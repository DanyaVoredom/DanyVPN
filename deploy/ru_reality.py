import json
import os
import sqlite3
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SECRETS = os.path.join(BASE, "ru_reality.json")
UNIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "danyvpn-ru-reality.service")
DB = "/etc/x-ui/x-ui.db"
REMOTE_DIR = "/opt/ru-reality"
REMOTE_CONF = REMOTE_DIR + "/config.json"
REMOTE_UNIT = "/etc/systemd/system/danyvpn-ru-reality.service"
XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
CADDY_DIR = "/var/lib/caddy/.local/share/caddy/certificates/acme-v02.api.letsencrypt.org-directory/vpn.yukino.my"
CERT_DIR = "/etc/sing-box/caddy"
CERT_FILES = ("vpn.yukino.my.crt", "vpn.yukino.my.key")
SSH_ARGS = [
    "ssh",
    "-i", "/root/.ssh/id_suicide",
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
    "root@10.10.10.1",
]


def remote(cmd, data=None):
    return subprocess.run(SSH_ARGS + [cmd], input=data, capture_output=True, text=True)


def stream_settings(sec):
    if sec.get("mode", "reality") == "ws":
        return {
            "network": "ws",
            "security": "tls",
            "tlsSettings": {
                "serverName": sec["sni"],
                "alpn": sec.get("alpn") or ["h2", "http/1.1"],
                "certificates": [{
                    "certificateFile": sec["certificate"],
                    "keyFile": sec["key"],
                }],
            },
            "wsSettings": {"path": sec.get("path") or "/"},
        }
    return {
        "network": "tcp",
        "security": "reality",
        "realitySettings": {
            "dest": sec["sni"] + ":443",
            "privateKey": sec["private_key"],
            "serverNames": sec["server_names"],
            "shortIds": [sec["short_id"], ""],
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


def build_config():
    with open(SECRETS, encoding="utf-8") as f:
        sec = json.load(f)
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    try:
        clients = [
            {"id": r[0], "email": r[1] or ""}
            for r in con.execute("select uuid, email from clients where enable=1 and uuid <> '' order by id")
        ]
    finally:
        con.close()
    base = {
        "listen": "0.0.0.0",
        "port": int(sec["port"]),
        "protocol": "vless",
        "settings": {"clients": clients, "decryption": "none"},
        "streamSettings": stream_settings(sec),
        "tag": "ru-entry",
    }
    inbounds = [base]
    for game in sec.get("games") or []:
        path = game.get("path")
        port = game.get("port")
        if not path or not port:
            continue
        proto = (game.get("protocol") or "vless").lower()
        if proto == "vmess":
            settings = {"clients": [{"id": c["id"], "email": c["email"]} for c in clients]}
        elif proto == "trojan":
            settings = {"clients": [{"password": c["id"], "email": c["email"]} for c in clients]}
        else:
            settings = {"clients": clients, "decryption": "none"}
            proto = "vless"
        stream = stream_settings(sec)
        stream["wsSettings"] = {"path": path}
        inbounds.append({
            "listen": "0.0.0.0",
            "port": int(port),
            "protocol": proto,
            "settings": settings,
            "streamSettings": stream,
            "tag": "ru-%s-%d" % (proto, int(port)),
        })
    xhttp = sec.get("xhttp") or {}
    if xhttp.get("port"):
        inbounds.append({
            "listen": "127.0.0.1",
            "port": int(xhttp["port"]),
            "protocol": "vless",
            "settings": {"clients": clients, "decryption": "none"},
            "streamSettings": {
                "network": "xhttp",
                "security": "none",
                "xhttpSettings": {"path": xhttp.get("path") or "/xh"},
            },
            "tag": "ru-xhttp-%d" % int(xhttp["port"]),
        })
    reality = sec.get("reality") or {}
    if reality.get("port") and reality.get("private_key"):
        flow = reality.get("flow") or "xtls-rprx-vision"
        inbounds.append({
            "listen": "0.0.0.0",
            "port": int(reality["port"]),
            "protocol": "vless",
            "settings": {
                "clients": [{"id": c["id"], "email": c["email"], "flow": flow}
                            for c in clients],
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
                },
            },
            "tag": "ru-reality-%d" % int(reality["port"]),
        })
    cfg = {
        "log": {"loglevel": "warning"},
        "inbounds": inbounds,
        "outbounds": [{"protocol": "freedom", "tag": "direct"}],
    }
    return json.dumps(cfg, indent=2, ensure_ascii=False) + "\n"


def main():
    if not os.path.exists(SECRETS):
        print("missing %s" % SECRETS)
        return 1
    with open(UNIT, encoding="utf-8") as f:
        unit = f.read()
    cert_changed = sync_certs()
    conf = build_config()
    cur_conf = remote("cat %s 2>/dev/null" % REMOTE_CONF).stdout
    cur_unit = remote("cat %s 2>/dev/null" % REMOTE_UNIT).stdout
    conf_changed = cur_conf != conf
    unit_changed = cur_unit != unit
    if conf_changed:
        new_conf = REMOTE_CONF + ".new"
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
    active = remote("systemctl is-active danyvpn-ru-reality").stdout.strip() == "active"
    if unit_changed:
        remote("systemctl daemon-reload")
    if not active:
        r = remote("systemctl enable --now danyvpn-ru-reality")
        if r.returncode:
            print("start failed: %s" % r.stderr.strip())
            return 1
    if (conf_changed or cert_changed) and active:
        r = remote("systemctl restart danyvpn-ru-reality")
        if r.returncode:
            print("restart failed: %s" % r.stderr.strip())
            return 1
    if cert_changed:
        r = remote("systemctl restart sing-box")
        if r.returncode:
            print("sing-box restart failed: %s" % r.stderr.strip())
            return 1
    print("config_changed=%s unit_changed=%s cert_changed=%s active=%s"
          % (conf_changed, unit_changed, cert_changed, active))
    return 0


if __name__ == "__main__":
    sys.exit(main())
