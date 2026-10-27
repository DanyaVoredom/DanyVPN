import concurrent.futures
import ipaddress
import json
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(BASE_DIR, "data", "whitelist.txt")
LOCK_FILE = CACHE_FILE + ".lock"
SOURCES = (
    "https://bitbucket.org/igareck/vpn-configs-for-russia/raw/main/"
    "Vless-Reality-White-Lists-Rus-Mobile.txt",
    "https://bitbucket.org/igareck/vpn-configs-for-russia/raw/main/BLACK_VLESS_RUS.txt",
    "https://bitbucket.org/igareck/vpn-configs-for-russia/raw/main/BLACK_VLESS_RUS_mobile.txt",
)
XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
PROBE_URL = "https://api.ipify.org"
LIMIT = 8
TTL = 3600
FETCH_TIMEOUT = 10
PROBE_TIMEOUT = 6
MAX_CANDIDATES = 40
BUILD_DEADLINE = 240
CHECK_HOST = "https://check-host.net"
RU_NODES = (
    "ru1.node.check-host.net",
    "ru2.node.check-host.net",
    "ru3.node.check-host.net",
)
RU_QUORUM = 2
RU_TIMEOUT = 8
RU_RPS_PAUSE = 1.0

LINE_RE = re.compile(r"^vless://([^@]+)@([^:/?#]+):(\d+)\?")

HOST_FLAGS = {
    "77.95.206.236": "\U0001f1eb\U0001f1ee",
}

_RU_LOCK = threading.Lock()
_RU_LAST = 0.0


def _flag(frag, host):
    if frag:
        text = urllib.parse.unquote(frag)
        flag = "".join(ch for ch in text if 0x1F1E6 <= ord(ch) <= 0x1F1F9)
        if flag:
            return flag
    return HOST_FLAGS.get(host.lower(), "")


def _label(index, frag, host):
    flag = _flag(frag, host)
    name = (
        "\u0411\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438 %d" % index
    )
    return "%s %s" % (flag, name) if flag else name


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


def parse(text):
    seen = set()
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("vless://"):
            continue
        m = LINE_RE.match(line)
        if not m:
            continue
        key = (m.group(1), m.group(2).lower(), m.group(3))
        if key in seen:
            continue
        seen.add(key)
        frag = line.split("#", 1)[1] if "#" in line else ""
        out.append((line.split("#", 1)[0], m.group(2), frag))
    return out


def _stream(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    host = u.hostname
    net = q.get("type", "tcp")
    ss = {"network": net, "security": q.get("security", "none")}
    if net == "grpc":
        ss["grpcSettings"] = {"serviceName": q.get("serviceName", "")}
    elif net == "ws":
        ss["wsSettings"] = {
            "path": q.get("path", "/"),
            "headers": {"Host": q.get("host", host)},
        }
    elif net == "xhttp":
        ss["xhttpSettings"] = {"path": q.get("path", "/"), "host": q.get("host", host)}
    if q.get("security") == "reality":
        ss["realitySettings"] = {
            "serverName": q.get("sni", ""),
            "publicKey": q.get("pbk", ""),
            "shortId": q.get("sid", ""),
            "fingerprint": q.get("fp", "chrome"),
            "spiderX": q.get("spx", ""),
        }
    elif q.get("security") == "tls":
        ss["tlsSettings"] = {
            "serverName": q.get("sni", ""),
            "fingerprint": q.get("fp", "chrome"),
            "allowInsecure": q.get("allowInsecure") == "1",
        }
    return ss, q


def probe(link, port):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    host = u.hostname
    if not host:
        return False
    ss, q = _stream(link)
    cfg = {
        "log": {"loglevel": "error"},
        "inbounds": [
            {
                "port": port,
                "listen": "127.0.0.1",
                "protocol": "socks",
                "settings": {"auth": "noauth", "udp": False},
            }
        ],
        "outbounds": [
            {
                "protocol": "vless",
                "settings": {
                    "vnext": [
                        {
                            "address": host,
                            "port": u.port or 443,
                            "users": [
                                {
                                    "id": u.username,
                                    "encryption": q.get("encryption", "none"),
                                    "flow": q.get("flow", ""),
                                }
                            ],
                        }
                    ]
                },
                "streamSettings": ss,
            }
        ],
    }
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
        time.sleep(1.2)
        r = subprocess.run(
            [
                "curl",
                "-4",
                "-s",
                "-m",
                str(PROBE_TIMEOUT),
                "-x",
                "socks5h://127.0.0.1:%d" % port,
                "-o",
                "/dev/null",
                "-w",
                "%{http_code}",
                PROBE_URL,
            ],
            capture_output=True,
            text=True,
            timeout=PROBE_TIMEOUT + 4,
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
        if os.path.exists(path):
            os.unlink(path)


def _ru_get(path):
    req = urllib.request.Request(
        CHECK_HOST + path,
        headers={"Accept": "application/json", "User-Agent": "curl/8.5.0"},
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _ru_alive(host, port):
    global _RU_LAST
    if not host:
        return False
    with _RU_LOCK:
        wait = RU_RPS_PAUSE - (time.time() - _RU_LAST)
        if wait > 0:
            time.sleep(wait)
        try:
            q = [("host", "%s:%d" % (host, port or 443))]
            q += [("node", n) for n in RU_NODES]
            data = _ru_get("/check-tcp?" + urllib.parse.urlencode(q))
        except Exception:
            _RU_LAST = time.time()
            return False
        _RU_LAST = time.time()
    rid = data.get("request_id")
    if not rid:
        return False
    deadline = time.time() + RU_TIMEOUT
    while time.time() < deadline:
        time.sleep(2)
        try:
            result = _ru_get("/check-result/" + rid)
        except Exception:
            continue
        values = [v for v in result.values() if isinstance(v, list)]
        if len(values) < len(RU_NODES) or any(v is None for v in values):
            continue
        ok = 0
        for v in values:
            if v and isinstance(v[0], dict) and v[0].get("time") is not None:
                ok += 1
        return ok >= RU_QUORUM
    return False


def build(text):
    rows = [r for r in parse(text) if _public_host(r[1])][:MAX_CANDIDATES]
    if not rows:
        return []
    deadline = time.time() + BUILD_DEADLINE
    results = [False] * len(rows)

    def run(item):
        idx, row = item
        if time.time() > deadline:
            return idx, False
        return idx, probe(row[0], 27000 + idx)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for idx, ok in ex.map(run, list(enumerate(rows))):
            results[idx] = ok
    live = [r for r, ok in zip(rows, results) if ok]
    chosen = []
    for base, host, frag in live[: LIMIT * 2]:
        if time.time() > deadline:
            break
        try:
            port = urllib.parse.urlsplit(base).port or 443
        except ValueError:
            port = 443
        if _ru_alive(host, port):
            chosen.append((base, host, frag))
            if len(chosen) >= LIMIT:
                break
    if not chosen:
        chosen = live[:LIMIT]
    out = []
    for base, host, frag in chosen:
        out.append(
            "%s#%s" % (base, urllib.parse.quote(_label(len(out) + 1, frag, host)))
        )
    return out


def fetch():
    chunks = []
    for url in SOURCES:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8.5.0"})
        try:
            with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT) as resp:
                chunks.append(resp.read().decode("utf-8", "replace"))
        except Exception:
            continue
    return "\n".join(chunks)


def _read_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return [l.strip() for l in f if l.strip()]
    except OSError:
        return []


def _write_cache(lines):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    tmp = CACHE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, CACHE_FILE)


def _stale():
    try:
        return time.time() - os.path.getmtime(CACHE_FILE) >= TTL
    except OSError:
        return True


def _refresh():
    fd = None
    try:
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(LOCK_FILE) > 300:
                os.unlink(LOCK_FILE)
        except OSError:
            pass
        return
    except OSError:
        return
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        fd = None
        try:
            lines = build(fetch())
        except Exception:
            lines = []
        if lines:
            _write_cache(lines)
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(LOCK_FILE)
        except OSError:
            pass


def _refresh_async():
    threading.Thread(target=_refresh, daemon=True).start()


def get_links(force=False):
    if force:
        try:
            lines = build(fetch())
        except Exception:
            lines = []
        if lines:
            _write_cache(lines)
            return lines
        return _read_cache()
    cached = _read_cache()
    if _stale():
        _refresh_async()
    return cached


def text():
    return "\n".join(get_links()) + "\n"
