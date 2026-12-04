import argparse
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
API_URL = "https://api.github.com/repos/XTLS/Xray-core/releases/latest"
RELEASE_URL = "https://github.com/XTLS/Xray-core/releases/download"
DE_TARGET = Path("/usr/local/x-ui/bin/xray-linux-amd64")
DE_CONFIG = Path("/usr/local/x-ui/bin/config.json")
RU_TARGET = Path("/usr/local/x-ui/bin/xray-linux-amd64")
RU_CONFIG = Path("/opt/ru-reality/config.json")
REMOTE_HOST = "root@10.10.10.1"
REMOTE_KEY = "/root/.ssh/id_suicide"
REMOTE_KNOWN_HOSTS = "/opt/DanyVPN/deploy/ru_known_hosts"
REMOTE_HELPER = "/usr/local/sbin/danyvpn-xray-update.py"
REMOTE_HELPER_STAGING = "/var/tmp/danyvpn-xray-update.py.new"
REMOTE_CANDIDATE = "/var/tmp/danyvpn-xray-update.candidate"
LOCK_PATH = "/run/lock/danyvpn-xray-update.lock"
MAX_ASSET_SIZE = 100 * 1024 * 1024
TARGETS = {
    "de": (DE_TARGET, DE_CONFIG, "x-ui"),
    "ru": (RU_TARGET, RU_CONFIG, "danyvpn-ru-reality"),
}
SSH_OPTIONS = [
    "-i", REMOTE_KEY,
    "-o", "StrictHostKeyChecking=yes",
    "-o", "UserKnownHostsFile=" + REMOTE_KNOWN_HOSTS,
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=10",
]


def parse_version(value):
    match = re.search(r"(?:^|[^0-9])v?(\d+(?:\.\d+)+)(?:$|[^0-9])", value.strip())
    if not match:
        raise ValueError("invalid Xray version: %s" % value.strip())
    return tuple(int(part) for part in match.group(1).split("."))


def release_info(data):
    tag = data.get("tag_name", "")
    if data.get("draft") or data.get("prerelease"):
        raise ValueError("latest release is not stable")
    if not re.fullmatch(r"v\d+(?:\.\d+)+", tag):
        raise ValueError("invalid release tag")
    assets = [item for item in data.get("assets", [])
              if item.get("name") == "Xray-linux-64.zip"]
    if len(assets) != 1:
        raise ValueError("official Linux x64 archive is missing or ambiguous")
    asset = assets[0]
    digest = asset.get("digest", "")
    if not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
        raise ValueError("GitHub release has no valid SHA-256 digest")
    size = asset.get("size")
    if not isinstance(size, int) or size < 1 or size > MAX_ASSET_SIZE:
        raise ValueError("invalid release asset size")
    return {
        "tag": tag,
        "version": parse_version(tag),
        "size": size,
        "digest": digest.split(":", 1)[1].lower(),
        "url": "%s/%s/Xray-linux-64.zip" % (RELEASE_URL, tag),
    }


def request(url):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "DanyVPN-Xray-Updater",
        },
    )
    return urllib.request.urlopen(req, timeout=30)


def get_release():
    with request(API_URL) as response:
        data = json.loads(response.read().decode("utf-8"))
    return release_info(data)


def download_asset(info, destination):
    digest = hashlib.sha256()
    size = 0
    with request(info["url"]) as response, open(destination, "wb") as output:
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) != info["size"]:
            raise ValueError("release asset size does not match GitHub metadata")
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > info["size"] or size > MAX_ASSET_SIZE:
                raise ValueError("release asset exceeds the expected size")
            digest.update(chunk)
            output.write(chunk)
        output.flush()
        os.fsync(output.fileno())
    if size != info["size"]:
        raise ValueError("release asset size mismatch")
    if digest.hexdigest() != info["digest"]:
        raise ValueError("release asset SHA-256 mismatch")


def extract_binary(archive, destination, expected_version):
    with zipfile.ZipFile(archive) as bundle:
        try:
            item = bundle.getinfo("xray")
        except KeyError as exc:
            raise ValueError("Xray binary is missing from the release archive") from exc
        mode = item.external_attr >> 16
        if stat.S_ISLNK(mode) or item.file_size < 1024 * 1024 or item.file_size > MAX_ASSET_SIZE:
            raise ValueError("invalid Xray binary entry")
        with bundle.open(item) as source, open(destination, "wb") as output:
            shutil.copyfileobj(source, output)
            output.flush()
            os.fsync(output.fileno())
    os.chmod(destination, 0o755)
    if binary_version(destination) != expected_version:
        raise ValueError("binary version does not match the release tag")


def binary_version(path):
    result = subprocess.run(
        [str(path), "version"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode:
        raise RuntimeError("cannot read Xray version: %s" % result.stderr.strip())
    return parse_version(result.stdout.splitlines()[0])


def version_text(version):
    return ".".join(str(part) for part in version)


def hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_candidate(role, candidate, expected, expected_digest):
    target, config, _ = TARGETS[role]
    if hash_file(candidate) != expected_digest:
        raise ValueError("%s candidate SHA-256 mismatch" % role.upper())
    if binary_version(candidate) != expected:
        raise ValueError("%s candidate version mismatch" % role.upper())
    if not config.is_file():
        raise ValueError("%s Xray config is missing: %s" % (role.upper(), config))
    result = subprocess.run(
        [str(candidate), "run", "-test", "-config", str(config)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = (result.stdout + result.stderr).strip()
    if output:
        print("%s config test: %s" % (role.upper(), output))
    if result.returncode:
        raise RuntimeError("%s Xray config test failed" % role.upper())
    if not target.is_file():
        raise ValueError("%s active Xray binary is missing: %s" % (role.upper(), target))


def run_command(args, timeout=60):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        detail = (result.stdout + result.stderr).strip()
        raise RuntimeError("%s failed%s" % (
            shlex.join(str(part) for part in args),
            ": " + detail if detail else "",
        ))
    return result.stdout.strip()


def sync_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(source.stat().st_mode)
    fd, temp_name = tempfile.mkstemp(prefix=".%s." % destination.name, dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as output, open(source, "rb") as input_file:
            shutil.copyfileobj(input_file, output)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temp_name, mode)
        os.replace(temp_name, destination)
        dir_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def systemctl(action, unit):
    run_command(["systemctl", action, unit], timeout=90)


def executable_running(path):
    wanted = str(path.resolve())
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            executable = os.readlink(os.path.join(entry.path, "exe"))
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if executable == wanted:
            return True
    return False


def wait_healthy(role, expected, timeout=60):
    target, _, unit = TARGETS[role]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        active = subprocess.run(
            ["systemctl", "is-active", "--quiet", unit],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
        try:
            version_ok = binary_version(target) == expected
        except (OSError, RuntimeError, ValueError):
            version_ok = False
        if active and version_ok and executable_running(target):
            return
        time.sleep(1)
    raise RuntimeError("%s Xray did not become healthy" % role.upper())


def restore_backup(role):
    target, _, unit = TARGETS[role]
    backup = Path(str(target) + ".previous")
    if not backup.is_file():
        raise RuntimeError("%s rollback binary is missing" % role.upper())
    restored_version = binary_version(backup)
    sync_file(backup, target)
    systemctl("restart", unit)
    wait_healthy(role, restored_version)
    print("%s rolled back to %s" % (role.upper(), version_text(restored_version)))


def install_candidate(role, candidate, expected, expected_digest):
    target, _, unit = TARGETS[role]
    check_candidate(role, candidate, expected, expected_digest)
    current = binary_version(target)
    if current >= expected:
        print("%s already at %s" % (role.upper(), version_text(current)))
        return False
    backup = Path(str(target) + ".previous")
    sync_file(target, backup)
    sync_file(candidate, target)
    try:
        systemctl("restart", unit)
        wait_healthy(role, expected)
    except Exception as exc:
        try:
            restore_backup(role)
        except Exception as rollback_error:
            raise RuntimeError(
                "%s update failed: %s; rollback failed: %s"
                % (role.upper(), exc, rollback_error)
            ) from exc
        raise RuntimeError("%s update failed and was rolled back: %s" % (role.upper(), exc)) from exc
    print("%s updated to %s" % (role.upper(), version_text(expected)))
    return True


def ssh_command(command, timeout=90):
    return run_command(
        ["ssh", *SSH_OPTIONS, REMOTE_HOST, command],
        timeout=timeout,
    )


def scp_file(source, destination):
    run_command(
        ["scp", *SSH_OPTIONS, str(source), "%s:%s" % (REMOTE_HOST, destination)],
        timeout=180,
    )


def remote_helper_call(arguments, timeout=180):
    command = shlex.join(["/usr/bin/python3", REMOTE_HELPER, *arguments])
    return ssh_command(command, timeout=timeout)


def remote_version():
    output = ssh_command("%s version" % shlex.quote(str(RU_TARGET)))
    return parse_version(output.splitlines()[0])


def install_remote_helper():
    scp_file(Path(__file__).resolve(), REMOTE_HELPER_STAGING)
    ssh_command(
        "install -d -m 755 /usr/local/sbin && "
        "install -m 755 %s %s"
        % (shlex.quote(REMOTE_HELPER_STAGING), shlex.quote(REMOTE_HELPER))
    )


def remote_check(candidate_digest, expected):
    remote_helper_call([
        "--role", "ru",
        "--check-candidate",
        "--candidate", REMOTE_CANDIDATE,
        "--version", version_text(expected),
        "--sha256", candidate_digest,
    ])


def remote_install(candidate_digest, expected):
    return remote_helper_call([
        "--role", "ru",
        "--install-candidate",
        "--candidate", REMOTE_CANDIDATE,
        "--version", version_text(expected),
        "--sha256", candidate_digest,
    ])


def remote_rollback():
    return remote_helper_call(["--role", "ru", "--rollback"])


def remote_cleanup():
    try:
        ssh_command(
            "rm -f -- %s %s"
            % (shlex.quote(REMOTE_CANDIDATE), shlex.quote(REMOTE_HELPER_STAGING))
        )
    except Exception as exc:
        print("RU staging cleanup failed: %s" % exc, file=sys.stderr)


def update_all():
    info = get_release()
    local_version = binary_version(DE_TARGET)
    ru_version = remote_version()
    de_needed = local_version < info["version"]
    ru_needed = ru_version < info["version"]
    print(
        "latest=%s de=%s ru=%s"
        % (version_text(info["version"]), version_text(local_version), version_text(ru_version))
    )
    if not de_needed and not ru_needed:
        return 0
    with tempfile.TemporaryDirectory(prefix="danyvpn-xray-update-", dir="/var/tmp") as directory:
        archive = Path(directory) / "xray.zip"
        candidate = Path(directory) / "xray"
        download_asset(info, archive)
        extract_binary(archive, candidate, info["version"])
        candidate_digest = hash_file(candidate)
        installed = []
        remote_staged = False
        try:
            if de_needed:
                check_candidate("de", candidate, info["version"], candidate_digest)
            if ru_needed:
                remote_staged = True
                install_remote_helper()
                scp_file(candidate, REMOTE_CANDIDATE)
                remote_check(candidate_digest, info["version"])
            if de_needed and install_candidate(
                "de", candidate, info["version"], candidate_digest
            ):
                installed.append("de")
            if ru_needed:
                remote_install(candidate_digest, info["version"])
                installed.append("ru")
        except Exception:
            if ru_needed:
                try:
                    if remote_version() == info["version"]:
                        remote_rollback()
                except Exception as rollback_error:
                    print("RU rollback check failed: %s" % rollback_error, file=sys.stderr)
            for role in reversed(installed):
                try:
                    restore_backup(role)
                except Exception as rollback_error:
                    print("%s rollback failed: %s" % (role.upper(), rollback_error), file=sys.stderr)
            raise
        finally:
            if remote_staged:
                remote_cleanup()
    return 0


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=tuple(TARGETS))
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check-candidate", action="store_true")
    modes.add_argument("--install-candidate", action="store_true")
    modes.add_argument("--rollback", action="store_true")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--version")
    parser.add_argument("--sha256")
    return parser.parse_args()


def run_helper(args):
    if not args.role:
        raise ValueError("--role is required")
    if args.rollback:
        restore_backup(args.role)
        return 0
    if not (args.check_candidate or args.install_candidate):
        raise ValueError("an operation is required")
    if not args.candidate or not args.version or not args.sha256:
        raise ValueError("candidate, version and SHA-256 are required")
    expected = parse_version(args.version)
    if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
        raise ValueError("invalid candidate SHA-256")
    if args.check_candidate:
        check_candidate(args.role, args.candidate, expected, args.sha256)
        print("%s candidate %s passed config test" % (
            args.role.upper(), version_text(expected)
        ))
        return 0
    install_candidate(args.role, args.candidate, expected, args.sha256)
    return 0


def main():
    args = parse_args()
    try:
        Path(LOCK_PATH).parent.mkdir(parents=True, exist_ok=True)
        with open(LOCK_PATH, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.role:
                return run_helper(args)
            if args.check_candidate or args.install_candidate or args.rollback:
                raise ValueError("helper options require --role")
            return update_all()
    except Exception as exc:
        print("Xray update failed: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
