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
WHITELIST_LABEL = "Обход глушилок"
WHITELIST_DE_SNIS = [s.strip() for s in os.getenv(
    "VPN_WHITELIST_DE_SNIS", "kremlin.ru,government.ru,mos.ru,mil.ru").split(",") if s.strip()]
WHITELIST_RU_SNIS = [s.strip() for s in os.getenv(
    "VPN_WHITELIST_RU_SNIS", "ria.ru,rt.com,sberbank.ru,vtbrussia.ru").split(",") if s.strip()]
DROP_PORTS = {int(x) for x in os.getenv("VPN_DROP_PORTS", "").replace(" ", "").split(",") if x}
REALITY_HOST = os.getenv("VPN_REALITY_HOST", "37.114.46.113")
ORIGIN_HOST = os.getenv("VPN_ORIGIN_HOST", "37.114.46.113")
RU_HOST = os.getenv("VPN_RU_HOST", "185.105.117.230")
RU_REALITY_FILE = os.path.join(BASE_DIR, "ru_reality.json")
RU_HY2_FILE = os.path.join(BASE_DIR, "ru_hy2.json")
REALITY_FLOW = "xtls-rprx-vision"
_ADDR = {"ts": 0.0, "ip": ""}
_MISSING = object()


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
        _ADDR["ip"] = SERVER_HOST
        _ADDR["ts"] = now
    return SERVER_HOST


def _load_ru():
    try:
        with open(RU_REALITY_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_hy2():
    try:
        with open(RU_HY2_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _load_singbox():
    try:
        with open(SINGBOX) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

LABELS = {
    2053: "\U0001F1E9\U0001F1EA VMess",
    2088: "\U0001F1E9\U0001F1EA VLESS",
    2092: "\U0001F1E9\U0001F1EA Trojan",
    2094: "\U0001F1E9\U0001F1EA Reality",
    2097: "\U0001F1E9\U0001F1EA Hysteria2",
    2096: "\U0001F1E9\U0001F1EA TUIC",
    2106: "\U0001F1E9\U0001F1EA XHTTP",
}
MAIN_ORDER = [2094, 2106, 2053, 2088, 2095, 2092, 2097, 2096]
ADBLOCK_SUFFIX = " - \u0411\u0435\u0437 \u0440\u0435\u043a\u043b\u0430\u043c\u044b"
DE_HY2_ADBLOCK_LABEL = LABELS[2097] + ADBLOCK_SUFFIX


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
    for r in conn.execute(
            "select id,port,protocol,remark,stream_settings,settings from inbounds where enable=1"):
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
        "add": (host or _vpn_addr()) if tls_name else (host or SERVER_HOST),
        "port": str(out_port or port),
        "id": uuid, "aid": "0",
        "scy": "auto", "net": stream.get("network") or "tcp", "type": "none",
        "host": tls_name or ws.get("host") or "", "path": ws.get("path") or "/",
        "tls": "tls" if tls_name else "", "sni": tls_name or "",
    }
    return "vmess://" + base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")




def _trojan_ws_tls443(pwd, stream, tls_name, port=443, label_port=None, host=None):
    ws = stream.get("wsSettings") or {}
    params = {"type": "ws", "path": ws.get("path") or "/", "host": tls_name,
              "security": "tls", "sni": tls_name}
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = urllib.parse.quote(LABELS.get(label_port or 2092, "port %d" % (label_port or 2092)))
    return "trojan://%s@%s:%d?%s#%s" % (pwd, host or _vpn_addr(), port, q, label)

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
    addr = (host or _vpn_addr()) if tls_name else (host or SERVER_HOST)
    return "vless://%s@%s:%d?%s#%s" % (uuid, addr, out_port or port, q, label)


def _vless_xhttp(port, uuid, stream, tls_name, out_port=443, host=None, encryption="none", label=None):
    xs = stream.get("xhttpSettings") or {}
    params = {
        "encryption": encryption, "security": "tls", "type": "xhttp",
        "path": xs.get("path") or "/xh", "host": tls_name, "sni": tls_name,
        "alpn": "h2", "mode": xs.get("mode") or "packet-up",
    }
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    text = label or LABELS.get(port, "port %d" % port)
    return "vless://%s@%s:%d?%s#%s" % (
        uuid, host or _vpn_addr(), out_port, q, urllib.parse.quote(text))


def _vless_flow_tls_at(host, port, uuid, sni, flow=REALITY_FLOW, testseed=None, label=None):
    params = {
        "encryption": "none", "security": "tls", "sni": sni,
        "fp": "chrome", "type": "tcp", "flow": flow,
    }
    if testseed and len(testseed) >= 4:
        params["testseed"] = ",".join(str(int(value)) for value in testseed)
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    text = label or "\U0001F1E9\U0001F1EA VLESS"
    return "vless://%s@%s:%d?%s#%s" % (
        uuid, host, int(port), q, urllib.parse.quote(text))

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


def _ru_links(uuid, item=_MISSING):
    if item is _MISSING:
        item = _load_ru()
    if not uuid or not item:
        return []
    try:
        main_port = int(item.get("port") or 0)
    except (TypeError, ValueError):
        return []
    if not main_port:
        return []
    sni = item.get("sni") or ""
    mode = item.get("mode")
    if mode == "ws":
        if not sni:
            return []
        params = {
            "encryption": "none", "security": "tls", "sni": sni, "fp": "chrome",
            "type": "ws", "host": sni, "path": item.get("path") or "/",
        }
    elif mode == "xhttp":
        if not sni or not item.get("encryption"):
            return []
        params = {
            "encryption": item["encryption"], "security": "tls", "sni": sni,
            "fp": "chrome", "type": "xhttp", "host": sni,
            "path": item.get("path") or "/", "alpn": "h2",
            "mode": item.get("xhttp_mode") or "packet-up",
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
    if item.get("alt_port"):
        try:
            entries = [(int(item["alt_port"]), item.get("alt_label") or base_label)]
        except (TypeError, ValueError):
            return []
    else:
        entries = [(main_port, base_label)]
    out = []
    for port, label in entries:
        entry = dict(params)
        if mode == "ws" and port != main_port:
            entry["alpn"] = "http/1.1"
        q = urllib.parse.urlencode(entry, quote_via=urllib.parse.quote, safe="")
        out.append("vless://%s@%s:%d?%s#%s" % (uuid, host, port, q, urllib.parse.quote(label)))
    return out

def _ru_link(uuid):
    found = _ru_links(uuid)
    return found[0] if found else None


RU_GAME_LABELS = {
    "vless": "\U0001F1F7\U0001F1FA VLESS",
    "vmess": "\U0001F1F7\U0001F1FA VMess",
    "trojan": "\U0001F1F7\U0001F1FA Trojan",
    "vless_encryption": "\U0001F1F7\U0001F1FA VLESS",
    "vlessenc": "\U0001F1F7\U0001F1FA VLESS",
    "vless_flow": "\U0001F1F7\U0001F1FA VLESS",
    "flow": "\U0001F1F7\U0001F1FA VLESS",
}


def _ru_reality_link(uuid, item=_MISSING):
    if item is _MISSING:
        item = _load_ru()
    if not item:
        return []
    sec = item.get("reality") or {}
    if not uuid or not sec.get("port") or not sec.get("public_key"):
        return []
    names = sec.get("server_names") or []
    params = {
        "encryption": "none", "security": "reality", "sni": names[0] if names else "",
        "fp": "chrome", "pbk": sec["public_key"], "sid": sec.get("short_id") or "",
        "type": "tcp", "headerType": "none", "flow": sec.get("flow") or REALITY_FLOW,
    }
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = sec.get("label") or "\U0001F1F7\U0001F1FA Reality"
    host = item.get("host") or RU_HOST
    return ["vless://%s@%s:%d?%s#%s" % (
        uuid, host, int(sec["port"]), q, urllib.parse.quote(label))]


def _ru_xhttp_link(uuid, item=_MISSING):
    if item is _MISSING:
        item = _load_ru()
    if not item:
        return []
    sec = item.get("xhttp") or {}
    if not uuid or not sec.get("port"):
        return []
    host = item.get("host") or RU_HOST
    sni = item.get("sni") or ""
    params = {
        "encryption": "none", "security": "tls", "type": "xhttp",
        "path": sec.get("path") or "/xh", "host": sni, "sni": sni,
        "alpn": "h2", "mode": sec.get("mode") or "packet-up",
    }
    q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
    label = sec.get("label") or "\U0001F1F7\U0001F1FA XHTTP"
    return ["vless://%s@%s:443?%s#%s" % (uuid, host, q, urllib.parse.quote(label))]


def _ru_game_links(uuid, item=_MISSING):
    if item is _MISSING:
        item = _load_ru()
    if not item:
        return []
    games = item.get("games") or []
    if not uuid or not games:
        return []
    sni = item.get("sni") or ""
    host = item.get("host") or RU_HOST
    out = []
    for game in games:
        path = game.get("path")
        proto = (game.get("protocol") or "vless").lower()
        if not path and proto not in ("vless_flow", "flow"):
            continue
        label = game.get("label") or RU_GAME_LABELS.get(proto, RU_GAME_LABELS["vless"])
        if proto == "vmess":
            payload = {
                "v": "2", "ps": label, "add": host, "port": "443",
                "id": uuid, "aid": "0", "scy": "auto", "net": "ws", "type": "none",
                "host": sni, "path": path, "tls": "tls", "sni": sni,
                "alpn": "http/1.1",
            }
            out.append("vmess://" + base64.b64encode(
                json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii"))
            continue
        if proto == "trojan":
            params = {
                "security": "tls", "sni": sni, "fp": "chrome", "type": "ws",
                "host": sni, "path": path, "alpn": "http/1.1",
            }
            q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
            out.append("trojan://%s@%s:443?%s#%s" % (
                uuid, host, q, urllib.parse.quote(label)))
            continue
        if proto in ("vless_encryption", "vlessenc"):
            encryption = game.get("encryption") or ""
            if not encryption:
                continue
            params = {
                "encryption": encryption, "security": "tls", "sni": sni,
                "fp": "chrome", "type": "xhttp", "host": sni,
                "path": path, "alpn": "h2",
                "mode": game.get("mode") or "packet-up",
            }
            q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
            out.append("vless://%s@%s:443?%s#%s" % (
                uuid, host, q, urllib.parse.quote(label)))
            continue
        if proto in ("vless_flow", "flow"):
            port = game.get("public_port") or game.get("out_port") or 4449
            seed = game.get("testseed") or [900, 500, 900, 256]
            out.append(_vless_flow_tls_at(
                host, port, uuid, sni, game.get("flow") or REALITY_FLOW,
                seed, label=label))
            continue
        params = {
            "encryption": "none", "security": "tls", "sni": sni, "fp": "chrome",
            "type": "ws", "host": sni, "path": path, "alpn": "http/1.1",
        }
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        out.append("vless://%s@%s:443?%s#%s" % (uuid, host, q, urllib.parse.quote(label)))
    return out

def _ru_hy2_links(items=_MISSING):
    if items is _MISSING:
        items = _load_hy2()
    if not items:
        return []
    out = []
    for item in items:
        port = item.get("port")
        if not port or item.get("enabled") is False:
            continue
        label = item.get("label") or "\U0001F1F7\U0001F1FA \u0421\u0435\u0440\u0432\u0435\u0440 %d" % port
        server = item.get("server") or RU_HOST
        if item.get("type") == "tuic":
            uuid = item.get("uuid")
            pwd = item.get("password")
            if not uuid or not pwd:
                continue
            params = {
                "congestion_control": item.get("congestion_control") or "bbr",
                "alpn": item.get("alpn") or "h3",
                "sni": item.get("sni") or "",
            }
            q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
            out.append("tuic://%s:%s@%s:%d?%s#%s" % (
                uuid, pwd, server, port, q, urllib.parse.quote(label)))
            continue
        pwd = item.get("password")
        if not pwd:
            continue
        params = {}
        if item.get("sni"):
            params["sni"] = item["sni"]
        if item.get("obfs"):
            params["obfs"] = item["obfs"]
        if item.get("obfs_password"):
            params["obfs-password"] = item["obfs_password"]
        q = urllib.parse.urlencode(params, quote_via=urllib.parse.quote, safe="")
        out.append("hysteria2://%s@%s:%d/?%s#%s" % (
            pwd, server, port, q, urllib.parse.quote(label)))
    return out


def own_links(inbounds, enc, uuid, flow="", allow=None):
    ru = _load_ru()
    if not ru:
        return order(build_links(inbounds, enc, uuid, flow=flow, allow=allow))
    de = de_via_ru_links(inbounds, enc, uuid, flow=flow, allow=allow)
    ru_reality = _ru_reality_link(uuid, ru)
    out = list(de)
    de_hy2 = next((link for link in de
                   if link.startswith("hysteria2://")
                   and "@%s:2097?" % RU_HOST in link), None)
    if de_hy2:
        out.insert(de.index(de_hy2) + 1, _retag(de_hy2, DE_HY2_ADBLOCK_LABEL))
    out.extend(ru_reality)
    out.extend(_ru_xhttp_link(uuid, ru))
    out.extend(_ru_links(uuid, ru))
    out.extend(_ru_game_links(uuid, ru))
    out.extend(_ru_hy2_links(_load_hy2()))
    out.extend(_whitelist_links(inbounds, ru, de, ru_reality))
    return out


def _hysteria2(port, cfg=_MISSING, host=None):
    if cfg is _MISSING:
        cfg = _load_singbox()
    if not cfg:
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
        return "hysteria2://%s@%s:%d/?%s#%s" % (pwd, host or ORIGIN_HOST, port, q, label)
    return None



def _tuic(port, cfg=_MISSING, host=None):
    if cfg is _MISSING:
        cfg = _load_singbox()
    if not cfg:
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
        return "tuic://%s:%s@%s:%d?%s#%s" % (u.get("uuid"), u.get("password"), host or ORIGIN_HOST, port, q, label)
    return None

def build_links(inbounds, enc, uuid, flow="", allow=None, singbox=_MISSING, via_host=None):
    if singbox is _MISSING:
        singbox = _load_singbox()
    links = {}
    if 2053 in inbounds and uuid and (allow is None or 2053 in allow):
        info = inbounds[2053]
        stream = info["stream"]
        if info.get("protocol") == "vless" and stream.get("network") == "xhttp":
            pair = enc.get("2053") or {}
            if pair.get("enc"):
                links[2053] = _vless_xhttp(
                    2053, uuid, stream, TLS_NAME, out_port=443, host=via_host,
                    encryption=pair["enc"], label="\U0001F1E9\U0001F1EA VLESS")
        else:
            links[2053] = _vmess(
                2053, uuid, stream, tls_name=TLS_NAME, out_port=443, host=via_host)
    if 2088 in inbounds and uuid and (allow is None or 2088 in allow):
        info = inbounds[2088]
        stream = info["stream"]
        pair = enc.get("2088") or {}
        if info.get("protocol") == "vless" and stream.get("network") == "xhttp":
            if pair.get("enc"):
                links[2088] = _vless_xhttp(
                    2088, uuid, stream, TLS_NAME, out_port=443, host=via_host,
                    encryption=pair["enc"])
        elif pair.get("enc"):
            links[2088] = _vless_ws(
                2088, uuid, stream, pair["enc"], tls_name=TLS_NAME,
                out_port=443, host=via_host)
    if 2092 in inbounds and 2095 not in inbounds and uuid and (allow is None or 2092 in allow):
        links[2092] = _trojan_ws_tls443(
            uuid, inbounds[2092]["stream"], TLS_NAME, host=via_host)
    if 2094 in inbounds and uuid and (allow is None or 2094 in allow):
        links[2094] = _vless_reality_at(
            via_host or ORIGIN_HOST, 2094, uuid, inbounds[2094]["stream"], flow=flow or REALITY_FLOW,
            label=LABELS.get(2094))
    if 2095 in inbounds and uuid and (allow is None or 2095 in allow):
        info = inbounds[2095]
        stream = info["stream"]
        if info.get("protocol") == "vless" and stream.get("network") in ("tcp", "raw"):
            tls = stream.get("tlsSettings") or {}
            settings = info.get("settings") or {}
            links[2095] = _vless_flow_tls_at(
                via_host or _vpn_addr(), 2095, uuid,
                tls.get("serverName") or TLS_NAME, flow or REALITY_FLOW,
                settings.get("testseed") or [900, 500, 900, 256],
                label="\U0001F1E9\U0001F1EA VLESS")
    if 2106 in inbounds and uuid and (allow is None or 2106 in allow):
        links[2106] = _vless_xhttp(
            2106, uuid, inbounds[2106]["stream"], TLS_NAME,
            out_port=443, host=via_host)
    if links:
        h = _hysteria2(2097, singbox, host=via_host)
        if h:
            links[2097] = h
        t = _tuic(2096, singbox, host=via_host)
        if t:
            links[2096] = t
    for p in DROP_PORTS:
        links.pop(p, None)
    return links

def order(items):
    return [items[p] for p in MAIN_ORDER if p in items]


def reality_link(uuid, inbounds, flow=""):
    info = inbounds.get(2094)
    if not info or not uuid:
        return None
    return _vless_reality_at(
        ORIGIN_HOST, 2094, uuid, info["stream"],
        flow=flow or REALITY_FLOW, label=LABELS.get(2094))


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


DE_VIA_RU_PORT_MAP = {2053: 4444, 2088: 4443, 2092: 4445, 2095: 4445, 2106: 4446,
                      2094: 4447, 2096: 2096, 2097: 2097}


def _replace_qs(link, key, value):
    if "#" in link:
        base, frag = link.split("#", 1)
    else:
        base, frag = link, None
    if "?" not in base:
        return link
    head, query = base.split("?", 1)
    parts = urllib.parse.parse_qsl(query, keep_blank_values=True)
    parts = [(k, value if k == key else v) for k, v in parts]
    q = urllib.parse.urlencode(parts, quote_via=urllib.parse.quote, safe="")
    text = head + "?" + q
    if frag is not None:
        text += "#" + frag
    return text


def _vmess_via_ru(link, ru_host, port):
    """Rewrite VMess base64 payload: add, port, tls, sni."""
    try:
        b64 = link.split("vmess://", 1)[1].split("#")[0]
        payload = json.loads(base64.b64decode(b64 + "===").decode("utf-8"))
    except Exception:
        return link
    payload["add"] = ru_host
    payload["port"] = str(port)
    payload["tls"] = "tls"
    payload["sni"] = TLS_NAME
    new_b64 = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    label_idx = link.rfind("#")
    if label_idx >= 0:
        return "vmess://" + new_b64 + link[label_idx:]
    return "vmess://" + new_b64


def de_via_ru_links(inbounds, enc, uuid, flow="", allow=None):
    """Build DE protocol links proxied via RU (GRE tunnel). Server = RU_HOST."""
    singbox = _load_singbox()
    reality_sni = ""
    try:
        names = (inbounds[2094]["stream"].get("realitySettings") or {}).get("serverNames") or []
        if TLS_NAME in names:
            reality_sni = TLS_NAME
        elif names:
            reality_sni = names[0]
    except Exception:
        reality_sni = ""
    built = build_links(inbounds, enc, uuid, flow=flow, allow=allow, singbox=singbox,
                        via_host=RU_HOST)

    out = {}
    for port, link in built.items():
        new_port = DE_VIA_RU_PORT_MAP.get(port, port)
        if link.startswith("vmess://"):
            out[new_port] = _vmess_via_ru(link, RU_HOST, new_port)
            continue
        # URL-based links: vless://, trojan://
        at_idx = link.rfind("@")
        if at_idx < 0:
            out[new_port] = link
            continue
        after_at = link[at_idx + 1:]
        colon_idx = after_at.find(":")
        if colon_idx < 0:
            out[new_port] = link
            continue
        rest = after_at[colon_idx + 1:]
        port_end = len(rest)
        for sep in ("?", "#"):
            idx = rest.find(sep)
            if idx >= 0 and idx < port_end:
                port_end = idx
        suffix = rest[port_end:]
        new_link = link[:at_idx + 1] + RU_HOST + ":" + str(new_port) + suffix
        if port == 2094 and reality_sni:
            new_link = _replace_qs(new_link, "sni", reality_sni)
        out[new_port] = new_link

    via_order = [4447, 4446, 4444, 4443, 4445, 2097, 2096]
    # Deduplicate by port keeping first occurrence
    seen = set()
    result = []
    for p in via_order:
        if p in out and p not in seen:
            seen.add(p)
            result.append(out[p])
    return result


def _retag(link, label):
    if "#" in link:
        link = link.rsplit("#", 1)[0]
    return link + "#" + urllib.parse.quote(label)


def _whitelist_links(inbounds, ru, de_links, ru_reality):
    out = []
    try:
        names = (inbounds[2094]["stream"].get("realitySettings") or {}).get("serverNames") or []
    except Exception:
        names = []
    base = ""
    for link in de_links:
        if link.startswith("vless://") and "@%s:4447?" % RU_HOST in link:
            base = link
            break
    if base:
        for sni in WHITELIST_DE_SNIS:
            if sni in names:
                out.append(_retag(_replace_qs(base, "sni", sni),
                                  "%s - %s" % (WHITELIST_LABEL, sni)))
    sec = (ru or {}).get("reality") or {}
    ru_names = sec.get("server_names") or []
    if ru_reality:
        for sni in WHITELIST_RU_SNIS:
            if sni in ru_names:
                out.append(_retag(_replace_qs(ru_reality[0], "sni", sni),
                                  "%s - %s" % (WHITELIST_LABEL, sni)))
    return out

