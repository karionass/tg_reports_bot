import aiosqlite
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
DB_PATH = "support.db"


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS messages (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id    INTEGER NOT NULL,
                chat_id       INTEGER NOT NULL,
                chat_title    TEXT,
                sender_id     INTEGER,
                sender_name   TEXT,
                text          TEXT NOT NULL,
                date          TEXT NOT NULL,
                category      TEXT,
                priority      TEXT,
                classified_at TEXT,
                UNIQUE(message_id, chat_id)
            );

            CREATE TABLE IF NOT EXISTS reports (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                period_from TEXT,
                period_to   TEXT,
                content     TEXT,
                created_at  TEXT
            );
        """)
        await db.commit()
    logger.info("DB initialised")


async def save_message(
    message_id: int,
    chat_id: int,
    chat_title: str,
    sender_id: int,
    sender_name: str,
    text: str,
    date: str,
) -> bool:
    """Returns True if new message was inserted."""
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("""
            INSERT OR IGNORE INTO messages
                (message_id, chat_id, chat_title, sender_id, sender_name, text, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (message_id, chat_id, chat_title, sender_id, sender_name, text, date))
        await db.commit()
        return cur.rowcount > 0


async def get_unclassified(limit: int = 200) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT * FROM messages
            WHERE category IS NULL AND length(text) > 2
            ORDER BY date ASC LIMIT ?
        """, (limit,))
        return [dict(r) for r in await cur.fetchall()]


async def update_classifications(items: list[dict]):
    async with aiosqlite.connect(DB_PATH) as db:
        now = datetime.now(timezone.utc).isoformat()
        for item in items:
            await db.execute("""
                UPDATE messages SET category=?, priority=?, classified_at=?
                WHERE id=?
            """, (item["category"], item["priority"], now, item["id"]))
        await db.commit()


async def get_messages_since(since_iso: str) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("""
            SELECT * FROM messages
            WHERE date >= ? AND category IS NOT NULL
            ORDER BY chat_id, date ASC
        """, (since_iso,))
        return [dict(r) for r in await cur.fetchall()]


async def get_last_report_date() -> str | None:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT MAX(period_to) FROM reports")
        row = await cur.fetchone()
    return row[0] if row and row[0] else None


async def save_report(period_from: str, period_to: str, content: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT INTO reports (period_from, period_to, content, created_at)
            VALUES (?, ?, ?, ?)
        """, (period_from, period_to, content,
              datetime.now(timezone.utc).isoformat()))
        await db.commit()


async def get_last_report() -> dict | None:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM reports ORDER BY created_at DESC LIMIT 1")
        row = await cur.fetchone()
    return dict(row) if row else None


async def get_stats() -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        stats = {}
        rows = await (await db.execute("""
            SELECT
                COUNT(*) as total,
                COUNT(CASE WHEN category='bug'       THEN 1 END) as bugs,
                COUNT(CASE WHEN category='question'  THEN 1 END) as questions,
                COUNT(CASE WHEN category='complaint' THEN 1 END) as complaints,
                COUNT(CASE WHEN category='feature'   THEN 1 END) as features,
                COUNT(CASE WHEN category='offtopic'  THEN 1 END) as offtopic,
                COUNT(CASE WHEN category IS NULL     THEN 1 END) as unclassified
            FROM messages
        """)).fetchone()
        keys = ["total","bugs","questions","complaints","features","offtopic","unclassified"]
        stats = dict(zip(keys, rows))

        cur = await db.execute("SELECT COUNT(*) FROM reports")
        stats["reports"] = (await cur.fetchone())[0]

        # Distinct chats
        cur = await db.execute(
            "SELECT chat_title, COUNT(*) FROM messages GROUP BY chat_id")
        stats["chats"] = {r[0] or "?": r[1] for r in await cur.fetchall()}

    return stats

async def reset_database():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM messages")
        await db.execute("DELETE FROM reports")
        await db.execute("DELETE FROM sqlite_sequence WHERE name='messages'")
        await db.execute("DELETE FROM sqlite_sequence WHERE name='reports'")
        await db.commit()