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
    dst = os.path.join(DEST, "%s-%s.json" % (name, ts))
    shutil.copy2(src, dst)
    os.chmod(dst, 0o600)

for pattern in ("*.db", "*.json"):
    files = sorted(glob.glob(os.path.join(DEST, pattern)), key=os.path.getmtime, reverse=True)
    for f in files[KEEP:]:
        os.remove(f)