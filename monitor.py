import base64
import json
import os
import shutil
import socket
import sqlite3
import ssl
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

XUI_DB = "/etc/x-ui/x-ui.db"
STATE_FILE = "/opt/DanyVPN/data/monitor_state.json"
ALERT_FILE = "/opt/DanyVPN/data/monitor_alerts.json"
ALERT_STRIKES = 2
SUB_MIN_ENTRIES = 3
RU_HOST = "root@10.10.10.1"
RU_KEY = "/root/.ssh/id_suicide"
RU_KNOWN_HOSTS = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "deploy", "ru_known_hosts")
SSH_CM = ["-o", "ControlMaster=auto", "-o", "ControlPath=/tmp/danyvpn-mon-%C",
          "-o", "ControlPersist=300"]
TLS_HOST = "game.37.114.46.113.sslip.io"
TLS_MIN_DAYS = 14
IP_DE = "37.114.46.113"
IP_RU = "185.105.117.230"
RU_SERVICES = {
    "danyvpn-ru-reality": "xray RU",
    "sing-box": "sing-box RU",
    "caddy": "Caddy RU",
    "danyvpn-tgrelay": "TG релей RU",
}
RU_PORTS = {
    443: "Caddy RU",
    2101: "вход RU",
    2103: "VMess RU",
    2104: "Trojan RU",
    2102: "Reality RU",
    2106: "XHTTP RU",
    4443: "DE VLESS relay RU",
    4444: "DE VMess relay RU",
    4445: "DE Trojan relay RU",
    4446: "DE XHTTP relay RU",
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
    "docker": "Docker",
    "ssh": "SSH",
    "fail2ban": "fail2ban",
    "tor@default": "Tor",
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
    2053: "VMess",
    2088: "VLESS",
    2092: "Trojan",
    2094: "Reality",
    443: "TLS вход",
    2087: "подписка http",
    8443: "MTProto",
    2106: "XHTTP",
}

UDP_PORTS = {
    2096: "TUIC",
    2097: "Hysteria2",
}

SERVERS = {
    2053: "VMess",
    2088: "VLESS",
    2092: "Trojan",
    2094: "Reality",
    2106: "XHTTP",
}

HTTP_CHECKS = {
    "веб локально": "http://127.0.0.1:2087/healthz",
    "сайт локально": "http://127.0.0.1:2087/",
}

DISK_MIN_FREE_PCT = 10
MEM_MIN_FREE_PCT = 10
LOAD_MAX_FACTOR = 6
CONN_MAX = 5000
BACKEND_PORT = 8000
BACKEND_CONN_MAX = 2000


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
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
           "-o", "StrictHostKeyChecking=yes", "-o", "LogLevel=ERROR",
           "-o", "UserKnownHostsFile=" + RU_KNOWN_HOSTS,
           "-i", RU_KEY] + SSH_CM + [RU_HOST] + args
    return subprocess.run(cmd, input=input, capture_output=True, text=True, timeout=timeout)


def _service_ok(name):
    _, out = _run(["systemctl", "is-active", name])
    return out == "active"


def _container_ok(name):
    rc, out = _run(["docker", "inspect", "-f", "{{.State.Running}}", name])
    return rc == 0 and out == "true"


def _tcp_ok(port):
    s = socket.socket()
    s.settimeout(5)
    try:
        s.connect(("127.0.0.1", port))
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
        count = len(links.own_links(
            links.read_inbounds(con), links.load_enc(), row["uuid"],
            flow=row["flow"] or "", allow=allow))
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
        for r in con.execute("select port, up, down from inbounds where remark like 'danyvpn%' order by port"):
            rows.append((r[0], int(r[1] or 0), int(r[2] or 0)))
    except Exception:
        pass
    finally:
        if con:
            con.close()
    return rows


def _fmt_gb(value):
    gb = value / 1024 ** 3
    if gb < 1:
        return "%.0f МБ" % (value / 1024 ** 2)
    return "%.2f ГБ" % gb


def _ru_checks():
    commands = ["systemctl is-active %s" % name for name in RU_SERVICES]
    for port in RU_PORTS:
        commands.append("ss -ltnH | grep -q ':%d ' && echo active || echo inactive" % port)
    try:
        r = _ssh(["; ".join(commands)], timeout=25)
    except Exception:
        return {"ru:host": False}, ["RU хост недоступен"]
    lines = [line.strip() for line in r.stdout.splitlines()]
    if r.returncode != 0 or len(lines) < len(RU_SERVICES) + len(RU_PORTS):
        return {"ru:host": False}, ["RU хост недоступен"]
    state = {"ru:host": True}
    problems = []
    index = 0
    for name, label in RU_SERVICES.items():
        ok = lines[index] == "active"
        index += 1
        state["ru:svc:" + name] = ok
        if not ok:
            problems.append("RU сервис: " + label)
    for port, label in RU_PORTS.items():
        ok = lines[index] == "active"
        index += 1
        state["ru:tcp:%d" % port] = ok
        if not ok:
            problems.append("RU порт %d (%s)" % (port, label))
    return state, problems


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
        r = _ssh(["curl", "-s", "-w", "%{http_code}", "-o", "/dev/null",
                  "https://danyvpn.cloudpub.ru/"], timeout=25)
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
        return links.own_links(links.read_inbounds(con), links.load_enc(),
                               row["uuid"], flow=row["flow"] or "")
    finally:
        con.close()


def _exit_picks(all_links):
    import links
    picks = []
    seen = set()
    for link in all_links:
        u = urllib.parse.urlsplit(link)
        q = dict(urllib.parse.parse_qsl(u.query))
        if link.startswith("vmess://"):
            try:
                body = link[8:].split("#", 1)[0]
                data = json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
                vm_host = str(data.get("add") or "")
                vm_port = int(data.get("port") or 0)
            except Exception:
                vm_host, vm_port = "", 0
        else:
            vm_host, vm_port = u.hostname or "", u.port or 0

        if (link.startswith("vless://") and vm_host == IP_RU and vm_port == 4447
              and (q.get("security") or "").lower() == "reality"
              and (q.get("sni") or "") in links.WHITELIST_DE_SNIS):
            sni = q["sni"]
            key = "exit:wl_de:%s" % sni
            if key not in seen:
                picks.append((key, "%s - %s" % (links.WHITELIST_LABEL, sni),
                              link, IP_DE, "ru")); seen.add(key)
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 2102
              and (q.get("security") or "").lower() == "reality"
              and (q.get("sni") or "") in links.WHITELIST_RU_SNIS):
            sni = q["sni"]
            key = "exit:wl_ru:%s" % sni
            if key not in seen:
                picks.append((key, "%s - %s" % (links.WHITELIST_LABEL, sni),
                              link, IP_RU, "ru")); seen.add(key)
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 443
              and (q.get("type") or "").lower() == "ws" and "ru_vless" not in seen):
            picks.append(("exit:ru_vless", "RU VLESS", link, IP_RU, "ru")); seen.add("ru_vless")
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 443
              and (q.get("type") or "").lower() == "xhttp" and "ru_xhttp" not in seen):
            picks.append(("exit:ru_xhttp", "RU XHTTP", link, IP_RU, "ru")); seen.add("ru_xhttp")
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 2102
              and (q.get("security") or "").lower() == "reality" and "ru_reality" not in seen):
            picks.append(("exit:ru_reality", "RU Reality", link, IP_RU, "ru")); seen.add("ru_reality")
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 4447
              and (q.get("security") or "").lower() == "reality" and "de_reality" not in seen):
            picks.append(("exit:de_reality", "DE Reality", link, IP_DE, "ru")); seen.add("de_reality")
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 4443
              and (q.get("type") or "").lower() == "ws" and "de_vless" not in seen):
            picks.append(("exit:de_vless", "DE VLESS", link, IP_DE, "ru")); seen.add("de_vless")
        elif (link.startswith("vless://") and vm_host == IP_RU and vm_port == 4446
              and (q.get("type") or "").lower() == "xhttp" and "de_xhttp" not in seen):
            picks.append(("exit:de_xhttp", "DE XHTTP", link, IP_DE, "ru")); seen.add("de_xhttp")
        elif (link.startswith("vmess://") and vm_host == IP_RU and vm_port == 4444
              and "de_vmess" not in seen):
            picks.append(("exit:de_vmess", "DE VMess", link, IP_DE, "ru")); seen.add("de_vmess")
        elif (link.startswith("vmess://") and vm_host == IP_RU and vm_port == 443
              and "ru_vmess" not in seen):
            picks.append(("exit:ru_vmess", "RU VMess", link, IP_RU, "ru")); seen.add("ru_vmess")
        elif (link.startswith("trojan://") and vm_host == IP_RU and vm_port == 4445
              and "de_trojan" not in seen):
            picks.append(("exit:de_trojan", "DE Trojan", link, IP_DE, "ru")); seen.add("de_trojan")
        elif (link.startswith("trojan://") and vm_host == IP_RU and vm_port == 443
              and "ru_trojan" not in seen):
            picks.append(("exit:ru_trojan", "RU Trojan", link, IP_RU, "ru")); seen.add("ru_trojan")
        elif (link.startswith("hysteria2://") and vm_host == IP_RU and vm_port == 2097
              and "de_hy2" not in seen):
            picks.append(("exit:de_hy2", "DE Hysteria2", link, IP_DE, "udp")); seen.add("de_hy2")
        elif (link.startswith("hysteria2://") and vm_host == IP_RU and vm_port != 2097
              and "ru_hy2" not in seen):
            picks.append(("exit:ru_hy2", "RU Hysteria2", link, IP_RU, "udp")); seen.add("ru_hy2")
        elif (link.startswith("tuic://") and vm_host == IP_RU and vm_port == 2096
              and "de_tuic" not in seen):
            picks.append(("exit:de_tuic", "DE TUIC", link, IP_DE, "udp")); seen.add("de_tuic")
        elif (link.startswith("tuic://") and vm_host == IP_RU and vm_port != 2096
              and "ru_tuic" not in seen):
            picks.append(("exit:ru_tuic", "RU TUIC", link, IP_RU, "udp")); seen.add("ru_tuic")
    return picks


def _exit_checks():
    try:
        picks = _exit_picks(_exit_links())
    except Exception as exc:
        return {}, ["выход: %s" % exc]
    state = {}
    problems = []
    ru_picks = [p for p in picks if p[4] == "ru"]
    udp_picks = [p for p in picks if p[4] == "udp"]
    ru_state, ru_problems = _ru_exit_checks([(k, l, ln, e) for k, l, ln, e, _ in ru_picks])
    state.update(ru_state)
    problems.extend(ru_problems)
    udp_state, udp_problems = _ru_udp_exit_checks([(k, l, ln, e) for k, l, ln, e, _ in udp_picks])
    state.update(udp_state)
    problems.extend(udp_problems)
    return state, problems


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


def _ru_exit_checks(picks):
    import happ
    ru = []
    for key, label, link, expected in picks:
        host = ""
        if link.startswith("vmess://"):
            try:
                body = link[8:].split("#", 1)[0]
                data = json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
                host = str(data.get("add") or "")
            except Exception:
                pass
        else:
            host = urllib.parse.urlsplit(link).hostname or ""
        if host == IP_RU:
            ru.append((key, label, link, expected))
    if not ru:
        return {}, []
    items = []
    for index, (key, label, link, expected) in enumerate(ru):
        proxy = None
        for prefix, func in happ.CONVERTERS:
            if link.startswith(prefix):
                proxy = func(link); break
        if not proxy:
            items.append({"key": key, "label": label, "expected": expected, "config": None})
            continue
        cfg = happ._base("test", [proxy, happ.DIRECT, happ.BLOCK],
                         [{"type": "field", "network": "tcp,udp", "outboundTag": "proxy"}])
        port = 39280 + index * 10
        for offset, inbound in enumerate(cfg["inbounds"]):
            inbound["port"] = port + offset
        items.append({"key": key, "label": label, "expected": expected, "config": cfg, "port": port})
    payload = base64.b64encode(json.dumps(items, ensure_ascii=False).encode("utf-8")).decode("ascii")
    remote = r'''import base64,json,subprocess,tempfile,time,os,sys
from concurrent.futures import ThreadPoolExecutor
items=json.loads(base64.b64decode(sys.argv[1]).decode('utf-8'))
XRAY="/usr/local/x-ui/bin/xray-linux-amd64"
def one(it):
    if not it.get('config'):
        return [it['key'],False,'не удалось разобрать',it['label'],it['expected']]
    fd,path=tempfile.mkstemp(suffix='.json'); os.close(fd)
    open(path,'w',encoding='utf-8').write(json.dumps(it['config'],ensure_ascii=False))
    proc=subprocess.Popen([XRAY,'run','-config',path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        okp=False
        for _ in range(40):
            try:
                import socket; s=socket.socket(); s.settimeout(0.2); s.connect(('127.0.0.1',it['port'])); s.close(); okp=True; break
            except Exception: time.sleep(0.2)
        if not okp:
            return [it['key'],False,'xray не запустился',it['label'],it['expected']]
        ip=''
        for url in ('https://api.ipify.org','https://ifconfig.me/ip','https://icanhazip.com'):
            r=subprocess.run(['curl','-s','-m','10','--socks5-hostname','127.0.0.1:%d'%it['port'],url], capture_output=True, text=True, timeout=15)
            ip=r.stdout.strip()
            if ip==it['expected']:
                return [it['key'], True, ip, it['label'], it['expected']]
        return [it['key'], False, ip, it['label'], it['expected']]
    except Exception as e:
        return [it['key'],False,str(e),it['label'],it['expected']]
    finally:
        try: proc.terminate(); proc.wait(5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        try: os.unlink(path)
        except Exception: pass
def one2(it):
    row=one(it)
    for _ in range(2):
        if row[1]:
            return row
        time.sleep(2)
        row=one(it)
    return row
with ThreadPoolExecutor(max_workers=6) as ex:
    out=list(ex.map(one2, items))
print(json.dumps(out, ensure_ascii=False))
'''
    try:
        r = _ssh(["python3", "-", payload], input=remote, timeout=240)
        rows = json.loads(r.stdout.strip() or "[]") if r.returncode == 0 else []
    except Exception as exc:
        return {k: False for k, *_ in ru}, ["выход RU: %s" % exc]
    state = {}
    problems = []
    got = {row[0]: row for row in rows}
    for key, label, _, expected in ru:
        row = got.get(key)
        if not row:
            state[key] = False
            problems.append("выход %s: нет ответа" % label)
        else:
            state[key] = bool(row[1])
            if not row[1]:
                problems.append("выход %s: %s вместо %s" % (label, row[2] or "нет ответа", expected))
    return state, problems


def _ru_udp_exit_checks(picks):
    ru = []
    for key, label, link, expected in picks:
        outbound = _singbox_outbound(link)
        if outbound and key.startswith("exit:de_"):
            outbound = dict(outbound)
            outbound["server"] = "10.10.10.2"
        if outbound:
            ru.append((key, label, outbound, expected))
        else:
            ru.append((key, label, None, expected))
    if not ru:
        return {}, []
    items = []
    for index, (key, label, outbound, expected) in enumerate(ru):
        if not outbound:
            items.append({"key": key, "label": label, "expected": expected, "config": None})
            continue
        port = 39380 + index * 10
        cfg = {
            "log": {"level": "error"},
            "inbounds": [{"type": "socks", "listen": "127.0.0.1", "listen_port": port}],
            "outbounds": [outbound],
        }
        items.append({"key": key, "label": label, "expected": expected, "config": cfg, "port": port})
    payload = base64.b64encode(json.dumps(items, ensure_ascii=False).encode("utf-8")).decode("ascii")
    remote = r'''import base64,json,subprocess,tempfile,time,os,sys
from concurrent.futures import ThreadPoolExecutor
items=json.loads(base64.b64decode(sys.argv[1]).decode('utf-8'))
BIN="/usr/local/bin/sing-box"
def one(it):
    if not it.get('config'):
        return [it['key'],False,'не удалось разобрать',it['label'],it['expected']]
    fd,path=tempfile.mkstemp(suffix='.json'); os.close(fd)
    open(path,'w',encoding='utf-8').write(json.dumps(it['config'],ensure_ascii=False))
    proc=subprocess.Popen([BIN,'run','-c',path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        okp=False
        for _ in range(40):
            try:
                import socket; s=socket.socket(); s.settimeout(0.2); s.connect(('127.0.0.1',it['port'])); s.close(); okp=True; break
            except Exception: time.sleep(0.2)
        if not okp:
            return [it['key'],False,'sing-box не запустился',it['label'],it['expected']]
        ip=''
        for url in ('https://api.ipify.org','https://ifconfig.me/ip','https://icanhazip.com'):
            r=subprocess.run(['curl','-s','-m','10','--socks5-hostname','127.0.0.1:%d'%it['port'],url], capture_output=True, text=True, timeout=15)
            ip=r.stdout.strip()
            if ip==it['expected']:
                return [it['key'], True, ip, it['label'], it['expected']]
        return [it['key'], False, ip, it['label'], it['expected']]
    except Exception as e:
        return [it['key'],False,str(e),it['label'],it['expected']]
    finally:
        try: proc.terminate(); proc.wait(5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        try: os.unlink(path)
        except Exception: pass
def one2(it):
    row=one(it)
    for _ in range(2):
        if row[1]:
            return row
        time.sleep(2)
        row=one(it)
    return row
with ThreadPoolExecutor(max_workers=4) as ex:
    out=list(ex.map(one2, items))
print(json.dumps(out, ensure_ascii=False))
'''
    try:
        r = _ssh(["python3", "-", payload], input=remote, timeout=180)
        rows = json.loads(r.stdout.strip() or "[]") if r.returncode == 0 else []
    except Exception as exc:
        return {k: False for k, *_ in ru}, ["выход RU UDP: %s" % exc]
    state = {}
    problems = []
    got = {row[0]: row for row in rows}
    for key, label, _, expected in ru:
        row = got.get(key)
        if not row:
            state[key] = False
            problems.append("выход %s: нет ответа" % label)
        else:
            state[key] = bool(row[1])
            if not row[1]:
                problems.append("выход %s: %s вместо %s" % (label, row[2] or "нет ответа", expected))
    return state, problems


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
    state = {}
    problems = []

    ru_state, ru_problems = _ru_checks()
    state.update(ru_state)
    problems.extend(ru_problems)

    service_items = list(SERVICES.items())
    for (name, label), ok in zip(
            service_items, _map(lambda item: _service_ok(item[0]), service_items)):
        state["svc:" + name] = ok
        if not ok:
            problems.append("сервис: " + label)

    container_items = list(CONTAINERS.items())
    for (name, label), ok in zip(
            container_items, _map(lambda item: _container_ok(item[0]), container_items)):
        state["ctr:" + name] = ok
        if not ok:
            problems.append("контейнер: " + label)

    tcp_items = list(TCP_PORTS.items())
    for (port, label), ok in zip(
            tcp_items, _map(lambda item: _tcp_ok(item[0]), tcp_items)):
        state["tcp:%d" % port] = ok
        if not ok:
            problems.append("порт %d (%s)" % (port, label))

    udp_listing = _run(["ss", "-ulpn"])[1]
    for port, label in UDP_PORTS.items():
        ok = _udp_ok(port, udp_listing)
        state["udp:%d" % port] = ok
        if not ok:
            problems.append("udp %d (%s)" % (port, label))

    http_items = list(HTTP_CHECKS.items())
    for (label, url), ok in zip(
            http_items, _map(lambda item: _http_ok(item[1]), http_items)):
        state["http:" + label] = ok
        if not ok:
            problems.append("проверка: " + label)

    cert_ok, cert_text = _cert_check()
    state["cert:tls"] = cert_ok
    if not cert_ok:
        problems.append(cert_text)

    slow = _map(lambda fn: fn(), [_exit_checks, _ru_sub_entries,
                                  _expected_sub_entries, _ru_site_check], workers=5)
    exit_state, exit_problems = slow[0]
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
    free_gb = du.free / 1024 ** 3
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
        mem_avail_pct = mem.get("MemAvailable", 0) * 100.0 / (mem.get("MemTotal", 0) or 1)
        _, out = _run(["sh", "-c", "ss -Htan state established | wc -l"])
        conns = int(out or 0)
        _, out = _run(["sh", "-c", "ss -Htan state established '( sport = :%d )' | wc -l" % BACKEND_PORT])
        backend_conns = int(out or 0)
    except Exception:
        pass
    state["de:load"] = load1 <= cores * LOAD_MAX_FACTOR
    if not state["de:load"]:
        problems.append("DE нагрузка: %.1f" % load1)
    state["de:mem"] = mem_avail_pct >= MEM_MIN_FREE_PCT
    if not state["de:mem"]:
        problems.append("DE память: свободно %.0f%%" % mem_avail_pct)
    state["de:conns"] = conns <= CONN_MAX and backend_conns <= BACKEND_CONN_MAX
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

    try:
        up_sec = float(open("/proc/uptime").read().split()[0])
        days = int(up_sec // 86400)
        hours = int(up_sec % 86400 // 3600)
        used_gb = (mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) / 1024 ** 2
        total_gb = mem.get("MemTotal", 0) / 1024 ** 2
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
        return {"strikes": data.get("strikes") or {},
                "active": list(data.get("active") or [])}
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
        if key not in state:
            strikes.pop(key, None)
    for key in list(active):
        if key not in state:
            active.discard(key)
    return ({"strikes": strikes, "active": sorted(active)},
            problems, recovered)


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
        sub, value = name.split(":", 1)
        if sub == "svc":
            return "RU сервис " + RU_SERVICES.get(value, value)
        if sub == "tcp":
            return "RU порт %s (%s)" % (value, RU_PORTS.get(int(value), ""))
        return "RU " + name
    if kind == "cert":
        return "сертификат TLS"
    if kind == "de":
        return {"load": "DE нагрузка", "mem": "DE память",
                "conns": "DE соединения"}.get(name, "DE " + name)
    if kind == "exit":
        if name.startswith("wl_de:") or name.startswith("wl_ru:"):
            return "выход Обход глушилок - " + name.split(":", 1)[1]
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
