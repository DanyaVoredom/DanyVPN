import argparse
import base64
import json
import os

import clash
import happ
import links


def client_uuids(path, emails):
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    found = {}
    for inb in cfg.get("inbounds", []):
        clients = (inb.get("settings") or {}).get("clients") or []
        for client in clients:
            email = (client.get("email") or "").strip()
            uuid = client.get("id")
            if not email or not uuid:
                continue
            if emails and email.lower() not in emails:
                continue
            found.setdefault(email, uuid)
    return found


def write_client(out, email, items):
    folder = os.path.join(out, email)
    os.makedirs(folder, exist_ok=True)
    body = "\n".join(items) + "\n"
    with open(os.path.join(folder, "sub.txt"), "w", encoding="utf-8") as f:
        f.write(base64.b64encode(body.encode("utf-8")).decode("ascii"))
    with open(os.path.join(folder, "clash.yaml"), "w", encoding="utf-8") as f:
        f.write(clash.subscription(items))
    with open(os.path.join(folder, "happ.json"), "w", encoding="utf-8") as f:
        f.write(happ.subscription(items))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--xray", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reality")
    parser.add_argument("--hy2")
    parser.add_argument("--email", action="append", default=[])
    args = parser.parse_args()
    if args.reality:
        links.RU_REALITY_FILE = args.reality
    if args.hy2:
        links.RU_HY2_FILE = args.hy2
    emails = {item.strip().lower() for item in args.email if item.strip()}
    clients = client_uuids(args.xray, emails)
    for email, uuid in sorted(clients.items()):
        items = links.own_links({}, {}, uuid)
        write_client(args.out, email, items)
        print(email, len(items))
    return 0 if clients else 1


if __name__ == "__main__":
    raise SystemExit(main())
