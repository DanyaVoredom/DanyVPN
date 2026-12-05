import json
import os
import sqlite3

from links import TLS_NAME
from subs import PUBLIC_PORTS

XUI_DB = "/etc/x-ui/x-ui.db"
RU_SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ru_reality.json")


def _conn():
    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    con.row_factory = sqlite3.Row
    return con


def validate():
    problems = []
    con = _conn()
    try:
        ports = {
            r["port"]: r["id"]
            for r in con.execute("select id, port from inbounds where enable=1")
        }
        for p in PUBLIC_PORTS:
            if p not in ports:
                problems.append("нет inbound на порту %d" % p)
        for port, host in (
            (2088, "127.0.0.1"),
            (2094, "10.10.10.2"),
            (2095, "10.10.10.2"),
        ):
            row = con.execute(
                "select listen from inbounds where port=?", (port,)
            ).fetchone()
            if row and (row["listen"] or "") != host:
                problems.append("порт %d: listen должен быть %s" % (port, host))

        if 2088 in ports:
            row = con.execute(
                "select protocol, stream_settings from inbounds where port=2088"
            ).fetchone()
            try:
                stream = json.loads(row["stream_settings"])
            except Exception:
                problems.append("порт 2088: битый json в stream_settings")
            else:
                if row["protocol"] != "vless":
                    problems.append("порт 2088: протокол должен быть VLESS")
                if (stream.get("network") or "") != "ws":
                    problems.append("порт 2088: транспорт должен быть WebSocket")

        for port in (2053, 2092, 2106, 53065):
            if port in ports:
                problems.append("порт %d: устаревший inbound всё ещё включён" % port)

        if 2095 in ports:
            row = con.execute(
                "select protocol, stream_settings from inbounds where port=2095"
            ).fetchone()
            try:
                stream = json.loads(row["stream_settings"])
            except Exception:
                problems.append("порт 2095: битый json в stream_settings")
            else:
                if row["protocol"] != "vless":
                    problems.append("порт 2095: протокол должен быть VLESS")
                if (stream.get("network") or "") not in ("tcp", "raw"):
                    problems.append("порт 2095: транспорт должен быть RAW/TCP")
                if stream.get("security") != "tls":
                    problems.append("порт 2095: требуется TLS")
        bad_flow = con.execute(
            "select count(*) from client_inbounds ci join inbounds i on i.id=ci.inbound_id "
            "where i.port in (2094,2095) and (ci.flow_override is null or ci.flow_override!='xtls-rprx-vision')"
        ).fetchone()[0]
        if bad_flow:
            problems.append(
                "порты 2094/2095: у %d клиентов нет flow xtls-rprx-vision" % bad_flow
            )

        bad_client_flow = con.execute(
            "select count(*) from clients c join client_inbounds ci on ci.client_id=c.id "
            "join inbounds i on i.id=ci.inbound_id where i.port in (2094,2095) "
            "and (c.flow is null or c.flow!='xtls-rprx-vision')"
        ).fetchone()[0]
        if bad_client_flow:
            problems.append(
                "порты 2094/2095: у %d клиентов пустой flow в clients" % bad_client_flow
            )

        row = con.execute(
            "select stream_settings from inbounds where port=2094"
        ).fetchone()
        if row:
            try:
                stream = json.loads(row["stream_settings"])
            except Exception:
                problems.append("порт 2094: битый json в stream_settings")
            else:
                rs = stream.get("realitySettings", {})
                if not rs.get("minClientVer"):
                    problems.append(
                        "порт 2094: нет minClientVer, mihomo не пройдёт reality"
                    )
                if TLS_NAME not in (rs.get("serverNames") or []):
                    problems.append(
                        "порт 2094: в serverNames нет %s, RU-релей этот SNI не пропустит"
                        % TLS_NAME
                    )

        orphans = con.execute(
            "select count(*) from client_inbounds ci left join clients c on c.id=ci.client_id where c.id is null"
        ).fetchone()[0]
        if orphans:
            problems.append("client_inbounds: %d висячих записей" % orphans)
    except Exception as e:
        problems.append("ошибка чтения x-ui.db: %s" % e)
    finally:
        con.close()
    if os.path.exists(RU_SECRET):
        try:
            with open(RU_SECRET, encoding="utf-8") as f:
                sec = json.load(f)
            names = (sec.get("reality") or {}).get("server_names") or []
            if not names:
                problems.append("ru_reality.json: пустой reality.server_names")
            elif names[0] != (sec.get("sni") or "vpn.yukino.my"):
                problems.append(
                    "ru_reality.json: первым server_names должен быть %s"
                    % (sec.get("sni") or "vpn.yukino.my")
                )
        except Exception as e:
            problems.append("ошибка чтения ru_reality.json: %s" % e)
    return problems


def report():
    problems = validate()
    if not problems:
        return "x-ui конфиг в порядке."
    return "x-ui конфиг: проблемы\n" + "\n".join("- " + p for p in problems)
