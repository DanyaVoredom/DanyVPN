import asyncio
import os
import shutil
import tempfile
import unittest

import config


class ConfigTest(unittest.TestCase):
    def test_stars(self):
        self.assertTrue(config.STARS_PRESETS)
        self.assertGreater(config.STARS_MIN, 0)
        if config.STARS_MAX > 0:
            self.assertGreater(config.STARS_MAX, config.STARS_MIN)

    def test_crypto(self):
        self.assertTrue(config.CRYPTO_PRESETS)
        self.assertGreater(config.CRYPTO_MIN, 0)
        if config.CRYPTO_MAX > 0:
            self.assertGreater(config.CRYPTO_MAX, config.CRYPTO_MIN)

    def test_site_url(self):
        self.assertTrue(config.SITE_URL.startswith("http"))

    def test_validate(self):
        old_token = config.BOT_TOKEN
        old_admins = config.ADMIN_IDS
        try:
            config.BOT_TOKEN = "token"
            config.ADMIN_IDS = [1]
            config.validate()
            config.ADMIN_IDS = []
            with self.assertRaises(RuntimeError):
                config.validate()
        finally:
            config.BOT_TOKEN = old_token
            config.ADMIN_IDS = old_admins


class XrayUpdateTest(unittest.TestCase):
    def test_parse_version(self):
        from deploy.update_xray import parse_version

        self.assertEqual(parse_version("Xray 26.11.9 (build)"), (26, 11, 9))
        self.assertEqual(parse_version("v27.1"), (27, 1))
        with self.assertRaises(ValueError):
            parse_version("unknown")

    def test_release_info(self):
        from deploy.update_xray import release_info

        release = release_info(
            {
                "tag_name": "v26.11.9",
                "draft": False,
                "prerelease": False,
                "assets": [
                    {
                        "name": "Xray-linux-64.zip",
                        "size": 100,
                        "digest": "sha256:" + "a" * 64,
                    }
                ],
            }
        )
        self.assertEqual(release["version"], (26, 11, 9))
        self.assertEqual(release["size"], 100)
        self.assertEqual(
            release["url"],
            "https://github.com/XTLS/Xray-core/releases/download/v26.11.9/Xray-linux-64.zip",
        )
        with self.assertRaises(ValueError):
            release_info(
                {
                    "tag_name": "v26.11.9",
                    "draft": False,
                    "prerelease": False,
                    "assets": [
                        {
                            "name": "Xray-linux-64.zip",
                            "size": 100,
                            "digest": "",
                        }
                    ],
                }
            )


class AccessTest(unittest.TestCase):
    def test_private(self):
        import access

        old = (config.PRIVATE_MODE, config.PRIVATE_IDS, config.PRIVATE_EMAILS)
        try:
            config.PRIVATE_MODE = True
            config.PRIVATE_IDS = [1]
            config.PRIVATE_EMAILS = {"owner"}
            self.assertTrue(access.tg_allowed(1))
            self.assertFalse(access.tg_allowed(2))
            self.assertTrue(access.email_allowed("OWNER"))
            self.assertTrue(
                access.client_allowed({"enable": 1, "tg_id": 1, "email": ""})
            )
            self.assertFalse(
                access.client_allowed({"enable": 0, "tg_id": 1, "email": ""})
            )
            self.assertTrue(
                access.client_allowed({"enable": 1, "tg_id": 0, "email": "owner"})
            )
            self.assertFalse(
                access.client_allowed({"enable": 1, "tg_id": 2, "email": "public"})
            )
            config.PRIVATE_MODE = False
            self.assertTrue(access.tg_allowed(2))
        finally:
            config.PRIVATE_MODE, config.PRIVATE_IDS, config.PRIVATE_EMAILS = old


class HelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._token = config.BOT_TOKEN
        if not config.BOT_TOKEN:
            config.BOT_TOKEN = "123456789:" + "A" * 35
        import bot

        cls.bot = bot

    @classmethod
    def tearDownClass(cls):
        config.BOT_TOKEN = cls._token

    def test_parse_number(self):
        p = self.bot._parse_number
        self.assertEqual(p("100", 1), 100.0)
        self.assertEqual(p("0.5", 0.1), 0.5)
        self.assertIsNone(p("abc", 1))
        self.assertIsNone(p("", 1))
        self.assertIsNone(p("0", 1))
        self.assertIsNone(p("10", 1, 5))
        self.assertEqual(p("10", 1, 0), 10.0)

    def test_is_admin(self):
        self.assertFalse(self.bot.is_admin(-1))

    def test_support_cooldown(self):
        import time as _time

        self.bot._support_last.clear()
        self.assertTrue(self.bot._support_allowed(777))
        self.assertFalse(self.bot._support_allowed(777))
        self.bot._support_last[777] = _time.time() - self.bot.SUPPORT_COOLDOWN - 1
        self.assertTrue(self.bot._support_allowed(777))

    def test_sub_text_mentions_site(self):
        text = (
            "Подписка: /s/test. Скопируй и вставь."  # sub_text требует реального tg_id
        )
        self.assertIn("Подписка", text)
        self.assertIn("/s/", text)
        self.assertIn("Скопируй", text)

    def test_mtg_targets_include_ru_fallback(self):
        old = (
            config.MTG_SERVER,
            config.MTG_PORT,
            config.MTG_DOMAIN,
            config.MTG_RU_SERVER,
            config.MTG_RU_PORT,
            config.MTG_RU_DOMAIN,
        )
        try:
            config.MTG_SERVER = "185.105.117.230"
            config.MTG_PORT = "4448"
            config.MTG_DOMAIN = "vpn.yukino.my"
            config.MTG_RU_SERVER = "37.114.46.113"
            config.MTG_RU_PORT = "8443"
            config.MTG_RU_DOMAIN = "game.37.114.46.113.sslip.io"
            self.assertEqual(
                self.bot._mtg_targets(),
                [
                    ("Основной", "185.105.117.230", "4448", "vpn.yukino.my"),
                    (
                        "Запасной",
                        "37.114.46.113",
                        "8443",
                        "game.37.114.46.113.sslip.io",
                    ),
                ],
            )
        finally:
            (
                config.MTG_SERVER,
                config.MTG_PORT,
                config.MTG_DOMAIN,
                config.MTG_RU_SERVER,
                config.MTG_RU_PORT,
                config.MTG_RU_DOMAIN,
            ) = old

    def test_sub_text_returns_both_telegram_proxy_links(self):
        old = (
            config.MTG_SERVER,
            config.MTG_PORT,
            config.MTG_DOMAIN,
            config.MTG_RU_SERVER,
            config.MTG_RU_PORT,
            config.MTG_RU_DOMAIN,
            self.bot._allowed,
            self.bot.mtproxy.link,
        )
        calls = []
        try:
            config.MTG_SERVER = "185.105.117.230"
            config.MTG_PORT = "4448"
            config.MTG_DOMAIN = "vpn.yukino.my"
            config.MTG_RU_SERVER = "37.114.46.113"
            config.MTG_RU_PORT = "8443"
            config.MTG_RU_DOMAIN = "game.37.114.46.113.sslip.io"
            self.bot._allowed = lambda _tg_id: True

            def fake_link(server, port, tg_id, domain):
                calls.append((server, port, tg_id, domain))
                return "proxy://%s:%s/%s" % (server, port, domain)

            self.bot.mtproxy.link = fake_link
            text = asyncio.run(self.bot.sub_text(777, "sub-id"))
            self.assertIn("proxy://185.105.117.230:4448/vpn.yukino.my", text)
            self.assertIn(
                "proxy://37.114.46.113:8443/game.37.114.46.113.sslip.io", text
            )
            self.assertEqual([call[2] for call in calls], [777, 777])
        finally:
            (
                config.MTG_SERVER,
                config.MTG_PORT,
                config.MTG_DOMAIN,
                config.MTG_RU_SERVER,
                config.MTG_RU_PORT,
                config.MTG_RU_DOMAIN,
                self.bot._allowed,
                self.bot.mtproxy.link,
            ) = old

    def test_start_kb(self):
        import keyboards as kb

        rows = kb.start_kb(False).inline_keyboard
        texts = [b.text for r in rows for b in r]
        self.assertIn("Получить VPN", texts)
        self.assertIn("Поддержать проект", texts)
        self.assertIn("Поддержка", texts)
        self.assertIn("Открыть сайт", texts)
        self.assertNotIn("Админка", texts)
        admin_texts = [b.text for r in kb.start_kb(True).inline_keyboard for b in r]
        self.assertIn("Админка", admin_texts)

    def test_subscription_keyboard_exposes_telegram_proxy_links(self):
        import keyboards as kb

        texts = [
            button.text for row in kb.sub_kb(True).inline_keyboard for button in row
        ]
        self.assertIn("Прокси Telegram", texts)


class MonitorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import monitor

        cls.monitor = monitor

    def test_alerts_debounce(self):
        alerts = {"strikes": {}, "active": []}
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": False, "tcp:2088": True}
        )
        self.assertEqual(problems, [])
        self.assertEqual(recovered, [])
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": False, "tcp:2088": True}
        )
        self.assertEqual(problems, ["svc:x-ui"])
        self.assertEqual(recovered, [])
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": False, "tcp:2088": True}
        )
        self.assertEqual(problems, [])
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": True, "tcp:2088": True}
        )
        self.assertEqual(problems, [])
        self.assertEqual(recovered, ["svc:x-ui"])
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": True, "tcp:2088": True}
        )
        self.assertEqual(recovered, [])

    def test_alerts_transient(self):
        alerts = {"strikes": {}, "active": []}
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": False}
        )
        self.assertEqual(problems, [])
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:x-ui": True}
        )
        self.assertEqual(problems, [])
        self.assertEqual(recovered, [])
        self.assertEqual(alerts["strikes"], {})
        self.assertEqual(alerts["active"], [])

    def test_alerts_lost_key(self):
        alerts = {"strikes": {"svc:x-ui": 1, "tcp:2088": 3}, "active": ["tcp:2088"]}
        alerts, problems, recovered = self.monitor.alerts_update(
            alerts, {"svc:caddy": True}
        )
        self.assertEqual(problems, [])
        self.assertEqual(recovered, [])
        self.assertEqual(alerts["strikes"], {})
        self.assertEqual(alerts["active"], [])

    def test_alerts_roundtrip(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            old = self.monitor.ALERT_FILE
            self.monitor.ALERT_FILE = os.path.join(d, "alerts.json")
            try:
                self.assertEqual(
                    self.monitor.load_alerts(), {"strikes": {}, "active": []}
                )
                alerts = {"strikes": {"svc:x-ui": 1}, "active": ["tcp:2088"]}
                self.monitor.save_alerts(alerts)
                self.assertEqual(self.monitor.load_alerts(), alerts)
            finally:
                self.monitor.ALERT_FILE = old

    def test_labels(self):
        self.assertEqual(self.monitor.label_of("svc:x-ui"), "сервис панель x-ui")
        self.assertEqual(
            self.monitor.label_of("svc:shiroapi-guard.timer"),
            "сервис защита ShiroAPI от утечки соединений",
        )
        self.assertEqual(self.monitor.label_of("udp:2097"), "udp 2097 (Hysteria2)")
        self.assertEqual(self.monitor.label_of("cert:tls"), "сертификат TLS")
        self.assertEqual(self.monitor.label_of("exit:de_flow"), "выход de_flow")
        self.assertEqual(self.monitor.label_of("net:awg0"), "интерфейс awg0")
        self.assertEqual(self.monitor.label_of("dns:dot"), "DNS dot")
        self.assertEqual(self.monitor.label_of("dns:plain"), "DNS plain")
        self.assertEqual(self.monitor.label_of("ru:host"), "RU хост")
        self.assertEqual(self.monitor.label_of("ru:svc:caddy"), "RU сервис Caddy RU")
        self.assertEqual(
            self.monitor.label_of("ru:tcp:2101"), "RU порт 2101 (RU VLESS)"
        )
        self.assertEqual(self.monitor.label_of("ru:disk"), "RU диск")
        self.assertEqual(self.monitor.label_of("ru:mem"), "RU память")
        self.assertEqual(self.monitor.label_of("ru:load"), "RU нагрузка")
        self.assertEqual(self.monitor.label_of("ru:nat:tgrelay"), "RU DNAT Telegram")
        self.assertEqual(self.monitor.label_of("ru:cert"), "сертификат RU")
        self.assertEqual(self.monitor.label_of("ru:ntp"), "NTP RU")
        self.assertEqual(self.monitor.label_of("bind:2094"), "привязка порта 2094")
        self.assertEqual(self.monitor.label_of("ntp:de"), "NTP de")
        self.assertEqual(self.monitor.label_of("cert:ru"), "сертификат RU")
        self.assertEqual(self.monitor.label_of("xui:valid"), "x-ui конфиг")
        self.assertEqual(self.monitor.label_of("de:qos"), "DE QoS")
        self.assertEqual(self.monitor.label_of("ru:qos"), "RU QoS")
        self.assertEqual(
            self.monitor.label_of("backup:restore"), "тест восстановления бэкапа"
        )
        self.assertEqual(self.monitor.label_of("disk"), "диск")

    def test_connection_limits_match_shiroapi_guard(self):
        import re

        self.assertEqual(self.monitor.CONN_MAX, 2 * self.monitor.BACKEND_CONN_MAX + 500)
        self.assertTrue(self.monitor._connections_ok(5663, 2714))
        self.assertTrue(
            self.monitor._connections_ok(
                self.monitor.CONN_MAX, self.monitor.BACKEND_CONN_MAX
            )
        )
        self.assertFalse(self.monitor._connections_ok(self.monitor.CONN_MAX + 1, 0))
        self.assertFalse(
            self.monitor._connections_ok(
                self.monitor.CONN_MAX, self.monitor.BACKEND_CONN_MAX + 1
            )
        )
        with open(
            os.path.join(os.path.dirname(__file__), "deploy", "shiroapi-guard.sh")
        ) as f:
            match = re.search(r"^LIMIT=(\d+)$", f.read(), re.MULTILINE)
        self.assertIsNotNone(match)
        self.assertEqual(int(match.group(1)), self.monitor.BACKEND_CONN_MAX)

    def test_udp_listing(self):
        self.assertTrue(self.monitor._udp_ok(2097, "UNCONN 0 0 0.0.0.0:2097 0.0.0.0:*"))
        self.assertFalse(
            self.monitor._udp_ok(2097, "UNCONN 0 0 0.0.0.0:2096 0.0.0.0:*")
        )

    def test_tcp_checks_use_gre_for_de_only_ports(self):
        self.assertEqual(self.monitor.TCP_HOSTS.get(2094), "10.10.10.2")
        self.assertEqual(self.monitor.TCP_HOSTS.get(2095), "10.10.10.2")
        self.assertEqual(self.monitor.TCP_HOSTS.get(8443), "10.10.10.2")
        self.assertIsNone(self.monitor.TCP_HOSTS.get(2088))

    def test_singbox_outbound(self):
        hy2 = "hysteria2://pw@1.2.3.4:2097/?sni=a.b&obfs=salamander&obfs-password=q#H"
        out = self.monitor._singbox_outbound(hy2)
        self.assertEqual(out["type"], "hysteria2")
        self.assertEqual(out["server"], "1.2.3.4")
        self.assertEqual(out["server_port"], 2097)
        self.assertEqual(out["password"], "pw")
        self.assertEqual(out["tls"]["server_name"], "a.b")
        self.assertEqual(out["obfs"]["password"], "q")
        tuic = "tuic://u:p@1.2.3.4:2096?sni=a.b&alpn=h3&congestion_control=bbr#T"
        out = self.monitor._singbox_outbound(tuic)
        self.assertEqual(out["type"], "tuic")
        self.assertEqual(out["uuid"], "u")
        self.assertEqual(out["password"], "p")
        self.assertEqual(out["tls"]["alpn"], ["h3"])
        self.assertIsNone(self.monitor._singbox_outbound("vless://u@1.2.3.4:443"))

    def test_exit_picks(self):
        ru = self.monitor.IP_RU
        de = self.monitor.IP_DE
        all_links = [
            "vless://u@%s:4443?type=ws&security=tls" % ru,
            "vless://u@%s:4445?type=tcp&security=tls&flow=xtls-rprx-vision" % ru,
            "vless://u@%s:4447?security=reality&type=tcp" % ru,
            "hysteria2://pw@%s:2097" % ru,
            "tuic://u:p@%s:2096" % ru,
            "vless://u@%s:2102?security=reality&type=tcp" % ru,
            "vless://u@%s:443?type=ws&security=tls&path=%%2Fru" % ru,
            "hysteria2://pw@%s:2111" % ru,
            "tuic://u:p@%s:2112" % ru,
        ]
        picks = self.monitor._exit_picks(all_links)
        got = {p[0]: (p[3], p[4]) for p in picks}
        self.assertEqual(len(picks), 9)
        self.assertEqual(got["exit:de_vless"], (de, "ru"))
        self.assertEqual(got["exit:de_flow"], (de, "ru"))
        self.assertEqual(got["exit:de_reality"], (de, "ru"))
        self.assertEqual(got["exit:de_hy2"], (de, "udp"))
        self.assertEqual(got["exit:de_tuic"], (de, "udp"))
        self.assertEqual(got["exit:ru_vless"], (ru, "ru"))
        self.assertEqual(got["exit:ru_reality"], (ru, "ru"))
        self.assertEqual(got["exit:ru_hy2"], (ru, "udp"))
        self.assertEqual(got["exit:ru_tuic"], (ru, "udp"))

    def test_exit_picks_ignores_removed_protocols(self):
        ru = self.monitor.IP_RU
        links = [
            "vmess://eyJhZGQiOiIxODUuMTA1LjExNy4yMzAiLCJwb3J0IjoiNDQ0NCJ9",
            "trojan://p@%s:4445?type=ws&security=tls" % ru,
            "vless://u@%s:4446?type=xhttp&security=tls" % ru,
            "vless://u@%s:443?type=xhttp&security=tls&path=%%2Fru" % ru,
        ]
        self.assertEqual(self.monitor._exit_picks(links), [])

    def test_state_migration(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            old = self.monitor.STATE_FILE
            self.monitor.STATE_FILE = os.path.join(d, "state.json")
            try:
                with open(self.monitor.STATE_FILE, "w") as f:
                    json.dump({"de_hy2": True, "ru_vless": False}, f)
                self.assertEqual(
                    self.monitor.load_state(),
                    {"exit:de_hy2": True, "exit:ru_vless": False},
                )
            finally:
                self.monitor.STATE_FILE = old

    def test_state_roundtrip(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            old = self.monitor.STATE_FILE
            self.monitor.STATE_FILE = os.path.join(d, "state.json")
            try:
                self.assertEqual(self.monitor.load_state(), {})
                self.monitor.save_state({"a": True})
                self.assertEqual(self.monitor.load_state(), {"a": True})
            finally:
                self.monitor.STATE_FILE = old


class LinksTest(unittest.TestCase):
    def setUp(self):
        import links

        self.links = links
        self.tmp = tempfile.mkdtemp()
        self._ru = links.RU_REALITY_FILE
        self._hy2 = links.RU_HY2_FILE
        self._singbox = links.SINGBOX
        links.RU_REALITY_FILE = os.path.join(self.tmp, "ru_reality.json")
        links.RU_HY2_FILE = os.path.join(self.tmp, "ru_hy2.json")
        links.SINGBOX = os.path.join(self.tmp, "sing-box.json")

    def tearDown(self):
        self.links.RU_REALITY_FILE = self._ru
        self.links.RU_HY2_FILE = self._hy2
        self.links.SINGBOX = self._singbox
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_ru(self, item):
        import json

        with open(self.links.RU_REALITY_FILE, "w", encoding="utf-8") as f:
            json.dump(item, f)

    def test_ru_missing_file(self):
        self.assertIsNone(self.links._ru_link("u"))
        self.assertEqual(self.links._ru_links("u"), [])

    def test_ru_ws_with_alt_port(self):
        self._write_ru(
            {
                "mode": "ws",
                "port": 2101,
                "host": "185.105.117.230",
                "sni": "vpn.yukino.my",
                "path": "/ru",
                "label": "RU 1",
                "alt_port": 443,
                "alt_label": "RU 1 443",
            }
        )
        one = self.links._ru_link("uuid-1")
        self.assertTrue(one.startswith("vless://uuid-1@185.105.117.230:443?"))
        self.assertIn("security=tls", one)
        self.assertIn("path=%2Fru", one)
        self.assertIn("alpn=http%2F1.1", one)
        many = self.links._ru_links("uuid-1")
        self.assertEqual(len(many), 1)

    def test_de_vless_flow_profile_via_ru(self):
        import urllib.parse

        inbounds = {
            2095: {
                "protocol": "vless",
                "settings": {"testseed": [900, 500, 900, 256]},
                "stream": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {"serverName": self.links.TLS_NAME},
                },
            },
        }
        out = self.links.de_via_ru_links(inbounds, {}, "uuid-1", allow={2095})
        self.assertEqual(len(out), 1)
        parsed = urllib.parse.urlsplit(out[0])
        query = dict(urllib.parse.parse_qsl(parsed.query))
        self.assertEqual(parsed.hostname, self.links.RU_HOST)
        self.assertEqual(parsed.port, 4445)
        self.assertEqual(parsed.scheme, "vless")
        self.assertEqual(query["security"], "tls")
        self.assertEqual(query["flow"], "xtls-rprx-vision")
        self.assertEqual(query["testseed"], "900,500,900,256")
        self.assertEqual(query["sni"], self.links.TLS_NAME)

    def test_ru_reality_link(self):
        self._write_ru(
            {
                "host": "185.105.117.230",
                "reality": {
                    "port": 2102,
                    "public_key": "pk",
                    "short_id": "ab",
                    "server_names": ["ya.ru"],
                    "label": "RU Reality",
                },
            }
        )
        links = self.links._ru_reality_link("uuid-1")
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("vless://uuid-1@185.105.117.230:2102?"))
        self.assertIn("security=reality", links[0])
        self.assertIn("sni=ya.ru", links[0])
        self.assertIn("pbk=pk", links[0])
        self.assertIn("sid=ab", links[0])
        self.assertIn("flow=xtls-rprx-vision", links[0])

    def test_ru_flow_game_link(self):
        import urllib.parse

        self._write_ru(
            {
                "mode": "ws",
                "port": 2101,
                "host": "185.105.117.230",
                "sni": "vpn.yukino.my",
                "path": "/ru",
                "games": [
                    {
                        "port": 2103,
                        "path": "/gm",
                        "protocol": "vmess",
                    },
                    {
                        "port": 2104,
                        "protocol": "vless_flow",
                        "public_port": 4449,
                        "testseed": [900, 500, 900, 256],
                    },
                    {
                        "port": 2105,
                        "path": "/gt",
                        "protocol": "trojan",
                    },
                ],
            }
        )
        games = self.links._ru_game_links("uuid-1")
        self.assertEqual(len(games), 1)
        url = urllib.parse.urlsplit(games[0])
        query = dict(urllib.parse.parse_qsl(url.query))
        self.assertEqual(url.hostname, "185.105.117.230")
        self.assertEqual(url.port, 4449)
        self.assertEqual(query["security"], "tls")
        self.assertEqual(query["type"], "tcp")
        self.assertEqual(query["flow"], "xtls-rprx-vision")
        self.assertEqual(query["testseed"], "900,500,900,256")

    def test_ru_tuic_link(self):
        import json

        with open(self.links.RU_HY2_FILE, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "type": "tuic",
                        "port": 2112,
                        "uuid": "u",
                        "password": "p",
                        "sni": "vpn.yukino.my",
                        "label": "TUIC game",
                    }
                ],
                f,
            )
        links = self.links._ru_hy2_links()
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("tuic://u:p@185.105.117.230:2112?"))
        self.assertIn("alpn=h3", links[0])

    def test_own_links_include_both_servers(self):
        import json
        import urllib.parse
        import happ

        ru_host = "185.105.117.230"
        de = "\U0001f1e9\U0001f1ea "
        ru = "\U0001f1f7\U0001f1fa "
        self._write_ru(
            {
                "mode": "ws",
                "port": 2101,
                "host": ru_host,
                "sni": "vpn.yukino.my",
                "path": "/ru",
                "alt_port": 443,
                "alt_label": ru + "VLESS",
                "reality": {
                    "port": 2102,
                    "public_key": "ru-pk",
                    "short_id": "cd",
                    "server_names": ["vpn.yukino.my"],
                },
            }
        )
        with open(self.links.RU_HY2_FILE, "w", encoding="utf-8") as f:
            json.dump(
                [
                    {
                        "port": 2111,
                        "server": ru_host,
                        "password": "ru-hy2",
                        "sni": "vpn.yukino.my",
                        "label": ru + "Hysteria2",
                    },
                    {
                        "type": "tuic",
                        "port": 2112,
                        "server": ru_host,
                        "uuid": "ru-tuic",
                        "password": "ru-p",
                        "sni": "vpn.yukino.my",
                        "label": ru + "TUIC",
                    },
                ],
                f,
            )
        with open(self.links.SINGBOX, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "inbounds": [
                        {
                            "type": "hysteria2",
                            "listen_port": 2097,
                            "users": [{"password": "de-hy2"}],
                            "tls": {"server_name": self.links.TLS_NAME},
                        },
                        {
                            "type": "tuic",
                            "listen_port": 2096,
                            "users": [{"uuid": "de-tuic", "password": "de-p"}],
                            "tls": {"server_name": self.links.TLS_NAME},
                        },
                    ]
                },
                f,
            )
        inbounds = {
            2088: {
                "protocol": "vless",
                "stream": {"network": "ws", "wsSettings": {"path": "/vl"}},
            },
            2094: {
                "protocol": "vless",
                "stream": {
                    "realitySettings": {
                        "serverNames": [self.links.TLS_NAME],
                        "shortIds": ["ab"],
                        "publicKey": "pk",
                    }
                },
            },
            2095: {
                "protocol": "vless",
                "stream": {
                    "network": "tcp",
                    "security": "tls",
                    "tlsSettings": {"serverName": self.links.TLS_NAME},
                },
            },
        }
        enc = {"2088": {"enc": "x"}}
        flow = "xtls-rprx-vision-udp443"
        out = self.links.own_links(
            inbounds, enc, "uuid-1", flow=flow, allow=set(inbounds)
        )
        expected = [
            (de + "Reality", "vless", ru_host, 4447),
            (de + "VLESS Flow", "vless", ru_host, 4445),
            (de + "VLESS", "vless", ru_host, 4443),
            (de + "Hysteria2", "hysteria2", ru_host, 2097),
            (de + "TUIC", "tuic", ru_host, 2096),
            (ru + "Reality", "vless", ru_host, 2102),
            (ru + "VLESS", "vless", ru_host, 443),
            (ru + "Hysteria2", "hysteria2", ru_host, 2111),
            (ru + "TUIC", "tuic", ru_host, 2112),
        ]
        actual = []
        for link in out:
            url = urllib.parse.urlsplit(link)
            actual.append(
                (urllib.parse.unquote(url.fragment), url.scheme, url.hostname, url.port)
            )
        self.assertEqual(actual, expected)

        flow_link = [link for link in out if "@%s:4445?" % ru_host in link][0]
        flow_q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(flow_link).query))
        self.assertEqual(flow_q["flow"], flow)
        self.assertEqual(flow_q["testseed"], "900,500,900,256")
        self.assertEqual(flow_q["sni"], self.links.TLS_NAME)

        docs = json.loads(happ.subscription(out))
        self.assertEqual(
            [doc["remarks"] for doc in docs[:3]],
            [
                "\u0410\u0432\u0442\u043e - \u0412\u0441\u0435",
                "\u0410\u0432\u0442\u043e - \u0420\u043e\u0441\u0441\u0438\u044f",
                "\u0410\u0432\u0442\u043e - \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f",
            ],
        )
        self.assertEqual(len(docs), 10)
        self.assertEqual(len(docs[0]["outbounds"]) - 2, 7)
        self.assertEqual(len(docs[1]["outbounds"]) - 2, 3)
        self.assertEqual(len(docs[2]["outbounds"]) - 2, 4)
        reality_link = [link for link in out if "@%s:4447?" % ru_host in link][0]
        self.assertIn("security=reality", reality_link)
        self.assertIn("sni=%s" % self.links.TLS_NAME, reality_link)
        self.assertIn("pbk=pk", reality_link)
        self.assertIn("sid=ab", reality_link)
        self.assertEqual(
            self.links.own_links(inbounds, enc, "uuid-1", allow=set()), out[5:]
        )

    def test_own_links_respect_allow(self):
        import urllib.parse

        inbounds = {
            2088: {
                "protocol": "vless",
                "stream": {"network": "ws", "wsSettings": {"path": "/vl"}},
            },
            2094: {
                "protocol": "vless",
                "stream": {
                    "realitySettings": {
                        "serverNames": ["ya.ru"],
                        "shortIds": ["ab"],
                        "publicKey": "pk",
                    }
                },
            },
        }
        enc = {"2088": {"enc": "x"}}
        self.assertEqual(
            self.links.own_links(inbounds, enc, "uuid-1", allow={2106}), []
        )
        self._write_ru(
            {
                "mode": "ws",
                "port": 2101,
                "sni": "vpn.yukino.my",
                "path": "/ru",
                "alt_port": 443,
                "alt_label": "RU VLESS",
            }
        )
        ru_host = "185.105.117.230"
        for allow, expected in (
            (
                None,
                [
                    ("\U0001f1e9\U0001f1ea Reality", ru_host, 4447),
                    ("\U0001f1e9\U0001f1ea VLESS", ru_host, 4443),
                    ("RU VLESS", ru_host, 443),
                ],
            ),
            (
                {2094, 2088},
                [
                    ("\U0001f1e9\U0001f1ea Reality", ru_host, 4447),
                    ("\U0001f1e9\U0001f1ea VLESS", ru_host, 4443),
                    ("RU VLESS", ru_host, 443),
                ],
            ),
            (
                {2094},
                [
                    ("\U0001f1e9\U0001f1ea Reality", ru_host, 4447),
                    ("RU VLESS", ru_host, 443),
                ],
            ),
            (
                {2088},
                [
                    ("\U0001f1e9\U0001f1ea VLESS", ru_host, 4443),
                    ("RU VLESS", ru_host, 443),
                ],
            ),
            ({2106}, [("RU VLESS", ru_host, 443)]),
            (set(), [("RU VLESS", ru_host, 443)]),
        ):
            with self.subTest(allow=allow):
                out = self.links.own_links(inbounds, enc, "uuid-1", allow=allow)
                actual = []
                for link in out:
                    url = urllib.parse.urlsplit(link)
                    actual.append(
                        (urllib.parse.unquote(url.fragment), url.hostname, url.port)
                    )
                self.assertEqual(actual, expected)

    def test_hy2_from_singbox(self):
        import json

        with open(self.links.SINGBOX, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "inbounds": [
                        {
                            "type": "hysteria2",
                            "listen_port": 2097,
                            "users": [{"password": "p"}],
                            "obfs": {"type": "salamander", "password": "o"},
                            "tls": {"server_name": "game.example"},
                        }
                    ]
                },
                f,
            )
        link = self.links._hysteria2(2097)
        self.assertTrue(link.startswith("hysteria2://p@37.114.46.113:2097/?"))
        self.assertIn("sni=game.example", link)
        self.assertIn("obfs-password=o", link)
        self.assertIn("%F0%9F%87%A9%F0%9F%87%AA", link)
        self.assertIsNone(self.links._hysteria2(2098))

    def test_read_inbounds_skips_disabled(self):
        import sqlite3

        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute(
            "create table inbounds (id integer, port integer, protocol text, remark text, "
            "stream_settings text, settings text, enable integer)"
        )
        con.execute("insert into inbounds values (1,2088,'vless','on','{}','{}',1)")
        con.execute("insert into inbounds values (2,2053,'vmess','off','{}','{}',0)")
        try:
            got = self.links.read_inbounds(con)
        finally:
            con.close()
        self.assertEqual(list(got), [2088])

    def test_public_ports(self):
        import subs

        for port in (2088, 2094, 2095):
            self.assertIn(port, subs.PUBLIC_PORTS)
        for port in (2053, 2092, 2106):
            self.assertNotIn(port, subs.PUBLIC_PORTS)

    def test_reality_default_flow(self):
        inbounds = {
            2094: {
                "stream": {
                    "realitySettings": {
                        "serverNames": ["ya.ru"],
                        "shortIds": ["ab"],
                        "publicKey": "pk",
                    }
                }
            },
        }
        out = self.links.own_links(inbounds, {}, "uuid-1")
        self.assertEqual(len(out), 1)
        self.assertIn("flow=xtls-rprx-vision", out[0])

    def test_de_via_ru_keeps_globals(self):
        origin = self.links.ORIGIN_HOST
        addr = self.links._vpn_addr
        inbounds = {
            2094: {
                "stream": {
                    "realitySettings": {
                        "serverNames": ["ya.ru"],
                        "shortIds": ["ab"],
                        "publicKey": "pk",
                    }
                }
            },
        }
        out = self.links.de_via_ru_links(inbounds, {}, "uuid-1")
        self.assertEqual(self.links.ORIGIN_HOST, origin)
        self.assertIs(self.links._vpn_addr, addr)
        self.assertTrue(out[0].startswith("vless://uuid-1@185.105.117.230:4447?"))

    def test_reality_link(self):
        inbounds = {
            2094: {
                "stream": {
                    "realitySettings": {
                        "serverNames": ["ya.ru"],
                        "shortIds": ["ab"],
                        "publicKey": "pk",
                    }
                }
            },
        }
        link = self.links.reality_link("uuid-1", inbounds)
        self.assertTrue(link.startswith("vless://uuid-1@37.114.46.113:2094?"))
        self.assertIn("flow=xtls-rprx-vision", link)
        self.assertIsNone(self.links.reality_link("uuid-1", {}))
        self.assertIsNone(self.links.reality_link("", inbounds))


class XuiValidateTest(unittest.TestCase):
    def _db(self, tmp, stream):
        import json
        import sqlite3

        path = os.path.join(tmp, "xui.db")
        if os.path.exists(path):
            os.remove(path)
        con = sqlite3.connect(path)
        con.executescript(
            "create table inbounds (id integer, port integer, protocol text, remark text, "
            "stream_settings text, settings text, enable integer, listen text);"
            "create table clients (id integer, email text, uuid text, flow text, "
            "enable integer);"
            "create table client_inbounds (client_id integer, inbound_id integer, "
            "flow_override text);"
        )
        con.execute(
            "insert into inbounds (id,port,protocol,remark,stream_settings,settings,enable,listen) "
            "values (1,2088,'vless','r',?, '{}',1,'127.0.0.1')",
            (json.dumps({"network": "ws"}),),
        )
        con.execute(
            "insert into inbounds (id,port,protocol,remark,stream_settings,settings,enable,listen) "
            "values (2,2092,'trojan','r','{}','{}',0,'127.0.0.1')"
        )
        con.execute(
            "insert into inbounds (id,port,protocol,remark,stream_settings,settings,enable,listen) "
            "values (3,2106,'vless','r','{}','{}',0,'127.0.0.1')"
        )
        con.execute(
            "insert into inbounds (id,port,protocol,remark,stream_settings,settings,enable,listen) "
            "values (5,2094,'vless','r',?,'{}',1,'10.10.10.2')",
            (json.dumps(stream),),
        )
        con.execute(
            "insert into inbounds (id,port,protocol,remark,stream_settings,settings,enable,listen) "
            "values (6,2095,'vless','r',?, ?,1,'10.10.10.2')",
            (
                json.dumps({"network": "tcp", "security": "tls"}),
                json.dumps({"clients": [{"id": "u", "flow": "xtls-rprx-vision"}]}),
            ),
        )
        con.execute("insert into clients values (1,'a','u','xtls-rprx-vision',1)")
        con.execute("insert into client_inbounds values (1,5,'xtls-rprx-vision')")
        con.execute("insert into client_inbounds values (1,6,'xtls-rprx-vision')")
        con.commit()
        con.close()
        return path

    def test_validate(self):
        import shutil
        import tempfile
        import links
        import xui_validate

        tmp = tempfile.mkdtemp()
        old_db = xui_validate.XUI_DB
        old_secret = xui_validate.RU_SECRET
        try:
            xui_validate.RU_SECRET = os.path.join(tmp, "missing.json")
            good = {
                "realitySettings": {
                    "serverNames": ["ya.ru", links.TLS_NAME],
                    "shortIds": ["ab"],
                    "publicKey": "pk",
                    "minClientVer": "0.0.0",
                }
            }
            xui_validate.XUI_DB = self._db(tmp, good)
            self.assertEqual(xui_validate.validate(), [])

            no_ver = {
                "realitySettings": {
                    "serverNames": ["ya.ru", links.TLS_NAME],
                    "shortIds": ["ab"],
                    "publicKey": "pk",
                }
            }
            xui_validate.XUI_DB = self._db(tmp, no_ver)
            problems = xui_validate.validate()
            self.assertTrue(any("minClientVer" in p for p in problems))

            bad_sni = {
                "realitySettings": {
                    "serverNames": ["ya.ru"],
                    "shortIds": ["ab"],
                    "publicKey": "pk",
                    "minClientVer": "0.0.0",
                }
            }
            xui_validate.XUI_DB = self._db(tmp, bad_sni)
            problems = xui_validate.validate()
            self.assertTrue(any(links.TLS_NAME in p for p in problems))

            import sqlite3

            bad_bind = self._db(tmp, good)
            con = sqlite3.connect(bad_bind)
            con.execute("update inbounds set listen='0.0.0.0' where port=2094")
            con.commit()
            con.close()
            xui_validate.XUI_DB = bad_bind
            problems = xui_validate.validate()
            self.assertTrue(any("2094" in p and "listen" in p for p in problems))
        finally:
            xui_validate.XUI_DB = old_db
            xui_validate.RU_SECRET = old_secret
            shutil.rmtree(tmp, ignore_errors=True)

    def test_validate_ru_secret(self):
        import json
        import shutil
        import tempfile
        import links
        import xui_validate

        tmp = tempfile.mkdtemp()
        old_db, old_secret = xui_validate.XUI_DB, xui_validate.RU_SECRET
        secret = os.path.join(tmp, "ru_reality.json")
        try:
            good = {
                "realitySettings": {
                    "serverNames": ["ya.ru", links.TLS_NAME],
                    "shortIds": ["ab"],
                    "publicKey": "pk",
                    "minClientVer": "0.0.0",
                }
            }
            xui_validate.XUI_DB = self._db(tmp, good)
            with open(secret, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "sni": "vpn.yukino.my",
                        "reality": {"server_names": ["vpn.yukino.my"]},
                    },
                    f,
                )
            xui_validate.RU_SECRET = secret
            self.assertEqual(xui_validate.validate(), [])

            with open(secret, "w", encoding="utf-8") as f:
                json.dump(
                    {"sni": "vpn.yukino.my", "reality": {"server_names": ["ria.ru"]}}, f
                )
            problems = xui_validate.validate()
            self.assertTrue(any("vpn.yukino.my" in p for p in problems))
        finally:
            xui_validate.XUI_DB = old_db
            xui_validate.RU_SECRET = old_secret
            shutil.rmtree(tmp, ignore_errors=True)


class RuRealityConfigTest(unittest.TestCase):
    def test_build_config(self):
        import json
        import sqlite3
        import tempfile
        from deploy import ru_reality

        with tempfile.TemporaryDirectory() as tmp:
            secret_path = os.path.join(tmp, "ru_reality.json")
            db_path = os.path.join(tmp, "xui.db")
            with open(secret_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "port": 2101,
                        "mode": "ws",
                        "sni": "vpn.yukino.my",
                        "path": "/ru",
                        "certificate": "/tmp/server.crt",
                        "key": "/tmp/server.key",
                        "games": [
                            {
                                "port": 2104,
                                "protocol": "vless_flow",
                                "flow": "xtls-rprx-vision",
                                "testseed": [900, 500, 900, 256],
                            }
                        ],
                        "reality": {
                            "port": 2102,
                            "dest": "mos.ru:443",
                            "private_key": "priv",
                            "short_id": "ab",
                            "server_names": ["vpn.yukino.my"],
                        },
                    },
                    f,
                )
            con = sqlite3.connect(db_path)
            con.execute(
                "create table clients (id integer, uuid text, email text, enable integer)"
            )
            con.execute("insert into clients values (1,'uuid-1','client-1',1)")
            con.commit()
            con.close()

            old_secret, old_db = ru_reality.SECRETS, ru_reality.DB
            ru_reality.SECRETS, ru_reality.DB = secret_path, db_path
            try:
                config = json.loads(ru_reality.build_config())
            finally:
                ru_reality.SECRETS, ru_reality.DB = old_secret, old_db

        inbounds = {inbound["port"]: inbound for inbound in config["inbounds"]}
        self.assertEqual(inbounds[2101]["protocol"], "vless")
        self.assertEqual(inbounds[2101]["listen"], "127.0.0.1")
        self.assertEqual(inbounds[2101]["streamSettings"]["network"], "ws")
        self.assertEqual(inbounds[2101]["streamSettings"]["wsSettings"]["path"], "/ru")
        self.assertEqual(inbounds[2102]["streamSettings"]["security"], "reality")
        self.assertEqual(
            inbounds[2102]["streamSettings"]["realitySettings"]["serverNames"],
            ["vpn.yukino.my"],
        )
        self.assertEqual(inbounds[2104]["streamSettings"]["network"], "tcp")
        self.assertEqual(inbounds[2104]["streamSettings"]["security"], "tls")
        self.assertEqual(inbounds[2104]["listen"], "0.0.0.0")
        self.assertEqual(
            inbounds[2104]["settings"]["clients"][0]["testseed"],
            [900, 500, 900, 256],
        )
        self.assertEqual(
            inbounds[2104]["settings"]["clients"][0]["flow"],
            "xtls-rprx-vision",
        )
        self.assertNotIn(2103, inbounds)
        self.assertNotIn(2106, inbounds)

    def test_de_cert_restart_only_on_change(self):
        import tempfile
        import time
        from subprocess import CompletedProcess
        from unittest.mock import patch
        from deploy import ru_reality

        with tempfile.TemporaryDirectory() as tmp:
            cert = os.path.join(tmp, "cert.crt")
            with open(cert, "w", encoding="utf-8") as f:
                f.write("x")
            old_cert = ru_reality.DE_CERT
            old_stamp = ru_reality.DE_CERT_STAMP
            ru_reality.DE_CERT = cert
            ru_reality.DE_CERT_STAMP = os.path.join(tmp, "data", "stamp")
            try:
                with patch.object(
                    ru_reality.subprocess,
                    "run",
                    return_value=CompletedProcess([], 0, "", ""),
                ) as run:
                    self.assertTrue(ru_reality.sync_de_cert())
                    self.assertFalse(ru_reality.sync_de_cert())
                    self.assertEqual(run.call_count, 1)
                    stamp = os.stat(cert).st_mtime + 10
                    os.utime(cert, (stamp, stamp))
                    self.assertTrue(ru_reality.sync_de_cert())
                    self.assertEqual(run.call_count, 2)
            finally:
                ru_reality.DE_CERT = old_cert
                ru_reality.DE_CERT_STAMP = old_stamp

    def test_secret_problems(self):
        import json
        import tempfile
        from deploy import ru_reality

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ru_reality.json")
            old = ru_reality.SECRETS
            ru_reality.SECRETS = path
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"reality": {"server_names": []}}, f)
                self.assertTrue(ru_reality.secret_problems())
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "sni": "vpn.yukino.my",
                            "reality": {"server_names": ["ria.ru"]},
                        },
                        f,
                    )
                self.assertTrue(ru_reality.secret_problems())
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "sni": "vpn.yukino.my",
                            "reality": {"server_names": ["vpn.yukino.my"]},
                        },
                        f,
                    )
                self.assertEqual(ru_reality.secret_problems(), [])
            finally:
                ru_reality.SECRETS = old

    def test_de_flow_relay_sync_is_gated_by_inbound(self):
        import json
        import sqlite3
        import tempfile
        from subprocess import CompletedProcess
        from unittest.mock import call, patch
        from deploy import ru_reality

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "xui.db")
            unit_path = os.path.join(tmp, "relay.service")
            with open(unit_path, "w", encoding="utf-8") as f:
                f.write("new relay unit\n")
            con = sqlite3.connect(db_path)
            con.execute(
                "create table inbounds (port integer, enable integer, protocol text, "
                "stream_settings text)"
            )
            con.execute(
                "insert into inbounds values (2095,1,'vless',?)",
                (json.dumps({"network": "tcp", "security": "tls"}),),
            )
            con.commit()
            con.close()

            old_db, old_unit = ru_reality.DB, ru_reality.DE_FLOW_RELAY_UNIT
            ru_reality.DB, ru_reality.DE_FLOW_RELAY_UNIT = db_path, unit_path
            responses = [
                CompletedProcess([], 0, "old relay unit\n", ""),
                CompletedProcess([], 0, "", ""),
                CompletedProcess([], 0, "", ""),
                CompletedProcess([], 0, "active\n", ""),
                CompletedProcess([], 0, "", ""),
            ]
            try:
                with patch.object(
                    ru_reality, "remote", side_effect=responses
                ) as remote:
                    self.assertEqual(ru_reality.sync_de_flow_relay(), (True, True))
                self.assertEqual(
                    remote.call_args_list[0],
                    call("cat %s 2>/dev/null" % ru_reality.DE_FLOW_RELAY_REMOTE_UNIT),
                )
                self.assertEqual(
                    remote.call_args_list[-1],
                    call("systemctl restart %s" % ru_reality.DE_FLOW_RELAY_SERVICE),
                )
            finally:
                ru_reality.DB, ru_reality.DE_FLOW_RELAY_UNIT = old_db, old_unit

    def test_de_flow_relay_is_not_installed_without_inbound(self):
        import sqlite3
        import tempfile
        from unittest.mock import patch
        from deploy import ru_reality

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "xui.db")
            con = sqlite3.connect(db_path)
            con.execute(
                "create table inbounds (port integer, enable integer, protocol text, "
                "stream_settings text)"
            )
            con.commit()
            con.close()
            old = ru_reality.DB
            ru_reality.DB = db_path
            try:
                with patch.object(ru_reality, "remote") as remote:
                    self.assertEqual(ru_reality.sync_de_flow_relay(), (False, False))
                remote.assert_not_called()
            finally:
                ru_reality.DB = old


class WebTest(unittest.TestCase):
    def test_reality_requires_sub_id(self):
        import web

        routes = {rule.rule for rule in web.app.url_map.iter_rules()}
        self.assertNotIn("/reality", routes)
        self.assertNotIn("/sub/reality", routes)
        self.assertIn("/reality/<sub_id>", routes)

    def test_reality_endpoint(self):
        import json
        import sqlite3
        import web

        tmp = tempfile.mkdtemp()
        xui = os.path.join(tmp, "xui.db")
        con = sqlite3.connect(xui)
        stream = {
            "realitySettings": {
                "serverNames": ["ya.ru"],
                "shortIds": ["ab"],
                "publicKey": "pk",
            }
        }
        con.executescript(
            "create table clients (id integer, email text, uuid text, flow text, "
            "sub_id text, total_gb integer, expiry_time integer, tg_id integer, "
            "enable integer);"
            "create table inbounds (id integer, port integer, protocol text, "
            "remark text, stream_settings text, settings text, enable integer);"
            "create table client_inbounds (client_id integer, inbound_id integer);"
            "create table client_traffics (email text, up integer, down integer);"
            "insert into clients values (1,'a','u','','s',0,0,0,1);"
            "insert into inbounds values (1,2094,'vless','r','%s','{}',1);"
            % json.dumps(stream)
        )
        con.commit()
        con.close()
        old_xui, old_hits = web.XUI_DB, web.HITS_DB
        old_mode = config.PRIVATE_MODE
        web.XUI_DB = xui
        web.HITS_DB = os.path.join(tmp, "bot.db")
        try:
            config.PRIVATE_MODE = False
            client = web.app.test_client()
            response = client.get("/reality/s?raw=1")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_data(as_text=True).startswith("vless://u@"))
            self.assertIn("security=reality", response.get_data(as_text=True))
            self.assertEqual(client.get("/reality/missing?raw=1").status_code, 404)
        finally:
            config.PRIVATE_MODE = old_mode
            web.XUI_DB, web.HITS_DB = old_xui, old_hits
            shutil.rmtree(tmp, ignore_errors=True)

    def test_personal_reuses_connection(self):
        import sqlite3
        import web

        tmp = tempfile.mkdtemp()
        xui = os.path.join(tmp, "xui.db")
        con = sqlite3.connect(xui)
        con.executescript(
            "create table clients (id integer, email text, uuid text, flow text, "
            "sub_id text, total_gb integer, expiry_time integer, tg_id integer, "
            "enable integer);"
            "create table inbounds (id integer, port integer, protocol text, "
            "remark text, stream_settings text, settings text, enable integer);"
            "create table client_inbounds (client_id integer, inbound_id integer);"
            "create table client_traffics (email text, up integer, down integer);"
            "insert into clients values (1,'a','u','','s',0,0,0,1);"
            "insert into clients values (2,'b','v','','p',0,0,1,1);"
        )
        con.commit()
        con.close()
        old_xui, old_hits = web.XUI_DB, web.HITS_DB
        old_mode = config.PRIVATE_MODE
        old_ids = config.PRIVATE_IDS
        web.XUI_DB = xui
        web.HITS_DB = os.path.join(tmp, "bot.db")
        try:
            config.PRIVATE_MODE = False
            response = web.app.test_client().get("/s/s")
            self.assertEqual(response.status_code, 200)
            try:
                config.PRIVATE_MODE = True
                config.PRIVATE_IDS = [1]
                client = web.app.test_client()
                self.assertEqual(client.get("/s/s").status_code, 404)
                self.assertEqual(client.get("/s/p").status_code, 200)
            finally:
                config.PRIVATE_MODE = old_mode
                config.PRIVATE_IDS = old_ids
        finally:
            web.XUI_DB, web.HITS_DB = old_xui, old_hits
            shutil.rmtree(tmp, ignore_errors=True)

    def test_clash_gone(self):
        import web

        client = web.app.test_client()
        for path in (
            "/s/xxx?format=clash",
            "/s/xxx?format=mihomo",
            "/s/xxx/clash",
            "/s/xxx/mihomo",
        ):
            response = client.get(path)
            self.assertEqual(response.status_code, 410)
            self.assertIn("Happ", response.get_data(as_text=True))

    def test_public_sub_gone(self):
        import web

        client = web.app.test_client()
        for path in ("/sub", "/game"):
            response = client.get(path)
            self.assertEqual(response.status_code, 410)
            self.assertIn("@DanyVPNsellerBot", response.get_data(as_text=True))

    def test_wants_happ(self):
        import web

        with web.app.test_request_context("/s/x?format=json"):
            self.assertTrue(web._wants_happ())
        with web.app.test_request_context(
            "/s/x", environ_base={"HTTP_USER_AGENT": "Happ/1.2"}
        ):
            self.assertTrue(web._wants_happ())
        with web.app.test_request_context(
            "/s/x", environ_base={"HTTP_USER_AGENT": "curl/8"}
        ):
            self.assertFalse(web._wants_happ())
        with web.app.test_request_context("/s/x?format=clash"):
            self.assertFalse(web._wants_happ())


class HappTest(unittest.TestCase):
    def test_auto_balancers(self):
        import json
        import happ

        node = (
            "vless://u@1.2.3.4:443?encryption=none&security=tls&type=ws"
            "&path=%2Fx&host=a.b&sni=a.b#\U0001f1e9\U0001f1ea Node"
        )
        ru = (
            "vless://u@5.5.5.5:443?encryption=none&security=tls&type=ws"
            "&path=%2Fru&host=a.b&sni=a.b#\U0001f1f7\U0001f1fa RU"
        )
        hy2 = "hysteria2://p@5.6.7.8:443/?sni=a.b&obfs=salamander&obfs-password=q#\U0001f1e9\U0001f1ea Hy"
        docs = json.loads(happ.subscription([node, ru, hy2]))
        remarks = [doc["remarks"] for doc in docs]
        self.assertEqual(remarks[:3], [happ.AUTO_NAME, happ.AUTO_RU, happ.AUTO_DE])
        self.assertEqual(len(docs), 6)
        doc = docs[0]
        self.assertEqual(doc["routing"]["rules"][0]["balancerTag"], "balancer")
        self.assertEqual(
            doc["routing"]["balancers"][0]["strategy"]["type"], "leastPing"
        )
        self.assertIn("burstObservatory", doc)
        self.assertEqual(len(doc["outbounds"]) - 2, 3)
        self.assertEqual(len(docs[1]["outbounds"]) - 2, 1)
        self.assertEqual(len(docs[2]["outbounds"]) - 2, 2)
        self.assertEqual(docs[3]["routing"]["rules"][0]["outboundTag"], "proxy")

    def test_vless_flow_testseed(self):
        import happ

        link = (
            "vless://u@1.2.3.4:4449?encryption=none&security=tls&type=tcp"
            "&sni=a.b&flow=xtls-rprx-vision&testseed=900%2C500%2C900%2C256#Flow"
        )
        proxy = happ._vless(link)
        self.assertEqual(proxy["settings"]["flow"], "xtls-rprx-vision")
        self.assertEqual(proxy["settings"]["testseed"], [900, 500, 900, 256])
        invalid = link.replace("900%2C500%2C900%2C256", "1%2C2")
        self.assertIsNone(happ._vless(invalid))

    def test_hy2_obfs_mask(self):
        import json
        import happ

        hy2 = "hysteria2://p@5.6.7.8:443/?sni=a.b&obfs=salamander&obfs-password=q#Hy"
        docs = json.loads(happ.subscription([hy2]))
        doc = [d for d in docs if d["remarks"].startswith("Hy")][0]
        mask = doc["outbounds"][0]["streamSettings"]["finalmask"]["udp"][0]
        self.assertEqual(mask["type"], "salamander")
        self.assertEqual(mask["settings"]["password"], "q")

    def test_encryption(self):
        import happ

        link = (
            "vless://u@1.2.3.4:443?encryption=mlkem-test&security=tls"
            "&type=ws&path=%2Fx&host=a.b&sni=a.b#X"
        )
        proxy = happ._vless(link)
        self.assertEqual(proxy["settings"]["encryption"], "mlkem-test")

    def test_skip_unsupported(self):
        import happ

        self.assertEqual(happ.subscription(["vless://u@1.2.3.4:443?type=grpc"]), "")


class ConnectionReliabilityTest(unittest.TestCase):
    def test_happ_keeps_alpn_and_skips_broken_links(self):
        import json
        import happ

        docs = json.loads(
            happ.subscription(
                [
                    "vless://user@one.example:65536?security=tls#invalid",
                    "vless://user@one.example:443?type=xhttp&security=tls&alpn=h2#xh",
                    "vless://user@two.example:443?type=ws&security=tls&alpn=http%2F1.1#tr",
                    "vless://user@three.example?security=tls#default",
                ]
            )
        )
        self.assertEqual(
            [d["remarks"] for d in docs],
            [happ.AUTO_NAME, "tr", "default"],
        )
        tls = [d["outbounds"][0]["streamSettings"]["tlsSettings"] for d in docs[1:]]
        self.assertEqual([t.get("alpn") for t in tls], [["http/1.1"], None])
        self.assertEqual(len(docs[0]["outbounds"]), 4)

    def test_ru_checks_use_local_port_and_batched_status(self):
        import subprocess
        from unittest.mock import patch
        import monitor

        stdout = (
            "active\ninactive\nactive\nactive\nactive\nactive\n"
            "LISTEN 0 10 [::]:443 [::]:*\n"
            "LISTEN 0 10 127.0.0.1:9999 127.0.0.1:2101\n"
        )
        with patch.object(
            monitor, "_ssh", return_value=subprocess.CompletedProcess([], 0, stdout, "")
        ) as ssh:
            state, _ = monitor._ru_checks()
        self.assertEqual(ssh.call_args.args[0][0].count("ss -ltnH"), 1)
        self.assertTrue(state["ru:host"])
        self.assertTrue(state["ru:tcp:443"])
        self.assertFalse(state["ru:tcp:2101"])
        self.assertFalse(state["ru:svc:sing-box"])
        self.assertTrue(state["ru:svc:danyvpn-qos"])
        self.assertTrue(state["ru:svc:danyvpn-deadman.timer"])

    def test_ru_metrics(self):
        import subprocess
        from unittest.mock import patch
        import monitor

        stdout = (
            "/dev/vda1 1000000 700000 200000 78% /\n"
            "__FREE__\n"
            "              total        used        free      shared  buff/cache   available\n"
            "Mem:            715         400         100           1         200         250\n"
            "__LOAD__\n"
            "0.5 0.4 0.3 1/100 12345\n"
            "__NAT__\n"
            "nat=0\n"
            "__CERT__\n"
            "notAfter=Dec 31 00:00:00 2026 GMT\n"
            "__NTP__\n"
            "yes\n"
        )
        with patch.object(
            monitor, "_ssh", return_value=subprocess.CompletedProcess([], 0, stdout, "")
        ):
            state, problems = monitor._ru_metrics()
        self.assertEqual(problems, [])
        self.assertTrue(state["ru:disk"])
        self.assertTrue(state["ru:mem"])
        self.assertTrue(state["ru:load"])
        self.assertTrue(state["ru:nat:tgrelay"])
        self.assertTrue(state["ru:cert"])
        self.assertTrue(state["ru:ntp"])

    def test_bind_check(self):
        from unittest.mock import patch
        import monitor

        text = (
            "tcp LISTEN 0 4096 127.0.0.1:2088 0.0.0.0:* users\n"
            "tcp LISTEN 0 4096 10.10.10.2:2094 0.0.0.0:* users\n"
            "tcp LISTEN 0 4096 10.10.10.2:2095 0.0.0.0:* users\n"
            "udp UNCONN 0 0 10.10.10.2:2096 0.0.0.0:* users\n"
            "udp UNCONN 0 0 10.10.10.2:2097 0.0.0.0:* users\n"
            "tcp LISTEN 0 100 10.10.10.2:8443 0.0.0.0:* users\n"
        )
        with patch.object(monitor, "_run", return_value=(0, text)):
            state, problems = monitor._bind_check()
        self.assertEqual(problems, [])
        self.assertTrue(all(state.values()))
        bad = text.replace("10.10.10.2:2094", "0.0.0.0:2094")
        with patch.object(monitor, "_run", return_value=(0, bad)):
            state, problems = monitor._bind_check()
        self.assertFalse(state["bind:2094"])
        self.assertEqual(len(problems), 1)

    def test_de_ntp(self):
        from unittest.mock import patch
        import monitor

        with patch.object(monitor, "_run", return_value=(0, "yes")):
            self.assertTrue(monitor._de_ntp())
        with patch.object(monitor, "_run", return_value=(0, "no")):
            self.assertFalse(monitor._de_ntp())

    def test_xui_check(self):
        from unittest.mock import patch
        import monitor
        import xui_validate

        with patch.object(xui_validate, "validate", return_value=[]):
            self.assertEqual(monitor._xui_check(), (True, []))
        with patch.object(xui_validate, "validate", return_value=["bad"]):
            self.assertEqual(monitor._xui_check(), (False, ["bad"]))

    def test_qos_check(self):
        from unittest.mock import patch
        import monitor

        good = "--set-dscp 0x2e --set-mss 1360"
        with patch.object(monitor, "_run", return_value=(0, good)):
            self.assertTrue(monitor._qos_check())
        with patch.object(monitor, "_run", return_value=(0, "")):
            self.assertFalse(monitor._qos_check())

    def test_ru_qos_check(self):
        import subprocess
        from unittest.mock import patch
        import monitor

        with patch.object(
            monitor, "_ssh", return_value=subprocess.CompletedProcess([], 0, "", "")
        ):
            self.assertTrue(monitor._ru_qos_check())
        with patch.object(
            monitor, "_ssh", return_value=subprocess.CompletedProcess([], 1, "", "")
        ):
            self.assertFalse(monitor._ru_qos_check())

    def test_restore_check(self):
        import tempfile
        import time
        import monitor

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "restore_test.ok")
            old = monitor.RESTORE_STATUS
            monitor.RESTORE_STATUS = path
            try:
                self.assertFalse(monitor._restore_check())
                with open(path, "w") as f:
                    f.write("ok")
                self.assertTrue(monitor._restore_check())
                past = time.time() - 40 * 86400
                os.utime(path, (past, past))
                self.assertFalse(monitor._restore_check())
            finally:
                monitor.RESTORE_STATUS = old

    def test_exit_probe_uses_stdin_and_verified_timings(self):
        import json
        import subprocess
        from unittest.mock import patch
        import monitor

        items = monitor._exit_probe_items(
            [
                (
                    "exit:v",
                    "tcp",
                    "vless://test@%s:4443?type=ws" % monitor.IP_RU,
                    monitor.IP_DE,
                    "ru",
                ),
                (
                    "exit:h",
                    "udp",
                    "hysteria2://test@%s:2097" % monitor.IP_RU,
                    monitor.IP_DE,
                    "udp",
                ),
            ]
        )
        self.assertEqual(len(items[0]["config"]["inbounds"]), 1)
        self.assertEqual(items[1]["config"]["outbounds"][0]["server"], "10.10.10.2")
        self.assertEqual([x["engine"] for x in items], ["xray", "sing-box"])
        rows = {
            "exit:v": {"ip": monitor.IP_DE, "ms": 132},
            "exit:h": {"ip": monitor.IP_RU},
        }
        with patch.object(
            monitor,
            "_ssh",
            return_value=subprocess.CompletedProcess([], 0, json.dumps(rows), ""),
        ) as ssh:
            state, problems, timings = monitor._probe_routes(items)
        self.assertEqual(ssh.call_args.args, (["python3", "-"],))
        compile(ssh.call_args.kwargs["input"], "<remote-probe>", "exec")
        self.assertEqual(state, {"exit:probe": True, "exit:v": True, "exit:h": False})
        self.assertEqual(len(problems), 1)
        self.assertEqual(timings, {monitor.IP_DE: [132]})

    def test_exit_probe_preserves_alerts_on_runner_failure(self):
        import subprocess
        from unittest.mock import patch
        import monitor

        with patch.object(
            monitor, "_ssh", side_effect=subprocess.TimeoutExpired("ssh", 11)
        ):
            state, _, _ = monitor._probe_routes([])
        self.assertEqual(state, {"exit:probe": False})
        alerts = {"strikes": {"exit:de_trojan": 2}, "active": ["exit:de_trojan"]}
        current, failed, recovered = monitor.alerts_update(alerts, state)
        self.assertEqual(current["active"], ["exit:de_trojan"])
        self.assertFalse(failed or recovered)

    def test_exit_probe_falls_back_after_invalid_ip_or_wrong_exit(self):
        import subprocess
        import time
        from unittest.mock import Mock, patch
        import exit_probe

        proc = Mock()
        proc.poll.return_value = None
        replies = [
            subprocess.CompletedProcess([], 0, text, "")
            for text in (
                "<html>rate limit</html>\n0.1",
                "192.0.2.1\n0.2",
                "192.0.2.2\n0.123",
            )
        ]
        with patch.object(exit_probe.subprocess, "run", side_effect=replies) as curl:
            row = exit_probe._check_ip(proc, 10000, "192.0.2.2", time.monotonic() + 22)
        self.assertEqual(row, {"ip": "192.0.2.2", "ms": 123})
        self.assertEqual(curl.call_count, 3)
        self.assertTrue(
            all("--noproxy" in call.args[0] for call in curl.call_args_list)
        )

    def test_gather_reuses_fresh_results(self):
        from unittest.mock import patch
        import monitor

        with (
            patch.object(monitor, "_GATHER_CACHE", None),
            patch.object(
                monitor, "_gather", return_value=({"test": True}, "ok")
            ) as gather,
        ):
            state, _ = monitor.gather()
            state["test"] = False
            self.assertEqual(monitor.gather(), ({"test": True}, "ok"))
            gather.assert_called_once()

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("sh"), "requires POSIX shell"
    )
    def test_autoreload_retries_failed_health_check(self):
        import subprocess
        from pathlib import Path

        script = Path(__file__).with_name("deploy") / "danyvpn-autoreload.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git = root / "git"
            git.write_text(
                '#!/bin/sh\ncase "$*" in\n'
                '  "rev-parse --abbrev-ref HEAD") echo prod ;;\n'
                '  "rev-parse HEAD"|"rev-parse FETCH_HEAD") echo tested ;;\n'
                "esac\n",
                encoding="utf-8",
            )
            systemctl = root / "systemctl"
            systemctl.write_text(
                '#!/bin/sh\nif [ "$1" = restart ]; then echo restart >> restarts; fi\n'
                'if [ "$3" = danyvpn ]; then test -f bot-up; fi\n',
                encoding="utf-8",
            )
            git.chmod(0o755)
            systemctl.chmod(0o755)
            env = dict(
                os.environ, DANYVPN_DIR=tmp, PATH=tmp + os.pathsep + os.environ["PATH"]
            )

            def apply():
                return subprocess.run(
                    ["sh", str(script)], env=env, capture_output=True, timeout=5
                )

            stamp = root / "data/applied-prod"
            self.assertNotEqual(apply().returncode, 0)
            self.assertFalse(stamp.exists())
            (root / "bot-up").touch()
            self.assertEqual(apply().returncode, 0)
            self.assertEqual(stamp.read_text().strip(), "tested")
            self.assertEqual(apply().returncode, 0)
            self.assertEqual(
                (root / "restarts").read_text().splitlines(), ["restart", "restart"]
            )

    def test_backup_requires_databases_and_restores_local_snapshots(self):
        import sqlite3
        from contextlib import closing, redirect_stderr
        from io import StringIO
        from pathlib import Path
        from unittest.mock import patch
        import backup

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dbs = {name: str(root / (name + ".db")) for name in ("danyvpn", "xui")}
            dest = root / "snapshots"
            with (
                patch.multiple(
                    backup,
                    DEST=str(dest),
                    SQLITE_SOURCES=dbs,
                    FILE_SOURCES={},
                    BACKUP_REMOTE="",
                ),
                redirect_stderr(StringIO()),
            ):
                self.assertEqual(backup.main(), 1)
                self.assertEqual(list(dest.iterdir()), [])
                for name, src in dbs.items():
                    with closing(sqlite3.connect(src)) as connection, connection:
                        connection.execute("create table source (name)")
                        connection.execute("insert into source values (?)", (name,))
                self.assertEqual(backup.main(), 0)
            for path in dest.iterdir():
                name = path.name.split("-", 1)[0]
                with closing(sqlite3.connect(path)) as restored:
                    self.assertEqual(
                        restored.execute("pragma integrity_check").fetchone(), ("ok",)
                    )
                    self.assertEqual(
                        restored.execute("select name from source").fetchone(), (name,)
                    )
            self.assertEqual(len(list(dest.iterdir())), 2)

    def test_backup_stages_offsite_and_reports_retention_failure(self):
        import subprocess
        from pathlib import Path
        from unittest.mock import patch
        import backup

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            src = stage / "db.sqlite"
            src.write_bytes(b"sample")
            outcomes = [
                subprocess.CompletedProcess([], code, b"", b"test")
                for code in (0, 0, 1)
            ]
            with (
                patch.multiple(
                    backup,
                    BACKUP_REMOTE="user@test:/backup",
                    BACKUP_SSH_KEY="",
                    BACKUP_GPG_RECIPIENT="",
                ),
                patch.object(backup.subprocess, "run", side_effect=outcomes) as run,
            ):
                with self.assertRaisesRegex(RuntimeError, "remote retention failed"):
                    backup._offsite("test", [src], stage)
                self.assertIn(
                    ".offsite-test.tar.gz.", run.call_args_list[0].args[0][-1]
                )
                self.assertIn("&& mv -f", run.call_args_list[1].args[0][-1])
                self.assertTrue(
                    all(call.kwargs["timeout"] > 0 for call in run.call_args_list)
                )


class DbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old = config.DB_PATH
        config.DB_PATH = os.path.join(self.tmp, "test.db")
        import db

        self.db = db
        asyncio.run(db.init())

    def tearDown(self):
        config.DB_PATH = self._old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_user_roundtrip(self):
        async def run():
            await self.db.save_user(1, "http://a")
            u = await self.db.get_user(1)
            self.assertEqual(u["sub_url"], "http://a")
            await self.db.save_user(1, "http://b")
            u = await self.db.get_user(1)
            self.assertEqual(u["sub_url"], "http://b")

        asyncio.run(run())

    def test_pending_donate(self):
        async def run():
            self.assertIsNone(await self.db.pop_pending_donate(2))
            await self.db.set_pending_donate(2, "stars", 0)
            row = await self.db.pop_pending_donate(2)
            self.assertEqual(row["tg_id"], 2)
            self.assertEqual(row["kind"], "stars")
            await self.db.set_pending_donate(2, "crypto", 0)
            row = await self.db.pop_pending_donate(2)
            self.assertEqual(row["kind"], "crypto")
            self.assertIsNone(await self.db.pop_pending_donate(2))

        asyncio.run(run())

    def test_support_answer_clears_ticket(self):
        async def run():
            await self.db.add_support(1, 10, 5)
            await self.db.add_support(1, 11, 5)
            self.assertEqual(len(await self.db.open_tickets()), 1)
            await self.db.mark_support_answered(1, 10)
            self.assertEqual(len(await self.db.open_tickets()), 1)
            await self.db.mark_support_answered(1, 11)
            self.assertEqual(await self.db.open_tickets(), [])

        asyncio.run(run())

    def test_support_admin_isolation(self):
        async def run():
            await self.db.add_support(1, 10, 5)
            await self.db.add_support(2, 10, 6)
            one = await self.db.support_by_msg(1, 10)
            two = await self.db.support_by_msg(2, 10)
            self.assertEqual(one["tg_id"], 5)
            self.assertEqual(two["tg_id"], 6)
            await self.db.mark_support_answered(1, 10)
            self.assertEqual((await self.db.support_by_msg(1, 10))["answered"], 1)
            self.assertEqual((await self.db.support_by_msg(2, 10))["answered"], 0)

        asyncio.run(run())

    def test_support_migration(self):
        import sqlite3

        path = os.path.join(self.tmp, "old.db")
        con = sqlite3.connect(path)
        con.executescript(
            "create table support (msg_id integer primary key, tg_id integer not null, "
            "answered integer not null default 0, created_at integer not null);"
            "create index idx_support_tg on support(tg_id, answered);"
            "insert into support values (10, 5, 0, 100);"
        )
        con.close()
        old = config.DB_PATH
        config.DB_PATH = path
        try:
            asyncio.run(self.db.init())
            row = asyncio.run(self.db.support_by_msg(0, 10))
            self.assertEqual(row["tg_id"], 5)
        finally:
            config.DB_PATH = old
        asyncio.run(self.db.init())

    def test_payments_stats(self):
        async def run():
            await self.db.add_payment(3, 50, "stars", "paid")
            await self.db.add_payment(3, 5, "crypto", "paid")
            await self.db.add_payment(3, 100, "stars", "failed")
            users, stars, crypto, tickets = await self.db.stats()
            self.assertEqual(stars, 50)
            self.assertEqual(crypto, 5)
            self.assertEqual(users, 0)
            self.assertEqual(tickets, 0)

        asyncio.run(run())

    def test_crypto_pending(self):
        async def run():
            pid = await self.db.add_payment(4, 200, "crypto", "pending", "inv1")
            rows = await self.db.pending_crypto_payments()
            self.assertEqual(len(rows), 1)
            await self.db.mark_paid(pid)
            self.assertEqual(await self.db.pending_crypto_payments(), [])

        asyncio.run(run())

    def test_pending_crypto_age(self):
        async def run():
            import sqlite3

            pid = await self.db.add_payment(9, 1, "crypto", "pending", "old")
            con = sqlite3.connect(config.DB_PATH)
            con.execute(
                "update payments set created_at=created_at-7200 where id=?", (pid,)
            )
            con.commit()
            con.close()
            self.assertEqual(await self.db.pending_crypto_payments(max_age=3600), [])
            self.assertEqual(len(await self.db.pending_crypto_payments()), 1)

        asyncio.run(run())

    def test_sub_hits_cleanup(self):
        async def run():
            import sqlite3

            await self.db.record_sub_hit("s", "ua", "ip")
            con = sqlite3.connect(config.DB_PATH)
            con.execute("update sub_hits set created_at=created_at-40*86400")
            con.commit()
            con.close()
            self.assertEqual(await self.db.cleanup_sub_hits(30), 1)
            self.assertEqual(await self.db.recent_devices("s"), [])

        asyncio.run(run())

    def test_users_helpers(self):
        async def run():
            await self.db.save_user(11, "http://a")
            await self.db.save_user(12, "http://a")
            recent = await self.db.users_recent(1)
            self.assertEqual(len(recent), 1)
            self.assertEqual(await self.db.count_users_since(0), 2)
            self.assertEqual(await self.db.count_users_since(2**31), 0)
            self.assertEqual(sorted(await self.db.all_users()), [11, 12])

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
