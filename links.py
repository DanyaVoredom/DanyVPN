import base64
import json
import os
import socket
import time
import urllib.parse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
XUI_DB = "/etc/x-ui/x-ui.db"
SINGBOX = "/etc/sing-box/config.json"
ENC_FILE = os.path.join(BASE_DIR, "vlessenc.json")
SERVER_HOST = os.getenv("VPN_HOST", "37.114.46.113")
TLS_NAME = os.getenv("VPN_TLS_NAME", "game.37.114.46.113.sslip.io")
DROP_PORTS = {int(x) for x in os.getenv("VPN_DROP_PORTS", "").replace(" ", "").split(",") if x}
REALITY_HOST = os.getenv("VPN_REALITY_HOST", "37.114.46.113")
ORIGIN_HOST = os.getenv("VPN_ORIGIN_HOST", "37.114.46.113")
RU_HOST = os.getenv("VPN_RU_HOST", "185.105.117.230")
RU_REALITY_FILE = os.path.join(BASE_DIR, "ru_reality.json")
RU_HY2_FILE = os.path.join(BASE_DIR, "ru_hy2.json")
REALITY_FLOW = "xtls-rprx-vision"
_ADDR = {"ts": 0.0, "ip": ""}


def _vpn_addr():
    now = time.time()
    if _ADDR["ip"] and now - _ADDR["ts"] < 300:
        return _ADDR["ip"]
    try:
        for info in socket.getaddrinfo(TLS_NAME, 443, socket.AF_INET, socket.SOCK_STREAM):
            _ADDR["ip"] = info[4][0]
            _ADDR["ts"] = now
            return _ADDR["ip"]
    except Exception:
        pass
    return SERVER_HOST

LABELS = {
    2053: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2088: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2091: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2089: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2090: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2092: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2094: "\U0001F1E9\U0001F1EA Reality (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2093: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2101: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2102: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2103: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2104: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2105: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2106: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    53065: "\U0001F1E9\U0001F1EA \u0421\u0435\u0440\u0432\u0435\u0440",
    2098: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2097: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439 (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)",
    2095: "\U0001F1E9\U0001F1EA \u0418\u0433\u0440\u043E\u0432\u043E\u0439",
}
MAIN_ORDER = [
    2053, 2088, 2091, 2094, 2089, 2090, 2092, 53065, 2095, 2097, 2098,
    2101, 2102, 2103, 2104, 2105, 2106,
]


def load_enc():
    if os.path.exists(ENC_FILE):
        try:
            with open(ENC_FILE) as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def read_inbounds(conn):
    out = {}
    for r in conn.execute("select id,port,protocol,remark,stream_settings,settings from inbounds"):
        try:
            stream = json.loads(r["stream_settings"] or "{}")
        except Exception:
            stream = {}
        try:
            settings = json.loads(r["settings"] or "{}")
        except Exception:
            settings = {}
        out[r["port"]] = {
            "id": r["id"],
            "port": r["port"],
            "protocol": r["protocol"],
            "remark": r["remark"],
            "stream": stream,
            "settings": settings,
        }
    return out


def _vmess(port, uuid, stream, tls_name=None, host=None, out_port=None):
    ws = stream.get("wsSettings") or {}
    payload = {
        "v": "2", "ps": LABELS.get(port, "port %d" % port),
        "add": _vpn_addr() if tls_name else (host or SERVER_HOST), "port": str(out_port or port),
        "id": uuid, "aid": "0",
        "scy": "auto", "net": stream.get("network") or "tcp", "type": "none",
        "host": tls_name or ws.get("host") or "", "path": ws.get("path") or "/",
        "tls": "tls" if tls_name else "", "sni": tls_name or "",
    }
    return "vmess://" + base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")




def _trojan_ws_tls443(pwd, stream, tls_name, port=443):
    ws = stream.get("wsSettings") or {}
    params = {"type": "ws", "path": ws.get("path") or "/", "host": tls_name,
              "security": "tls", "sni": tls_name}
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(2092, "port 2092"))
    return "trojan://%s@%s:%d?%s#%s" % (pwd, _vpn_addr(), port, q, label)

def _vless_ws_tls443(uuid, stream, tls_name, port=443):
    ws = stream.get("wsSettings") or {}
    params = {"encryption": "none", "type": "ws", "path": ws.get("path") or "/",
              "host": tls_name, "security": "tls", "sni": tls_name}
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(2089, "port 2089"))
    return "vless://%s@%s:%d?%s#%s" % (uuid, _vpn_addr(), port, q, label)

def _vless_ws(port, uuid, stream, enc, tls_name=None, host=None, out_port=None, mux=False):
    ws = stream.get("wsSettings") or {}
    params = {"encryption": enc, "type": "ws", "path": ws.get("path") or "/", "host": ws.get("host") or ""}
    if mux:
        params["mux"] = "1"
    if tls_name:
        params["security"] = "tls"
        params["sni"] = tls_name
        params["host"] = tls_name
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(port, "port %d" % port))
    addr = _vpn_addr() if tls_name else (host or SERVER_HOST)
    return "vless://%s@%s:%d?%s#%s" % (uuid, addr, out_port or port, q, label)


def _vless_xhttp(port, uuid, stream, enc, tls_name=None, alpn=None, host=None, out_port=None):
    xs = stream.get("xhttpSettings") or {}
    params = {"encryption": enc, "type": "xhttp", "path": xs.get("path") or "/"}
    if tls_name:
        params["host"] = tls_name
        params["security"] = "tls"
        params["sni"] = tls_name
        if alpn:
            params["alpn"] = alpn
        params["mode"] = "auto"
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(port, "port %d" % port))
    addr = _vpn_addr() if tls_name else (host or SERVER_HOST)
    return "vless://%s@%s:%d?%s#%s" % (uuid, addr, out_port or port, q, label)


def _vless_tcp(port, uuid):
    params = {"encryption": "none", "security": "none", "type": "tcp", "headerType": "none"}
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(port, "port %d" % port))
    return "vless://%s@%s:%d?%s#%s" % (uuid, ORIGIN_HOST, port, q, label)


def _vless_reality_at(host, port, uuid, stream, flow="", label=None):
    rs = stream.get("realitySettings") or {}
    names = rs.get("serverNames") or []
    ids = rs.get("shortIds") or []
    params = {
        "encryption": "none", "security": "reality", "sni": names[0] if names else "",
        "fp": "chrome", "pbk": rs.get("publicKey") or "", "sid": ids[0] if ids else "",
        "type": "tcp", "headerType": "none",
    }
    if flow:
        params["flow"] = flow
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    text = label or LABELS.get(port, "port %d" % port)
    return "vless://%s@%s:%d?%s#%s" % (uuid, host, port, q, urllib.parse.quote(text))


def _ru_links(uuid):
    try:
        with open(RU_REALITY_FILE, encoding="utf-8") as f:
            item = json.load(f)
    except Exception:
        return []
    if not uuid or not item.get("port"):
        return []
    sni = item.get("sni") or ""
    if item.get("mode") == "ws":
        if not sni:
            return []
        params = {
            "encryption": "none", "security": "tls", "sni": sni, "fp": "chrome",
            "type": "ws", "host": sni, "path": item.get("path") or "/",
        }
    else:
        if not item.get("public_key"):
            return []
        params = {
            "encryption": "none", "security": "reality", "sni": sni, "fp": "chrome",
            "pbk": item["public_key"], "sid": item.get("short_id") or "",
            "type": "tcp", "headerType": "none",
        }
    host = item.get("host") or RU_HOST
    base_label = item.get("label") or "\U0001F1F7\U0001F1FA \u0421\u0435\u0440\u0432\u0435\u0440"
    entries = [(int(item["port"]), base_label)]
    if item.get("alt_port"):
        entries.append((int(item["alt_port"]), item.get("alt_label") or base_label))
    out = []
    for port, label in entries:
        entry = dict(params)
        if item.get("mode") == "ws" and port != int(item["port"]):
            entry["alpn"] = "http/1.1"
        q = urllib.parse.urlencode(entry, quote_via=urllib.parse.quote, safe="")
        out.append("vless://%s@%s:%d?%s#%s" % (uuid, host, port, q, urllib.parse.quote(label)))
    return out


def _ru_link(uuid):
    found = _ru_links(uuid)
    return found[0] if found else None


def _ru_game_links(uuid):
    try:
        with open(RU_REALITY_FILE, encoding="utf-8") as f:
            item = json.load(f)
    except Exception:
        return []
    games = item.get("games") or []
    if not uuid or not games:
        return []
    sni = item.get("sni") or ""
    host = item.get("host") or RU_HOST
    out = []
    for game in games:
        path = game.get("path")
        if not path:
            continue
        params = {
            "encryption": "none", "security": "tls", "sni": sni, "fp": "chrome",
            "type": "ws", "host": sni, "path": path, "alpn": "http/1.1",
        }
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        label = game.get("label") or (
            "\U0001F1F7\U0001F1FA \u0418\u0433\u0440\u043E\u0432\u043E\u0439"
            " (\u0440\u0435\u043A\u043E\u043C\u0435\u043D\u0434\u0443\u0435\u0442\u0441\u044F)")
        out.append("vless://%s@%s:443?%s#%s" % (uuid, host, q, urllib.parse.quote(label)))
    return out


def _ru_hy2_links():
    try:
        with open(RU_HY2_FILE, encoding="utf-8") as f:
            items = json.load(f)
    except Exception:
        return []
    out = []
    for item in items:
        port = item.get("port")
        pwd = item.get("password")
        if not port or not pwd:
            continue
        params = {}
        if item.get("sni"):
            params["sni"] = item["sni"]
        if item.get("obfs"):
            params["obfs"] = item["obfs"]
        if item.get("obfs_password"):
            params["obfs-password"] = item["obfs_password"]
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        label = item.get("label") or "\U0001F1F7\U0001F1FA \u0421\u0435\u0440\u0432\u0435\u0440 %d" % port
        out.append("hysteria2://%s@%s:%d/?%s#%s" % (
            pwd, item.get("server") or RU_HOST, port, q, urllib.parse.quote(label)))
    return out


def own_links(inbounds, enc, uuid, flow="", allow=None):
    built = build_links(inbounds, enc, uuid, flow=flow, allow=allow)
    out = []
    primary = built.pop(2094, None)
    if primary:
        out.append(primary)
    out.extend(_ru_links(uuid))
    out.extend(_ru_game_links(uuid))
    out.extend(_ru_hy2_links())
    out.extend(order(built))
    return out


def _hysteria2(port):
    try:
        with open(SINGBOX) as f:
            cfg = json.load(f)
    except Exception:
        return None
    for inb in cfg.get("inbounds") or []:
        if inb.get("listen_port") != port or inb.get("type") != "hysteria2":
            continue
        users = inb.get("users") or []
        if not users:
            return None
        pwd = users[0].get("password") or ""
        obfs = inb.get("obfs") or {}
        tls = inb.get("tls") or {}
        params = {}
        if obfs.get("type"):
            params["obfs"] = obfs["type"]
        if obfs.get("password"):
            params["obfs-password"] = obfs["password"]
        if tls.get("server_name"):
            params["sni"] = tls["server_name"]
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        label = urllib.parse.quote(LABELS.get(port, "port %d" % port))
        return "hysteria2://%s@%s:%d/?%s#%s" % (pwd, ORIGIN_HOST, port, q, label)
    return None



def _tuic(port):
    try:
        with open(SINGBOX) as f:
            cfg = json.load(f)
    except Exception:
        return None
    for inb in cfg.get("inbounds") or []:
        if inb.get("listen_port") != port or inb.get("type") != "tuic":
            continue
        users = inb.get("users") or []
        if not users:
            return None
        u = users[0]
        tls = inb.get("tls") or {}
        params = {"congestion_control": inb.get("congestion_control") or "bbr",
                  "alpn": ",".join(tls.get("alpn") or ["h3"]),
                  "sni": tls.get("server_name") or ""}
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        label = urllib.parse.quote(LABELS.get(port, "port %d" % port))
        return "tuic://%s:%s@%s:%d?%s#%s" % (u.get("uuid"), u.get("password"), ORIGIN_HOST, port, q, label)
    return None

def build_links(inbounds, enc, uuid, flow="", allow=None):
    links = {}
    if 2053 in inbounds and uuid and (allow is None or 2053 in allow):
        links[2053] = _vmess(2053, uuid, inbounds[2053]["stream"], tls_name=TLS_NAME, out_port=443)
    if 2088 in inbounds and uuid and enc.get("2088") and (allow is None or 2088 in allow):
        links[2088] = _vless_ws(2088, uuid, inbounds[2088]["stream"], enc["2088"]["enc"], tls_name=TLS_NAME, out_port=443)
    if 2091 in inbounds and uuid and enc.get("2091") and (allow is None or 2091 in allow):
        links[2091] = _vless_ws(2091, uuid, inbounds[2091]["stream"], enc["2091"]["enc"], tls_name=TLS_NAME, out_port=443)
    if 2090 in inbounds and uuid and (allow is None or 2090 in allow):
        ts_name = TLS_NAME
        links[2090] = _vless_ws(2090, uuid, inbounds[2090]["stream"], "none", tls_name=ts_name, out_port=443)
    if 2092 in inbounds and uuid and (allow is None or 2092 in allow):
        ts_name = TLS_NAME
        links[2092] = _trojan_ws_tls443(uuid, inbounds[2092]["stream"], ts_name)
    if 2089 in inbounds and uuid and (allow is None or 2089 in allow):
        ts_name = TLS_NAME
        links[2089] = _vless_ws_tls443(uuid, inbounds[2089]["stream"], ts_name)
    if 2094 in inbounds and uuid and (allow is None or 2094 in allow):
        links[2094] = _vless_reality_at(
            ORIGIN_HOST, 2094, uuid, inbounds[2094]["stream"], flow=flow or REALITY_FLOW,
            label=LABELS.get(2094))
    if 2093 in inbounds and uuid and (allow is None or 2093 in allow):
        links[2093] = _vless_ws(2093, uuid, inbounds[2093]["stream"], "none", tls_name=TLS_NAME, out_port=443)
    for gp in (2101, 2102, 2103, 2104, 2105, 2106):
        if gp in inbounds and uuid and (allow is None or gp in allow):
            links[gp] = _vless_ws(gp, uuid, inbounds[gp]["stream"], "none", tls_name=TLS_NAME, out_port=443)
    if 53065 in inbounds and uuid and (allow is None or 53065 in allow):
        links[53065] = _vless_tcp(53065, uuid)
    if links:
        for hp in (2098, 2097):
            h = _hysteria2(hp)
            if h:
                links[hp] = h
        t = _tuic(2095)
        if t:
            links[2095] = t
    for p in DROP_PORTS:
        links.pop(p, None)
    return links


def order(items):
    return [items[p] for p in MAIN_ORDER if p in items]

def ports_for_sub_id(con, sub_id):
    ports = set()
    row = con.execute("select id, uuid from clients where sub_id=? limit 1", (sub_id,)).fetchone()
    if not row:
        return ports
    cid = row["id"] if hasattr(row, "keys") else row[0]
    for r in con.execute(
        "select i.port from client_inbounds ci join inbounds i on i.id = ci.inbound_id where ci.client_id=?",
        (cid,),
    ):
        ports.add(r["port"] if hasattr(r, "keys") else r[0])
    return ports

EXPIRED_PARTS = [
    "Эта подписка устарела,",
    "получите новую",
    "в @DanyVPNsellerBot",
]
EXPIRED_UUID = "00000000-0000-0000-0000-000000000000"


def expired_lines():
    params = {"encryption": "none", "type": "tcp", "headerType": "none"}
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    out = []
    for i, part in enumerate(EXPIRED_PARTS, 1):
        frag = urllib.parse.quote(part)
        out.append("vless://%s@127.0.0.1:%d?%s#%s" % (EXPIRED_UUID, i, q, frag))
    return out
