import html
import json
import sqlite3
import time

XUI_DB = "/etc/x-ui/x-ui.db"


def _esc(value):
    return html.escape(str(value))


def _fmt_ms(ts):
    if not ts:
        return "нет"
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts / 1000))


def _fmt_s(ts):
    if not ts:
        return "нет"
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


def _fmt_bytes(value):
    value = int(value or 0)
    if value < 1024:
        return "%d Б" % value
    if value < 1024 ** 2:
        return "%.1f КБ" % (value / 1024)
    if value < 1024 ** 3:
        return "%.1f МБ" % (value / 1024 ** 2)
    return "%.2f ГБ" % (value / 1024 ** 3)


def _transport(stream):
    if not stream:
        return "tcp"
    net = stream.get("network") or "tcp"
    sec = stream.get("security") or ""
    extra = []
    if net == "ws":
        path = (stream.get("wsSettings") or {}).get("path")
        if path:
            extra.append(path)
    elif net == "xhttp":
        xs = stream.get("xhttpSettings") or {}
        if xs.get("path"):
            extra.append(xs["path"])
        if xs.get("host"):
            extra.append(xs["host"])
    head = net + (" " + sec if sec else "")
    if sec == "reality":
        names = (stream.get("realitySettings") or {}).get("serverNames") or []
        if names:
            extra.append(names[0])
    elif sec == "tls":
        name = (stream.get("tlsSettings") or {}).get("serverName")
        if name:
            extra.append(name)
    return " ".join([head] + extra)


def _parse_ips(raw):
    try:
        data = json.loads(raw or "[]")
    except Exception:
        return []
    out = []
    for item in data:
        ip = item.get("ip")
        if ip:
            out.append((ip, int(item.get("timestamp") or 0)))
    return out


def overview():
    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    con.row_factory = sqlite3.Row
    try:
        inbounds = {}
        for r in con.execute("select id, remark, port, protocol, stream_settings from inbounds"):
            try:
                stream = json.loads(r["stream_settings"] or "{}")
            except Exception:
                stream = {}
            inbounds[r["id"]] = {
                "remark": r["remark"],
                "port": r["port"],
                "protocol": r["protocol"],
                "transport": _transport(stream),
            }
        clients = [dict(r) for r in con.execute("select id, email, comment, enable from clients")]
        traffic = {r["email"]: dict(r) for r in con.execute("select email, up, down, last_online from client_traffics")}
        ips = {r["client_email"]: _parse_ips(r["ips"]) for r in con.execute("select client_email, ips from inbound_client_ips")}
        links = {}
        for r in con.execute("select client_id, inbound_id from client_inbounds"):
            links.setdefault(r["client_id"], []).append(r["inbound_id"])
        entries = []
        for c in clients:
            email = c["email"]
            tr = traffic.get(email, {})
            last = int(tr.get("last_online") or 0)
            stamp = time.strftime("%d.%m %H:%M", time.localtime(last / 1000)) if last else "нет"
            entries.append({
                "email": email,
                "comment": c.get("comment") or "",
                "enable": c.get("enable"),
                "inbounds": [inbounds[i] for i in links.get(c["id"], []) if i in inbounds],
                "ips": ips.get(email, []),
                "up": int(tr.get("up") or 0),
                "down": int(tr.get("down") or 0),
                "last_online": last,
                "label": "%s %s" % (email[:36], stamp),
            })
        entries.sort(key=lambda e: e["last_online"], reverse=True)
        return entries
    finally:
        con.close()


def find(email):
    for entry in overview():
        if entry["email"] == email:
            return entry
    return None


def format_detail(entry):
    lines = ["Клиент: " + _esc(entry["email"])]
    if entry["comment"]:
        lines.append("Метка: " + _esc(entry["comment"]))
    lines.append("Статус: " + ("включён" if entry["enable"] else "выключен"))
    lines.append("Онлайн: " + _fmt_ms(entry["last_online"]))
    lines.append("Трафик: отдано %s, принято %s" % (_fmt_bytes(entry["up"]), _fmt_bytes(entry["down"])))
    if entry["inbounds"]:
        lines.append("")
        lines.append("Подключения:")
        for i in entry["inbounds"]:
            lines.append("%s порт %s %s %s" % (_esc(i["remark"]), i["port"], i["protocol"], _esc(i["transport"])))
    if entry["ips"]:
        lines.append("")
        lines.append("IP:")
        for ip, ts in sorted(entry["ips"], key=lambda x: x[1], reverse=True):
            lines.append("%s - %s" % (_esc(ip), _fmt_s(ts)))
    return "\n".join(lines)