"""
Background scheduler cog.

Uses APScheduler to automatically send flashcard questions to the configured
channel during study hours, respecting the daily question limit.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import discord
from discord.ext import commands

import database as db

log = logging.getLogger(__name__)

# APScheduler is imported lazily inside setup() so that an ImportError gives
# a clear message instead of crashing the whole bot.
try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
except ImportError as _err:  # pragma: no cover
    raise ImportError(
        "APScheduler is required: pip install APScheduler>=3.10.0"
    ) from _err


# ---------------------------------------------------------------------------
# Re-use the interactive views from the study cog
# ---------------------------------------------------------------------------


def _get_study_views() -> tuple[type, type]:
    """
    Import ShowAnswerView and RatingView from the study cog at call time
    so that we are always using the live class (avoids circular-import issues
    at module level).
    """
    from cogs.study import ShowAnswerView, RatingView  # noqa: PLC0415

    return ShowAnswerView, RatingView


def _card_embed_question(card: dict[str, Any]) -> discord.Embed:
    """Build a 'question only' embed for an automatically sent card."""
    embed = discord.Embed(
        title=f"Daily Review – {card['topic_name']}",
        colour=discord.Colour.blurple(),
    )
    embed.add_field(name="Question", value=card["question"], inline=False)
    embed.set_footer(text='Click "Show Answer" when you are ready.')
    return embed


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class SchedulerCog(commands.Cog, name="Scheduler"):
    """Background job that sends daily flashcard questions."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.scheduler: AsyncIOScheduler = AsyncIOScheduler(timezone="UTC")
        # Track how many questions have been sent today.
        # key = ISO date string, value = int count
        self._sent_today: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def cog_load(self) -> None:  # discord.py 2.x hook
        self.scheduler.add_job(
            self._check_and_send,
            trigger="interval",
            minutes=30,
            id="daily_study_check",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        self.scheduler.start()
        log.info("Scheduler started – checking every 30 minutes.")

    async def cog_unload(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            log.info("Scheduler stopped.")

    # ------------------------------------------------------------------
    # Core job
    # ------------------------------------------------------------------

    async def _check_and_send(self) -> None:
        """
        Evaluate whether a card should be sent right now, and if so, post it.

        Conditions that must ALL be true:
        - bot is active (not paused)
        - a study channel is configured
        - current UTC hour is within daily_start_hour..daily_end_hour
        - questions sent today < questions_per_day
        - there are due cards
        """
        try:
            settings = await db.get_settings()
        except Exception:
            log.exception("Could not fetch settings in scheduler job.")
            return

        if not settings["active"]:
            return

        channel_id: int | None = settings["channel_id"]
        if not channel_id:
            return

        now_hour = datetime.utcnow().hour
        if not (settings["daily_start_hour"] <= now_hour < settings["daily_end_hour"]):
            return

        today_str = date.today().isoformat()
        # Reset counter if the date has changed
        if today_str not in self._sent_today:
            self._sent_today = {today_str: 0}

        sent_count = self._sent_today[today_str]
        if sent_count >= settings["questions_per_day"]:
            return

        due_cards = await db.get_due_cards(limit=20)
        if not due_cards:
            return

        # Pick a random card from the due pool for variety
        import random  # noqa: PLC0415

        card = random.choice(due_cards)

        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except discord.NotFound:
                log.warning(
                    "Configured study channel %d not found; clearing it.", channel_id
                )
                await db.update_settings(channel_id=None)
                return
            except discord.Forbidden:
                log.warning(
                    "No permission to access channel %d.", channel_id
                )
                return

        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            log.warning("Channel %d is not a text channel.", channel_id)
            return

        ShowAnswerView, _ = _get_study_views()
        embed = _card_embed_question(card)
        view = ShowAnswerView(card)

        try:
            await channel.send(embed=embed, view=view)
            self._sent_today[today_str] = sent_count + 1
            log.info(
                "Sent daily card (id=%d) to channel %d (%d/%d today).",
                card["id"],
                channel_id,
                self._sent_today[today_str],
                settings["questions_per_day"],
            )
        except discord.Forbidden:
            log.error("Missing permission to send to channel %d.", channel_id)
        except Exception:
            log.exception("Unexpected error sending daily card.")

    # ------------------------------------------------------------------
    # Public helper – called by the bot to trigger an immediate send
    # (useful for testing or manual triggers)
    # ------------------------------------------------------------------

    async def trigger_now(self) -> bool:
        """
        Immediately attempt to send a card outside the normal schedule.

        Returns True if a card was sent, False otherwise.
        """
        before = dict(self._sent_today)
        await self._check_and_send()
        today_str = date.today().isoformat()
        return self._sent_today.get(today_str, 0) > before.get(today_str, 0)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SchedulerCog(bot))
