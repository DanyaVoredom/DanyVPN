import base64
import json
import urllib.parse

from links import WHITELIST_LABEL

AUTO_NAME = "\u0410\u0432\u0442\u043e"
AUTO_RU = "\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f"
AUTO_DE = "\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"
WL_AUTO = "\u0410\u0432\u0442\u043e \u043e\u0431\u0445\u043e\u0434 \u0431\u0435\u043b\u044b\u0445 \u0441\u043f\u0438\u0441\u043a\u043e\u0432"
TEST_URL = "https://www.gstatic.com/generate_204"
RU_FLAG = "\U0001F1F7\U0001F1FA"
DE_FLAG = "\U0001F1E9\U0001F1EA"
WL_DE_PORT = 4447
WL_RU_PORT = 2102


def _scalar(value):
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _dump(obj, indent=0):
    pad = "  " * indent
    lines = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, (dict, list)):
                lines.append("%s%s:" % (pad, key))
                lines.extend(_dump(value, indent + 1))
            else:
                lines.append("%s%s: %s" % (pad, key, _scalar(value)))
        return lines
    for item in obj:
        if isinstance(item, dict):
            first = True
            for key, value in item.items():
                prefix = pad + ("- " if first else "  ")
                if isinstance(value, (dict, list)):
                    lines.append("%s%s:" % (prefix, key))
                    lines.extend(_dump(value, indent + 2))
                else:
                    lines.append("%s%s: %s" % (prefix, key, _scalar(value)))
                first = False
        else:
            lines.append("%s- %s" % (pad, _scalar(item)))
    return lines


def _label(link):
    if "#" not in link:
        return ""
    return urllib.parse.unquote(link.split("#", 1)[1])


def _ws_opts(query):
    opts = {"path": query.get("path") or "/"}
    host = query.get("host") or query.get("sni")
    if host:
        opts["headers"] = {"Host": host}
    return opts


def _vless(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    encryption = q.get("encryption") or "none"
    network = (q.get("type") or "tcp").lower()
    if network not in ("tcp", "ws", "xhttp"):
        return None
    proxy = {
        "name": _label(link) or "%s:%d" % (u.hostname, u.port or 443),
        "type": "vless",
        "server": u.hostname,
        "port": u.port or 443,
        "uuid": urllib.parse.unquote(u.username or ""),
        "udp": True,
    }
    if encryption not in ("", "none"):
        proxy["encryption"] = encryption
    security = (q.get("security") or "").lower()
    sni = q.get("sni") or q.get("host")
    if security == "tls":
        proxy["tls"] = True
        proxy["servername"] = sni or u.hostname
        proxy["skip-cert-verify"] = False
    elif security == "reality":
        proxy["tls"] = True
        proxy["servername"] = sni or ""
        proxy["reality-opts"] = {
            "public-key": q.get("pbk") or "",
            "short-id": q.get("sid") or "",
            "support-x25519mlkem768": True,
        }
        proxy["client-fingerprint"] = q.get("fp") or "chrome"
    if q.get("flow"):
        proxy["flow"] = q["flow"]
    if q.get("fp") and "client-fingerprint" not in proxy:
        proxy["client-fingerprint"] = q["fp"]
    if q.get("alpn"):
        proxy["alpn"] = [a for a in q["alpn"].split(",") if a]
    if network == "ws":
        proxy["network"] = "ws"
        proxy["ws-opts"] = _ws_opts(q)
    elif network == "xhttp":
        proxy["network"] = "xhttp"
        proxy["xhttp-opts"] = {
            "path": q.get("path") or "/",
            "host": q.get("host") or q.get("sni") or u.hostname,
            "mode": q.get("mode") or "auto",
        }
    else:
        proxy["network"] = "tcp"
    return proxy


def _vmess(link):
    body = link[8:].split("#", 1)[0]
    try:
        data = json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
    except Exception:
        return None
    host = str(data.get("add") or "")
    uid = str(data.get("id") or "")
    if not host or not uid:
        return None
    network = (data.get("net") or "tcp").lower()
    if network not in ("tcp", "ws"):
        return None
    try:
        port = int(data.get("port") or 443)
        alter = int(data.get("aid") or 0)
    except (TypeError, ValueError):
        return None
    proxy = {
        "name": data.get("ps") or "%s:%d" % (host, port),
        "type": "vmess",
        "server": host,
        "port": port,
        "uuid": uid,
        "alterId": alter,
        "cipher": data.get("scy") or "auto",
        "udp": True,
    }
    sni = data.get("sni") or data.get("host")
    if data.get("tls") == "tls":
        proxy["tls"] = True
        proxy["servername"] = sni or host
        proxy["skip-cert-verify"] = False
    if network == "ws":
        proxy["network"] = "ws"
        proxy["ws-opts"] = {
            "path": data.get("path") or "/",
            "headers": {"Host": data.get("host") or sni or host},
        }
    else:
        proxy["network"] = "tcp"
    return proxy


def _trojan(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    network = (q.get("type") or "tcp").lower()
    if network not in ("tcp", "ws"):
        return None
    proxy = {
        "name": _label(link) or "%s:%d" % (u.hostname, u.port or 443),
        "type": "trojan",
        "server": u.hostname,
        "port": u.port or 443,
        "password": urllib.parse.unquote(u.username or ""),
        "udp": True,
        "sni": q.get("sni") or q.get("host") or u.hostname,
        "skip-cert-verify": False,
    }
    if network == "ws":
        proxy["network"] = "ws"
        proxy["ws-opts"] = _ws_opts(q)
    return proxy


def _hysteria2(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    proxy = {
        "name": _label(link) or "%s:%d" % (u.hostname, u.port or 443),
        "type": "hysteria2",
        "server": u.hostname,
        "port": u.port or 443,
        "password": urllib.parse.unquote(u.username or ""),
        "sni": q.get("sni") or "",
        "skip-cert-verify": False,
        "udp": True,
    }
    if q.get("obfs"):
        proxy["obfs"] = q["obfs"]
        proxy["obfs-password"] = q.get("obfs-password") or ""
    return proxy


def _tuic(link):
    u = urllib.parse.urlsplit(link)
    q = dict(urllib.parse.parse_qsl(u.query))
    alpn = [part for part in (q.get("alpn") or "h3").split(",") if part]
    return {
        "name": _label(link) or "%s:%d" % (u.hostname, u.port or 443),
        "type": "tuic",
        "server": u.hostname,
        "port": u.port or 443,
        "uuid": urllib.parse.unquote(u.username or ""),
        "password": urllib.parse.unquote(u.password or ""),
        "sni": q.get("sni") or "",
        "alpn": alpn,
        "congestion-controller": q.get("congestion_control") or "bbr",
        "udp-relay-mode": "native",
        "reduce-rtt": True,
        "skip-cert-verify": False,
        "udp": True,
    }


CONVERTERS = (
    ("vless://", _vless),
    ("vmess://", _vmess),
    ("trojan://", _trojan),
    ("hysteria2://", _hysteria2),
    ("tuic://", _tuic),
)


def proxies(links):
    out = []
    names = set()
    for link in links:
        for prefix, func in CONVERTERS:
            if not link.startswith(prefix):
                continue
            proxy = func(link)
            if not proxy or not proxy.get("server") or not proxy.get("port"):
                continue
            name = proxy["name"]
            while name in names:
                name = name + "\u200b"
            proxy["name"] = name
            names.add(name)
            out.append(proxy)
            break
    return out


def _auto_group(name, names):
    return {
        "name": name,
        "type": "url-test",
        "url": TEST_URL,
        "interval": 300,
        "tolerance": 50,
        "proxies": names,
    }


def _country_groups(items):
    names = [item["name"] for item in items]
    wl_names = [item["name"] for item in items
                if item["name"].startswith(WHITELIST_LABEL)]
    ru_names = [item["name"] for item in items
                if item["name"].startswith(RU_FLAG)
                or (item["name"].startswith(WHITELIST_LABEL)
                    and item.get("port") == WL_RU_PORT)]
    de_names = [item["name"] for item in items
                if item["name"].startswith(DE_FLAG)
                or (item["name"].startswith(WHITELIST_LABEL)
                    and item.get("port") == WL_DE_PORT)]
    groups = [_auto_group(AUTO_NAME, names)]
    if ru_names:
        groups.append(_auto_group(AUTO_RU, ru_names))
    if de_names:
        groups.append(_auto_group(AUTO_DE, de_names))
    if wl_names:
        groups.append(_auto_group(WL_AUTO, wl_names))
    return groups


def subscription(links):
    items = proxies(links)
    if not items:
        return ""
    config = {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "info",
        "proxies": items,
        "proxy-groups": _country_groups(items),
        "rules": ["MATCH," + AUTO_NAME],
    }
    return "\n".join(_dump(config)) + "\n"
