import base64
import concurrent.futures
import hashlib
import ipaddress
import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_BLACK = os.path.join(DATA_DIR, "pool_black.txt")
CACHE_WHITE = os.path.join(DATA_DIR, "pool_white.txt")
LOCK_FILE = os.path.join(DATA_DIR, "pool.lock")

XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
PROBE_URL = "https://api.ipify.org"

GH = "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/main/"
BB = "https://bitbucket.org/igareck/vpn-configs-for-russia/raw/main/"

BLACK_SOURCES = (
    GH + "BLACK_VLESS_RUS.txt",
    GH + "BLACK_VLESS_RUS_mobile.txt",
    GH + "BLACK_SS%2BAll_RUS.txt",
    BB + "BLACK_VLESS_RUS.txt",
    BB + "BLACK_VLESS_RUS_mobile.txt",
    BB + "BLACK_SS%2BAll_RUS.txt",
)
WHITE_SOURCES = (
    GH + "Vless-Reality-White-Lists-Rus-Mobile.txt",
    GH + "WHITE-CIDR-RU-all.txt",
    GH + "WHITE-CIDR-RU-checked.txt",
    GH + "WHITE-SNI-RU-all.txt",
    BB + "Vless-Reality-White-Lists-Rus-Mobile.txt",
)

FETCH_TIMEOUT = 25
PROBE_TIMEOUT = 8
LIMIT_BLACK = 10
LIMIT_WHITE = 10
MAX_BLACK = 200
MAX_WHITE = 260
LOCAL_WORKERS = 12
RF_WORKERS = 3
LOCAL_BASE = 27000
WHITE_BASE = 28000
RF_BASE = 36000
LOCAL_DEADLINE = 420
RF_SUBSET = 50
TTL = 5400
LOCK_STALE = 900

RF_HOST = "root@10.10.10.1"
RF_KEY = "/root/.ssh/id_suicide"
RF_SCRIPT = "/usr/local/bin/danyvpn-rfprobe"

SCHEMES = ("vless://", "vmess://", "trojan://")

RF_SOURCE = r'''
import concurrent.futures
import json
import os
import subprocess
import sys
import time

XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
URL = "https://api.ipify.org"
WORKERS = 3
TIMEOUT = 8


def run(item):
    path = "/tmp/rfprobe_%d.json" % item["id"]
    with open(path, "w") as f:
        json.dump(item["cfg"], f)
    proc = subprocess.Popen([XRAY, "run", "-c", path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ok = False
    try:
        time.sleep(1.4)
        r = subprocess.run(["curl", "-4", "-s", "-m", str(TIMEOUT),
                            "-x", "socks5h://127.0.0.1:%d" % item["port"],
                            "-o", "/dev/null", "-w", "%{http_code}", URL],
                           capture_output=True, text=True, timeout=TIMEOUT + 6)
        ok = r.stdout.strip() == "200"
    except Exception:
        ok = False
    finally:
        proc.terminate()
        try:
            proc.wait(2)
        except Exception:
            proc.kill()
        try:
            os.unlink(path)
        except OSError:
            pass
    return item["id"], ok


def main():
    data = json.load(open(sys.argv[1]))
    out = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for key, ok in ex.map(run, data):
            out[str(key)] = ok
    print(json.dumps(out))


main()
'''


def _ssh():
    return [
        "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
        "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
        "-i", RF_KEY, RF_HOST,
    ]


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


def _expand(text):
    if text.count("://") >= 3:
        return text
    raw = "".join(text.split())
    if len(raw) < 64:
        return text
    try:
        decoded = base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
    except Exception:
        return text
    return decoded if decoded.count("://") >= 3 else text


def _fetch_all(urls):
    chunks = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(urls)) as ex:
        for part in ex.map(lambda u: _try_fetch(u), urls):
            if part:
                chunks.append(_expand(part))
    return "\n".join(chunks)


def _try_fetch(url):
    try:
        return _fetch(url)
    except Exception:
        return ""


def _public_host(host):
    try:
        infos = socket.getaddrinfo(host, None)
    except Exception:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved:
            return False
    return True


def _stream(q, host, tls_name=""):
    net = (q.get("type") or q.get("net") or "tcp").lower()
    sec = (q.get("security") or "").lower()
    sni = q.get("sni") or tls_name or q.get("host") or host
    ss = {"network": net, "security": sec or "none"}
    if net == "ws":
        ss["wsSettings"] = {
            "path": q.get("path") or "/",
            "headers": {"Host": q.get("host") or sni or host},
        }
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": q.get("serviceName") or q.get("path") or ""}
    elif net in ("xhttp", "splithttp"):
        ss["xhttpSettings"] = {
            "path": q.get("path") or "/",
            "host": q.get("host") or sni or host,
        }
    elif net == "httpupgrade":
        ss["httpupgradeSettings"] = {
            "path": q.get("path") or "/",
            "host": q.get("host") or sni or host,
        }
    elif net == "kcp":
        ss["kcpSettings"] = {"header": {"type": q.get("headerType") or "none"}}
    elif net == "http":
        ss["network"] = "tcp"
        ss["tcpSettings"] = {"header": {"type": "http", "request": {"path": [q.get("path") or "/"]}}}
    else:
        ss["tcpSettings"] = {"header": {"type": q.get("headerType") or "none"}}
    if sec == "tls":
        tls = {
            "serverName": sni,
            "fingerprint": q.get("fp") or "chrome",
            "allowInsecure": q.get("allowInsecure") in ("1", "true"),
        }
        if q.get("alpn"):
            tls["alpn"] = [a for a in q["alpn"].split(",") if a]
        ss["tlsSettings"] = tls
    elif sec == "reality":
        ss["realitySettings"] = {
            "serverName": q.get("sni") or "",
            "publicKey": q.get("pbk") or "",
            "shortId": q.get("sid") or "",
            "fingerprint": q.get("fp") or "chrome",
            "spiderX": q.get("spx") or "/",
        }
    return ss


def _vless(link):
    u = urllib.parse.urlsplit(link)
    if not u.hostname or not u.username:
        return None
    q = dict(urllib.parse.parse_qsl(u.query))
    port = u.port or 443
    out = {
        "protocol": "vless",
        "settings": {"vnext": [{
            "address": u.hostname,
            "port": port,
            "users": [{
                "id": urllib.parse.unquote(u.username),
                "encryption": q.get("encryption") or "none",
                "flow": q.get("flow") or "",
            }],
        }]},
        "streamSettings": _stream(q, u.hostname),
    }
    return u.hostname, port, out, urllib.parse.unquote(u.username)


def _vmess(link):
    body = link[8:].split("#", 1)[0]
    try:
        data = json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
    except Exception:
        return None
    host = str(data.get("add") or "")
    try:
        port = int(data.get("port") or 443)
        aid = int(data.get("aid") or 0)
    except (TypeError, ValueError):
        return None
    uid = str(data.get("id") or "")
    if not host or not uid:
        return None
    q = {
        "type": data.get("net") or "tcp",
        "security": "tls" if data.get("tls") == "tls" else "",
        "sni": data.get("sni") or "",
        "host": data.get("host") or "",
        "path": data.get("path") or "/",
        "headerType": data.get("type") or "none",
        "serviceName": data.get("path") or "",
    }
    out = {
        "protocol": "vmess",
        "settings": {"vnext": [{
            "address": host,
            "port": port,
            "users": [{"id": uid, "alterId": aid, "security": data.get("scy") or "auto"}],
        }]},
        "streamSettings": _stream(q, host, data.get("host") or ""),
    }
    return host, port, out, uid


def _trojan(link):
    u = urllib.parse.urlsplit(link)
    if not u.hostname or not u.username:
        return None
    q = dict(urllib.parse.parse_qsl(u.query))
    if not q.get("security"):
        q["security"] = "tls"
    port = u.port or 443
    pwd = urllib.parse.unquote(u.username)
    out = {
        "protocol": "trojan",
        "settings": {"servers": [{"address": u.hostname, "port": port, "password": pwd}]},
        "streamSettings": _stream(q, u.hostname),
    }
    return u.hostname, port, out, pwd


def _item(link):
    head = link.split("#", 1)[0]
    frag = link.split("#", 1)[1] if "#" in link else ""
    try:
        if head.startswith("vless://"):
            parsed = _vless(head)
        elif head.startswith("vmess://"):
            parsed = _vmess(head)
        elif head.startswith("trojan://"):
            parsed = _trojan(head)
        else:
            return None
    except Exception:
        return None
    if not parsed:
        return None
    host, port, out, key = parsed
    if not _public_host(host):
        return None
    return {"link": head, "host": host, "port": port, "key": key, "frag": frag, "out": out}


def _parse(text):
    seen = set()
    items = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith(SCHEMES):
            continue
        item = _item(line)
        if not item:
            continue
        key = item["link"]
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
    return items


def _config(out, port):
    return {
        "log": {"loglevel": "error"},
        "inbounds": [{
            "port": port,
            "listen": "127.0.0.1",
            "protocol": "socks",
            "settings": {"auth": "noauth", "udp": False},
        }],
        "outbounds": [out],
    }


def _wait_port(port, deadline):
    while time.time() < deadline:
        s = socket.socket()
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except Exception:
            time.sleep(0.05)
        finally:
            s.close()
    return False


def _probe(cfg, port):
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    with open(path, "w") as f:
        json.dump(cfg, f)
    proc = subprocess.Popen(
        [XRAY, "run", "-c", path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_port(port, time.time() + 2.5):
            return False
        r = subprocess.run(
            ["curl", "-4", "-s", "-m", str(PROBE_TIMEOUT),
             "-x", "socks5h://127.0.0.1:%d" % port,
             "-o", "/dev/null", "-w", "%{http_code}", PROBE_URL],
            capture_output=True, text=True, timeout=PROBE_TIMEOUT + 6,
        )
        return r.stdout.strip() == "200"
    except Exception:
        return False
    finally:
        proc.terminate()
        try:
            proc.wait(2)
        except Exception:
            proc.kill()
        try:
            os.unlink(path)
        except OSError:
            pass


def _probe_local(items, base_port):
    if not items:
        return []
    deadline = time.time() + LOCAL_DEADLINE

    def run(pair):
        idx, item = pair
        if time.time() > deadline:
            return idx, False
        return idx, _probe(_config(item["out"], base_port + idx), base_port + idx)

    results = [False] * len(items)
    with concurrent.futures.ThreadPoolExecutor(max_workers=LOCAL_WORKERS) as ex:
        for idx, ok in ex.map(run, list(enumerate(items))):
            results[idx] = ok
    return [item for item, ok in zip(items, results) if ok]


def _rf_probe(items):
    if not items:
        return {}
    try:
        digest = hashlib.sha256(RF_SOURCE.encode()).hexdigest()
        cur = subprocess.run(
            _ssh() + ["sha256sum %s 2>/dev/null" % RF_SCRIPT],
            capture_output=True, text=True, timeout=25,
        ).stdout.strip()
        if not cur.startswith(digest):
            subprocess.run(
                _ssh() + ["cat > /tmp/rfprobe.py && install -m755 /tmp/rfprobe.py %s" % RF_SCRIPT],
                input=RF_SOURCE.encode(), timeout=60, check=True,
            )
        payload = []
        for i, item in enumerate(items):
            payload.append({
                "id": i,
                "port": RF_BASE + i,
                "cfg": _config(item["out"], RF_BASE + i),
            })
        subprocess.run(
            _ssh() + ["cat > /tmp/danyvpn_rf.json"],
            input=json.dumps(payload).encode(), timeout=60, check=True,
        )
        out = subprocess.run(
            _ssh() + ["python3 %s /tmp/danyvpn_rf.json" % RF_SCRIPT],
            capture_output=True, text=True, timeout=300,
        ).stdout.strip().splitlines()
        if not out:
            return {}
        data = json.loads(out[-1])
        return {int(k): bool(v) for k, v in data.items()}
    except Exception:
        return {}


def _flag(frag):
    text = urllib.parse.unquote(frag or "")
    return "".join(ch for ch in text if 0x1F1E6 <= ord(ch) <= 0x1F1F9)


def _label(prefix, index, frag):
    flag = _flag(frag)
    name = "%s %d" % (prefix, index)
    if flag:
        return flag + " " + name
    return name


CDN_NETS = (
    ipaddress.ip_network("151.101.0.0/16"),
    ipaddress.ip_network("104.16.0.0/12"),
    ipaddress.ip_network("172.64.0.0/13"),
    ipaddress.ip_network("162.159.0.0/16"),
)


def _cdn(host):
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:
            ip = ipaddress.ip_address(socket.gethostbyname(host))
        except Exception:
            return False
    return any(ip in net for net in CDN_NETS)


def _final(items, limit, prefix, rf):
    ranked = sorted(enumerate(items), key=lambda p: (1 if _cdn(p[1]["host"]) else 0, p[0]))
    ordered = [item for _, item in ranked]
    picked = []
    seen = set()
    for item in ordered:
        if len(picked) >= limit:
            break
        if rf and item.get("rid") in rf and not rf[item["rid"]]:
            continue
        if item["host"] in seen:
            continue
        picked.append(item)
        seen.add(item["host"])
    for item in ordered:
        if len(picked) >= limit:
            break
        if item in picked:
            continue
        if rf and item.get("rid") in rf and not rf[item["rid"]]:
            continue
        picked.append(item)
    lines = []
    for i, item in enumerate(picked, 1):
        label = urllib.parse.quote(_label(prefix, i, item["frag"]))
        lines.append("%s#%s" % (item["link"], label))
    return lines


def build():
    started = time.time()
    black_raw = _fetch_all(BLACK_SOURCES)
    white_raw = _fetch_all(WHITE_SOURCES)
    white_items = _parse(white_raw)[:MAX_WHITE]
    black_items = _parse(black_raw)[:MAX_BLACK]
    white_keys = {(i["host"], i["port"], i["key"]) for i in white_items}
    black_items = [i for i in black_items if (i["host"], i["port"], i["key"]) not in white_keys]

    live_white = _probe_local(white_items, WHITE_BASE)
    live_black = _probe_local(black_items, LOCAL_BASE)

    head_black = live_black[:RF_SUBSET]
    head_white = live_white[:RF_SUBSET]
    for i, item in enumerate(head_black):
        item["rid"] = i
    for i, item in enumerate(head_white):
        item["rid"] = len(head_black) + i
    rf = _rf_probe(head_black + head_white)

    black = _final(live_black, LIMIT_BLACK, "\u0427\u0451\u0440\u043d\u044b\u0439 \u0441\u043f\u0438\u0441\u043e\u043a", rf)
    white = _final(live_white, LIMIT_WHITE, "\u0411\u0435\u043b\u044b\u0439 \u0441\u043f\u0438\u0441\u043e\u043a", rf)
    print(
        "pool: black %d/%d, white %d/%d, rf %d, %.0fs"
        % (len(black), len(live_black), len(white), len(live_white), len(rf), time.time() - started)
    )
    return black, white


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip()]
    except OSError:
        return []


def _write(path, lines):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _stale():
    for path in (CACHE_BLACK, CACHE_WHITE):
        try:
            if time.time() - os.path.getmtime(path) >= TTL:
                return True
        except OSError:
            return True
    return False


def refresh():
    fd = None
    try:
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(LOCK_FILE) > LOCK_STALE:
                os.unlink(LOCK_FILE)
        except OSError:
            pass
        return False
    except OSError:
        return False
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        fd = None
        black, white = build()
        if black:
            _write(CACHE_BLACK, black)
        if white:
            _write(CACHE_WHITE, white)
        return bool(black or white)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(LOCK_FILE)
        except OSError:
            pass


def _refresh_async():
    threading.Thread(target=refresh, daemon=True).start()


def get_links():
    if _stale():
        _refresh_async()
    return _read(CACHE_BLACK) + _read(CACHE_WHITE)


def text():
    return "\n".join(get_links()) + "\n"


if __name__ == "__main__":
    refresh()
