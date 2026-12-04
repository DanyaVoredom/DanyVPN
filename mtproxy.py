import json
import os
import secrets
import subprocess
import threading

USERS_FILE = "/opt/mtprotoproxy/danyvpn_users.json"
SERVICE = "mtprotoproxy.service"
_lock = threading.Lock()


def _load():
    if not os.path.exists(USERS_FILE):
        return {}
    with open(USERS_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except ValueError:
            return {}


def _save(data):
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, USERS_FILE)


def _reload():
    try:
        subprocess.run(["systemctl", "reload", SERVICE], capture_output=True, timeout=15)
    except Exception:
        pass


def secret_for(tg_id):
    key = str(int(tg_id))
    with _lock:
        data = _load()
        secret = data.get(key)
        if secret:
            return secret
        secret = secrets.token_hex(16)
        data[key] = secret
        _save(data)
        _reload()
        return secret


def link(server, port, tg_id, domain=""):
    secret = secret_for(tg_id)
    if domain:
        full = "ee" + secret + domain.encode().hex()
    else:
        full = secret
    return "https://t.me/proxy?server=%s&port=%s&secret=%s" % (server, port, full)