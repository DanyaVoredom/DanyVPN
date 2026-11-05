import glob
import os
import shutil
import sqlite3
import time

DEST = "/opt/DanyVPN/backups"
SQLITE_SOURCES = {
    "danyvpn": "/opt/DanyVPN/data/danyvpn.db",
    "xui": "/etc/x-ui/x-ui.db",
}
FILE_SOURCES = {
    "mtproxy-users": "/opt/mtprotoproxy/danyvpn_users.json",
    "vlessenc": "/opt/DanyVPN/vlessenc.json",
    "ru-hy2": "/opt/DanyVPN/ru_hy2.json",
    "ru-reality": "/opt/DanyVPN/ru_reality.json",
    "env": "/opt/DanyVPN/.env",
    "caddyfile": "/etc/caddy/Caddyfile",
    "unit-danyvpn": "/etc/systemd/system/danyvpn.service",
    "unit-danyvpn-web": "/etc/systemd/system/danyvpn-web.service",
    "unit-danyvpn-tunnel": "/etc/systemd/system/danyvpn-tunnel.service",
    "unit-danyvpn-autoreload": "/etc/systemd/system/danyvpn-autoreload.service",
    "unit-danyvpn-autoreload-timer": "/etc/systemd/system/danyvpn-autoreload.timer",
    "unit-web-env": "/etc/systemd/system/danyvpn-web.service.d/env.conf",
}
KEEP = 14

os.makedirs(DEST, exist_ok=True)
ts = time.strftime("%Y%m%d-%H%M%S")

for name, src in SQLITE_SOURCES.items():
    if not os.path.exists(src):
        continue
    dst = os.path.join(DEST, "%s-%s.db" % (name, ts))
    con = sqlite3.connect(src)
    b = sqlite3.connect(dst)
    with b:
        con.backup(b)
    b.close()
    con.close()
    os.chmod(dst, 0o600)

for name, src in FILE_SOURCES.items():
    if not os.path.exists(src):
        continue
    dst = os.path.join(DEST, "%s-%s%s" % (name, ts, os.path.splitext(src)[1]))
    shutil.copy2(src, dst)
    os.chmod(dst, 0o600)

for name in list(SQLITE_SOURCES) + list(FILE_SOURCES):
    files = sorted(
        glob.glob(os.path.join(DEST, name + "-*")), key=os.path.getmtime, reverse=True
    )
    for f in files[KEEP:]:
        os.remove(f)
