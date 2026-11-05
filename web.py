import base64
import os
import re
import sqlite3

from flask import Flask, Response, abort, request, send_file, send_from_directory

import clash
import happ
import links

BASE = os.path.dirname(os.path.abspath(__file__))
XUI_DB = "/etc/x-ui/x-ui.db"
SUB_DIR = "/var/www/xray-sub"
SUB_B64 = os.path.join(SUB_DIR, "sub")
GAME_B64 = os.path.join(SUB_DIR, "game")
INDEX = os.path.join(BASE, "templates", "index.html")
HITS_DB = os.getenv("HITS_DB", "/opt/DanyVPN/data/danyvpn.db")

app = Flask(__name__)


def _conn():
    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True)
    con.row_factory = sqlite3.Row
    return con


def _client_by_sub_id(con, sub_id):
    return con.execute("select uuid, flow from clients where sub_id=? limit 1", (sub_id,)).fetchone()


def _client_ip():
    fwd = request.headers.get("X-Forwarded-For")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.remote_addr or ""


def _record_hit(sub_id):
    try:
        con = sqlite3.connect(HITS_DB, timeout=5)
        con.execute(
            "insert into sub_hits (sub_id, user_agent, ip, created_at) values (?,?,?,strftime('%s','now'))",
            (sub_id, (request.headers.get("User-Agent") or "")[:200], _client_ip()[:64]),
        )
        con.commit()
        con.close()
    except Exception:
        pass


def _traffic_for_sub(con, sub_id):
    row = con.execute(
        "select c.email, c.total_gb, c.expiry_time from clients c where c.sub_id=? limit 1",
        (sub_id,),
    ).fetchone()
    if not row:
        return 0, 0, 0, 0
    email = row["email"]
    up = down = 0
    for t in con.execute("select up, down from client_traffics where email=?", (email,)):
        up += int(t["up"] or 0)
        down += int(t["down"] or 0)
    total = int(row["total_gb"] or 0)
    if total:
        total = total * 1024 ** 3
    expire = int(row["expiry_time"] or 0)
    if expire:
        expire = expire // 1000
    return up, down, total, expire


def _plain(body, sub_id=None, mimetype="text/plain", con=None):
    resp = Response(body, mimetype=mimetype)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Profile-Update-Interval"] = "1"
    up = down = total = expire = 0
    if sub_id:
        own = con is None
        if own:
            con = _conn()
        try:
            up, down, total, expire = _traffic_for_sub(con, sub_id)
        finally:
            if own:
                con.close()
    resp.headers["Subscription-Userinfo"] = (
        "upload=%d; download=%d; total=%d; expire=%d" % (up, down, total, expire)
    )
    return resp


def _b64(text, sub_id=None, con=None):
    return _plain(base64.b64encode(text.encode("utf-8")).decode("ascii"),
                  sub_id=sub_id, con=con)


def _wants_clash():
    if request.args.get("format") == "clash":
        return True
    ua = (request.headers.get("User-Agent") or "").lower()
    return any(name in ua for name in ("clash", "mihomo", "stash", "flclash"))


def _wants_happ():
    if request.args.get("format") == "json":
        return True
    ua = request.headers.get("User-Agent") or ""
    return re.search(r"(?i)\bhapp\b", ua) is not None


def _own(con, row, sub_id):
    return links.own_links(
        links.read_inbounds(con),
        links.load_enc(),
        row["uuid"],
        flow=row["flow"] or "",
        allow=links.ports_for_sub_id(con, sub_id),
    )


def _clash_response(con, row, sub_id):
    text = clash.subscription(_own(con, row, sub_id))
    if not text:
        abort(404)
    return _plain(text, sub_id=sub_id, mimetype="text/yaml", con=con)


def _happ_response(con, row, sub_id):
    text = happ.subscription(_own(con, row, sub_id))
    if not text:
        abort(404)
    return _plain(text, sub_id=sub_id, mimetype="application/json", con=con)


@app.route("/")
def index():
    return send_file(INDEX)


@app.route("/healthz")
def healthz():
    return Response("ok", mimetype="text/plain")


@app.route("/s/<sub_id>")
@app.route("/s/<sub_id>/sub")
def personal(sub_id):
    con = _conn()
    try:
        row = _client_by_sub_id(con, sub_id)
        if not row:
            abort(404)
        if _wants_clash():
            resp = _clash_response(con, row, sub_id)
            _record_hit(sub_id)
            return resp
        if _wants_happ():
            resp = _happ_response(con, row, sub_id)
            _record_hit(sub_id)
            return resp
        body = _own(con, row, sub_id)
        if not body:
            body = links.order(links.build_links(
                links.read_inbounds(con), links.load_enc(), row["uuid"],
                flow=row["flow"] or "", allow=links.ports_for_sub_id(con, sub_id)))
    finally:
        con.close()
    _record_hit(sub_id)
    return _b64("\n".join(body) + "\n", sub_id=sub_id, con=con)


@app.route("/s/<sub_id>/clash")
@app.route("/s/<sub_id>/mihomo")
def clash_sub(sub_id):
    con = _conn()
    try:
        row = _client_by_sub_id(con, sub_id)
        if not row:
            abort(404)
        resp = _clash_response(con, row, sub_id)
        _record_hit(sub_id)
        return resp
    finally:
        con.close()


@app.route("/s/<sub_id>/json")
@app.route("/s/<sub_id>/happ")
def happ_sub(sub_id):
    con = _conn()
    try:
        row = _client_by_sub_id(con, sub_id)
        if not row:
            abort(404)
        resp = _happ_response(con, row, sub_id)
        _record_hit(sub_id)
        return resp
    finally:
        con.close()


@app.route("/sub")
def public_sub():
    full = SUB_B64
    if not os.path.exists(full):
        return Response("", mimetype="text/plain")
    with open(full, "rb") as f:
        return Response(f.read(), mimetype="text/plain")


@app.route("/game")
def public_game():
    full = GAME_B64
    if not os.path.exists(full):
        return Response("", mimetype="text/plain")
    with open(full, "rb") as f:
        return Response(f.read(), mimetype="text/plain")


@app.route("/<path:name>")
def static_files(name):
    if name not in {"sub.png", "mtg.png"}:
        return Response("not found", status=404, mimetype="text/plain")
    full = os.path.join(SUB_DIR, name)
    if not os.path.exists(full):
        return Response("not found", status=404, mimetype="text/plain")
    return send_from_directory(SUB_DIR, name)



@app.route('/reality')
@app.route('/sub/reality')
@app.route('/reality/<sub_id>')
@app.route('/s/<sub_id>/reality')
def reality_only(sub_id='4gfkqaj6pzzinzyh'):
    con = _conn()
    try:
        row = _client_by_sub_id(con, sub_id)
        if not row:
            row = con.execute("select uuid, flow from clients where email='herat' limit 1").fetchone()
        if not row:
            abort(404)
        inbounds = links.read_inbounds(con)
    finally:
        con.close()
    if 2094 not in inbounds:
        abort(404)
    _record_hit(sub_id)
    reality_link = links._vless_reality_at(
        links.ORIGIN_HOST, 2094, row['uuid'], inbounds[2094]['stream'],
        flow=row['flow'] or links.REALITY_FLOW, label=links.LABELS.get(2094))
    if request.args.get('raw') == '1':
        return _plain(reality_link + chr(10), sub_id=sub_id)
    return _b64(reality_link + chr(10), sub_id=sub_id)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=2087)