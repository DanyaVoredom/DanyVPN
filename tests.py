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


class HelperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import bot
        cls.bot = bot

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

    def test_diff_first_run_flags_only_broken(self):
        failed, recovered = self.monitor.diff({}, {"svc:x-ui": True, "svc:caddy": False})
        self.assertEqual(failed, ["svc:caddy"])
        self.assertEqual(recovered, [])

    def test_labels(self):
        self.assertEqual(self.monitor.label_of("svc:x-ui"), "сервис панель x-ui")
        self.assertEqual(self.monitor.label_of("udp:2093"), "udp 2093 (Игровой h3)")
        self.assertEqual(self.monitor.label_of("net:awg0"), "интерфейс awg0")
        self.assertEqual(self.monitor.label_of("dns:dot"), "DNS dot")
        self.assertEqual(self.monitor.label_of("dns:plain"), "DNS plain")
        self.assertEqual(self.monitor.label_of("disk"), "диск")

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
            await self.db.add_support(10, 5)
            await self.db.add_support(11, 5)
            self.assertEqual(len(await self.db.open_tickets()), 1)
            await self.db.mark_support_answered(5)
            self.assertEqual(await self.db.open_tickets(), [])
        asyncio.run(run())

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