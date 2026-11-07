# DanyVPN

## Run and test

- Python 3.12. Install deps with `pip install -r requirements.txt`.
- Full suite: `python -m unittest tests`.
- Single test: `python -m unittest tests.ClashTest.test_xhttp`.
- On Windows set `$env:PYTHONIOENCODING='utf-8'` first, otherwise Cyrillic output breaks.
- Tests do not need live servers, x-ui DB, or secrets. LinksTest rewrites RU and sing-box paths to a temp dir.
- CI is `.woodpecker.yml`: Python 3.12, install requirements, run the full suite. CI only tests; it does not deploy.

## Branches and deploy

- Work on `dev`, keep `prod` stable.
- DE server pulls only `prod`: `deploy/danyvpn-autoreload.sh` runs every 10 minutes, does `fetch` plus `merge --ff-only origin/prod`, then restarts `danyvpn-web` and `danyvpn`. A push to `dev` does not deploy.
- Manual DE deploy: `cd /opt/DanyVPN && git pull --ff-only origin prod && systemctl restart danyvpn-web danyvpn`.
- `deploy/ru_reality.py` runs on DE from `danyvpn-rureality.timer` every 15 minutes. It reads gitignored `/opt/DanyVPN/ru_reality.json`, connects to `root@10.10.10.1` with `/root/.ssh/id_suicide` and the pinned `deploy/ru_known_hosts`, writes `/opt/ru-reality/config.json`, and syncs the RU xray and tgrelay units.
- Immediate RU sync: on DE run `cd /opt/DanyVPN && .venv/bin/python deploy/ru_reality.py`.
- `ru_reality.json` and `ru_hy2.json` are not in git. `links.py` reads `ru_hy2.json` for RU Hysteria2 and TUIC, so losing it removes those profiles from the subscription.

## Runtime layout

- `bot.py`: aiogram polling entrypoint. `db.py` is the bot SQLite layer. `monitor.py` is called from the bot loop; it has no standalone process.
- `web.py`: Flask/gunicorn on `127.0.0.1:2087`, reads `/etc/x-ui/x-ui.db` read-only.
- `gen_sub.py`: hourly timer. Syncs `client_inbounds`, refreshes `vlessenc.json`, rewrites `/var/www/xray-sub/sub` and `game`.
- `links.py`: link generation and profile order. `clash.py` and `happ.py` are format converters.
- `deploy/ru_reality.py`: generates and deploys the RU xray config. It cannot run locally without the RU secret and SSH access.
- `gen_sub.py` and `deploy/ru_reality.py` write system paths. Run them on DE, not from a local checkout.
- `backup.py` keeps 14 local copies. If `BACKUP_REMOTE` is set, it scp's an archive there; `BACKUP_GPG_RECIPIENT` encrypts it first.
- DE has a `caddy-llm` fail2ban jail that bans port 80/443 for the whole IP. A 401 loop on the LLM app can look like an ISP block. Check `fail2ban-client status caddy-llm` and keep admin IPs in `ignoreip`.
- RU TCP runs best with cubic and fq_codel. BBR caused a 10x slowdown on this VPS; do not enable it again.

## Subscription

- `/sub` and `/game` are not real subscriptions. `gen_sub.py` writes an "expired" stub there. Real links are only at `/s/<sub_id>`.
- `/s/<sub_id>` chooses Clash, Happ, or base64 by User-Agent. Force with `?format=clash` or `?format=json`.
- DE profiles are filtered by `client_inbounds`. RU profiles from `ru_reality.json` and `ru_hy2.json` are appended by `links.py` without a `client_inbounds` check.
- A client is created by `subs.py` from a Telegram ID: email `tg<id>`, random 16-char `sub_id`.
- `subs.PUBLIC_PORTS` controls which DE inbounds new clients get and which ports `xui_validate` requires. Keep it in sync with the real inbound list; adding a port there also backfills `client_inbounds` on the next `gen_sub.py` run.
- `PRIVATE_MODE=1` is the default and gates the bot through a `PrivateGate` middleware on messages, callbacks, and payments, plus `/s/<sub_id>` through `access.py`. `PRIVATE_IDS` defaults to `ADMIN_IDS`; add non-Telegram clients by email in `PRIVATE_EMAILS`. Set `PRIVATE_MODE=0` to open the bot and public subscription again.
- `deploy/private_sub.py` builds per-client private subscriptions from a filtered xray config plus `ru_reality.json` and `ru_hy2.json`: `--xray`, `--out`, optional `--reality`, `--hy2`, repeatable `--email`. It writes `sub.txt`, `clash.yaml`, and `happ.json` per email, ready for a static host.
- RU private mode is served statically from `/var/www/dany-private/<email>/` behind a secret Caddy path on `vpn.yukino.my`. The RU xray service runs `/opt/ru-reality/private.json` through a drop-in at `/etc/systemd/system/danyvpn-ru-reality.service.d/private.conf`; `ru_reality.py` keeps rewriting the public `/opt/ru-reality/config.json`, which that drop-in ignores. Removing the drop-in restores the public client list.
- RU private clients use different UUIDs than the DE database, so links from the old `/s/<sub_id>` subscription no longer work on RU. Regenerate both the RU config and the private subs whenever clients change.
- DE is unreachable from the user IP (`5.18.126.90`) on all ports including 22 — blocked upstream, not on the server. There is a GRE tunnel from RU to DE (`gre-yukino`, `10.10.10.0/30`), so DE can be reached through RU: `ssh -F /root/.ssh/config yukino` (root, `id_ed25519`). Use it to edit `.env` on DE, pull prod, restart `danyvpn-web` and `danyvpn`, and clean the DE client list to seven private clients once DE is released.
- DE ports are proxied from RU via socat forwarders (systemd units `dany-ru-de-tcp-*` and `dany-ru-de-udp-*` on RU):
  - RU:3094 → DE:2094 (Reality, direct xray, TLS handshake may not work from all locations through GRE)
  - RU:4443 → DE:443 (VLESS via Caddy, path /vl)
  - RU:4444 → DE:443 (VMess via Caddy, path /vm)
  - RU:4445 → DE:443 (Trojan via Caddy, path /tr)
  - RU:4446 → DE:443 (XHTTP via Caddy, path /xh)
  - RU:2096 → DE:2096 (TUIC UDP)
  - RU:2097 → DE:2097 (Hysteria2 UDP)
- `links.de_via_ru_links()` generates via-RU DE links: server = 185.105.117.230, ports mapped per above. VMess `add`/`port` are rewritten inside the base64 payload. DE VLESS uses `encryption=x` which some clients (Windows xray) do not support.

## x-ui

- DB is `/etc/x-ui/x-ui.db`. The authoritative data is in tables `clients` and `client_inbounds`. `inbounds.settings.clients` is legacy; do not treat it as the main client list.
- Stop `x-ui` before direct DB edits and start it afterwards.
- Panels listen on localhost only: DE `33354`, RU `2053`. Use an SSH tunnel.
- VLESS encryption for port 2088 lives in `vlessenc.json`, generated by `xray vlessenc`. Do not hand-edit it.

## Profiles

- 14 profiles, 7 per server. Do not add two profiles with the same protocol and server.
- Labels are flag plus protocol only. Do not use "Игровой", "(рекомендуется)", or white/black-list wording.
- Keep exactly one `Авто` group: Clash `url-test`, Happ `leastPing`.
- Profile order is `links.MAIN_ORDER`. A new profile touches `links.py`, `clash.py`, `happ.py`, `monitor.py`, and `tests.py`; add the port to `subs.PUBLIC_PORTS` if it is a DE inbound, and to `deploy/ru_reality.py` plus the RU secret if it is an RU inbound.
- Reality is the only protocol allowed a foreign SNI. DE Reality uses `ya.ru`. RU Reality uses `vpn.yukino.my`, dest `127.0.0.1:443`, port `2102`; the RU provider drops TLS with SNI `ya.ru`, so do not switch it back. All other TLS profiles must use the domain on their certificate.
- Happ has no TUIC converter: 14 links produce 12 configs. This is expected.

## Verify after changes

- `python -m unittest tests`.
- Fetch `/s/<sub_id>` and its `?format=clash` and `?format=json` variants. Expect 14 profiles, one `Авто` group, correct server and protocol in every label.
- Run the monitor on DE and expect all states true.
