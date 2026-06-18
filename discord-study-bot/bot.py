"""
Discord Study Bot – main entry point.

Usage:
    python bot.py

Requires a .env file (or environment variables) with:
    DISCORD_TOKEN=<your bot token>
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import discord
from discord.ext import commands
from dotenv import load_dotenv

import database as db

# ---------------------------------------------------------------------------
# Load environment variables
# ---------------------------------------------------------------------------

# Look for .env in the same directory as this file
_ENV_PATH = Path(__file__).with_name(".env")
load_dotenv(dotenv_path=_ENV_PATH)

DISCORD_TOKEN: str | None = os.getenv("DISCORD_TOKEN")

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)

# Quieten noisy third-party loggers
logging.getLogger("discord.gateway").setLevel(logging.WARNING)
logging.getLogger("discord.client").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)

# ---------------------------------------------------------------------------
# Bot definition
# ---------------------------------------------------------------------------

COGS = [
    "cogs.study",
    "cogs.scheduler",
    "cogs.conversation",
]


class StudyBot(commands.Bot):
    """Custom bot subclass that handles setup tasks on startup."""

    def __init__(self) -> None:
        intents = discord.Intents.default()
        # Required to read message content for @mention / DM conversation handling.
        intents.message_content = True
        super().__init__(
            command_prefix=commands.when_mentioned,  # prefix commands disabled
            intents=intents,
            help_command=None,
        )

    async def setup_hook(self) -> None:
        """Called before the bot connects to the gateway."""
        # Initialise the database
        await db.init_db()

        # Load cogs
        for cog in COGS:
            try:
                await self.load_extension(cog)
                log.info("Loaded cog: %s", cog)
            except Exception:
                log.exception("Failed to load cog: %s", cog)

        # Sync slash commands globally.
        # During development you can sync to a specific guild for instant
        # propagation: await self.tree.sync(guild=discord.Object(id=GUILD_ID))
        synced = await self.tree.sync()
        log.info("Synced %d slash command(s) globally.", len(synced))

    async def on_ready(self) -> None:
        log.info("Logged in as %s (id=%d)", self.user, self.user.id)  # type: ignore[union-attr]
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="your study progress | /study",
            )
        )

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,  # type: ignore[name-defined]
    ) -> None:
        """Global error handler for slash commands."""
        log.exception("App command error in '%s':", interaction.command, exc_info=error)
        msg = "An unexpected error occurred. Please try again."
        if isinstance(error, app_commands.CommandOnCooldown):  # type: ignore[name-defined]
            msg = f"This command is on cooldown. Try again in {error.retry_after:.1f}s."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            pass  # Nothing sensible to do if we can't respond


# Need app_commands in scope for the error handler type hint
from discord import app_commands  # noqa: E402 (after bot class definition)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def main() -> None:
    if not DISCORD_TOKEN:
        log.critical(
            "DISCORD_TOKEN is not set. "
            "Create a .env file with DISCORD_TOKEN=<your token> "
            "or set the environment variable directly."
        )
        sys.exit(1)

    bot = StudyBot()

    async with bot:
        await bot.start(DISCORD_TOKEN)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Bot stopped by user.")
