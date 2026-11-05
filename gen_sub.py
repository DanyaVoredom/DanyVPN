#!/usr/bin/env python3
import base64
import json
import os
import re
import sqlite3
import subprocess
import sys

import links
import subs

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
XUI_DB = "/etc/x-ui/x-ui.db"
XRAY = "/usr/local/x-ui/bin/xray-linux-amd64"
SUB_DIR = "/var/www/xray-sub"
SUB_TXT = os.path.join(SUB_DIR, "sub.txt")
SUB_B64 = os.path.join(SUB_DIR, "sub")
GAME_TXT = os.path.join(SUB_DIR, "game.txt")
GAME_B64 = os.path.join(SUB_DIR, "game")


def _gen_pair():
    out = subprocess.run([XRAY, "vlessenc"], capture_output=True, text=True, timeout=30).stdout
    dec = re.search(r'"decryption":\s*"([^"]+)"', out)
    enc = re.search(r'"encryption":\s*"([^"]+)"', out)
    if not dec or not enc:
        raise RuntimeError("vlessenc returned no pair")
    return dec.group(1), enc.group(1)


def _sync_enc(inbounds, enc):
    changed = False
    con = sqlite3.connect(XUI_DB, timeout=30)
    try:
        for port in (2088, 2091):
            info = inbounds.get(port)
            if not info:
                continue
            cur_dec = info["settings"].get("decryption") or ""
            saved = enc.get(str(port)) or {}
            if saved.get("dec") == cur_dec and saved.get("enc"):
                continue
            dec, enc_s = _gen_pair()
            info["settings"]["decryption"] = dec
            con.execute("update inbounds set settings=? where id=?",
                        (json.dumps(info["settings"], ensure_ascii=False), info["id"]))
            enc[str(port)] = {"dec": dec, "enc": enc_s}
            changed = True
        con.commit()
    finally:
        con.close()
    if changed:
        with open(links.ENC_FILE + ".tmp", "w") as f:
            json.dump(enc, f)
        os.replace(links.ENC_FILE + ".tmp", links.ENC_FILE)
    return changed


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def main():
    enc = links.load_enc()
    con = sqlite3.connect("file:%s?mode=ro" % XUI_DB, uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        inbounds = links.read_inbounds(con)
    finally:
        con.close()

    try:
        if _sync_enc(inbounds, enc):
            subs._restart_xui()
    except Exception as e:
        print("vlessenc sync failed: %s" % e)
    added = subs.sync_all_inbounds()

    expired = "\n".join(links.expired_lines()) + "\n"
    encoded = base64.b64encode(expired.encode("utf-8")).decode("ascii")
    _write(SUB_TXT, expired)
    _write(SUB_B64, encoded)
    _write(GAME_TXT, expired)
    _write(GAME_B64, encoded)
    print("client_inbounds synced: %d" % added)
    print("public sub -> expired stub")
    return 0


if __name__ == "__main__":
    sys.exit(main())
