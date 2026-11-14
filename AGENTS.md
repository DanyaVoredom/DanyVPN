# DanyVPN

## Run and test

- Python 3.12. Install deps with `pip install -r requirements.txt`.
- Full suite: `python -m unittest tests`.
- Single test: `python -m unittest tests.HappTest.test_xhttp`.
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
- `links.py`: link generation and profile order. `happ.py` is the format converter.
- `deploy/ru_reality.py`: generates and deploys the RU xray config. It cannot run locally without the RU secret and SSH access.
- `gen_sub.py` and `deploy/ru_reality.py` write system paths. Run them on DE, not from a local checkout.
- `backup.py` keeps 14 local copies. If `BACKUP_REMOTE` is set, it scp's an archive there; `BACKUP_GPG_RECIPIENT` encrypts it first.
- `monitor.py` exit-checks all 14 profiles: TCP through xray and UDP (Hysteria2, TUIC) through `/usr/local/bin/sing-box` on DE. All RU checks share one SSH multiplexed connection (`/tmp/danyvpn-mon-*`).
- `deploy/danyvpn-cpulimit.sh` plus its timer renice tesseract and vpncollector on DE to 19 so they stop starving the VPN stack.
- DE has a `caddy-llm` fail2ban jail that bans port 80/443 for the whole IP. A 401 loop on the LLM app can look like an ISP block. Check `fail2ban-client status caddy-llm` and keep admin IPs in `ignoreip`.
- RU TCP runs best with cubic and fq_codel. BBR caused a 10x slowdown on this VPS; do not enable it again.
- Telegram uses direct DE 37.114.46.113:8443. Set MTG_DOMAIN and the proxy TLS_DOMAIN to game.37.114.46.113.sslip.io, with MASK_HOST=127.0.0.1 to use the local Caddy certificate. Verify an authenticated fake-TLS handshake and a Telegram response, not just TCP connectivity. Old RU links still reach DE through the 8443 DNAT relay; their SNI must be vpn.yukino.my because ya.ru is filtered on the RU path.

## Subscription

- `/sub` and `/game` are not real subscriptions. `gen_sub.py` writes an "expired" stub there. Real links are only at `/s/<sub_id>`.
- `/s/<sub_id>` serves Happ JSON (User-Agent contains happ) or the base64 link list. Force Happ with `?format=json`. Clash is not supported: no clash format, no `/s/<sub_id>/clash` or `/s/<sub_id>/mihomo` routes, `clash.py` is deleted.
- DE profiles are filtered by `client_inbounds`. RU profiles from `ru_reality.json` and `ru_hy2.json` are appended by `links.py` without a `client_inbounds` check.
- A client is created by `subs.py` from a Telegram ID: email `tg<id>`, random 16-char `sub_id`.
- `subs.PUBLIC_PORTS` controls which DE inbounds new clients get and which ports `xui_validate` requires. Keep it in sync with the real inbound list; adding a port there also backfills `client_inbounds` on the next `gen_sub.py` run.
- `PRIVATE_MODE=0` is the default. Set `PRIVATE_MODE=1` to gate bot handlers and `/s/<sub_id>` through `access.py`. `PRIVATE_IDS` defaults to `ADMIN_IDS`; add non-Telegram clients by email in `PRIVATE_EMAILS`.
- `deploy/private_sub.py` builds per-client private subscriptions from a filtered xray config plus `ru_reality.json` and `ru_hy2.json`: `--xray`, `--out`, optional `--reality`, `--hy2`, repeatable `--email`. It writes `sub.txt` and `happ.json` per email, ready for a static host.
- RU private mode is served statically from `/var/www/dany-private/<email>/` behind a secret Caddy path on `vpn.yukino.my`. The RU xray service runs `/opt/ru-reality/private.json` through a drop-in at `/etc/systemd/system/danyvpn-ru-reality.service.d/private.conf`; `ru_reality.py` keeps rewriting the public `/opt/ru-reality/config.json`, which that drop-in ignores. Removing the drop-in restores the public client list.
- RU private clients use different UUIDs than the DE database, so links from the old `/s/<sub_id>` subscription no longer work on RU. Regenerate both the RU config and the private subs whenever clients change.
- DE profiles are published via RU relay endpoints because direct DE is blocked for affected users. The GRE tunnel 10.10.10.0/30 provides the RU→DE path and management access from RU to root@10.10.10.2.
- DE relay endpoints use TCP socat forwarders and UDP DNAT/SNAT rules on RU:
  - RU:4443 → DE:443 (VLESS via Caddy, path /vl)
  - RU:4444 → DE:443 (VMess via Caddy, path /vm)
  - RU:4445 → DE:443 (Trojan via Caddy, path /tr)
  - RU:4446 → DE:443 (XHTTP via Caddy, path /xh)
  - RU:4447 → DE:2094 (Reality)
  - RU:2096 → DE:2096 (TUIC UDP)
  - RU:2097 → DE:2097 (Hysteria2 UDP)
- links.own_links() publishes 7 DE profiles via RU, 7 RU profiles, then 8 whitelist profiles. links.de_via_ru_links() generates the seven DE relay profiles with VMess add/port rewritten inside its base64 payload and Reality SNI rewritten to VPN_TLS_NAME. links._whitelist_links() appends one profile per SNI last: DE Reality via RU links (port 4447) for every SNI in `links.WHITELIST_DE_SNIS` present in the DE inbound `serverNames`, then RU Reality links (port 2102) for every SNI in `links.WHITELIST_RU_SNIS` present in the secret `reality.server_names`, each labeled "Обход белых списков (глушилок) - <sni>" (`links.WHITELIST_LABEL`).

## x-ui

- DB is `/etc/x-ui/x-ui.db`. The authoritative data is in tables `clients` and `client_inbounds`. `inbounds.settings.clients` is legacy; do not treat it as the main client list.
- Stop `x-ui` before direct DB edits and start it afterwards.
- Panels listen on localhost only: DE `33354`, RU `2053`. Use an SSH tunnel.
- VLESS encryption for port 2088 lives in `vlessenc.json`, generated by `xray vlessenc`. Do not hand-edit it.
- `xui_validate` requires `minClientVer`, `VPN_TLS_NAME`, and every SNI from `VPN_WHITELIST_DE_SNIS` in `serverNames` on inbound 2094. Direct panel edits can erase them; the validator catches it.

## Profiles

- 22 profiles: 7 DE via RU, 7 RU, and 8 whitelist profiles at the end. Do not add two profiles with the same protocol and server, except the whitelist profiles, which reuse the two reality endpoints.
- Labels are flag plus protocol only, except the whitelist profiles, which are named "Обход белых списков (глушилок) - <sni>". Do not use "Игровой" or "(рекомендуется)" wording.
- Happ has 4 leastPing configs: `Авто` (all 22), `Авто - Россия`, `Авто - Германия`, and `Авто - обход белых списков (глушилок)` (only the 8 whitelist profiles). Default routing uses `Авто`. Whitelist profiles join the country groups automatically: DE whitelist (port 4447) into `Авто - Германия`, RU whitelist (port 2102) into `Авто - Россия`, classified by the "Обход белых списков (глушилок)" label prefix plus port in `happ.subscription`. `Авто - обход белых списков (глушилок)` is the auto bypass: during a blackout select it and leastPing switches to the surviving whitelist profile, testing only 8 candidates instead of 22.
- Profile order is `links.MAIN_ORDER`. A new profile touches `links.py`, `happ.py`, `monitor.py`, and `tests.py`; add the port to `subs.PUBLIC_PORTS` if it is a DE inbound, and to `deploy/ru_reality.py` plus the RU secret if it is an RU inbound.
- Reality is the only protocol allowed a foreign SNI. DE Reality via RU uses `game.37.114.46.113.sslip.io` (`VPN_TLS_NAME`), which must be present in the DE inbound `serverNames`; dest stays `ya.ru:443`, which completes handshakes for any SNI. RU Reality uses `vpn.yukino.my` (first entry of the secret `reality.server_names`), dest `mos.ru:443`, port 2102. The whitelist profiles are the same two reality endpoints with spoofed SNI, one profile per SNI: 4 DE links on 4447 with SNIs from `links.WHITELIST_DE_SNIS` (kremlin.ru, government.ru, mos.ru, mil.ru; env `VPN_WHITELIST_DE_SNIS`) and 4 RU links on 2102 with SNIs from `links.WHITELIST_RU_SNIS` (ria.ru, rt.com, sberbank.ru, vtbrussia.ru; env `VPN_WHITELIST_RU_SNIS`). All DE whitelist SNIs must stay in the DE inbound `serverNames`, all RU whitelist SNIs in the secret `reality.server_names`. Eight different whitelist domains hedge a mobile whitelist dropping some. All other TLS profiles must use the domain on their certificate.
- The RU provider (Ihor) silently drops TLS to 185.105.117.230 whose SNI is a brand not hosted there: `ya.ru`, `yandex.*`, `dzen.ru`, `mail.ru`, `gosuslugi.ru`, `nalog.gov.ru`, `pfr.gov.ru`, `gov.ru`, `tass.ru`, `rg.ru`, `vk.com`, `google.com`, `tinkoff.ru`. Passing on all ports: `kremlin.ru`, `government.ru`, `mos.ru`, `mil.ru`, `ria.ru`, `rt.com`, `sberbank.ru`, `vtbrussia.ru`, `example.com`, `vpn.yukino.my`, `game.37.114.46.113.sslip.io`. `kremlin.ru:443` and `government.ru:443` are unreachable from the RU server itself; `mos.ru`, `ria.ru`, `rt.com` work as RU-side reality dests.
- Xray 26.7.11 (DE) requires `minClientVer 0.0.0` in the inbound `realitySettings`; `xui_validate` checks it. Happ's xray core handles the MLKEM key share natively, no client-side flag is needed.
- Happ has no TUIC converter: 22 links produce 20 configs plus 4 auto configs. This is expected.

## Verify after changes

- `python -m unittest tests`.
- Fetch /s/<sub_id> base64 and its ?format=json variant. Expect 22 profiles ending with the 8 "Обход белых списков (глушилок) - <sni>" profiles (kremlin.ru, government.ru, mos.ru, mil.ru on 4447, then ria.ru, rt.com, sberbank.ru, vtbrussia.ru on 2102), 4 leastPing configs `Авто`/`Авто - Россия`/`Авто - Германия`/`Авто - обход белых списков (глушилок)` with the whitelist profiles inside their country groups and all 8 in `Авто - обход белых списков (глушилок)`, and correct server and protocol in every label.
- Run the monitor on DE and expect all states true.

## Findings log

- Record every finding and investigation result in this file, always and unconditionally, in the same change that produced it. No details may be lost: symptom, hypothesis, what was tested, exact results, root cause, fix or absence of one. If a later finding contradicts an entry, correct the entry instead of deleting it. Newest entries go first.
- 2026-11-14, Clash support dropped, Happ is the only supported client. User decision: nobody uses clash/mihomo, all clients are Happ. Removed: clash.py, web.py clash format (?format=clash, UA detection for clash/mihomo/stash/flclash, /s/<sub_id>/clash and /s/<sub_id>/mihomo routes), deploy/private_sub.py clash.yaml output, monitor sub:mlkem check (_mlkem_state + _ru_clash_mlkem, which fetched the clash format from RU and counted reality-opts flags), and the ClashTest suite. /s/<sub_id> now serves Happ JSON (happ UA or ?format=json) or the base64 link list. Deploy note: the stale sub:mlkem key was removed from monitor_state.json with the bot stopped, otherwise diff() would report it failed. The mlkem flag itself was a mihomo workaround; Happ's xray core does MLKEM natively, so nothing client-side is needed. minClientVer 0.0.0 stays required on DE 2094 and xui_validate still checks it.
- 2026-11-14, Mobile whitelist blackout bypass via Reality SNI. Symptom: 13.11 in SPb on mobile internet only Yandex and state sites worked, Telegram and WhatsApp were dead, RU 185.105.117.230 was silent on all ports; user intel: the mobile filter checks SNI, not IP, and others bypass it with SNI spoofing. Hypothesis: only Reality can spoof SNI, ws/TLS profiles need the domain on their certificate. Tested: `openssl s_client -brief` from the local machine to 185.105.117.230 on 443, 2102, 4447 with candidate SNIs, direct DE 2094 with ya.ru, and from the RU server to candidate dest sites. Results: Ihor silently drops TLS to 185.105.117.230 whose SNI is a brand not hosted there (ya.ru, yandex.*, dzen.ru, mail.ru, gosuslugi.ru, nalog.gov.ru, pfr.gov.ru, gov.ru, tass.ru, rg.ru, vk.com, google.com, tinkoff.ru) on every port; kremlin.ru, government.ru, mos.ru, mil.ru, ria.ru, rt.com, sberbank.ru, vtbrussia.ru, example.com, vpn.yukino.my, game.37.114.46.113.sslip.io pass; no SNI rules in RU nft/iptables, no zapret, so the filter is provider-side; direct DE 2094 with ya.ru passes from the local machine, so the home ISP does not SNI-filter; from the RU server kremlin.ru:443 and government.ru:443 time out, mos.ru/ria.ru/rt.com complete with valid public certs and tolerate any SNI, mil.ru/sberbank.ru/vtbrussia.ru serve untrusted chains, ya.ru:443 completes for every SNI. Root cause of RU silence from mobile: the mobile whitelist blocked non-whitelisted SNI, and every whitelisted brand SNI is additionally dropped by Ihor in transit, so no old SNI could reach the server. Fix: eight dedicated whitelist profiles appended last in the subscription, one per SNI, labeled "Обход белых списков (глушилок) - <sni>": four DE Reality via RU links (4447) with SNIs kremlin.ru, government.ru, mos.ru, mil.ru (links.WHITELIST_DE_SNIS, env VPN_WHITELIST_DE_SNIS, all added to DE 2094 serverNames, dest ya.ru:443 unchanged), and four RU Reality links (2102) with SNIs ria.ru, rt.com, sberbank.ru, vtbrussia.ru (links.WHITELIST_RU_SNIS, env VPN_WHITELIST_RU_SNIS; secret reality.dest=mos.ru:443, server_names [vpn.yukino.my, mos.ru plus the four]). All 8 SNIs were probe-tested: on 4447 (dest ya.ru:443) every one completes TLSv1.3, on 2102 (dest mos.ru:443) the dest accepts any SNI. The main reality profiles keep their own SNI: DE Reality via RU uses game.37.114.46.113.sslip.io, RU Reality uses vpn.yukino.my (first server_names entry); all whitelist SNIs stay authorized on the servers. Auto failover: a dedicated fourth leastPing config "Авто - обход белых списков (глушилок)" contains only the 8 whitelist profiles, and happ.subscription also puts DE whitelist profiles into "Авто - Германия" and RU whitelist into "Авто - Россия" by label prefix plus port, so leastPing switches to a surviving whitelist profile when a blackout kills every non-whitelist profile. Monitor exit-checks cover each SNI separately (state keys exit:wl_de:<sni>, exit:wl_ru:<sni>). Eight different whitelist domains hedge some falling out of the mobile list. Verification from mobile during a real blackout still pending, user must retest.
- 2026-11-14, False exit-check alerts 03:55-04:26 (ru_vless, ru_trojan, de_reality, each self-recovered in one or two 5-minute cycles). Tested: DE load average 12.00 with tesseract at 102% CPU on nice 19, RU load 0.24, RU conntrack drops dated 12.11, bot journal for the window clean. Root cause: exit-check curl timeouts under CPU starvation on DE, not real profile failures. Fix: retry in monitor exit checks, _run_exit_check retries _run_exit_check_once after 2 s, _udp_exit_checks and the remote _ru_exit_checks script repeat curl once when the exit IP does not match.
- 2026-11-14, Happ ping failure on DE Reality, DE XHTTP, RU Reality, RU XHTTP. Symptom: Happ failed the latency test on exactly those four profiles while every ws and UDP profile pinged. Live checks from the local Windows machine during the incident: raw TLS to 185.105.117.230 on 443, 4443, 4444, 4445, 4446, 4447, 2102 completed with and without ALPN h2; all 12 happ outbounds from the live subscription passed an end-to-end exit-IP test with both C:\Windows\xray.exe (26.3.27) and Happ's own core C:\Program Files\FlyFrogLLC\Happ\core\xray.exe (26.10.29), DE profiles exiting 37.114.46.113 and RU profiles 185.105.117.230. Root cause: transient problem on the user's ISP (ya.ru also timed out from the local machine at the same moment), resolved by itself; servers, links, and configs were healthy. Diagnosis recipe for future Happ complaints: danyvpn.cloudpub.ru is unreachable from the local machine, so fetch the sub on RU with ssh, feed each happ doc to Happ's core, and curl https://api.ipify.org through socks 127.0.0.1:10808; the direct exit IP of the local machine was 5.18.126.90 that day.
- 2026-11-14, danyvpn-ru-reality inactive false alarm. `systemctl is-active danyvpn-ru-reality` run on DE returns inactive because the unit exists only on RU; ru_reality.py checks it on RU over SSH and its active=True is authoritative. Check RU units on RU (ssh vpsru, or root@10.10.10.1 from DE), never on DE.
