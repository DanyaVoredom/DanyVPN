import base64
import json
import urllib.parse

from links import ADBLOCK_SUFFIX, WHITELIST_LABEL

AUTO_NAME = "\u0410\u0432\u0442\u043e - \u0412\u0441\u0435"
AUTO_RU = "\u0410\u0432\u0442\u043e - \u0420\u043e\u0441\u0441\u0438\u044f"
AUTO_DE = "\u0410\u0432\u0442\u043e - \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"
WL_AUTO = "\u0410\u0432\u0442\u043e - \u041e\u0431\u0445\u043e\u0434 \u0433\u043b\u0443\u0448\u0438\u043b\u043e\u043a"
ADBLOCK_AUTO = "\u0410\u0432\u0442\u043e - \u0411\u0435\u0437 \u0440\u0435\u043a\u043b\u0430\u043c\u044b"
ADBLOCK_DOH = "https://dns.adguard-dns.com/dns-query"
ADBLOCK_DNS_HOST = "dns.adguard-dns.com"
ADBLOCK_DNS_IPS = ["94.140.14.14", "94.140.15.15"]
TEST_URL = "https://www.gstatic.com/generate_204"
RU_FLAG = "\U0001F1F7\U0001F1FA"
DE_FLAG = "\U0001F1E9\U0001F1EA"
WL_DE_PORT = 4447
WL_RU_PORT = 2102

DIRECT = {"tag": "direct", "protocol": "freedom", "settings": {"redirect": "", "noises": []}}
BLOCK = {"tag": "block", "protocol": "blackhole", "settings": {"response": {"type": "http"}}}


def _label(link):
    if "#" not in link:
        return ""
    return urllib.parse.unquote(link.split("#", 1)[1])


def _query(link):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(link).query))


def _ws(stream, query):
    opts = {"path": query.get("path") or "/"}
    host = query.get("host") or query.get("sni")
    if host:
        opts["headers"] = {"Host": host}
    stream["network"] = "ws"
    stream["wsSettings"] = opts


def _tls(query, host):
    opts = {
        "serverName": query.get("sni") or query.get("host") or host,
        "fingerprint": query.get("fp") or "chrome",
    }
    alpn = query.get("alpn")
    if isinstance(alpn, str):
        protocols = [value.strip() for value in alpn.split(",") if value.strip()]
        if protocols:
            opts["alpn"] = protocols
    return opts


def _port(value):
    if value is None or value == "":
        return 443
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("invalid port")
    port = int(value)
    if not 1 <= port <= 65535:
        raise ValueError("invalid port")
    return port


def _vless(link):
    u = urllib.parse.urlsplit(link)
    q = _query(link)
    encryption = q.get("encryption") or "none"
    network = (q.get("type") or "tcp").lower()
    if network not in ("tcp", "ws", "xhttp"):
        return None
    security = (q.get("security") or "").lower()
    stream = {}
    if network == "ws":
        _ws(stream, q)
    elif network == "xhttp":
        stream["network"] = "xhttp"
        stream["xhttpSettings"] = {
            "path": q.get("path") or "/",
            "host": q.get("host") or q.get("sni") or u.hostname,
            "mode": q.get("mode") or "auto",
        }
    else:
        stream["network"] = "tcp"
    if security == "reality":
        stream["security"] = "reality"
        stream["realitySettings"] = {
            "serverName": q.get("sni") or "",
            "fingerprint": q.get("fp") or "chrome",
            "publicKey": q.get("pbk") or "",
            "shortId": q.get("sid") or "",
            "spiderX": "/",
        }
    elif security == "tls":
        stream["security"] = "tls"
        stream["tlsSettings"] = _tls(q, u.hostname)
    else:
        stream["security"] = "none"
    settings = {
        "address": u.hostname,
        "port": _port(u.port),
        "id": urllib.parse.unquote(u.username or ""),
        "encryption": encryption,
        "level": 8,
    }
    if q.get("flow"):
        settings["flow"] = q["flow"]
    if q.get("testseed"):
        try:
            seed = [int(value) for value in q["testseed"].split(",")]
        except ValueError:
            return None
        if len(seed) < 4 or any(value < 0 or value > 4294967295 for value in seed):
            return None
        settings["testseed"] = seed
    return {
        "protocol": "vless",
        "tag": "proxy",
        "settings": settings,
        "streamSettings": stream,
    }


def _vmess(link):
    body = link[8:].split("#", 1)[0]
    try:
        data = json.loads(base64.b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    host = str(data.get("add") or "")
    uid = str(data.get("id") or "")
    if not host or not uid:
        return None
    network = str(data.get("net") or "tcp").lower()
    if network not in ("tcp", "ws"):
        return None
    try:
        port = _port(data.get("port"))
    except ValueError:
        return None
    stream = {}
    if network == "ws":
        query = {
            "path": data.get("path"),
            "host": data.get("host"),
            "sni": data.get("sni"),
            "fp": data.get("fp"),
        }
        _ws(stream, query)
    else:
        stream["network"] = "tcp"
    if str(data.get("tls") or "").lower() == "tls":
        stream["security"] = "tls"
        stream["tlsSettings"] = _tls(data, host)
    else:
        stream["security"] = "none"
    return {
        "protocol": "vmess",
        "tag": "proxy",
        "settings": {
            "address": host,
            "port": port,
            "id": uid,
            "security": data.get("scy") or "auto",
            "level": 8,
        },
        "streamSettings": stream,
    }


def _trojan(link):
    u = urllib.parse.urlsplit(link)
    q = _query(link)
    network = (q.get("type") or "tcp").lower()
    if network not in ("tcp", "ws"):
        return None
    stream = {}
    if network == "ws":
        _ws(stream, q)
    else:
        stream["network"] = "tcp"
    stream["security"] = "tls"
    stream["tlsSettings"] = _tls(q, u.hostname)
    return {
        "protocol": "trojan",
        "tag": "proxy",
        "settings": {
            "servers": [{
                "address": u.hostname,
                "port": _port(u.port),
                "password": urllib.parse.unquote(u.username or ""),
                "level": 8,
            }]
        },
        "streamSettings": stream,
    }


def _hysteria(link):
    u = urllib.parse.urlsplit(link)
    q = _query(link)
    obfs = (q.get("obfs") or "").lower()
    if obfs and obfs != "salamander":
        return None
    stream = {
        "network": "hysteria",
        "security": "tls",
        "tlsSettings": {"serverName": q.get("sni") or u.hostname},
        "hysteriaSettings": {
            "version": 2,
            "auth": urllib.parse.unquote(u.username or ""),
        },
    }
    password = q.get("obfs-password") or ""
    if obfs == "salamander" and password:
        stream["finalmask"] = {
            "udp": [{"type": "salamander", "settings": {"password": password}}]
        }
    return {
        "protocol": "hysteria",
        "tag": "proxy",
        "settings": {
            "version": 2,
            "address": u.hostname,
            "port": _port(u.port),
        },
        "streamSettings": stream,
    }


CONVERTERS = (
    ("vless://", _vless),
    ("vmess://", _vmess),
    ("trojan://", _trojan),
    ("hysteria2://", _hysteria),
    ("hy2://", _hysteria),
)


def _address(proxy):
    settings = proxy["settings"]
    if settings.get("address"):
        return settings["address"]
    servers = settings.get("servers") or []
    if servers and servers[0].get("address"):
        return servers[0]["address"]
    return ""


def convert(link):
    for prefix, func in CONVERTERS:
        if link.startswith(prefix):
            try:
                proxy = func(link)
            except ValueError:
                return None
            return proxy if proxy and _address(proxy) else None
    return None


def _remark(link, proxy):
    if link.startswith("vmess://"):
        body = link[8:].split("#", 1)[0]
        try:
            data = json.loads(base64.b64decode(
                body + "=" * (-len(body) % 4)).decode("utf-8", "replace"))
            if data.get("ps"):
                return str(data["ps"])
        except Exception:
            pass
    return _label(link) or "%s:%d" % (_address(proxy), proxy["settings"].get("port") or 443)


def _base(remark, outbounds, rules, adblock=False):
    dns = {
        "tag": "dns_out",
        "queryStrategy": "UseIP",
        "servers": [{"address": "8.8.8.8", "skipFallback": False}],
    }
    outbounds = list(outbounds)
    rules = list(rules)
    if adblock:
        dns["hosts"] = {ADBLOCK_DNS_HOST: ADBLOCK_DNS_IPS}
        dns["servers"] = [{"address": ADBLOCK_DOH, "skipFallback": False}]
        outbounds.append({"tag": "dns-out", "protocol": "dns", "settings": {}})
        rules.insert(0, {
            "type": "field",
            "network": "tcp,udp",
            "port": "53",
            "outboundTag": "dns-out",
        })
    return {
        "remarks": remark,
        "log": {"loglevel": "warning"},
        "dns": dns,
        "inbounds": [
            {
                "listen": "127.0.0.1",
                "port": 10808,
                "protocol": "socks",
                "settings": {"auth": "noauth", "udp": True, "userLevel": 8},
                "sniffing": {
                    "destOverride": ["http", "tls", "quic", "fakedns"],
                    "enabled": True,
                },
                "tag": "mixed",
            },
            {
                "listen": "127.0.0.1",
                "port": 10809,
                "protocol": "http",
                "settings": {"userLevel": 8},
                "tag": "http",
            },
        ],
        "outbounds": outbounds,
        "policy": {
            "levels": {
                "8": {
                    "connIdle": 300,
                    "downlinkOnly": 1,
                    "handshake": 4,
                    "uplinkOnly": 1,
                }
            },
            "system": {"statsOutboundUplink": True, "statsOutboundDownlink": True},
        },
        "routing": {"domainStrategy": "AsIs", "rules": rules},
        "stats": {},
    }


def _auto(proxies, name=AUTO_NAME, adblock=False):
    members = []
    for index, proxy in enumerate(proxies, 1):
        member = dict(proxy)
        member["tag"] = "bal-%d" % index
        members.append(member)
    rules = [{"type": "field", "network": "tcp,udp", "balancerTag": "balancer"}]
    config = _base(name, members + [DIRECT, BLOCK], rules, adblock=adblock)
    config["routing"]["balancers"] = [{
        "tag": "balancer",
        "selector": ["bal-"],
        "strategy": {"type": "leastPing"},
        "fallbackTag": "bal-1",
    }]
    config["burstObservatory"] = {
        "subjectSelector": ["bal-"],
        "pingConfig": {
            "destination": TEST_URL,
            "connectivity": "",
            "interval": "1m",
            "sampling": 2,
            "timeout": "5s",
            "httpMethod": "HEAD",
        },
    }
    return config


def subscription(links):
    items = []
    names = set()
    configs = []
    for link in links:
        proxy = convert(link)
        if not proxy:
            continue
        remark = _remark(link, proxy)
        while remark in names:
            remark = remark + "\u200b"
        names.add(remark)
        config = _base(
            remark,
            [proxy, DIRECT, BLOCK],
            [{"type": "field", "network": "tcp,udp", "outboundTag": "proxy"}],
            adblock=remark.endswith(ADBLOCK_SUFFIX),
        )
        items.append((remark, proxy))
        configs.append(config)
    if not items:
        return ""
    standard_items = [(remark, proxy) for remark, proxy in items
                      if not remark.endswith(ADBLOCK_SUFFIX)]
    all_proxies = [proxy for _, proxy in standard_items]
    ru_proxies = [proxy for remark, proxy in standard_items
                  if remark.startswith(RU_FLAG)
                  or (remark.startswith(WHITELIST_LABEL)
                      and (proxy["settings"].get("port") or 0) == WL_RU_PORT)]
    de_proxies = [proxy for remark, proxy in standard_items
                  if remark.startswith(DE_FLAG)
                  or (remark.startswith(WHITELIST_LABEL)
                      and (proxy["settings"].get("port") or 0) == WL_DE_PORT)]
    autos = [_auto(all_proxies)]
    if ru_proxies:
        autos.append(_auto(ru_proxies, name=AUTO_RU))
    if de_proxies:
        autos.append(_auto(de_proxies, name=AUTO_DE))
    wl_proxies = [proxy for remark, proxy in items
                  if remark.startswith(WHITELIST_LABEL)]
    if wl_proxies:
        autos.append(_auto(wl_proxies, name=WL_AUTO))
    autos.append(_auto(all_proxies, name=ADBLOCK_AUTO, adblock=True))
    return json.dumps(autos + configs, indent=2, ensure_ascii=False) + "\n"
