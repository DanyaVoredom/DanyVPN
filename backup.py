import glob
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

DEST = "/opt/DanyVPN/backups"
BACKUP_REMOTE = os.getenv("BACKUP_REMOTE", "").strip()
BACKUP_SSH_KEY = os.getenv("BACKUP_SSH_KEY", "").strip()
BACKUP_GPG_RECIPIENT = os.getenv("BACKUP_GPG_RECIPIENT", "").strip()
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
    "unit-danyvpn-backup": "/etc/systemd/system/danyvpn-backup.service",
    "unit-danyvpn-backup-timer": "/etc/systemd/system/danyvpn-backup.timer",
    "unit-danyvpn-subgen": "/etc/systemd/system/danyvpn-subgen.service",
    "unit-danyvpn-subgen-timer": "/etc/systemd/system/danyvpn-subgen.timer",
    "unit-web-env": "/etc/systemd/system/danyvpn-web.service.d/env.conf",
    "unit-shiroapi-guard": "/etc/systemd/system/shiroapi-guard.service",
    "unit-shiroapi-guard-timer": "/etc/systemd/system/shiroapi-guard.timer",
    "unit-shiroapi-guard-script": "/usr/local/sbin/shiroapi-guard",
    "monitor-alerts": "/opt/DanyVPN/data/monitor_alerts.json",
}
KEEP = 14

os.makedirs(DEST, exist_ok=True)
ts = time.strftime("%Y%m%d-%H%M%S")

failed = []
created = []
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
        created.append(dst)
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
        os.utime(dst, None)
        created.append(dst)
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

if BACKUP_REMOTE and created:
    archive = os.path.join(DEST, "offsite-%s.tar.gz" % ts)
    try:
        with tarfile.open(archive, "w:gz") as tar:
            for path in created:
                tar.add(path, arcname=os.path.basename(path))
        if BACKUP_GPG_RECIPIENT:
            encrypted = archive + ".gpg"
            r = subprocess.run(
                ["gpg", "--batch", "--yes", "--trust-model", "always",
                 "--recipient", BACKUP_GPG_RECIPIENT, "--output", encrypted,
                 "--encrypt", archive],
                capture_output=True,
            )
            if r.returncode:
                raise RuntimeError(r.stderr.decode(errors="replace")[:200])
            os.remove(archive)
            archive = encrypted
        host, remote_dir = BACKUP_REMOTE.split(":", 1)
        ssh_opts = ["-o", "BatchMode=yes"]
        if BACKUP_SSH_KEY:
            ssh_opts += ["-i", BACKUP_SSH_KEY]
        r = subprocess.run(
            ["scp", "-q"] + ssh_opts + [archive, "%s:%s/" % (host, remote_dir.rstrip("/"))],
            capture_output=True,
        )
        if r.returncode:
            raise RuntimeError(r.stderr.decode(errors="replace")[:200])
        remote_path = remote_dir.rstrip("/") + "/" + os.path.basename(archive)
        r = subprocess.run(
            ["ssh"] + ssh_opts + [host, "chmod 600 %s" % shlex.quote(remote_path)],
            capture_output=True,
        )
        if r.returncode:
            raise RuntimeError(r.stderr.decode(errors="replace")[:200])
        subprocess.run(
            ["ssh"] + ssh_opts + [
                host,
                "find %s -maxdepth 1 -name 'offsite-*' -type f -mtime +%d -delete"
                % (shlex.quote(remote_dir.rstrip("/")), KEEP),
            ],
            capture_output=True,
        )
        os.remove(archive)
    except Exception as e:
        failed.append("offsite: %s" % e)

for path in glob.glob(os.path.join(DEST, "offsite-*")):
    try:
        if os.path.getmtime(path) < time.time() - KEEP * 86400:
            os.remove(path)
    except OSError:
        pass

if failed:
    print("backup failed: " + "; ".join(failed), file=sys.stderr)
    raise SystemExit(1)
