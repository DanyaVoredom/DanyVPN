import json
import os
import shutil
import socket
import sqlite3
import ssl
import statistics
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import exit_probe

XUI_DB = "/etc/x-ui/x-ui.db"
STATE_FILE = "/opt/DanyVPN/data/monitor_state.json"
ALERT_FILE = "/opt/DanyVPN/data/monitor_alerts.json"
ALERT_STRIKES = 2
SUB_MIN_ENTRIES = 3
RU_DISK_MIN_FREE_PCT = 10
RU_MEM_MIN_FREE_PCT = 10
RU_LOAD_MAX = 6.0
RU_CERT_MIN_DAYS = 14
BIND_EXPECT = {
    2088: "127.0.0.1",
    2094: "10.10.10.2",
    2095: "10.10.10.2",
    2096: "10.10.10.2",
    2097: "10.10.10.2",
    8443: "10.10.10.2",
}
RESTORE_STATUS = "/opt/DanyVPN/data/restore_test.ok"
RU_HOST = "root@10.10.10.1"
RU_KEY = "/root/.ssh/id_suicide"
RU_KNOWN_HOSTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "deploy", "ru_known_hosts"
)
SSH_CM = [
    "-o",
    "ControlMaster=auto",
    "-o",
    "ControlPath=/tmp/danyvpn-mon-%C",
    "-o",
    "ControlPersist=300",
]
TLS_HOST = "game.37.114.46.113.sslip.io"
TLS_MIN_DAYS = 14
IP_DE = "37.114.46.113"
IP_RU = "185.105.117.230"
RU_SERVICES = {
    "danyvpn-ru-reality": "xray RU",
    "sing-box": "sing-box RU",
    "caddy": "Caddy RU",
    "danyvpn-tgrelay": "TG релей RU",
    "danyvpn-qos": "QoS RU",
    "danyvpn-deadman.timer": "deadman RU",
}
RU_PORTS = {
    443: "Caddy RU",
    2101: "RU VLESS",
    2102: "Reality RU",
    4443: "DE VLESS relay RU",
    4445: "DE VLESS Flow relay RU",
    4447: "DE Reality relay RU",
}

SERVICES = {
    "x-ui": "панель x-ui",
    "caddy": "Caddy",
    "cloudpub": "CloudPub",
    "sing-box": "sing-box",
    "mtprotoproxy": "MTProto прокси",
    "danyvpn": "бот",
    "danyvpn-web": "веб-фронт",
    "danyvpn-qos": "QoS",
    "danyvpn-qos.timer": "QoS таймер",
    "danyvpn-restore-test.timer": "тест восстановления",
    "docker": "Docker",
    "ssh": "SSH",
    "fail2ban": "fail2ban",
    "tor@default": "Tor",
    "shiroapi-guard.timer": "защита ShiroAPI от утечки соединений",
}

CONTAINERS = {
    "tracker-grafana": "tracker grafana",
    "tracker-nginx": "tracker nginx",
    "suicide_nginx": "suicide nginx",
    "suicide_php": "suicide php",
    "suicide_tor": "suicide tor",
    "suicide_mariadb": "suicide db",
    "suicide_i2pd": "suicide i2pd",
    "shironet-db-1": "shironet db",
}

TCP_PORTS = {
    2088: "VLESS",
    2094: "Reality",
    2095: "VLESS Flow",
    443: "TLS вход",
    2087: "подписка http",
    8443: "MTProto",
}
TCP_HOSTS = {2094: "10.10.10.2", 2095: "10.10.10.2", 8443: "10.10.10.2"}

UDP_PORTS = {
    2096: "TUIC",
    2097: "Hysteria2",
}

SERVERS = {
    2088: "VLESS",
    2094: "Reality",
    2095: "VLESS Flow",
}

HTTP_CHECKS = {
    "веб локально": "http://127.0.0.1:2087/healthz",
    "сайт локально": "http://127.0.0.1:2087/",
}

DISK_MIN_FREE_PCT = 10
MEM_MIN_FREE_PCT = 10
LOAD_MAX_FACTOR = 6
BACKEND_PORT = 8000
BACKEND_CONN_MAX = 3000
# ss reports both local socket endpoints; reserve 500 entries for other traffic.
CONN_MAX = 2 * BACKEND_CONN_MAX + 500
_GATHER_LOCK = threading.Lock()
_GATHER_CACHE = None
_GATHER_TTL = 10


def _run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return out.returncode, out.stdout.strip()
    except Exception as e:
        return 1, str(e)


def _map(func, items, workers=12):
    items = list(items)
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as pool:
        return list(pool.map(func, items))


def _ssh(args, input=None, timeout=30):
    cmd = (
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "LogLevel=ERROR",
            "-o",
            "UserKnownHostsFile=" + RU_KNOWN_HOSTS,
            "-i",
            RU_KEY,
        ]
        + SSH_CM
        + [RU_HOST]
        + args
    )
    return subprocess.run(
        cmd, input=input, capture_output=True, text=True, timeout=timeout
    )


def _service_ok(name):
    _, out = _run(["systemctl", "is-active", name])
    return out == "active"


def _connections_ok(conns, backend_conns):
    return conns <= CONN_MAX and backend_conns <= BACKEND_CONN_MAX


def _container_ok(name):
    rc, out = _run(["docker", "inspect", "-f", "{{.State.Running}}", name])
    return rc == 0 and out == "true"


def _tcp_ok(port):
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect((TCP_HOSTS.get(port, "127.0.0.1"), port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def _udp_ok(port, listing=None):
    if listing is None:
        _, listing = _run(["ss", "-ulpn"])
    return (":%d " % port) in listing or (":%d\t" % port) in listing


def _http_ok(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "danyvpn-monitor"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except Exception:
        return False


_EXPECTED = {"ts": 0.0, "value": SUB_MIN_ENTRIES}


def _expected_sub_entries():
    now = time.time()
    if now - _EXPECTED["ts"] < 3600:
        return _EXPECTED["value"]
    import links

    con = None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
        con.row_factory = sqlite3.Row
        row = con.execute(
            "select uuid, flow, sub_id from clients where enable=1 and sub_id <> '' order by id limit 1"
        ).fetchone()
        if not row:
            return SUB_MIN_ENTRIES
        allow = links.ports_for_sub_id(con, row["sub_id"])
        count = len(
            links.own_links(
                links.read_inbounds(con),
                links.load_enc(),
                row["uuid"],
                flow=row["flow"] or "",
                allow=allow,
            )
        )
        value = max(SUB_MIN_ENTRIES, count)
        _EXPECTED["ts"] = now
        _EXPECTED["value"] = value
        return value
    except Exception:
        return SUB_MIN_ENTRIES
    finally:
        if con:
            con.close()


def _traffic():
    rows = []
    con = None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
        for r in con.execute(
            "select port, up, down from inbounds where remark like 'danyvpn%' order by port"
        ):
            rows.append((r[0], int(r[1] or 0), int(r[2] or 0)))
    except Exception:
        pass
    finally:
        if con:
            con.close()
    return rows


def _fmt_gb(value):
    gb = value / 1024**3
    if gb < 1:
        return "%.0f МБ" % (value / 1024**2)
    return "%.2f ГБ" % gb


def _ru_checks():
    command = "systemctl is-active -- %s; ss -ltnH" % " ".join(RU_SERVICES)
    try:
        r = _ssh([command], timeout=25)
    except Exception:
        return {"ru:host": False}, ["RU хост недоступен"]
    lines = [line.strip() for line in r.stdout.splitlines()]
    services = lines[: len(RU_SERVICES)]
    if (
        r.returncode != 0
        or len(services) != len(RU_SERVICES)
        or any(len(line.split()) != 1 for line in services)
    ):
        return {"ru:host": False}, ["RU хост недоступен"]
    listeners = set()
    for line in lines[len(RU_SERVICES) :]:
        fields = line.split()
        if len(fields) >= 5 and fields[0] == "LISTEN":
            port = fields[3].rsplit(":", 1)[-1]
            if port.isdecimal():
                listeners.add(int(port))
    state = {"ru:host": True}
    problems = []
    for (name, label), status in zip(RU_SERVICES.items(), services):
        ok = status == "active"
        state["ru:svc:" + name] = ok
        if not ok:
            problems.append("RU сервис: " + label)
    for port, label in RU_PORTS.items():
        ok = port in listeners
        state["ru:tcp:%d" % port] = ok
        if not ok:
            problems.append("RU порт %d (%s)" % (port, label))
    return state, problems


def _ru_metrics():
    command = (
        "df -P / | tail -1; echo __FREE__; free -m; echo __LOAD__; cat /proc/loadavg; "
        "echo __NAT__; iptables -t nat -C PREROUTING -p tcp --dport 4448 "
        "-j DNAT --to-destination 10.10.10.2:8443; echo nat=$?; "
        "echo __CERT__; openssl x509 -in /etc/sing-box/caddy/vpn.yukino.my.crt "
        "-noout -enddate 2>/dev/null || echo nocert; "
        "echo __NTP__; timedatectl show -p NTPSynchronized --value 2>/dev/null || echo unknown"
    )
    try:
        r = _ssh([command], timeout=25)
    except Exception:
        return {}, ["RU метрики недоступны"]
    parts = {"df": []}
    current = "df"
    markers = {
        "__FREE__": "free",
        "__LOAD__": "load",
        "__NAT__": "nat",
        "__CERT__": "cert",
        "__NTP__": "ntp",
    }
    for line in r.stdout.splitlines():
        line = line.strip()
        if line in markers:
            current = markers[line]
            parts.setdefault(current, [])
        else:
            parts.setdefault(current, []).append(line)

    state = {}
    problems = []
    try:
        fields = parts.get("df", [""])[0].split()
        total = int(fields[1])
        avail = int(fields[3])
        free_pct = avail * 100.0 / (total or 1)
        state["ru:disk"] = free_pct >= RU_DISK_MIN_FREE_PCT
        if not state["ru:disk"]:
            problems.append("RU диск: свободно %.1f%%" % free_pct)
    except Exception:
        state["ru:disk"] = False
        problems.append("RU диск: не удалось прочитать df")
    try:
        mem_line = next(
            line for line in parts.get("free", []) if line.startswith("Mem:")
        )
        values = mem_line.split()[1:]
        total = int(values[0])
        avail = int(values[5])
        avail_pct = avail * 100.0 / (total or 1)
        state["ru:mem"] = avail_pct >= RU_MEM_MIN_FREE_PCT
        if not state["ru:mem"]:
            problems.append("RU память: свободно %.0f%%" % avail_pct)
    except Exception:
        state["ru:mem"] = False
        problems.append("RU память: не удалось прочитать free")
    try:
        load1 = float(parts.get("load", [""])[0].split()[0])
        state["ru:load"] = load1 <= RU_LOAD_MAX
        if not state["ru:load"]:
            problems.append("RU нагрузка: %.1f" % load1)
    except Exception:
        state["ru:load"] = False
        problems.append("RU нагрузка: не удалось прочитать loadavg")
    nat_lines = parts.get("nat", [])
    state["ru:nat:tgrelay"] = bool(nat_lines) and nat_lines[-1] == "nat=0"
    if not state["ru:nat:tgrelay"]:
        problems.append("RU DNAT Telegram 4448 отсутствует")
    cert_lines = parts.get("cert", [])
    try:
        value = cert_lines[0].split("=", 1)[1]
        left = (ssl.cert_time_to_seconds(value) - time.time()) / 86400
        state["ru:cert"] = left >= RU_CERT_MIN_DAYS
        if not state["ru:cert"]:
            problems.append("RU сертификат: осталось %.0f дн" % left)
    except Exception:
        state["ru:cert"] = False
        problems.append("RU сертификат: не удалось прочитать")
    ntp = parts.get("ntp", [""])[0].strip()
    state["ru:ntp"] = ntp == "yes"
    if not state["ru:ntp"]:
        problems.append("RU NTP не синхронизирован")
    return state, problems


def _bind_check():
    rc, out = _run(["ss", "-lntup"])
    state = {}
    problems = []
    if rc != 0:
        return {"bind:all": False}, ["bind: ss недоступен"]
    locals_ = []
    for line in out.splitlines():
        fields = line.split()
        if len(fields) >= 5:
            locals_.append(fields[4])
    for port, host in BIND_EXPECT.items():
        exact = "%s:%d" % (host, port)
        public = ("0.0.0.0:%d" % port, "*:%d" % port, "[::]:%d" % port)
        found = any(value == exact for value in locals_)
        exposed = any(value in public for value in locals_)
        ok = found and not exposed
        state["bind:%d" % port] = ok
        if not ok:
            problems.append("привязка порта %d: ожидался %s" % (port, host))
    return state, problems


def _de_ntp():
    rc, out = _run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    ok = rc == 0 and out.strip() == "yes"
    return ok


def _xui_check():
    import xui_validate

    problems = xui_validate.validate()
    return not problems, problems


def _qos_check():
    rc, out = _run(["iptables", "-t", "mangle", "-S"])
    return rc == 0 and "set-dscp 0x2e" in out and "set-mss 1360" in out


def _ru_qos_check():
    command = (
        'tc qdisc show dev ens3 | grep -q "qdisc prio 1:" && '
        'tc filter show dev ens3 parent 1: | grep -q "flowid 1:1" && '
        'iptables -t mangle -S | grep -q "set-dscp 0x2e"'
    )
    try:
        r = _ssh([command], timeout=15)
    except Exception:
        return False
    return r.returncode == 0


def _restore_check():
    try:
        return time.time() - os.path.getmtime(RESTORE_STATUS) <= 35 * 86400
    except OSError:
        return False


def _sub_url():
    import config

    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    try:
        row = con.execute(
            "select sub_id from clients where enable=1 and sub_id <> '' order by id limit 1"
        ).fetchone()
    finally:
        con.close()
    if row and row[0]:
        return "%s/s/%s" % (config.SUB_BASE_URL, row[0])
    return ""


def _ru_sub_entries():
    url = _sub_url()
    if not url:
        return 0
    script = (
        "import base64, urllib.request\n"
        "url = %r\n"
        "req = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})\n"
        "raw = urllib.request.urlopen(req, timeout=15).read().decode().strip()\n"
        "text = base64.b64decode(raw).decode()\n"
        "print(len([line for line in text.splitlines() if '://' in line]))\n"
    ) % url
    try:
        r = _ssh(["python3", "-"], input=script, timeout=30)
    except Exception:
        return 0
    if r.returncode != 0:
        return 0
    try:
        return int(r.stdout.strip() or 0)
    except ValueError:
        return 0


def _ru_site_check():
    try:
        r = _ssh(
            [
                "curl",
                "-s",
                "-w",
                "%{http_code}",
                "-o",
                "/dev/null",
                "https://danyvpn.cloudpub.ru/",
            ],
            timeout=25,
        )
        return r.stdout.strip() == "200"
    except Exception:
        return False


def _exit_links():
    import links

    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    con.row_factory = sqlite3.Row
    try:
        row = con.execute(
            "select uuid, flow from clients where enable=1 and uuid <> '' order by id limit 1"
        ).fetchone()
        if not row:
            return []
        return links.own_links(
            links.read_inbounds(con),
            links.load_enc(),
            row["uuid"],
            flow=row["flow"] or "",
        )
    finally:
        con.close()


def _exit_picks(all_links):
    picks = []
    seen = set()
    for link in all_links:
        try:
            u = urllib.parse.urlsplit(link)
            q = dict(urllib.parse.parse_qsl(u.query))
        except ValueError:
            continue
        try:
            host = u.hostname or ""
            port = u.port or 0
        except ValueError:
            continue
        if (
            link.startswith("vless://")
            and host == IP_RU
            and port == 4445
            and q.get("flow") == "xtls-rprx-vision"
            and "de_flow" not in seen
        ):
            picks.append(("exit:de_flow", "DE VLESS Flow", link, IP_DE, "ru"))
            seen.add("de_flow")
        elif (
            link.startswith("vless://")
            and host == IP_RU
            and port == 443
            and (q.get("type") or "").lower() == "ws"
            and q.get("path") in (None, "", "/ru")
            and "ru_vless" not in seen
        ):
            picks.append(("exit:ru_vless", "RU VLESS", link, IP_RU, "ru"))
            seen.add("ru_vless")
        elif (
            link.startswith("vless://")
            and host == IP_RU
            and port == 2102
            and (q.get("security") or "").lower() == "reality"
            and "ru_reality" not in seen
        ):
            picks.append(("exit:ru_reality", "RU Reality", link, IP_RU, "ru"))
            seen.add("ru_reality")
        elif (
            link.startswith("vless://")
            and host == IP_RU
            and port == 4447
            and (q.get("security") or "").lower() == "reality"
            and "de_reality" not in seen
        ):
            picks.append(("exit:de_reality", "DE Reality", link, IP_DE, "ru"))
            seen.add("de_reality")
        elif (
            link.startswith("vless://")
            and host == IP_RU
            and port == 4443
            and (q.get("type") or "").lower() == "ws"
            and "de_vless" not in seen
        ):
            picks.append(("exit:de_vless", "DE VLESS", link, IP_DE, "ru"))
            seen.add("de_vless")
        elif (
            link.startswith("hysteria2://")
            and host == IP_RU
            and port == 2097
            and "de_hy2" not in seen
        ):
            picks.append(("exit:de_hy2", "DE Hysteria2", link, IP_DE, "udp"))
            seen.add("de_hy2")
        elif (
            link.startswith("hysteria2://")
            and host == IP_RU
            and port != 2097
            and "ru_hy2" not in seen
        ):
            picks.append(("exit:ru_hy2", "RU Hysteria2", link, IP_RU, "udp"))
            seen.add("ru_hy2")
        elif (
            link.startswith("tuic://")
            and host == IP_RU
            and port == 2096
            and "de_tuic" not in seen
        ):
            picks.append(("exit:de_tuic", "DE TUIC", link, IP_DE, "udp"))
            seen.add("de_tuic")
        elif (
            link.startswith("tuic://")
            and host == IP_RU
            and port != 2096
            and "ru_tuic" not in seen
        ):
            picks.append(("exit:ru_tuic", "RU TUIC", link, IP_RU, "udp"))
            seen.add("ru_tuic")
    return picks


def _exit_checks():
    try:
        picks = _exit_picks(_exit_links())
    except Exception:
        return {"exit:probe": False}, ["выход: не удалось получить профили"], {}
    if not picks:
        return {"exit:probe": False}, ["выход: нет профилей для проверки"], {}
    return _probe_routes(_exit_probe_items(picks))


def _singbox_outbound(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    if link.startswith("hysteria2://"):
        out = {
            "type": "hysteria2",
            "server": u.hostname,
            "server_port": u.port or 443,
            "password": urllib.parse.unquote(u.username or ""),
            "tls": {"enabled": True, "server_name": q.get("sni") or u.hostname},
        }
        if q.get("obfs"):
            out["obfs"] = {"type": q["obfs"], "password": q.get("obfs-password") or ""}
        return out
    if link.startswith("tuic://"):
        return {
            "type": "tuic",
            "server": u.hostname,
            "server_port": u.port or 443,
            "uuid": urllib.parse.unquote(u.username or ""),
            "password": urllib.parse.unquote(u.password or ""),
            "congestion_control": q.get("congestion_control") or "bbr",
            "tls": {
                "enabled": True,
                "server_name": q.get("sni") or u.hostname,
                "alpn": [a for a in (q.get("alpn") or "h3").split(",") if a],
            },
        }
    return None


def _exit_probe_items(picks):
    import happ

    items = []
    for key, label, link, expected, route in picks:
        engine = "sing-box" if route == "udp" else "xray"
        cfg = None
        try:
            if engine == "sing-box":
                outbound = _singbox_outbound(link)
                if outbound:
                    if expected == IP_DE:
                        outbound["server"] = "10.10.10.2"
                    cfg = {
                        "log": {"level": "error"},
                        "inbounds": [{"type": "socks", "listen": "127.0.0.1"}],
                        "outbounds": [outbound],
                    }
            else:
                proxy = happ.convert(link)
                if proxy:
                    cfg = happ._base(
                        "test",
                        [proxy, happ.DIRECT, happ.BLOCK],
                        [
                            {
                                "type": "field",
                                "network": "tcp,udp",
                                "outboundTag": "proxy",
                            }
                        ],
                    )
                    del cfg["inbounds"][1:]
        except ValueError:
            pass
        items.append(
            {
                "key": key,
                "label": label,
                "expected": expected,
                "engine": engine,
                "config": cfg,
            }
        )
    return items


def _probe_routes(items):
    try:
        r = _ssh(
            ["python3", "-"],
            input=exit_probe.remote_program(items),
            timeout=exit_probe.ssh_timeout(len(items)),
        )
        rows = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        rows = None
    if not isinstance(rows, dict) or items and not rows:
        return {"exit:probe": False}, ["выход: не удалось выполнить проверки на RU"], {}
    state = {"exit:probe": True}
    problems = []
    timings = {}
    for item in items:
        key, label, expected = item["key"], item["label"], item["expected"]
        row = rows.get(key)
        row = row if isinstance(row, dict) else {}
        ip, ms = row.get("ip"), row.get("ms")
        state[key] = ip == expected and type(ms) is int and ms >= 0
        if state[key]:
            timings.setdefault(expected, []).append(ms)
        else:
            reason = (
                "%s вместо %s" % (ip, expected)
                if ip and ip != expected
                else row.get("error")
            )
            problems.append("выход %s: %s" % (label, reason or "нет ответа"))
    return state, problems, timings


def _cert_check():
    try:
        context = ssl.create_default_context()
        with socket.create_connection((TLS_HOST, 443), timeout=6) as raw:
            with context.wrap_socket(raw, server_hostname=TLS_HOST) as tls:
                cert = tls.getpeercert()
        left = (ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400
        ok = left >= TLS_MIN_DAYS
        return ok, "сертификат TLS: осталось %.0f дн" % left
    except Exception as exc:
        return False, "сертификат TLS: %s" % exc


def gather():
    global _GATHER_CACHE
    with _GATHER_LOCK:
        if _GATHER_CACHE is None or time.monotonic() - _GATHER_CACHE[0] >= _GATHER_TTL:
            state, text = _gather()
            _GATHER_CACHE = time.monotonic(), state, text
        return _GATHER_CACHE[1].copy(), _GATHER_CACHE[2]


def _gather():
    state = {}
    problems = []

    ru_state, ru_problems = _ru_checks()
    state.update(ru_state)
    problems.extend(ru_problems)
    ru_metric_state, ru_metric_problems = _ru_metrics()
    state.update(ru_metric_state)
    problems.extend(ru_metric_problems)
    state["ru:qos"] = _ru_qos_check()
    if not state["ru:qos"]:
        problems.append("RU QoS: prio/filter/DSCP не найдены")

    service_items = list(SERVICES.items())
    for (name, label), ok in zip(
        service_items, _map(lambda item: _service_ok(item[0]), service_items)
    ):
        state["svc:" + name] = ok
        if not ok:
            problems.append("сервис: " + label)

    container_items = list(CONTAINERS.items())
    for (name, label), ok in zip(
        container_items, _map(lambda item: _container_ok(item[0]), container_items)
    ):
        state["ctr:" + name] = ok
        if not ok:
            problems.append("контейнер: " + label)

    tcp_items = list(TCP_PORTS.items())
    for (port, label), ok in zip(
        tcp_items, _map(lambda item: _tcp_ok(item[0]), tcp_items)
    ):
        state["tcp:%d" % port] = ok
        if not ok:
            problems.append("порт %d (%s)" % (port, label))

    udp_listing = _run(["ss", "-ulpn"])[1]
    for port, label in UDP_PORTS.items():
        ok = _udp_ok(port, udp_listing)
        state["udp:%d" % port] = ok
        if not ok:
            problems.append("udp %d (%s)" % (port, label))

    bind_state, bind_problems = _bind_check()
    state.update(bind_state)
    problems.extend(bind_problems)

    http_items = list(HTTP_CHECKS.items())
    for (label, url), ok in zip(
        http_items, _map(lambda item: _http_ok(item[1]), http_items)
    ):
        state["http:" + label] = ok
        if not ok:
            problems.append("проверка: " + label)

    cert_ok, cert_text = _cert_check()
    state["cert:tls"] = cert_ok
    if not cert_ok:
        problems.append(cert_text)
    state["ntp:de"] = _de_ntp()
    if not state["ntp:de"]:
        problems.append("DE NTP не синхронизирован")
    state["xui:valid"], xui_problems = _xui_check()
    if not state["xui:valid"]:
        problems.append(
            "x-ui: " + (xui_problems[0] if xui_problems else "конфиг невалиден")
        )
    state["de:qos"] = _qos_check()
    if not state["de:qos"]:
        problems.append("DE QoS: DSCP/MSS не найдены")
    state["backup:restore"] = _restore_check()
    if not state["backup:restore"]:
        problems.append("бэкап: нет свежего теста восстановления")

    slow = _map(
        lambda fn: fn(),
        [_exit_checks, _ru_sub_entries, _expected_sub_entries, _ru_site_check],
        workers=5,
    )
    exit_state, exit_problems, exit_timings = slow[0]
    state.update(exit_state)
    problems.extend(exit_problems)

    sub_count = slow[1]
    expected = slow[2]
    sub_ok = sub_count >= expected
    state["sub:entries"] = sub_ok
    if not sub_ok:
        problems.append("подписка: записей %d из %d" % (sub_count, expected))

    site_ok = slow[3]
    state["http:сайт cloudpub"] = site_ok
    if not site_ok:
        problems.append("проверка: сайт cloudpub")

    du = shutil.disk_usage("/")
    free_gb = du.free / 1024**3
    free_pct = du.free * 100 / du.total
    state["disk"] = free_pct >= DISK_MIN_FREE_PCT
    if not state["disk"]:
        problems.append("диск: свободно %.1f%%" % free_pct)

    cores = os.cpu_count() or 1
    load1 = 0.0
    mem = {}
    mem_avail_pct = 100.0
    conns = 0
    backend_conns = 0
    try:
        load1 = float(open("/proc/loadavg").read().split()[0])
        for line in open("/proc/meminfo"):
            parts = line.split(":")
            if len(parts) == 2:
                mem[parts[0].strip()] = int(parts[1].split()[0])
        mem_avail_pct = (
            mem.get("MemAvailable", 0) * 100.0 / (mem.get("MemTotal", 0) or 1)
        )
        _, out = _run(["sh", "-c", "ss -Htan state established | wc -l"])
        conns = int(out or 0)
        _, out = _run(
            [
                "sh",
                "-c",
                "ss -Htan state established '( sport = :%d )' | wc -l" % BACKEND_PORT,
            ]
        )
        backend_conns = int(out or 0)
    except Exception:
        pass
    state["de:load"] = load1 <= cores * LOAD_MAX_FACTOR
    if not state["de:load"]:
        problems.append("DE нагрузка: %.1f" % load1)
    state["de:mem"] = mem_avail_pct >= MEM_MIN_FREE_PCT
    if not state["de:mem"]:
        problems.append("DE память: свободно %.0f%%" % mem_avail_pct)
    state["de:conns"] = _connections_ok(conns, backend_conns)
    if not state["de:conns"]:
        problems.append("DE соединения: %d (backend %d)" % (conns, backend_conns))

    lines = []
    if problems:
        lines.append("Проблемы:")
        lines.extend(problems)
    else:
        lines.append("Все сервисы в норме.")

    lines.append("")
    lines.append("Диск: %.1f ГБ свободно (%.0f%%)" % (free_gb, free_pct))
    lines.append("Записей в подписке: %d" % sub_count)
    for name, ip in (("DE", IP_DE), ("RU", IP_RU)):
        ms = exit_timings.get(ip)
        if ms:
            lines.append(
                "HTTPS %s из RU: %.0f мс (медиана, %d проф.)"
                % (name, statistics.median(ms), len(ms))
            )

    try:
        up_sec = float(open("/proc/uptime").read().split()[0])
        days = int(up_sec // 86400)
        hours = int(up_sec % 86400 // 3600)
        used_gb = (mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) / 1024**2
        total_gb = mem.get("MemTotal", 0) / 1024**2
        lines.append("Нагрузка: %.2f, аптайм %d д %d ч" % (load1, days, hours))
        lines.append("Память: %.1f из %.1f ГБ" % (used_gb, total_gb))
        lines.append("Соединений: %d (backend %d)" % (conns, backend_conns))
    except Exception:
        pass

    traffic = _traffic()
    if traffic:
        lines.append("")
        lines.append("Трафик по серверам (всего):")
        total = 0
        for port, up, down in traffic:
            name = SERVERS.get(port, "порт %d" % port)
            total += up + down
            lines.append("%s: %s" % (name, _fmt_gb(up + down)))
        lines.append("Итого: %s" % _fmt_gb(total))

    return state, "\n".join(lines)


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                state = json.load(f)
            for old, new in (("de_hy2", "exit:de_hy2"), ("ru_vless", "exit:ru_vless")):
                if old in state and new not in state:
                    state[new] = state.pop(old)
            return state
        except Exception:
            return {}
    return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def load_alerts():
    try:
        with open(ALERT_FILE) as f:
            data = json.load(f)
        return {
            "strikes": data.get("strikes") or {},
            "active": list(data.get("active") or []),
        }
    except Exception:
        return {"strikes": {}, "active": []}


def save_alerts(alerts):
    tmp = ALERT_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(alerts, f)
    os.replace(tmp, ALERT_FILE)


def alerts_update(alerts, state):
    strikes = dict(alerts.get("strikes") or {})
    active = set(alerts.get("active") or [])
    problems = []
    recovered = []
    for key, ok in state.items():
        if ok:
            strikes.pop(key, None)
            if key in active:
                active.discard(key)
                recovered.append(key)
        else:
            strikes[key] = min(ALERT_STRIKES, strikes.get(key, 0) + 1)
            if strikes[key] >= ALERT_STRIKES and key not in active:
                active.add(key)
                problems.append(key)
    for key in list(strikes):
        if key not in state and not (
            state.get("exit:probe") is False and key.startswith("exit:")
        ):
            strikes.pop(key, None)
    for key in list(active):
        if key not in state and not (
            state.get("exit:probe") is False and key.startswith("exit:")
        ):
            active.discard(key)
    return ({"strikes": strikes, "active": sorted(active)}, problems, recovered)


def label_of(key):
    if ":" not in key:
        if key == "disk":
            return "диск"
        return key
    kind, name = key.split(":", 1)
    if kind == "svc":
        return "сервис " + SERVICES.get(name, name)
    if kind == "ctr":
        return "контейнер " + CONTAINERS.get(name, name)
    if kind == "tcp":
        return "порт %s (%s)" % (name, TCP_PORTS.get(int(name), ""))
    if kind == "udp":
        return "udp %s (%s)" % (name, UDP_PORTS.get(int(name), ""))
    if kind == "http":
        return "проверка " + name
    if kind == "ru":
        if name == "host":
            return "RU хост"
        if name in ("disk", "mem", "load"):
            return {"disk": "RU диск", "mem": "RU память", "load": "RU нагрузка"}[name]
        if name == "qos":
            return "RU QoS"
        if name.startswith("nat:"):
            return "RU DNAT Telegram"
        if name == "cert" or name.startswith("cert:"):
            return "сертификат RU"
        if name == "ntp" or name.startswith("ntp:"):
            return "NTP RU"
        sub, value = name.split(":", 1)
        if sub == "svc":
            return "RU сервис " + RU_SERVICES.get(value, value)
        if sub == "tcp":
            return "RU порт %s (%s)" % (value, RU_PORTS.get(int(value), ""))
        return "RU " + name
    if kind == "cert":
        return "сертификат RU" if name == "ru" else "сертификат TLS"
    if kind == "bind":
        return "привязка порта " + name
    if kind == "ntp":
        return "NTP " + name
    if kind == "de":
        return {
            "load": "DE нагрузка",
            "mem": "DE память",
            "conns": "DE соединения",
            "qos": "DE QoS",
        }.get(name, "DE " + name)
    if kind == "xui":
        return "x-ui конфиг"
    if kind == "backup":
        return "тест восстановления бэкапа"
    if kind == "exit":
        if name == "probe":
            return "проверки выходов из RU"
        return "выход " + name
    if kind == "net":
        return "интерфейс " + name
    if kind == "dns":
        return "DNS " + name
    if kind == "sub":
        return "подписка (%s)" % name
    if kind == "disk":
        return "диск"
    return key
