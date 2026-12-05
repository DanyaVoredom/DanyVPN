import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import closing
from pathlib import Path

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
    "unit-danyvpn-qos": "/etc/systemd/system/danyvpn-qos.service",
    "unit-danyvpn-qos-refresh": "/etc/systemd/system/danyvpn-qos-refresh.service",
    "unit-danyvpn-qos-timer": "/etc/systemd/system/danyvpn-qos.timer",
    "unit-danyvpn-cpulimit": "/etc/systemd/system/danyvpn-cpulimit.service",
    "unit-danyvpn-cpulimit-timer": "/etc/systemd/system/danyvpn-cpulimit.timer",
    "unit-ru-deadman": "/etc/systemd/system/ru-deadman.service",
    "unit-ru-deadman-timer": "/etc/systemd/system/ru-deadman.timer",
    "unit-danyvpn-restore-test": "/etc/systemd/system/danyvpn-restore-test.service",
    "unit-danyvpn-restore-test-timer": "/etc/systemd/system/danyvpn-restore-test.timer",
    "unit-danyvpn-bg-slice": "/etc/systemd/system/danyvpn-bg.slice",
    "unit-qoder-bg-slice": "/etc/systemd/system/qoder-bg.slice",
    "unit-gre-tunnel": "/etc/systemd/system/gre-tunnel.service",
    "iptables-rules": "/etc/iptables/rules.v4",
    "sysctl-buffers": "/etc/sysctl.d/99-z-danyvpn-buffers.conf",
    "sysctl-net-tuning": "/etc/sysctl.d/99-net-tuning.conf",
    "script-danyvpn-qos": "/usr/local/bin/danyvpn-qos",
    "script-danyvpn-cpulimit": "/usr/local/bin/danyvpn-cpulimit",
    "script-ru-deadman": "/usr/local/bin/ru-deadman",
    "script-danyvpn-restore-test": "/usr/local/bin/danyvpn-restore-test",
    "unit-web-env": "/etc/systemd/system/danyvpn-web.service.d/env.conf",
    "unit-shiroapi-guard": "/etc/systemd/system/shiroapi-guard.service",
    "unit-shiroapi-guard-timer": "/etc/systemd/system/shiroapi-guard.timer",
    "unit-shiroapi-guard-script": "/usr/local/sbin/shiroapi-guard",
    "monitor-alerts": "/opt/DanyVPN/data/monitor_alerts.json",
}
KEEP = 14


def _sqlite_copy(src, dst):
    deadline = time.monotonic() + 30

    def progress(*_):
        if time.monotonic() >= deadline:
            raise TimeoutError("sqlite backup timed out")

    with closing(sqlite3.connect(Path(src).as_uri() + "?mode=ro", uri=True)) as db:
        with closing(sqlite3.connect(dst)) as snapshot:
            db.backup(snapshot, pages=128, progress=progress)


def _checked(args, action, timeout):
    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("%s timed out" % action) from exc
    if result.returncode:
        raise RuntimeError(
            "%s failed: %s" % (action, result.stderr.decode(errors="replace")[:200])
        )


def _offsite(ts, files, stage):
    host, remote_dir = BACKUP_REMOTE.split(":", 1)
    remote_dir = remote_dir.rstrip("/") or "/"
    archive = stage / ("offsite-%s.tar.gz" % ts)
    with tarfile.open(archive, "w:gz") as tar:
        for path in files:
            tar.add(path, arcname=path.name)
    if BACKUP_GPG_RECIPIENT:
        encrypted = archive.with_suffix(".gz.gpg")
        _checked(
            [
                "gpg",
                "--batch",
                "--yes",
                "--trust-model",
                "always",
                "--recipient",
                BACKUP_GPG_RECIPIENT,
                "--output",
                str(encrypted),
                "--encrypt",
                str(archive),
            ],
            "gpg",
            60,
        )
        archive.unlink()
        archive = encrypted
    archive.chmod(0o600)
    ssh_opts = [
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=10",
        "-o",
        "ServerAliveCountMax=2",
    ]
    if BACKUP_SSH_KEY:
        ssh_opts += ["-i", BACKUP_SSH_KEY]
    remote_path = "%s/%s" % (remote_dir.rstrip("/"), archive.name)
    pending = "%s/.%s.%s" % (remote_dir.rstrip("/"), archive.name, stage.name)
    try:
        _checked(
            ["scp", "-q", *ssh_opts, "--", str(archive), "%s:%s" % (host, pending)],
            "scp",
            90,
        )
        _checked(
            [
                "ssh",
                *ssh_opts,
                "--",
                host,
                "chmod 600 %s && mv -f -- %s %s"
                % (
                    shlex.quote(pending),
                    shlex.quote(pending),
                    shlex.quote(remote_path),
                ),
            ],
            "publish",
            30,
        )
    except (OSError, RuntimeError):
        try:
            _checked(
                ["ssh", *ssh_opts, "--", host, "rm -f -- " + shlex.quote(pending)],
                "cleanup",
                15,
            )
        except (OSError, RuntimeError):
            pass
        raise
    _checked(
        [
            "ssh",
            *ssh_opts,
            "--",
            host,
            "find %s -maxdepth 1 -name 'offsite-*' -type f -mtime +%d -delete"
            % (shlex.quote(remote_dir), KEEP),
        ],
        "remote retention",
        30,
    )


def _prune(dest):
    for name in list(SQLITE_SOURCES) + list(FILE_SOURCES):
        files = [
            p
            for p in dest.glob(name + "-*")
            if re.match(r"^\d{8}-\d{6}", p.name[len(name) + 1 :])
        ]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for path in files[KEEP:]:
            path.unlink()
    for path in dest.glob("offsite-*"):
        if path.is_file() and path.stat().st_mtime < time.time() - KEEP * 86400:
            path.unlink()


def main():
    dest = Path(DEST)
    ts = time.strftime("%Y%m%d-%H%M%S")
    try:
        dest.mkdir(mode=0o700, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".backup-", dir=dest) as directory:
            stage = Path(directory)
            files = []
            for name, src in SQLITE_SOURCES.items():
                dst = stage / ("%s-%s.db" % (name, ts))
                _sqlite_copy(src, dst)
                files.append(dst)
            for name, src in FILE_SOURCES.items():
                if Path(src).is_file():
                    dst = stage / ("%s-%s%s" % (name, ts, Path(src).suffix))
                    shutil.copyfile(src, dst)
                    files.append(dst)
            local = []
            for path in files:
                path.chmod(0o600)
                target = dest / path.name
                path.replace(target)
                local.append(target)
            _prune(dest)
            if BACKUP_REMOTE:
                _offsite(ts, local, stage)
    except (OSError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print("backup failed: %s" % exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
