import json
import sqlite3

XUI_DB = "/etc/x-ui/x-ui.db"
PUBLIC_PORTS = (2053, 2088, 2091, 2093, 2094, 2089, 2090, 2092)


def _conn():
    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    con.row_factory = sqlite3.Row
    return con


def validate():
    problems = []
    con = _conn()
    try:
        ports = {r["port"]: r["id"] for r in con.execute("select id, port from inbounds")}
        for p in PUBLIC_PORTS:
            if p not in ports:
                problems.append("нет inbound на порту %d" % p)

        for port in (2088, 2091):
            if port not in ports:
                continue
            row = con.execute("select settings from inbounds where port=?", (port,)).fetchone()
            try:
                s = json.loads(row["settings"])
            except Exception:
                problems.append("порт %d: битый json в settings" % port)
                continue
            if not s.get("decryption"):
                problems.append("порт %d: пустой decryption" % port)

        bad_flow = con.execute(
            "select count(*) from client_inbounds ci join inbounds i on i.id=ci.inbound_id "
            "where i.port=2094 and (ci.flow_override is null or ci.flow_override!='xtls-rprx-vision')"
        ).fetchone()[0]
        if bad_flow:
            problems.append("порт 2094: у %d клиентов нет flow xtls-rprx-vision" % bad_flow)

        bad_client_flow = con.execute(
            "select count(*) from clients c join client_inbounds ci on ci.client_id=c.id "
            "join inbounds i on i.id=ci.inbound_id where i.port=2094 "
            "and (c.flow is null or c.flow!='xtls-rprx-vision')"
        ).fetchone()[0]
        if bad_client_flow:
            problems.append("порт 2094: у %d клиентов пустой flow в clients" % bad_client_flow)

        orphans = con.execute(
            "select count(*) from client_inbounds ci left join clients c on c.id=ci.client_id where c.id is null"
        ).fetchone()[0]
        if orphans:
            problems.append("client_inbounds: %d висячих записей" % orphans)
    except Exception as e:
        problems.append("ошибка чтения x-ui.db: %s" % e)
    finally:
        con.close()
    return problems


def report():
    problems = validate()
    if not problems:
        return "x-ui конфиг в порядке."
    return "x-ui конфиг: проблемы\n" + "\n".join("- " + p for p in problems)