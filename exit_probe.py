import ipaddress
import json
import math
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


WORKERS = 6
ROUTE_TIMEOUT = 24
STARTUP_TIMEOUT = 4
REQUEST_TIMEOUT = 6
URLS = ("https://api.ipify.org", "https://ifconfig.me/ip", "https://icanhazip.com")
ENGINES = {
    "xray": ("/usr/local/x-ui/bin/xray-linux-amd64", "run", "-config"),
    "sing-box": ("/usr/local/bin/sing-box", "run", "-c"),
}


def ssh_timeout(count):
    return 15 + math.ceil(count / WORKERS) * (ROUTE_TIMEOUT + 4)


def remote_program(items):
    return (Path(__file__).read_text(encoding="utf-8")
            + "\nrun(" + repr(json.dumps(items, separators=(",", ":"))) + ")\n")


def _wait_socks(proc, port, deadline):
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return proc.poll() is None
        except OSError:
            time.sleep(0.1)
    return False


def _check_ip(proc, port, expected, deadline):
    observed = ""
    for url in URLS:
        if proc.poll() is not None:
            break
        timeout = min(REQUEST_TIMEOUT, deadline - time.monotonic())
        if timeout < 0.1:
            break
        try:
            r = subprocess.run(
                ["curl", "--disable", "--silent", "--fail", "--noproxy", "",
                 "--max-time", "%.2f" % timeout, "--max-filesize", "1024",
                 "--socks5-hostname", "127.0.0.1:%d" % port,
                 "--write-out", "\n%{time_total}", url],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout + 1,
            )
            if r.returncode != 0:
                continue
            body, elapsed = r.stdout.strip().rsplit("\n", 1)
            ip = str(ipaddress.ip_address(body.strip()))
            seconds = float(elapsed)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            continue
        observed = ip
        if ip == expected and math.isfinite(seconds) and seconds >= 0 and proc.poll() is None:
            return {"ip": ip, "ms": round(seconds * 1000)}
    if observed and observed != expected:
        return {"ip": observed}
    return {"error": "нет ответа"}


def _stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1)


def _probe(item):
    cfg = item["config"]
    if cfg is None:
        return {"error": "не удалось разобрать профиль"}
    engine = item["engine"]
    deadline = time.monotonic() + ROUTE_TIMEOUT
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix="danyvpn-exit-", suffix=".json",
        ) as tmp:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                cfg["inbounds"][0]["port" if engine == "xray" else "listen_port"] = port
                json.dump(cfg, tmp)
                tmp.flush()
            proc = subprocess.Popen(
                [*ENGINES[engine], tmp.name], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            try:
                if not _wait_socks(proc, port, min(deadline, time.monotonic() + STARTUP_TIMEOUT)):
                    return {"error": "%s не запустился" % engine}
                return _check_ip(proc, port, item["expected"], deadline)
            finally:
                _stop(proc)
    except (OSError, subprocess.TimeoutExpired):
        return {"error": "ошибка запуска проверки %s" % engine}


def run(payload):
    items = json.loads(payload)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = dict(zip((item["key"] for item in items), pool.map(_probe, items)))
    print(json.dumps(rows))
