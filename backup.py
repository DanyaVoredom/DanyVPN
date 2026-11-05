import glob
import os
import re
import shutil
import sqlite3
import sys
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
    "unit-danyvpn-autoreload": "/etc/systemd/system/danyvpn-autoreload.service",
    "unit-danyvpn-autoreload-timer": "/etc/systemd/system/danyvpn-autoreload.timer",
    "unit-danyvpn-rureality": "/etc/systemd/system/danyvpn-rureality.service",
    "unit-danyvpn-rureality-timer": "/etc/systemd/system/danyvpn-rureality.timer",
    "unit-danyvpn-tgrelay": "/etc/systemd/system/danyvpn-tgrelay.service",
    "unit-web-env": "/etc/systemd/system/danyvpn-web.service.d/env.conf",
}
KEEP = 14

os.makedirs(DEST, exist_ok=True)
ts = time.strftime("%Y%m%d-%H%M%S")

failed = []
for name, src in SQLITE_SOURCES.items():
    if not os.path.exists(src):
        continue
    dst = os.path.join(DEST, "%s-%s.db" % (name, ts))
    con = b = None
    try:
        con = sqlite3.connect(src)
        b = sqlite3.connect(dst)
        with b:
            con.backup(b)
        os.chmod(dst, 0o600)
    except Exception as e:
        failed.append("%s: %s" % (name, e))
        if os.path.exists(dst):
            try:
                os.remove(dst)
            except OSError:
                pass
    finally:
        if b:
            b.close()
        if con:
            con.close()

for name, src in FILE_SOURCES.items():
    if not os.path.exists(src):
        continue
    dst = os.path.join(DEST, "%s-%s%s" % (name, ts, os.path.splitext(src)[1]))
    try:
        shutil.copy2(src, dst)
        os.chmod(dst, 0o600)
    except Exception as e:
        failed.append("%s: %s" % (name, e))
        if os.path.exists(dst):
            try:
                os.remove(dst)
            except OSError:
                pass

for name in list(SQLITE_SOURCES) + list(FILE_SOURCES):
    prefix = os.path.join(DEST, name + "-")
    files = []
    for path in glob.glob(prefix + "*"):
        if re.match(r"^\d{8}-\d{6}", os.path.basename(path)[len(name) + 1:]):
            files.append(path)
    files.sort(key=os.path.getmtime, reverse=True)
    for f in files[KEEP:]:
        os.remove(f)

if failed:
    print("backup failed: " + "; ".join(failed), file=sys.stderr)
    raise SystemExit(1)
