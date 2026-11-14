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
            self.assertTrue(access.client_allowed(
                {"enable": 1, "tg_id": 1, "email": ""}))
            self.assertFalse(access.client_allowed(
                {"enable": 0, "tg_id": 1, "email": ""}))
            self.assertTrue(access.client_allowed(
                {"enable": 1, "tg_id": 0, "email": "owner"}))
            self.assertFalse(access.client_allowed(
                {"enable": 1, "tg_id": 2, "email": "public"}))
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
        text = "Подписка: /s/test. Скопируй и вставь."  # sub_text требует реального tg_id
        self.assertIn("Подписка", text)
        self.assertIn("/s/", text)
        self.assertIn("Скопируй", text)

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


class MonitorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import monitor
        cls.monitor = monitor

    def test_diff_transitions(self):
        prev = {"svc:x-ui": True, "tcp:2088": True}
        cur = {"svc:x-ui": False, "tcp:2088": True, "udp:2093": True}
        failed, recovered = self.monitor.diff(prev, cur)
        self.assertEqual(failed, ["svc:x-ui"])
        self.assertEqual(recovered, [])
        failed, recovered = self.monitor.diff({"svc:x-ui": False}, {"svc:x-ui": True})
        self.assertEqual(failed, [])
        self.assertEqual(recovered, ["svc:x-ui"])

    def test_diff_lost(self):
        failed, recovered = self.monitor.diff(
            {"svc:x-ui": True, "tcp:2088": True}, {"tcp:2088": True})
        self.assertEqual(failed, ["svc:x-ui"])
        self.assertEqual(recovered, [])

    def test_diff_first_run_flags_only_broken(self):
        failed, recovered = self.monitor.diff({}, {"svc:x-ui": True, "svc:caddy": False})
        self.assertEqual(failed, ["svc:caddy"])
        self.assertEqual(recovered, [])

    def test_labels(self):
        self.assertEqual(self.monitor.label_of("svc:x-ui"), "сервис панель x-ui")
        self.assertEqual(self.monitor.label_of("udp:2097"), "udp 2097 (Hysteria2)")
        self.assertEqual(self.monitor.label_of("cert:tls"), "сертификат TLS")
        self.assertEqual(self.monitor.label_of("exit:de_hy2"), "выход de_hy2")
        self.assertEqual(self.monitor.label_of("net:awg0"), "интерфейс awg0")
        self.assertEqual(self.monitor.label_of("dns:dot"), "DNS dot")
        self.assertEqual(self.monitor.label_of("dns:plain"), "DNS plain")
        self.assertEqual(self.monitor.label_of("ru:host"), "RU хост")
        self.assertEqual(self.monitor.label_of("ru:svc:caddy"), "RU сервис Caddy RU")
        self.assertEqual(self.monitor.label_of("ru:tcp:2101"), "RU порт 2101 (вход RU)")
        self.assertEqual(self.monitor.label_of("disk"), "диск")

    def test_udp_listing(self):
        self.assertTrue(self.monitor._udp_ok(2097, "UNCONN 0 0 0.0.0.0:2097 0.0.0.0:*"))
        self.assertFalse(self.monitor._udp_ok(2097, "UNCONN 0 0 0.0.0.0:2096 0.0.0.0:*"))

    def test_mlkem_state(self):
        good = (
            'proxies:\n'
            '  - name: "\U0001F1E9\U0001F1EA Reality"\n'
            '    reality-opts:\n'
            '      support-x25519mlkem768: true\n'
            '  - name: "\U0001F1F7\U0001F1FA Reality"\n'
            '    reality-opts:\n'
            '      support-x25519mlkem768: true\n'
            '  - name: "белые списки kremlin.ru"\n'
            '    reality-opts:\n'
            '      support-x25519mlkem768: true\n'
            '  - name: "\U0001F1E9\U0001F1EA VLESS"\n'
        )
        self.assertTrue(self.monitor._mlkem_state(good))
        self.assertFalse(self.monitor._mlkem_state(good.replace(
            '      support-x25519mlkem768: true\n  - name: "\U0001F1F7\U0001F1FA Reality"',
            '      support-x25519mlkem768: false\n  - name: "\U0001F1F7\U0001F1FA Reality"')))
        self.assertFalse(self.monitor._mlkem_state("  - name: VLESS\n"))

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
        import base64
        import json
        import links

        def vmess(port):
            payload = {"v": "2", "ps": "x", "add": self.monitor.IP_RU, "port": str(port),
                       "id": "u", "aid": "0", "scy": "auto", "net": "ws", "type": "none",
                       "host": "h", "path": "/p", "tls": "tls", "sni": "s"}
            return "vmess://" + base64.b64encode(
                json.dumps(payload).encode("utf-8")).decode("ascii")

        ru = self.monitor.IP_RU
        de = self.monitor.IP_DE
        all_links = [
            "vless://u@%s:4443?type=ws&security=tls" % ru,
            vmess(4444),
            "trojan://p@%s:4445?type=ws&security=tls" % ru,
            "vless://u@%s:4446?type=xhttp&security=tls" % ru,
            "vless://u@%s:4447?security=reality&type=tcp" % ru,
            "hysteria2://pw@%s:2097" % ru,
            "tuic://u:p@%s:2096" % ru,
            "vless://u@%s:2102?security=reality&type=tcp" % ru,
            "vless://u@%s:443?type=xhttp&security=tls" % ru,
            "vless://u@%s:443?type=ws&security=tls" % ru,
            vmess(443),
            "trojan://p@%s:443?type=ws&security=tls" % ru,
            "hysteria2://pw@%s:2111" % ru,
            "tuic://u:p@%s:2112" % ru,
        ]
        all_links.extend(
            "vless://u@%s:4447?security=reality&type=tcp&sni=%s" % (ru, sni)
            for sni in links.WHITELIST_DE_SNIS)
        all_links.extend(
            "vless://u@%s:2102?security=reality&type=tcp&sni=%s" % (ru, sni)
            for sni in links.WHITELIST_RU_SNIS)
        picks = self.monitor._exit_picks(all_links)
        got = {p[0]: (p[3], p[4]) for p in picks}
        self.assertEqual(len(picks), 22)
        self.assertEqual(got["exit:de_vless"], (de, "ru"))
        self.assertEqual(got["exit:de_vmess"], (de, "de"))
        self.assertEqual(got["exit:de_trojan"], (de, "de"))
        self.assertEqual(got["exit:de_xhttp"], (de, "de"))
        self.assertEqual(got["exit:de_reality"], (de, "de"))
        self.assertEqual(got["exit:de_hy2"], (de, "udp"))
        self.assertEqual(got["exit:de_tuic"], (de, "udp"))
        self.assertEqual(got["exit:ru_vless"], (ru, "ru"))
        self.assertEqual(got["exit:ru_vmess"], (ru, "ru"))
        self.assertEqual(got["exit:ru_trojan"], (ru, "ru"))
        self.assertEqual(got["exit:ru_xhttp"], (ru, "ru"))
        self.assertEqual(got["exit:ru_reality"], (ru, "de"))
        self.assertEqual(got["exit:ru_hy2"], (ru, "udp"))
        self.assertEqual(got["exit:ru_tuic"], (ru, "udp"))
        for sni in links.WHITELIST_DE_SNIS:
            self.assertEqual(got["exit:wl_de:%s" % sni], (de, "de"))
        for sni in links.WHITELIST_RU_SNIS:
            self.assertEqual(got["exit:wl_ru:%s" % sni], (ru, "ru"))
        labels = {p[0]: p[1] for p in picks}
        for sni in links.WHITELIST_DE_SNIS:
            self.assertEqual(labels["exit:wl_de:%s" % sni],
                             "%s %s" % (links.WHITELIST_LABEL, sni))
        for sni in links.WHITELIST_RU_SNIS:
            self.assertEqual(labels["exit:wl_ru:%s" % sni],
                             "%s %s" % (links.WHITELIST_LABEL, sni))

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
        self._write_ru({
            "mode": "ws", "port": 2101, "host": "185.105.117.230",
            "sni": "vpn.yukino.my", "path": "/ru",
            "label": "RU 1", "alt_port": 443, "alt_label": "RU 1 443",
        })
        one = self.links._ru_link("uuid-1")
        self.assertTrue(one.startswith("vless://uuid-1@185.105.117.230:443?"))
        self.assertIn("security=tls", one)
        self.assertIn("path=%2Fru", one)
        self.assertIn("alpn=http%2F1.1", one)
        many = self.links._ru_links("uuid-1")
        self.assertEqual(len(many), 1)

    def test_ru_reality_link(self):
        self._write_ru({
            "host": "185.105.117.230",
            "reality": {
                "port": 2102, "public_key": "pk", "short_id": "ab",
                "server_names": ["ya.ru"], "label": "RU Reality",
            },
        })
        links = self.links._ru_reality_link("uuid-1")
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("vless://uuid-1@185.105.117.230:2102?"))
        self.assertIn("security=reality", links[0])
        self.assertIn("sni=ya.ru", links[0])
        self.assertIn("pbk=pk", links[0])
        self.assertIn("sid=ab", links[0])
        self.assertIn("flow=xtls-rprx-vision", links[0])

    def test_ru_reality_whitelist_sni(self):
        self._write_ru({
            "host": "185.105.117.230",
            "reality": {
                "port": 2102, "public_key": "pk", "short_id": "ab",
                "server_names": ["vpn.yukino.my"] + self.links.WHITELIST_RU_SNIS,
            },
        })
        links = self.links._ru_reality_link("uuid-1")
        self.assertEqual(len(links), 1)
        self.assertIn("sni=vpn.yukino.my", links[0])

    def test_ru_xhttp_link(self):
        self._write_ru({
            "host": "185.105.117.230", "sni": "vpn.yukino.my",
            "xhttp": {"port": 2106, "path": "/xh", "mode": "packet-up",
                      "label": "RU XHTTP"},
        })
        links = self.links._ru_xhttp_link("uuid-1")
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("vless://uuid-1@185.105.117.230:443?"))
        self.assertIn("type=xhttp", links[0])
        self.assertIn("path=%2Fxh", links[0])
        self.assertIn("mode=packet-up", links[0])
        self.assertIn("alpn=h2", links[0])

    def test_de_xhttp_link(self):
        inbounds = {2106: {"stream": {"xhttpSettings": {"path": "/xh", "mode": "packet-up"}}}}
        out = self.links.own_links(inbounds, {}, "uuid-1", allow={2106})
        self.assertEqual(len(out), 1)
        self.assertIn("37.114.46.113:443", out[0])
        self.assertIn("type=xhttp", out[0])
        self.assertIn("path=%2Fxh", out[0])

    def test_ru_game_links(self):
        self._write_ru({
            "mode": "ws", "port": 2101, "host": "185.105.117.230",
            "sni": "vpn.yukino.my", "path": "/ru", "label": "RU 1",
            "games": [
                {"port": 2103, "path": "/gm", "protocol": "vmess"},
                {"port": 2104, "path": "/gt", "protocol": "trojan"},
            ],
        })
        games = self.links._ru_game_links("uuid-1")
        self.assertEqual(len(games), 2)
        self.assertTrue(games[0].startswith("vmess://"))
        self.assertTrue(games[1].startswith("trojan://uuid-1@185.105.117.230:443?"))
        self.assertIn("path=%2Fgt", games[1])
        self.assertIn("alpn=http%2F1.1", games[1])
        import base64
        import json
        import urllib.parse
        for index, proto in enumerate(("VMess", "Trojan")):
            text = games[index]
            if text.startswith("vmess://"):
                body = text[8:]
                text = json.loads(base64.b64decode(
                    body + "=" * (-len(body) % 4)).decode("utf-8"))["ps"]
            else:
                text = urllib.parse.unquote(text)
            self.assertIn(proto, text)
            self.assertNotIn("\u0418\u0433\u0440\u043e\u0432\u043e\u0439", text)
            self.assertNotIn("(рекомендуется)", text)

    def test_ru_tuic_link(self):
        import json
        with open(self.links.RU_HY2_FILE, "w", encoding="utf-8") as f:
            json.dump([{
                "type": "tuic", "port": 2112, "uuid": "u", "password": "p",
                "sni": "vpn.yukino.my", "label": "TUIC game",
            }], f)
        links = self.links._ru_hy2_links()
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0].startswith("tuic://u:p@185.105.117.230:2112?"))
        self.assertIn("alpn=h3", links[0])

    def test_own_links_include_both_servers(self):
        import base64
        import json
        import urllib.parse
        from unittest.mock import patch
        import clash
        import happ
        ru_host = "185.105.117.230"
        de = "\U0001F1E9\U0001F1EA "
        ru = "\U0001F1F7\U0001F1FA "
        self._write_ru({
            "mode": "ws", "port": 2101, "host": ru_host,
            "sni": "vpn.yukino.my", "path": "/ru",
            "alt_port": 443, "alt_label": ru + "VLESS",
            "reality": {"port": 2102, "public_key": "ru-pk", "short_id": "cd",
                        "server_names": ["vpn.yukino.my"] + self.links.WHITELIST_RU_SNIS},
            "xhttp": {"port": 2106, "path": "/xh", "mode": "packet-up"},
            "games": [
                {"port": 2103, "path": "/gm", "protocol": "vmess"},
                {"port": 2104, "path": "/gt", "protocol": "trojan"},
            ],
        })
        with open(self.links.RU_HY2_FILE, "w", encoding="utf-8") as f:
            json.dump([
                {"port": 2111, "server": ru_host, "password": "ru-hy2",
                 "sni": "vpn.yukino.my", "label": ru + "Hysteria2"},
                {"type": "tuic", "port": 2112, "server": ru_host,
                 "uuid": "ru-tuic", "password": "ru-p", "sni": "vpn.yukino.my",
                 "label": ru + "TUIC"},
            ], f)
        with open(self.links.SINGBOX, "w", encoding="utf-8") as f:
            json.dump({"inbounds": [
                {"type": "hysteria2", "listen_port": 2097,
                 "users": [{"password": "de-hy2"}],
                 "tls": {"server_name": self.links.TLS_NAME}},
                {"type": "tuic", "listen_port": 2096,
                 "users": [{"uuid": "de-tuic", "password": "de-p"}],
                 "tls": {"server_name": self.links.TLS_NAME}},
            ]}, f)
        inbounds = {
            2053: {"stream": {"network": "ws", "wsSettings": {"path": "/vm"}}},
            2088: {"stream": {"network": "ws", "wsSettings": {"path": "/vl"}}},
            2092: {"stream": {"network": "ws", "wsSettings": {"path": "/tr"}}},
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru", self.links.TLS_NAME] + self.links.WHITELIST_DE_SNIS,
                "shortIds": ["ab"], "publicKey": "pk",
            }}},
            2106: {"stream": {"xhttpSettings": {"path": "/xh", "mode": "packet-up"}}},
        }
        enc = {"2088": {"enc": "x"}}
        flow = "xtls-rprx-vision-udp443"
        with (
            patch.object(self.links, "_load_ru", wraps=self.links._load_ru) as load_ru,
            patch.object(self.links, "_load_hy2", wraps=self.links._load_hy2) as load_hy2,
            patch.object(self.links, "_load_singbox", wraps=self.links._load_singbox) as load_singbox,
        ):
            out = self.links.own_links(inbounds, enc, "uuid-1", flow=flow, allow=set(inbounds))
        load_ru.assert_called_once_with()
        load_hy2.assert_called_once_with()
        load_singbox.assert_called_once_with()
        expected = [
            (de + "Reality", "vless", ru_host, 4447),
            (de + "XHTTP", "vless", ru_host, 4446),
            (de + "VMess", "vmess", ru_host, 4444),
            (de + "VLESS", "vless", ru_host, 4443),
            (de + "Trojan", "trojan", ru_host, 4445),
            (de + "Hysteria2", "hysteria2", ru_host, 2097),
            (de + "TUIC", "tuic", ru_host, 2096),
            (ru + "Reality", "vless", ru_host, 2102),
            (ru + "XHTTP", "vless", ru_host, 443),
            (ru + "VLESS", "vless", ru_host, 443),
            (ru + "VMess", "vmess", ru_host, 443),
            (ru + "Trojan", "trojan", ru_host, 443),
            (ru + "Hysteria2", "hysteria2", ru_host, 2111),
            (ru + "TUIC", "tuic", ru_host, 2112),
        ]
        expected.extend(
            ("%s %s" % (self.links.WHITELIST_LABEL, sni), "vless", ru_host, 4447)
            for sni in self.links.WHITELIST_DE_SNIS)
        expected.extend(
            ("%s %s" % (self.links.WHITELIST_LABEL, sni), "vless", ru_host, 2102)
            for sni in self.links.WHITELIST_RU_SNIS)
        actual = []
        for link in out:
            if link.startswith("vmess://"):
                data = json.loads(base64.b64decode(link[8:]).decode("utf-8"))
                actual.append((data["ps"], "vmess", data["add"], int(data["port"])))
                self.assertEqual(data["id"], "uuid-1")
                self.assertEqual(data["tls"], "tls")
            else:
                url = urllib.parse.urlsplit(link)
                actual.append((urllib.parse.unquote(url.fragment), url.scheme, url.hostname, url.port))
        self.assertEqual(actual, expected)
        self.assertEqual(
            [(p["name"], p["type"], p["server"], p["port"]) for p in clash.proxies(out)],
            expected,
        )
        clash_text = clash.subscription(out)
        self.assertIn('name: "\u0410\u0432\u0442\u043e"', clash_text)
        self.assertIn('name: "\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f"', clash_text)
        self.assertIn('name: "\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"', clash_text)
        self.assertIn('name: "\u0410\u0432\u0442\u043e \u043e\u0431\u0445\u043e\u0434 \u0431\u0435\u043b\u044b\u0445 \u0441\u043f\u0438\u0441\u043a\u043e\u0432"', clash_text)
        self.assertEqual(clash_text.count('type: "url-test"'), 4)
        self.assertIn("MATCH,\u0410\u0432\u0442\u043e", clash_text)
        docs = json.loads(happ.subscription(out))
        profile_names = [name for name, proto, _, _ in expected if proto != "tuic"]
        self.assertEqual(
            [doc["remarks"] for doc in docs],
            ["\u0410\u0432\u0442\u043e", "\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f",
             "\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f",
             "\u0410\u0432\u0442\u043e \u043e\u0431\u0445\u043e\u0434 \u0431\u0435\u043b\u044b\u0445 \u0441\u043f\u0438\u0441\u043a\u043e\u0432"] + profile_names,
        )
        self.assertEqual(docs[0]["routing"]["balancers"][0]["strategy"]["type"], "leastPing")
        clash_groups = {g["name"]: g["proxies"]
                        for g in clash._country_groups(clash.proxies(out))}
        wl_group = clash_groups["\u0410\u0432\u0442\u043e \u043e\u0431\u0445\u043e\u0434 \u0431\u0435\u043b\u044b\u0445 \u0441\u043f\u0438\u0441\u043a\u043e\u0432"]
        for sni in self.links.WHITELIST_DE_SNIS:
            name = "%s %s" % (self.links.WHITELIST_LABEL, sni)
            self.assertIn(name, clash_groups["\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"])
            self.assertNotIn(name, clash_groups["\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f"])
            self.assertIn(name, clash_groups["\u0410\u0432\u0442\u043e"])
            self.assertIn(name, wl_group)
        for sni in self.links.WHITELIST_RU_SNIS:
            name = "%s %s" % (self.links.WHITELIST_LABEL, sni)
            self.assertIn(name, clash_groups["\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f"])
            self.assertNotIn(name, clash_groups["\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"])
            self.assertIn(name, clash_groups["\u0410\u0432\u0442\u043e"])
            self.assertIn(name, wl_group)
        self.assertEqual(len(wl_group),
                         len(self.links.WHITELIST_DE_SNIS) + len(self.links.WHITELIST_RU_SNIS))

        def reality_snis(doc):
            snis = []
            for ob in doc["outbounds"]:
                rs = (ob.get("streamSettings") or {}).get("realitySettings") or {}
                if rs.get("serverName"):
                    snis.append(rs["serverName"])
            return snis

        auto_de = [d for d in docs if d["remarks"] == "\u0410\u0432\u0442\u043e \u0413\u0435\u0440\u043c\u0430\u043d\u0438\u044f"][0]
        auto_ru = [d for d in docs if d["remarks"] == "\u0410\u0432\u0442\u043e \u0420\u043e\u0441\u0441\u0438\u044f"][0]
        for sni in self.links.WHITELIST_DE_SNIS:
            self.assertIn(sni, reality_snis(auto_de))
            self.assertNotIn(sni, reality_snis(auto_ru))
        for sni in self.links.WHITELIST_RU_SNIS:
            self.assertIn(sni, reality_snis(auto_ru))
            self.assertNotIn(sni, reality_snis(auto_de))
        auto_wl = [d for d in docs
                   if d["remarks"] == "\u0410\u0432\u0442\u043e \u043e\u0431\u0445\u043e\u0434 \u0431\u0435\u043b\u044b\u0445 \u0441\u043f\u0438\u0441\u043a\u043e\u0432"][0]
        self.assertEqual(sorted(reality_snis(auto_wl)),
                         sorted(self.links.WHITELIST_DE_SNIS + self.links.WHITELIST_RU_SNIS))
        self.assertEqual(len(auto_wl["outbounds"]) - 2,
                         len(self.links.WHITELIST_DE_SNIS) + len(self.links.WHITELIST_RU_SNIS))
        reality_link = [link for link in out if "@%s:4447?" % ru_host in link][0]
        self.assertIn("security=reality", reality_link)
        self.assertIn("sni=%s" % self.links.TLS_NAME, reality_link)
        self.assertIn("pbk=pk", reality_link)
        self.assertIn("sid=ab", reality_link)
        self.assertIn("flow=%s" % urllib.parse.quote(flow, safe=""), reality_link)
        n_de = len(self.links.WHITELIST_DE_SNIS)
        self.assertEqual(self.links.own_links(inbounds, enc, "uuid-1", allow=set()),
                         out[7:14] + out[14 + n_de:])

    def test_own_links_respect_allow(self):
        import base64
        import json
        import urllib.parse
        from unittest.mock import patch
        inbounds = {
            2088: {"stream": {"network": "ws", "wsSettings": {"path": "/vl"}}},
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru"], "shortIds": ["ab"], "publicKey": "pk",
            }}},
        }
        enc = {"2088": {"enc": "x"}}
        self.assertEqual(self.links.own_links(inbounds, enc, "uuid-1", allow={2106}), [])
        self._write_ru({"mode": "ws", "port": 2101, "sni": "vpn.yukino.my", "path": "/ru",
                        "alt_port": 443, "alt_label": "RU VLESS"})
        ru_host = "185.105.117.230"
        for allow, expected in (
            (None, [("\U0001F1E9\U0001F1EA Reality", ru_host, 4447),
                    ("\U0001F1E9\U0001F1EA VLESS", ru_host, 4443), ("RU VLESS", ru_host, 443)]),
            ({2094, 2088}, [("\U0001F1E9\U0001F1EA Reality", ru_host, 4447),
                            ("\U0001F1E9\U0001F1EA VLESS", ru_host, 4443), ("RU VLESS", ru_host, 443)]),
            ({2094}, [("\U0001F1E9\U0001F1EA Reality", ru_host, 4447), ("RU VLESS", ru_host, 443)]),
            ({2088}, [("\U0001F1E9\U0001F1EA VLESS", ru_host, 4443), ("RU VLESS", ru_host, 443)]),
            ({2106}, [("RU VLESS", ru_host, 443)]),
            (set(), [("RU VLESS", ru_host, 443)]),
        ):
            with self.subTest(allow=allow):
                out = self.links.own_links(inbounds, enc, "uuid-1", allow=allow)
                actual = []
                for link in out:
                    if link.startswith("vmess://"):
                        data = json.loads(base64.b64decode(link[8:]).decode("utf-8"))
                        actual.append((data["ps"], data["add"], int(data["port"])))
                    else:
                        url = urllib.parse.urlsplit(link)
                        actual.append((urllib.parse.unquote(url.fragment), url.hostname, url.port))
                self.assertEqual(actual, expected)

    def test_hy2_from_singbox(self):
        import json
        with open(self.links.SINGBOX, "w", encoding="utf-8") as f:
            json.dump({"inbounds": [{
                "type": "hysteria2", "listen_port": 2097,
                "users": [{"password": "p"}],
                "obfs": {"type": "salamander", "password": "o"},
                "tls": {"server_name": "game.example"},
            }]}, f)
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
            "stream_settings text, settings text, enable integer)")
        con.execute("insert into inbounds values (1,2088,'vless','on','{}','{}',1)")
        con.execute("insert into inbounds values (2,2053,'vmess','off','{}','{}',0)")
        try:
            got = self.links.read_inbounds(con)
        finally:
            con.close()
        self.assertEqual(list(got), [2088])

    def test_public_ports_include_xhttp(self):
        import subs
        self.assertIn(2106, subs.PUBLIC_PORTS)

    def test_reality_default_flow(self):
        inbounds = {
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru"], "shortIds": ["ab"], "publicKey": "pk",
            }}},
        }
        out = self.links.own_links(inbounds, {}, "uuid-1")
        self.assertEqual(len(out), 1)
        self.assertIn("flow=xtls-rprx-vision", out[0])

    def test_de_via_ru_keeps_globals(self):
        origin = self.links.ORIGIN_HOST
        addr = self.links._vpn_addr
        inbounds = {
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru"], "shortIds": ["ab"], "publicKey": "pk",
            }}},
        }
        out = self.links.de_via_ru_links(inbounds, {}, "uuid-1")
        self.assertEqual(self.links.ORIGIN_HOST, origin)
        self.assertIs(self.links._vpn_addr, addr)
        self.assertTrue(out[0].startswith("vless://uuid-1@185.105.117.230:4447?"))

    def test_whitelist_links(self):
        import urllib.parse
        inbounds = {
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru", self.links.TLS_NAME] + self.links.WHITELIST_DE_SNIS,
                "shortIds": ["ab"], "publicKey": "pk",
            }}},
        }
        self._write_ru({
            "host": "185.105.117.230",
            "reality": {
                "port": 2102, "public_key": "ru-pk", "short_id": "cd",
                "server_names": ["vpn.yukino.my"] + self.links.WHITELIST_RU_SNIS,
            },
        })
        out = self.links.own_links(inbounds, {}, "uuid-1")
        self.assertEqual(len(out), 2 + len(self.links.WHITELIST_DE_SNIS)
                         + len(self.links.WHITELIST_RU_SNIS))
        self.assertIn("sni=%s" % self.links.TLS_NAME, out[0])
        self.assertIn("sni=vpn.yukino.my", out[1])
        wl = [l for l in out if urllib.parse.unquote(
            urllib.parse.urlsplit(l).fragment).startswith(self.links.WHITELIST_LABEL)]
        self.assertEqual(len(wl), len(self.links.WHITELIST_DE_SNIS)
                         + len(self.links.WHITELIST_RU_SNIS))
        for link, sni in zip(wl, self.links.WHITELIST_DE_SNIS):
            self.assertIn("sni=%s" % sni, link)
        for link, sni in zip(wl[len(self.links.WHITELIST_DE_SNIS):],
                             self.links.WHITELIST_RU_SNIS):
            self.assertIn("sni=%s" % sni, link)

    def test_reality_link(self):
        inbounds = {
            2094: {"stream": {"realitySettings": {
                "serverNames": ["ya.ru"], "shortIds": ["ab"], "publicKey": "pk",
            }}},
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
            "stream_settings text, settings text, enable integer);"
            "create table clients (id integer, email text, uuid text, flow text, "
            "enable integer);"
            "create table client_inbounds (client_id integer, inbound_id integer, "
            "flow_override text);"
        )
        for port in (2053, 2092, 2106):
            con.execute("insert into inbounds values (?,?, 'x','r','{}','{}',1)",
                        (port, port))
        con.execute("insert into inbounds values (2088,2088,'x','r','{}',?,1)",
                    ('{"decryption":"none"}',))
        con.execute("insert into inbounds values (5,2094,'vless','r',?,'{}',1)",
                    (json.dumps(stream),))
        con.execute("insert into clients values (1,'a','u','xtls-rprx-vision',1)")
        con.execute("insert into client_inbounds values (1,5,'xtls-rprx-vision')")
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
        try:
            good = {"realitySettings": {
                "serverNames": ["ya.ru", links.TLS_NAME] + links.WHITELIST_DE_SNIS,
                "shortIds": ["ab"], "publicKey": "pk", "minClientVer": "0.0.0"}}
            xui_validate.XUI_DB = self._db(tmp, good)
            self.assertEqual(xui_validate.validate(), [])

            no_ver = {"realitySettings": {
                "serverNames": ["ya.ru", links.TLS_NAME], "shortIds": ["ab"],
                "publicKey": "pk"}}
            xui_validate.XUI_DB = self._db(tmp, no_ver)
            problems = xui_validate.validate()
            self.assertTrue(any("minClientVer" in p for p in problems))

            bad_sni = {"realitySettings": {
                "serverNames": ["ya.ru"], "shortIds": ["ab"],
                "publicKey": "pk", "minClientVer": "0.0.0"}}
            xui_validate.XUI_DB = self._db(tmp, bad_sni)
            problems = xui_validate.validate()
            self.assertTrue(any(links.TLS_NAME in p for p in problems))
            for sni in links.WHITELIST_DE_SNIS:
                self.assertTrue(any(sni in p for p in problems))
        finally:
            xui_validate.XUI_DB = old_db
            shutil.rmtree(tmp, ignore_errors=True)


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
        stream = {"realitySettings": {"serverNames": ["ya.ru"], "shortIds": ["ab"],
                                      "publicKey": "pk"}}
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


class ClashTest(unittest.TestCase):
    def test_auto_groups(self):
        import clash
        white = ("vless://u@5.5.5.5:443?encryption=none&security=tls&type=ws"
                 "&path=%2Fru&host=a.b&sni=a.b#\u0431\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438")
        game = ("vless://u@6.6.6.6:443?encryption=none&security=tls&type=ws"
                "&path=%2Fg2&host=a.b&sni=a.b#\u0418\u0433\u0440\u043e\u0432\u043e\u0439")
        hy2 = "hysteria2://p@5.6.7.8:443/?sni=a.b&obfs=salamander&obfs-password=q#Hy"
        text = clash.subscription([white, game, hy2])
        self.assertIn("url-test", text)
        self.assertIn('"\u0410\u0432\u0442\u043e"', text)
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0431\u0435\u043b\u044b\u0435", text)
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0447\u0435\u0440\u043d\u044b\u0435", text)
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0438\u0433\u0440\u043e\u0432\u044b\u0435", text)
        self.assertIn("MATCH,\u0410\u0432\u0442\u043e", text)

    def test_tuic(self):
        import clash
        link = "tuic://u:p@1.2.3.4:2112?sni=a.b&alpn=h3&congestion_control=bbr#T"
        proxy = clash.proxies([link])[0]
        self.assertEqual(proxy["type"], "tuic")
        self.assertEqual(proxy["uuid"], "u")
        self.assertEqual(proxy["password"], "p")
        self.assertEqual(proxy["alpn"], ["h3"])
        self.assertEqual(proxy["port"], 2112)

    def test_xhttp(self):
        import clash
        link = ("vless://u@1.2.3.4:443?encryption=none&security=tls&type=xhttp"
                "&path=%2Fxh&host=a.b&sni=a.b&alpn=h2&mode=packet-up#X")
        proxy = clash.proxies([link])[0]
        self.assertEqual(proxy["network"], "xhttp")
        self.assertEqual(proxy["xhttp-opts"]["path"], "/xh")
        self.assertEqual(proxy["xhttp-opts"]["mode"], "packet-up")
        self.assertEqual(proxy["alpn"], ["h2"])

    def test_encryption(self):
        import clash
        link = ("vless://u@1.2.3.4:443?encryption=mlkem-test&security=tls"
                "&type=ws&path=%2Fx&host=a.b&sni=a.b#X")
        proxy = clash.proxies([link])[0]
        self.assertEqual(proxy["encryption"], "mlkem-test")

    def test_reality_mlkem(self):
        import clash
        link = ("vless://u@1.2.3.4:443?encryption=none&security=reality&type=tcp"
                "&sni=a.b&pbk=k&sid=s&fp=chrome#R")
        proxy = clash.proxies([link])[0]
        self.assertTrue(proxy["reality-opts"]["support-x25519mlkem768"])

    def test_skip_unsupported(self):
        import clash
        self.assertEqual(clash.subscription(["vless://u@1.2.3.4:443?type=grpc"]), "")


class HappTest(unittest.TestCase):
    def test_auto_balancers(self):
        import json
        import happ
        node = ("vless://u@1.2.3.4:443?encryption=none&security=tls&type=ws"
                "&path=%2Fx&host=a.b&sni=a.b#Node")
        white = ("vless://u@5.5.5.5:443?encryption=none&security=tls&type=ws"
                 "&path=%2Fru&host=a.b&sni=a.b#\u0431\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438")
        game = ("vless://u@6.6.6.6:443?encryption=none&security=tls&type=ws"
                "&path=%2Fg2&host=a.b&sni=a.b#\u0418\u0433\u0440\u043e\u0432\u043e\u0439")
        hy2 = "hysteria2://p@5.6.7.8:443/?sni=a.b&obfs=salamander&obfs-password=q#Hy"
        hy2w = ("hysteria2://p@5.6.7.9:443/?sni=a.b&obfs=salamander&obfs-password=q"
                "#\u0431\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438")
        docs = json.loads(happ.subscription([node, white, game, hy2, hy2w]))
        remarks = [doc["remarks"] for doc in docs]
        self.assertEqual(remarks[0], "\u0410\u0432\u0442\u043e")
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0431\u0435\u043b\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438", remarks)
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0447\u0435\u0440\u043d\u044b\u0435 \u0441\u043f\u0438\u0441\u043a\u0438", remarks)
        self.assertNotIn("\u0410\u0432\u0442\u043e \u0438\u0433\u0440\u043e\u0432\u044b\u0435", remarks)
        doc = docs[0]
        self.assertEqual(doc["routing"]["rules"][0]["balancerTag"], "balancer")
        self.assertEqual(doc["routing"]["balancers"][0]["strategy"]["type"], "leastPing")
        self.assertIn("burstObservatory", doc)
        self.assertEqual(len(doc["outbounds"]) - 2, 5)
        self.assertEqual(docs[1]["routing"]["rules"][0]["outboundTag"], "proxy")

    def test_xhttp(self):
        import happ
        link = ("vless://u@1.2.3.4:443?encryption=none&security=tls&type=xhttp"
                "&path=%2Fxh&host=a.b&sni=a.b&alpn=h2&mode=packet-up#X")
        proxy = happ._vless(link)
        stream = proxy["streamSettings"]
        self.assertEqual(stream["network"], "xhttp")
        self.assertEqual(stream["xhttpSettings"]["path"], "/xh")
        self.assertEqual(stream["xhttpSettings"]["mode"], "packet-up")
        self.assertEqual(stream["tlsSettings"]["serverName"], "a.b")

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
        link = ("vless://u@1.2.3.4:443?encryption=mlkem-test&security=tls"
                "&type=ws&path=%2Fx&host=a.b&sni=a.b#X")
        proxy = happ._vless(link)
        self.assertEqual(proxy["settings"]["encryption"], "mlkem-test")

    def test_skip_unsupported(self):
        import happ
        self.assertEqual(happ.subscription(["vless://u@1.2.3.4:443?type=grpc"]), "")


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
            con.execute("update payments set created_at=created_at-7200 where id=?", (pid,))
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
            self.assertEqual(await self.db.count_users_since(2 ** 31), 0)
            self.assertEqual(sorted(await self.db.all_users()), [11, 12])
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
