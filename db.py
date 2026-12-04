import os
import time

import aiosqlite

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    sub_url TEXT NOT NULL,
    sub_given_at INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    amount TEXT NOT NULL,
    method TEXT NOT NULL,
    status TEXT NOT NULL,
    external_id TEXT,
    created_at INTEGER NOT NULL,
    paid_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_payments_ext ON payments(external_id);
CREATE INDEX IF NOT EXISTS idx_payments_status_method ON payments(status, method);
CREATE TABLE IF NOT EXISTS support (
    admin_id INTEGER NOT NULL DEFAULT 0,
    msg_id INTEGER NOT NULL,
    tg_id INTEGER NOT NULL,
    answered INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (admin_id, msg_id)
);
CREATE INDEX IF NOT EXISTS idx_support_tg ON support(tg_id, answered);
CREATE INDEX IF NOT EXISTS idx_support_open ON support(answered, created_at);
CREATE TABLE IF NOT EXISTS pending_donate (
    tg_id INTEGER PRIMARY KEY,
    amount TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'stars',
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sub_hits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER,
    sub_id TEXT NOT NULL,
    user_agent TEXT,
    ip TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sub_hits_sub ON sub_hits(sub_id, created_at);
CREATE INDEX IF NOT EXISTS idx_sub_hits_created ON sub_hits(created_at);
CREATE INDEX IF NOT EXISTS idx_users_created ON users(created_at);
"""


async def init():
    os.makedirs(os.path.dirname(config.DB_PATH), exist_ok=True)
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.executescript(SCHEMA)
        cur = await db.execute("PRAGMA table_info(pending_donate)")
        cols = {r[1] for r in await cur.fetchall()}
        if "kind" not in cols:
            await db.execute("ALTER TABLE pending_donate ADD COLUMN kind TEXT NOT NULL DEFAULT 'stars'")
        cur = await db.execute("PRAGMA table_info(support)")
        cols = {r[1] for r in await cur.fetchall()}
        if "admin_id" not in cols:
            await db.execute("DROP INDEX IF EXISTS idx_support_tg")
            await db.execute("DROP INDEX IF EXISTS idx_support_open")
            await db.execute("DROP TABLE IF EXISTS support_old")
            await db.execute("ALTER TABLE support RENAME TO support_old")
            await db.execute(
                """CREATE TABLE support (
                       admin_id INTEGER NOT NULL DEFAULT 0,
                       msg_id INTEGER NOT NULL,
                       tg_id INTEGER NOT NULL,
                       answered INTEGER NOT NULL DEFAULT 0,
                       created_at INTEGER NOT NULL,
                       PRIMARY KEY (admin_id, msg_id)
                   )"""
            )
            await db.execute(
                """INSERT INTO support (admin_id, msg_id, tg_id, answered, created_at)
                   SELECT 0, msg_id, tg_id, answered, created_at FROM support_old"""
            )
            await db.execute("DROP TABLE support_old")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_support_tg ON support(tg_id, answered)")
            await db.execute("CREATE INDEX IF NOT EXISTS idx_support_open ON support(answered, created_at)")
        await db.commit()


def _now():
    return int(time.time())


async def get_user(tg_id):
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def save_user(tg_id, sub_url):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            """INSERT INTO users (tg_id, sub_url, sub_given_at, created_at)
               VALUES (?,?,?,?)
               ON CONFLICT(tg_id) DO UPDATE SET
                   sub_url=excluded.sub_url,
                   sub_given_at=excluded.sub_given_at""",
            (tg_id, sub_url, _now(), _now()),
        )
        await db.commit()


async def add_payment(tg_id, amount, method, status, external_id=None):
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            """INSERT INTO payments (tg_id, amount, method, status, external_id, created_at)
               VALUES (?,?,?,?,?,?)""",
            (tg_id, str(amount), method, status, external_id, _now()),
        )
        await db.commit()
        return cur.lastrowid


async def mark_paid(pid):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute("UPDATE payments SET status='paid', paid_at=? WHERE id=?", (_now(), pid))
        await db.commit()


async def pending_crypto_payments(max_age=0):
    query = "SELECT * FROM payments WHERE status='pending' AND method='crypto'"
    params = []
    if max_age:
        query += " AND created_at >= ?"
        params.append(_now() - int(max_age))
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(query, params)
        return [dict(r) for r in await cur.fetchall()]


async def stats():
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users")
        users = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COALESCE(SUM(CAST(amount AS REAL)),0) FROM payments WHERE status='paid' AND method='stars'")
        stars = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COALESCE(SUM(CAST(amount AS REAL)),0) FROM payments WHERE status='paid' AND method='crypto'")
        crypto = (await cur.fetchone())[0]
        cur = await db.execute("SELECT COUNT(*) FROM support WHERE answered=0")
        open_tickets = (await cur.fetchone())[0]
        return users, stars, crypto, open_tickets


async def count_users_since(ts):
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute("SELECT COUNT(*) FROM users WHERE created_at >= ?", (ts,))
        return (await cur.fetchone())[0]


async def users_recent(limit=20):
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in await cur.fetchall()]


async def all_users():
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute("SELECT tg_id FROM users ORDER BY created_at")
        return [r[0] for r in await cur.fetchall()]


async def add_support(admin_id, msg_id, tg_id):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            """INSERT OR IGNORE INTO support (admin_id, msg_id, tg_id, answered, created_at)
               VALUES (?,?,?,0,?)""",
            (admin_id, msg_id, tg_id, _now()),
        )
        await db.commit()


async def support_by_msg(admin_id, msg_id):
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM support WHERE admin_id=? AND msg_id=? LIMIT 1",
            (admin_id, msg_id),
        )
        row = await cur.fetchone()
        if not row:
            cur = await db.execute(
                "SELECT * FROM support WHERE admin_id=0 AND msg_id=? LIMIT 1", (msg_id,))
            row = await cur.fetchone()
        return dict(row) if row else None


async def mark_support_answered(admin_id, msg_id):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "UPDATE support SET answered=1 WHERE admin_id=? AND msg_id=?",
            (admin_id, msg_id),
        )
        await db.commit()


async def open_tickets():
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT tg_id, MAX(created_at) AS last_at FROM support WHERE answered=0 GROUP BY tg_id ORDER BY last_at"
        )
        return [dict(r) for r in await cur.fetchall()]


async def set_pending_donate(tg_id, kind, amount=0):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT INTO pending_donate (tg_id, amount, kind, created_at) VALUES (?,?,?,?) "
            "ON CONFLICT(tg_id) DO UPDATE SET amount=excluded.amount, kind=excluded.kind, created_at=excluded.created_at",
            (tg_id, str(amount), kind, _now()),
        )
        await db.commit()


async def record_sub_hit(sub_id, user_agent, ip):
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT INTO sub_hits (sub_id, user_agent, ip, created_at) VALUES (?,?,?,?)",
            (sub_id, (user_agent or "")[:200], (ip or "")[:64], _now()),
        )
        await db.commit()


async def cleanup_sub_hits(days=30):
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "DELETE FROM sub_hits WHERE created_at < ?", (_now() - days * 86400,))
        await db.commit()
        return cur.rowcount


async def recent_devices(sub_id, limit=20):
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT user_agent, ip, MAX(created_at) AS last_at, COUNT(*) AS hits "
            "FROM sub_hits WHERE sub_id=? GROUP BY user_agent, ip ORDER BY last_at DESC LIMIT ?",
            (sub_id, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def pop_pending_donate(tg_id):
    async with aiosqlite.connect(config.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM pending_donate WHERE tg_id=?", (tg_id,))
        row = await cur.fetchone()
        if row:
            await db.execute("DELETE FROM pending_donate WHERE tg_id=?", (tg_id,))
            await db.commit()
        return dict(row) if row else None