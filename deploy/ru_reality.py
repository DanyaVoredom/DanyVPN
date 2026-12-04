import json
import os
import sqlite3
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import links

SECRETS = os.path.join(BASE, "ru_reality.json")
UNIT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "danyvpn-ru-reality.service"
)
DB = "/etc/x-ui/x-ui.db"
REMOTE_DIR = "/opt/ru-reality"
REMOTE_CONF = REMOTE_DIR + "/config.json"
REMOTE_UNIT = "/etc/systemd/system/danyvpn-ru-reality.service"
XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
CADDY_DIR = "/var/lib/caddy/.local/share/caddy/certificates/acme-v02.api.letsencrypt.org-directory/vpn.yukino.my"
CERT_DIR = "/etc/sing-box/caddy"
CERT_FILES = ("vpn.yukino.my.crt", "vpn.yukino.my.key")
DE_CERT = (
    "/var/lib/caddy/.local/share/caddy/certificates/"
    "acme-v02.api.letsencrypt.org-directory/game.37.114.46.113.sslip.io/"
    "game.37.114.46.113.sslip.io.crt"
)
DE_CERT_STAMP = os.path.join(BASE, "data", "de_cert_mtime")
RELAY_SCRIPT = os.path.join(BASE, "deploy", "danyvpn-tgrelay.sh")
RELAY_UNIT = os.path.join(BASE, "deploy", "danyvpn-tgrelay.service")
RELAY_REMOTE_SCRIPT = "/usr/local/bin/danyvpn-tgrelay"
RELAY_REMOTE_UNIT = "/etc/systemd/system/danyvpn-tgrelay.service"
RELAY_SERVICE = "danyvpn-tgrelay"
DE_FLOW_RELAY_UNIT = os.path.join(
    BASE, "deploy", "ru-relay", "dany-ru-de-tcp-4445.service"
)
DE_FLOW_RELAY_REMOTE_UNIT = "/etc/systemd/system/dany-ru-de-tcp-4445.service"
DE_FLOW_RELAY_SERVICE = "dany-ru-de-tcp-4445"
KNOWN_HOSTS = os.path.join(BASE, "deploy", "ru_known_hosts")
SSH_ARGS = [
    "ssh",
    "-i",
    "/root/.ssh/id_suicide",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "UserKnownHostsFile=" + KNOWN_HOSTS,
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=10",
    "root@10.10.10.1",
]


def remote(cmd, data=None):
    return subprocess.run(SSH_ARGS + [cmd], input=data, capture_output=True, text=True)


def stream_settings(sec):
    if sec.get("mode", "reality") == "ws":
        return {
            "network": "ws",
            "security": "tls",
            "sockopt": {
                "tcpNoDelay": True,
                "tcpKeepAliveInterval": 30,
                "tcpFastOpen": True,
            },
            "tlsSettings": {
                "serverName": sec["sni"],
                "alpn": sec.get("alpn") or ["h2", "http/1.1"],
                "certificates": [
                    {
                        "certificateFile": sec["certificate"],
                        "keyFile": sec["key"],
                    }
                ],
            },
            "wsSettings": {"path": sec.get("path") or "/"},
        }
    return {
        "network": "tcp",
        "security": "reality",
        "sockopt": {
            "tcpNoDelay": True,
            "tcpKeepAliveInterval": 30,
            "tcpFastOpen": True,
        },
        "realitySettings": {
            "dest": sec["sni"] + ":443",
            "privateKey": sec["private_key"],
            "serverNames": sec["server_names"],
            "shortIds": [sec["short_id"], ""],
            "minClientVer": "0.0.0",
            "show": False,
            "xver": 0,
        },
    }


def sync_certs():
    parts = ["a=0"]
    for name in CERT_FILES:
        src = "%s/%s" % (CADDY_DIR, name)
        dst = "%s/%s" % (CERT_DIR, name)
        parts.append(
            "if [ -f %s ] && ! cmp -s %s %s; then cp %s %s; chmod 600 %s; a=1; fi"
            % (src, src, dst, src, dst, dst)
        )
    r = remote("; ".join(parts) + "; echo $a")
    return r.stdout.strip().endswith("1")


def sync_de_cert():
    try:
        mtime = int(os.stat(DE_CERT).st_mtime)
    except OSError as e:
        print("DE certificate stat failed: %s" % e)
        return False
    try:
        with open(DE_CERT_STAMP, encoding="utf-8") as f:
            old = f.read().strip()
    except OSError:
        old = ""
    if old == str(mtime):
        return False
    r = subprocess.run(
        ["systemctl", "restart", "x-ui"], capture_output=True, text=True, timeout=60
    )
    if r.returncode:
        print("x-ui restart failed: %s" % r.stderr.strip())
        return None
    os.makedirs(os.path.dirname(DE_CERT_STAMP), exist_ok=True)
    with open(DE_CERT_STAMP + ".tmp", "w", encoding="utf-8") as f:
        f.write(str(mtime) + "\n")
    os.replace(DE_CERT_STAMP + ".tmp", DE_CERT_STAMP)
    return True


def sync_relay():
    with open(RELAY_SCRIPT, encoding="utf-8") as f:
        script = f.read()
    with open(RELAY_UNIT, encoding="utf-8") as f:
        unit = f.read()
    cur_script = remote("cat %s 2>/dev/null" % RELAY_REMOTE_SCRIPT).stdout
    cur_unit = remote("cat %s 2>/dev/null" % RELAY_REMOTE_UNIT).stdout
    script_changed = cur_script != script
    unit_changed = cur_unit != unit
    if script_changed:
        r = remote(
            "cat > %s && chmod 755 %s" % (RELAY_REMOTE_SCRIPT, RELAY_REMOTE_SCRIPT),
            script,
        )
        if r.returncode:
            print("write relay script failed: %s" % r.stderr.strip())
            return None
    if unit_changed:
        r = remote("cat > %s" % RELAY_REMOTE_UNIT, unit)
        if r.returncode:
            print("write relay unit failed: %s" % r.stderr.strip())
            return None
        remote("systemctl daemon-reload")
    active = remote("systemctl is-active %s" % RELAY_SERVICE).stdout.strip() == "active"
    if not active:
        r = remote("systemctl enable --now %s" % RELAY_SERVICE)
        if r.returncode:
            print("relay start failed: %s" % r.stderr.strip())
            return None
    if (script_changed or unit_changed) and active:
        r = remote("systemctl restart %s" % RELAY_SERVICE)
        if r.returncode:
            print("relay restart failed: %s" % r.stderr.strip())
            return None
    return script_changed, unit_changed, active


def sync_de_flow_relay():
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    try:
        row = con.execute(
            "select protocol, stream_settings from inbounds where port=2095 and enable=1"
        ).fetchone()
    finally:
        con.close()
    if not row:
        return False, False
    try:
        stream = json.loads(row[1] or "{}")
    except Exception:
        print("DE port 2095 has invalid stream_settings")
        return None
    if (
        row[0] != "vless"
        or (stream.get("network") or "") not in ("tcp", "raw")
        or stream.get("security") != "tls"
    ):
        print("DE port 2095 must be VLESS Flow over TLS and TCP")
        return None
    with open(DE_FLOW_RELAY_UNIT, encoding="utf-8") as f:
        unit = f.read()
    current = remote("cat %s 2>/dev/null" % DE_FLOW_RELAY_REMOTE_UNIT).stdout
    changed = current != unit
    if changed:
        r = remote("cat > %s" % DE_FLOW_RELAY_REMOTE_UNIT, unit)
        if r.returncode:
            print("write DE VLESS Flow relay unit failed: %s" % r.stderr.strip())
            return None
        r = remote("systemctl daemon-reload")
        if r.returncode:
            print("reload DE VLESS Flow relay unit failed: %s" % r.stderr.strip())
            return None
    active = (
        remote("systemctl is-active %s" % DE_FLOW_RELAY_SERVICE).stdout.strip()
        == "active"
    )
    if not active:
        r = remote("systemctl enable --now %s" % DE_FLOW_RELAY_SERVICE)
        if r.returncode:
            print("start DE VLESS Flow relay failed: %s" % r.stderr.strip())
            return None
    elif changed:
        r = remote("systemctl restart %s" % DE_FLOW_RELAY_SERVICE)
        if r.returncode:
            print("restart DE VLESS Flow relay failed: %s" % r.stderr.strip())
            return None
    return changed, active


def build_config():
    with open(SECRETS, encoding="utf-8") as f:
        sec = json.load(f)
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    try:
        clients = [
            {"id": r[0], "email": r[1] or ""}
            for r in con.execute(
                "select uuid, email from clients where enable=1 and uuid <> '' order by id"
            )
        ]
    finally:
        con.close()
    base = {
        "listen": "127.0.0.1",
        "port": int(sec["port"]),
        "protocol": "vless",
        "settings": {"clients": clients, "decryption": "none"},
        "streamSettings": stream_settings(sec),
        "tag": "ru-entry",
    }
    inbounds = [base]
    for game in sec.get("games") or []:
        port = game.get("port")
        if not port:
            continue
        proto = (game.get("protocol") or "vless").lower()
        if proto in ("vless_flow", "flow"):
            flow = game.get("flow") or links.REALITY_FLOW
            seed = game.get("testseed") or links.TESTSEED
            settings = {
                "clients": [dict(c, flow=flow, testseed=seed) for c in clients],
                "decryption": "none",
            }
            stream = stream_settings(sec)
            stream["network"] = "tcp"
            stream["security"] = "tls"
            stream.pop("wsSettings", None)
            proto = "vless"
            listen = "0.0.0.0"
        else:
            settings = {"clients": clients, "decryption": "none"}
            stream = stream_settings(sec)
            proto = "vless"
            listen = "127.0.0.1"
        inbounds.append(
            {
                "listen": listen,
                "port": int(port),
                "protocol": proto,
                "settings": settings,
                "streamSettings": stream,
                "tag": "ru-%s-%d" % (proto, int(port)),
            }
        )
    reality = sec.get("reality") or {}
    if reality.get("port") and reality.get("private_key"):
        flow = reality.get("flow") or "xtls-rprx-vision"
        inbounds.append(
            {
                "listen": "0.0.0.0",
                "port": int(reality["port"]),
                "protocol": "vless",
                "settings": {
                    "clients": [
                        {"id": c["id"], "email": c["email"], "flow": flow}
                        for c in clients
                    ],
                    "decryption": "none",
                },
                "streamSettings": {
                    "network": "tcp",
                    "security": "reality",
                    "realitySettings": {
                        "show": False,
                        "dest": reality.get("dest") or "ya.ru:443",
                        "xver": 0,
                        "serverNames": reality.get("server_names") or ["ya.ru"],
                        "privateKey": reality["private_key"],
                        "shortIds": [reality.get("short_id") or "", ""],
                        "minClientVer": "0.0.0",
                    },
                },
                "tag": "ru-reality-%d" % int(reality["port"]),
            }
        )
    cfg = {
        "log": {"loglevel": "warning"},
        "inbounds": inbounds,
        "outbounds": [{"protocol": "freedom", "tag": "direct"}],
    }
    return json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"


def secret_problems():
    with open(SECRETS, encoding="utf-8") as f:
        sec = json.load(f)
    names = (sec.get("reality") or {}).get("server_names") or []
    if not names:
        return ["пустой reality.server_names"]
    main = sec.get("sni") or "vpn.yukino.my"
    if names[0] != main:
        return ["первым server_names должен быть %s" % main]
    return []


def main():
    if not os.path.exists(SECRETS):
        print("missing %s" % SECRETS)
        return 1
    problems = secret_problems()
    if problems:
        print("ru_reality.json: %s" % "; ".join(problems))
        return 1
    with open(UNIT, encoding="utf-8") as f:
        unit = f.read()
    cert_changed = sync_certs()
    de_cert_changed = sync_de_cert()
    if de_cert_changed is None:
        return 1
    conf = build_config()
    cur_conf = remote("cat %s 2>/dev/null" % REMOTE_CONF).stdout
    cur_unit = remote("cat %s 2>/dev/null" % REMOTE_UNIT).stdout
    conf_changed = cur_conf != conf
    unit_changed = cur_unit != unit
    if conf_changed:
        new_conf = REMOTE_DIR + "/config.new.json"
        r = remote("mkdir -p %s && cat > %s" % (REMOTE_DIR, new_conf), conf)
        if r.returncode:
            print("write config failed: %s" % r.stderr.strip())
            return 1
        r = remote("%s -test -config %s" % (XRAY, new_conf))
        if r.returncode:
            print("config test failed: %s" % r.stderr.strip())
            return 1
        r = remote("mv %s %s" % (new_conf, REMOTE_CONF))
        if r.returncode:
            print("replace config failed: %s" % r.stderr.strip())
            return 1
    if unit_changed:
        r = remote("cat > %s" % REMOTE_UNIT, unit)
        if r.returncode:
            print("write unit failed: %s" % r.stderr.strip())
            return 1
    relay = sync_relay()
    if relay is None:
        return 1
    relay_script_changed, relay_unit_changed, relay_active = relay
    de_flow_relay = sync_de_flow_relay()
    if de_flow_relay is None:
        return 1
    de_flow_relay_changed, de_flow_relay_active = de_flow_relay
    active = remote("systemctl is-active danyvpn-ru-reality").stdout.strip() == "active"
    if unit_changed:
        remote("systemctl daemon-reload")
    if not active:
        r = remote("systemctl enable --now danyvpn-ru-reality")
        if r.returncode:
            print("start failed: %s" % r.stderr.strip())
            return 1
    if (conf_changed or cert_changed or unit_changed) and active:
        r = remote("systemctl restart danyvpn-ru-reality")
        if r.returncode:
            print("restart failed: %s" % r.stderr.strip())
            return 1
    if cert_changed:
        r = remote("systemctl restart sing-box")
        if r.returncode:
            print("sing-box restart failed: %s" % r.stderr.strip())
            return 1
    print(
        "config_changed=%s unit_changed=%s cert_changed=%s de_cert_changed=%s "
        "relay_script=%s relay_unit=%s relay_active=%s "
        "de_flow_relay_changed=%s de_flow_relay_active=%s active=%s"
        % (
            conf_changed,
            unit_changed,
            cert_changed,
            de_cert_changed,
            relay_script_changed,
            relay_unit_changed,
            relay_active,
            de_flow_relay_changed,
            de_flow_relay_active,
            active,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
