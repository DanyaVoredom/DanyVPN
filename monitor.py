import json
import os
import shutil
import socket
import sqlite3
import ssl
import struct
import subprocess
import time
import urllib.request

XUI_DB = "/etc/x-ui/x-ui.db"
STATE_FILE = "/opt/DanyVPN/data/monitor_state.json"
SUB_FILE = "/var/www/xray-sub/sub.txt"
SUB_MIN_ENTRIES = 3

SERVICES = {
    "x-ui": "панель x-ui",
    "caddy": "Caddy",
    "cloudpub": "CloudPub",
    "sing-box": "sing-box",
    "mtg": "MTProto прокси",
    "danyvpn": "бот",
    "danyvpn-web": "веб-фронт",
    "docker": "Docker",
    "ssh": "SSH",
    "fail2ban": "fail2ban",
    "tor@default": "Tor",
    "unbound": "DNS",
}

CONTAINERS = {
    "tracker-grafana": "tracker grafana",
    "tracker-nginx": "tracker nginx",
    "suicide_nginx": "suicide nginx",
    "suicide_php": "suicide php",
    "suicide_tor": "suicide tor",
    "suicide_mariadb": "suicide db",
    "suicide_i2pd": "suicide i2pd",
    "notion_ai_service": "notion ai",
    "shironet-db-1": "shironet db",
}

TCP_PORTS = {
    2053: "Сервер 1",
    2088: "Сервер 2",
    2091: "Сервер 3",
    2094: "Сервер 4",
    2089: "Сервер 5",
    2090: "Сервер 6",
    2092: "Сервер 7",
    443: "TLS вход",
    2087: "подписка http",
    8443: "MTProto",
    853: "DNS DoT",
    9443: "DNS DoH",
}

UDP_PORTS = {
    2093: "Игровой h3",
    2098: "Игровой 2 hy2",
    2097: "Игровой 3 hy2",
    2095: "Игровой 4 tuic",
}

SERVERS = {
    2053: "Сервер 1",
    2088: "Сервер 2",
    2091: "Сервер 3",
    2094: "Сервер 4",
    2089: "Сервер 5",
    2090: "Сервер 6",
    2092: "Сервер 7",
    2093: "Игровой",
    2098: "Игровой 2",
    2097: "Игровой 3",
    2095: "Игровой 4",
}

HTTP_CHECKS = {
    "веб локально": "http://127.0.0.1:2087/healthz",
    "сайт локально": "http://127.0.0.1:2087/",
    "сайт cloudpub": "https://danyvpn.cloudpub.ru/",
}

DISK_MIN_FREE_PCT = 5


def _run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return out.returncode, out.stdout.strip()
    except Exception as e:
        return 1, str(e)


def _service_ok(name):
    rc, out = _run(["systemctl", "is-active", name])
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


def _udp_ok(port):
    rc, out = _run(["ss", "-ulpn"])
    return (":%d " % port) in out or (":%d\t" % port) in out


DNS_DOT_SERVER = "dns.37.114.46.113.sslip.io"


def _dot_ok():
    try:
        query = struct.pack(">HHHHHH", 0x2222, 0x0100, 1, 0, 0, 0)
        labels = b"".join(bytes([len(p)]) + p.encode() for p in "example.com".split(".")) + b"\x00"
        query += labels + struct.pack(">HH", 1, 1)
        ctx = ssl.create_default_context()
        with socket.create_connection(("127.0.0.1", 853), timeout=6) as raw:
            with ctx.wrap_socket(raw, server_hostname=DNS_DOT_SERVER) as s:
                s.sendall(struct.pack(">H", len(query)) + query)
                head = s.recv(2)
                if len(head) < 2:
                    return False
                length = struct.unpack(">H", head)[0]
                data = b""
                while len(data) < length:
                    chunk = s.recv(length - len(data))
                    if not chunk:
                        break
                    data += chunk
                return len(data) >= 12 and struct.unpack(">H", data[6:8])[0] > 0
    except Exception:
        return False


def _dns_ok():
    try:
        query = struct.pack(">HHHHHH", 0x3333, 0x0100, 1, 0, 0, 0)
        labels = b"".join(bytes([len(p)]) + p.encode() for p in "example.com".split(".")) + b"\x00"
        query += labels + struct.pack(">HH", 1, 1)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(6)
            s.sendto(query, ("127.0.0.1", 53))
            data, _ = s.recvfrom(4096)
        return len(data) >= 12 and struct.unpack(">H", data[6:8])[0] > 0
    except Exception:
        return False


def _http_ok(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "danyvpn-monitor"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except Exception:
        return False


def _sub_entries():
    try:
        with open(SUB_FILE) as f:
            return len([l for l in f.read().splitlines() if l.strip()])
    except Exception:
        return 0


def _traffic():
    rows = []
    try:
        con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
        for r in con.execute("select port, up, down from inbounds where remark like 'danyvpn%' order by port"):
            rows.append((r[0], int(r[1] or 0), int(r[2] or 0)))
        con.close()
    except Exception:
        pass
    return rows


def _fmt_gb(value):
    gb = value / 1024 ** 3
    if gb < 1:
        return "%.0f МБ" % (value / 1024 ** 2)
    return "%.2f ГБ" % gb


def gather():
    state = {}
    problems = []

    for name, label in SERVICES.items():
        ok = _service_ok(name)
        state["svc:" + name] = ok
        if not ok:
            problems.append("сервис: " + label)

    for name, label in CONTAINERS.items():
        ok = _container_ok(name)
        state["ctr:" + name] = ok
        if not ok:
            problems.append("контейнер: " + label)

    for port, label in TCP_PORTS.items():
        ok = _tcp_ok(port)
        state["tcp:%d" % port] = ok
        if not ok:
            problems.append("порт %d (%s)" % (port, label))

    for port, label in UDP_PORTS.items():
        ok = _udp_ok(port)
        state["udp:%d" % port] = ok
        if not ok:
            problems.append("udp %d (%s)" % (port, label))

    dot_ok = _dot_ok()
    state["dns:dot"] = dot_ok
    if not dot_ok:
        problems.append("DNS: DoT не отвечает")

    dns_ok = _dns_ok()
    state["dns:plain"] = dns_ok
    if not dns_ok:
        problems.append("DNS: обычный резолвер не отвечает")

    for label, url in HTTP_CHECKS.items():
        ok = _http_ok(url)
        state["http:" + label] = ok
        if not ok:
            problems.append("проверка: " + label)

    sub_count = _sub_entries()
    sub_ok = sub_count >= SUB_MIN_ENTRIES
    state["sub:entries"] = sub_ok
    if not sub_ok:
        problems.append("подписка: записей %d из %d" % (sub_count, SUB_MIN_ENTRIES))

    du = shutil.disk_usage("/")
    free_gb = du.free / 1024 ** 3
    free_pct = du.free * 100 / du.total
    state["disk"] = free_pct >= DISK_MIN_FREE_PCT
    if not state["disk"]:
        problems.append("диск: свободно %.1f%%" % free_pct)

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
        load1 = open("/proc/loadavg").read().split()[0]
        up_sec = float(open("/proc/uptime").read().split()[0])
        days = int(up_sec // 86400)
        hours = int(up_sec % 86400 // 3600)
        mem = {}
        for line in open("/proc/meminfo"):
            parts = line.split(":")
            if len(parts) == 2:
                mem[parts[0].strip()] = int(parts[1].split()[0])
        used_gb = (mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) / 1024 ** 2
        total_gb = mem.get("MemTotal", 0) / 1024 ** 2
        lines.append("Нагрузка: %s, аптайм %d д %d ч" % (load1, days, hours))
        lines.append("Память: %.1f из %.1f ГБ" % (used_gb, total_gb))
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
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def diff(prev, cur):
    failed = []
    recovered = []
    for key, ok in cur.items():
        was = prev.get(key)
        if was is None:
            if not ok:
                failed.append(key)
            continue
        if was and not ok:
            failed.append(key)
        elif (not was) and ok:
            recovered.append(key)
    return failed, recovered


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
    if kind == "net":
        return "интерфейс " + name
    if kind == "dns":
        return "DNS " + name
    if kind == "sub":
        return "подписка (%s)" % name
    if kind == "disk":
        return "диск"
    return key
