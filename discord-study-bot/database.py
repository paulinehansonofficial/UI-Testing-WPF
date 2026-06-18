"""
Async SQLite database layer for the Discord study bot.

All public coroutines are safe to call from any asyncio context.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import aiosqlite

log = logging.getLogger(__name__)

DB_PATH = "study_bot.db"

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_CREATE_TOPICS = """
CREATE TABLE IF NOT EXISTS topics (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    description TEXT    NOT NULL DEFAULT '',
    active      INTEGER NOT NULL DEFAULT 0
);
"""

_CREATE_CARDS = """
CREATE TABLE IF NOT EXISTS cards (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id     INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    question     TEXT    NOT NULL,
    answer       TEXT    NOT NULL,
    ease_factor  REAL    NOT NULL DEFAULT 2.5,
    interval     INTEGER NOT NULL DEFAULT 1,
    repetitions  INTEGER NOT NULL DEFAULT 0,
    next_review  TEXT    NOT NULL DEFAULT (date('now')),
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""

_CREATE_REVIEW_SESSIONS = """
CREATE TABLE IF NOT EXISTS review_sessions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id     INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    quality     INTEGER NOT NULL,
    reviewed_at TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""

_CREATE_USER_SETTINGS = """
CREATE TABLE IF NOT EXISTS user_settings (
    id                INTEGER PRIMARY KEY DEFAULT 1,
    daily_start_hour  INTEGER NOT NULL DEFAULT 9,
    daily_end_hour    INTEGER NOT NULL DEFAULT 21,
    questions_per_day INTEGER NOT NULL DEFAULT 10,
    active            INTEGER NOT NULL DEFAULT 1,
    channel_id        INTEGER
);
"""

_INSERT_DEFAULT_SETTINGS = """
INSERT OR IGNORE INTO user_settings (id) VALUES (1);
"""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def init_db(db_path: str = DB_PATH) -> None:
    """Create all tables and insert default settings row if needed."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("PRAGMA journal_mode = WAL")
        await db.execute(_CREATE_TOPICS)
        await db.execute(_CREATE_CARDS)
        await db.execute(_CREATE_REVIEW_SESSIONS)
        await db.execute(_CREATE_USER_SETTINGS)
        await db.execute(_INSERT_DEFAULT_SETTINGS)
        # Migration: add active column for databases created before this version
        try:
            await db.execute(
                "ALTER TABLE topics ADD COLUMN active INTEGER NOT NULL DEFAULT 0"
            )
            await db.commit()
        except aiosqlite.OperationalError:
            pass  # column already exists
        await db.commit()
    log.info("Database initialised at %s", db_path)


# ---------------------------------------------------------------------------
# Topics
# ---------------------------------------------------------------------------


async def add_topic(name: str, description: str = "", db_path: str = DB_PATH) -> int:
    """
    Insert a new topic and return its id.

    Raises ``ValueError`` if a topic with the same name already exists.
    """
    async with aiosqlite.connect(db_path) as db:
        try:
            cursor = await db.execute(
                "INSERT INTO topics (name, description) VALUES (?, ?)",
                (name, description),
            )
            await db.commit()
            return cursor.lastrowid  # type: ignore[return-value]
        except aiosqlite.IntegrityError:
            raise ValueError(f"A topic named '{name}' already exists.")


async def get_topics(db_path: str = DB_PATH) -> list[dict[str, Any]]:
    """
    Return all topics with card counts and due-card counts.

    Each row is a dict with keys:
        id, name, description, card_count, due_count
    """
    today_str = date.today().isoformat()
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT
                t.id,
                t.name,
                t.description,
                t.active,
                COUNT(c.id)                                            AS card_count,
                SUM(CASE WHEN c.next_review <= ? THEN 1 ELSE 0 END)   AS due_count
            FROM topics t
            LEFT JOIN cards c ON c.topic_id = t.id
            GROUP BY t.id
            ORDER BY t.name
            """,
            (today_str,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def get_topic_by_name(name: str, db_path: str = DB_PATH) -> dict[str, Any] | None:
    """Return a topic dict by name, or None if not found."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT id, name, description FROM topics WHERE name = ?", (name,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------


async def add_card(
    topic_id: int, question: str, answer: str, db_path: str = DB_PATH
) -> int:
    """Insert a new card and return its id."""
    today_str = date.today().isoformat()
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            """
            INSERT INTO cards (topic_id, question, answer, next_review)
            VALUES (?, ?, ?, ?)
            """,
            (topic_id, question, answer, today_str),
        )
        await db.commit()
        return cursor.lastrowid  # type: ignore[return-value]


async def get_due_cards(limit: int = 1, db_path: str = DB_PATH) -> list[dict[str, Any]]:
    """
    Return up to *limit* cards whose next_review date is today or earlier,
    ordered from most overdue to least.
    """
    today_str = date.today().isoformat()
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT c.*, t.name AS topic_name
            FROM cards c
            JOIN topics t ON t.id = c.topic_id
            WHERE c.next_review <= ? AND t.active = 1
            ORDER BY c.next_review ASC
            LIMIT ?
            """,
            (today_str, limit),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def get_random_card(db_path: str = DB_PATH) -> dict[str, Any] | None:
    """Return a random card from any topic, or None if no cards exist."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT c.*, t.name AS topic_name
            FROM cards c
            JOIN topics t ON t.id = c.topic_id
            WHERE t.active = 1
            ORDER BY RANDOM()
            LIMIT 1
            """
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_card_by_id(card_id: int, db_path: str = DB_PATH) -> dict[str, Any] | None:
    """Return a single card by id, or None if not found."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT c.*, t.name AS topic_name
            FROM cards c
            JOIN topics t ON t.id = c.topic_id
            WHERE c.id = ?
            """,
            (card_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def update_card_schedule(
    card_id: int, quality: int, db_path: str = DB_PATH
) -> dict[str, Any]:
    """
    Apply the SM-2 algorithm to the card and persist the result.

    Also inserts a review_sessions record.

    Returns a dict with the updated scheduling fields:
        interval, ease_factor, repetitions, next_review
    """
    from spaced_repetition import compute_next_schedule  # local import to avoid circulars

    card = await get_card_by_id(card_id, db_path=db_path)
    if card is None:
        raise ValueError(f"Card {card_id} does not exist.")

    schedule = compute_next_schedule(
        quality=quality,
        ease_factor=card["ease_factor"],
        interval=card["interval"],
        repetitions=card["repetitions"],
    )

    next_review_str = schedule.next_review.isoformat()
    reviewed_at_str = datetime.utcnow().isoformat(timespec="seconds")

    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            """
            UPDATE cards
            SET ease_factor = ?, interval = ?, repetitions = ?, next_review = ?
            WHERE id = ?
            """,
            (
                schedule.ease_factor,
                schedule.interval,
                schedule.repetitions,
                next_review_str,
                card_id,
            ),
        )
        await db.execute(
            "INSERT INTO review_sessions (card_id, quality, reviewed_at) VALUES (?, ?, ?)",
            (card_id, quality, reviewed_at_str),
        )
        await db.commit()

    return {
        "interval": schedule.interval,
        "ease_factor": schedule.ease_factor,
        "repetitions": schedule.repetitions,
        "next_review": next_review_str,
        "recalled": schedule.recalled,
    }


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------


async def get_stats(db_path: str = DB_PATH) -> dict[str, Any]:
    """
    Return aggregated statistics.

    Keys:
        total_cards     – total number of cards
        due_count       – cards due today or earlier
        total_topics    – number of topics
        reviews_today   – review sessions recorded today
        topics          – per-topic breakdown list (name, card_count, due_count)
        review_streak   – number of consecutive days with at least one review
    """
    today_str = date.today().isoformat()

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row

        # Totals
        row = await (
            await db.execute(
                """
                SELECT
                    COUNT(*)                                              AS total_cards,
                    SUM(CASE WHEN next_review <= ? THEN 1 ELSE 0 END)    AS due_count
                FROM cards
                """,
                (today_str,),
            )
        ).fetchone()
        total_cards: int = row["total_cards"] or 0
        due_count: int = row["due_count"] or 0

        # Topic count
        topic_count_row = await (
            await db.execute("SELECT COUNT(*) AS cnt FROM topics")
        ).fetchone()
        total_topics: int = topic_count_row["cnt"] or 0

        # Reviews today
        reviews_today_row = await (
            await db.execute(
                "SELECT COUNT(*) AS cnt FROM review_sessions WHERE reviewed_at LIKE ?",
                (f"{today_str}%",),
            )
        ).fetchone()
        reviews_today: int = reviews_today_row["cnt"] or 0

        # Per-topic breakdown
        topic_rows = await (
            await db.execute(
                """
                SELECT
                    t.name,
                    COUNT(c.id)                                          AS card_count,
                    SUM(CASE WHEN c.next_review <= ? THEN 1 ELSE 0 END) AS due_count
                FROM topics t
                LEFT JOIN cards c ON c.topic_id = t.id
                GROUP BY t.id
                ORDER BY t.name
                """,
                (today_str,),
            )
        ).fetchall()
        topics = [dict(r) for r in topic_rows]

        # Review streak: count consecutive days (going backwards from today) that
        # have at least one review session.
        streak_rows = await (
            await db.execute(
                """
                SELECT DISTINCT date(reviewed_at) AS review_date
                FROM review_sessions
                ORDER BY review_date DESC
                """
            )
        ).fetchall()

        streak = 0
        check_date = date.today()
        for sr in streak_rows:
            rd = date.fromisoformat(sr["review_date"])
            if rd == check_date:
                streak += 1
                check_date -= __import__("datetime").timedelta(days=1)
            elif rd < check_date:
                break

    return {
        "total_cards": total_cards,
        "due_count": due_count,
        "total_topics": total_topics,
        "reviews_today": reviews_today,
        "topics": topics,
        "review_streak": streak,
    }


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


async def get_settings(db_path: str = DB_PATH) -> dict[str, Any]:
    """Return the single user_settings row as a dict."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM user_settings WHERE id = 1")
        row = await cursor.fetchone()
        if row is None:
            raise RuntimeError("user_settings row missing – was init_db() called?")
        return dict(row)


async def update_settings(db_path: str = DB_PATH, **kwargs: Any) -> None:
    """
    Update one or more columns in user_settings.

    Allowed keyword arguments:
        daily_start_hour, daily_end_hour, questions_per_day, active, channel_id
    """
    allowed = {
        "daily_start_hour",
        "daily_end_hour",
        "questions_per_day",
        "active",
        "channel_id",
    }
    invalid = set(kwargs) - allowed
    if invalid:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(invalid))}")
    if not kwargs:
        return

    set_clause = ", ".join(f"{col} = ?" for col in kwargs)
    values = list(kwargs.values()) + [1]  # WHERE id = 1

    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            f"UPDATE user_settings SET {set_clause} WHERE id = ?", values
        )
        await db.commit()


# ---------------------------------------------------------------------------
# Topic activation
# ---------------------------------------------------------------------------


async def set_topic_active(
    topic_id: int, active: bool, db_path: str = DB_PATH
) -> None:
    """Mark a single topic as active (included in study sessions) or inactive."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "UPDATE topics SET active = ? WHERE id = ?", (int(active), topic_id)
        )
        await db.commit()


async def set_all_topics_active(active: bool, db_path: str = DB_PATH) -> None:
    """Mark every topic as active or inactive at once."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("UPDATE topics SET active = ?", (int(active),))
        await db.commit()
