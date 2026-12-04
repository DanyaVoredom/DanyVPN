import logging
import secrets
import sqlite3
import subprocess
import threading
import time
import uuid

import access

XUI_DB = "/etc/x-ui/x-ui.db"
REALITY_FLOW = "xtls-rprx-vision"
FLOW_PORTS = (2094, 2095)
PUBLIC_PORTS = (2088, 2094, 2095)
logger = logging.getLogger("danyvpn.subs")
_client_lock = threading.Lock()
_restart_lock = threading.Lock()
_restart_exec_lock = threading.Lock()
_restart_event = threading.Event()
_restart_thread = None


def _token(n=16):
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def _email_for(tg_id):
    return "tg%s" % tg_id


def _find_client(con, tg_id):
    row = con.execute(
        "select id, sub_id, uuid, email from clients where tg_id=? or email=? limit 1",
        (int(tg_id), _email_for(tg_id)),
    ).fetchone()
    return row


def _public_inbounds(con):
    return list(
        con.execute(
            "select id, port from inbounds where enable=1 and port in (%s)"
            % ",".join(str(p) for p in PUBLIC_PORTS)
        )
    )


def _sync_inbounds(con, client_id, inbounds=None):
    now = int(time.time() * 1000)
    added = 0
    if inbounds is None:
        inbounds = _public_inbounds(con)
    for iid, port in inbounds:
        fo = REALITY_FLOW if port in FLOW_PORTS else ""
        cur = con.execute(
            "insert or ignore into client_inbounds (client_id, inbound_id, flow_override, created_at) values (?,?,?,?)",
            (client_id, iid, fo, now),
        )
        added += cur.rowcount
        if port in FLOW_PORTS:
            con.execute(
                "update client_inbounds set flow_override=? where client_id=? and inbound_id=? and (flow_override is null or flow_override<>?)",
                (REALITY_FLOW, client_id, iid, REALITY_FLOW),
            )
    return added


def sync_all_inbounds():
    con = sqlite3.connect(XUI_DB, timeout=10)
    try:
        inbounds = _public_inbounds(con)
        added = 0
        for row in con.execute("select id from clients where enable=1"):
            added += _sync_inbounds(con, row[0], inbounds)
        con.execute(
            "update clients set flow=? where id in (select client_id from client_inbounds ci join inbounds i on i.id=ci.inbound_id where i.port in (?,?)) and (flow is null or flow<>?)",
            (REALITY_FLOW, *FLOW_PORTS, REALITY_FLOW),
        )
        con.commit()
        return added
    finally:
        con.close()


def _insert_client(con, tg_id):
    email = _email_for(tg_id)
    sub_id = _token()
    new_uuid = str(uuid.uuid4())
    now = int(time.time() * 1000)
    cur = con.execute(
        """insert into clients (email, sub_id, uuid, password, auth, flow, security, limit_ip, total_gb, expiry_time, enable, tg_id, group_name, comment, reset, created_at, updated_at)
           values (?,?,?,?,'',?,'auto',0,0,0,1,?,'','',0,?,?)""",
        (email, sub_id, new_uuid, new_uuid, REALITY_FLOW, int(tg_id), now, now),
    )
    client_id = cur.lastrowid
    _sync_inbounds(con, client_id)
    return client_id, sub_id, new_uuid


def _restart_xui():
    with _restart_exec_lock:
        try:
            r = subprocess.run(
                ["systemctl", "restart", "x-ui.service"],
                capture_output=True,
                timeout=30,
            )
            if r.returncode:
                logger.warning(
                    "x-ui restart failed: %s", r.stderr.decode(errors="replace")[:200]
                )
        except Exception as e:
            logger.warning("x-ui restart: %s", e)


def _restart_worker():
    while True:
        _restart_event.wait()
        _restart_event.clear()
        time.sleep(2)
        if _restart_event.is_set():
            continue
        _restart_xui()


def _schedule_xui_restart():
    global _restart_thread
    with _restart_lock:
        if _restart_thread is None or not _restart_thread.is_alive():
            _restart_thread = threading.Thread(target=_restart_worker, daemon=True)
            _restart_thread.start()
    _restart_event.set()


def ensure_sub_id(tg_id, bypass_access=False):
    try:
        if not tg_id or int(tg_id) <= 0:
            return "", False
    except (TypeError, ValueError):
        return "", False
    if not bypass_access and not access.tg_allowed(tg_id):
        return "", False
    created = False
    with _client_lock:
        con = sqlite3.connect(XUI_DB, timeout=10)
        try:
            con.row_factory = sqlite3.Row
            row = _find_client(con, tg_id)
            if row and row["sub_id"]:
                return row["sub_id"], False
            if row and not row["sub_id"]:
                sub_id = _token()
                con.execute(
                    "update clients set sub_id=? where id=?", (sub_id, row["id"])
                )
                con.commit()
                return sub_id, True
            _, sub_id, _ = _insert_client(con, tg_id)
            con.commit()
            created = True
        finally:
            con.close()
    if created:
        _schedule_xui_restart()
    return sub_id, True
