import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(BASE_DIR, "data", "whitelist.txt")
SOURCE_URL = (
    "https://bitbucket.org/igareck/vpn-configs-for-russia/raw/main/"
    "Vless-Reality-White-Lists-Rus-Mobile.txt"
)
XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
PROBE_URL = "https://api.ipify.org"
LIMIT = 10
MIN_LIVE = 5
TTL = 3600
TIMEOUT = 20

LINE_RE = re.compile(r"^vless://([^@]+)@([^:/?#]+):(\d+)\?")

HOST_FLAGS = {
    "77.95.206.236": "\U0001F1EB\U0001F1EE",
}


def _flag(frag, host):
    if frag:
        text = urllib.parse.unquote(frag)
        flag = "".join(ch for ch in text if 0x1F1E6 <= ord(ch) <= 0x1F1F9)
        if flag:
            return flag
    return HOST_FLAGS.get(host.lower(), "")


def _label(index, frag, host):
    flag = _flag(frag, host)
    name = "\u0411\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438 %d" % index
    return "%s %s" % (flag, name) if flag else name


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
        ss["wsSettings"] = {"path": q.get("path", "/"), "headers": {"Host": q.get("host", host)}}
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
    addr = u.port or 443
    ss, q = _stream(link)
    cfg = {
        "log": {"loglevel": "error"},
        "inbounds": [
            {"port": port, "listen": "127.0.0.1", "protocol": "socks",
             "settings": {"auth": "noauth", "udp": False}}
        ],
        "outbounds": [
            {
                "protocol": "vless",
                "settings": {
                    "vnext": [
                        {
                            "address": host,
                            "port": addr,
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
        for attempt in range(2):
            time.sleep(2.0 if attempt == 0 else 1.0)
            r = subprocess.run(
                ["curl", "-s", "-m", "12", "-x", "socks5h://127.0.0.1:%d" % port,
                 "-o", "/dev/null", "-w", "%{http_code}", PROBE_URL],
                capture_output=True,
                text=True,
            )
            if r.stdout.strip() == "200":
                return True
        return False
    except Exception:
        return False
    finally:
        proc.terminate()
        try:
            proc.wait(3)
        except Exception:
            proc.kill()
        if os.path.exists(path):
            os.unlink(path)


def build(text):
    rows = parse(text)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        marks = list(ex.map(lambda p: probe(p[1][0], 26000 + p[0]), enumerate(rows)))
    live = [r for r, ok in zip(rows, marks) if ok]
    picked = live if len(live) >= MIN_LIVE else rows
    out = []
    for base, host, frag in picked[:LIMIT]:
        out.append("%s#%s" % (base, urllib.parse.quote(_label(len(out) + 1, frag, host))))
    return out


def fetch():
    req = urllib.request.Request(SOURCE_URL, headers={"User-Agent": "curl/8.5.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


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


def get_links(force=False):
    if not force:
        try:
            if time.time() - os.path.getmtime(CACHE_FILE) < TTL:
                cached = _read_cache()
                if cached:
                    return cached
        except OSError:
            pass
    try:
        lines = build(fetch())
        if lines:
            _write_cache(lines)
            return lines
    except Exception:
        pass
    return _read_cache()


def text():
    return "\n".join(get_links()) + "\n"
