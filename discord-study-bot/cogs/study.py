"""
Study commands cog.

Provides all user-facing slash commands for the Discord study bot.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

import database as db
from spaced_repetition import ease_factor_description, quality_label

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------

COLOUR_INFO = discord.Colour.blurple()
COLOUR_SUCCESS = discord.Colour.green()
COLOUR_WARNING = discord.Colour.orange()
COLOUR_ERROR = discord.Colour.red()


def _card_embed(card: dict[str, Any], *, show_answer: bool = False) -> discord.Embed:
    """Build an embed for a flashcard."""
    embed = discord.Embed(
        title=f"Topic: {card['topic_name']}",
        colour=COLOUR_INFO,
    )
    embed.add_field(name="Question", value=card["question"], inline=False)
    if show_answer:
        embed.add_field(name="Answer", value=card["answer"], inline=False)
        embed.set_footer(text="How well did you recall this?")
    else:
        embed.set_footer(text='Click "Show Answer" when you are ready.')
    return embed


# ---------------------------------------------------------------------------
# Interactive views
# ---------------------------------------------------------------------------


class ShowAnswerView(discord.ui.View):
    """View with a single 'Show Answer' button."""

    def __init__(self, card: dict[str, Any]) -> None:
        super().__init__(timeout=300)
        self.card = card

    @discord.ui.button(label="Show Answer", style=discord.ButtonStyle.primary, emoji="👁️")
    async def show_answer(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        embed = _card_embed(self.card, show_answer=True)
        rating_view = RatingView(self.card)
        await interaction.response.edit_message(embed=embed, view=rating_view)

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]


class RatingView(discord.ui.View):
    """View with quality-rating buttons shown after the answer is revealed."""

    def __init__(self, card: dict[str, Any]) -> None:
        super().__init__(timeout=300)
        self.card = card

    # ------------------------------------------------------------------ buttons

    @discord.ui.button(label="Forgot (0)", style=discord.ButtonStyle.danger, row=0)
    async def rate_0(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._rate(interaction, 0)

    @discord.ui.button(label="Hard (3)", style=discord.ButtonStyle.secondary, row=0)
    async def rate_3(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._rate(interaction, 3)

    @discord.ui.button(label="Good (4)", style=discord.ButtonStyle.success, row=0)
    async def rate_4(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._rate(interaction, 4)

    @discord.ui.button(label="Perfect (5)", style=discord.ButtonStyle.primary, row=0)
    async def rate_5(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._rate(interaction, 5)

    # ------------------------------------------------------------------ logic

    async def _rate(self, interaction: discord.Interaction, quality: int) -> None:
        result = await db.update_card_schedule(self.card["id"], quality)

        # Disable all buttons
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]

        # Build result embed
        colour = (
            COLOUR_SUCCESS if result["recalled"] else COLOUR_ERROR
        )
        embed = _card_embed(self.card, show_answer=True)
        embed.colour = colour

        next_review_date = date.fromisoformat(result["next_review"])
        days_until = (next_review_date - date.today()).days
        if days_until == 0:
            when = "again today"
        elif days_until == 1:
            when = "tomorrow"
        else:
            when = f"in {days_until} days ({next_review_date.strftime('%b %d')})"

        ef_label = ease_factor_description(result["ease_factor"])
        reps = result["repetitions"]

        feedback_lines = [
            f"**Rating:** {quality_label(quality)}",
            f"**Next review:** {when}",
            f"**Ease:** {ef_label} (EF = {result['ease_factor']:.2f})",
            f"**Correct streak:** {reps} in a row" if reps > 0 else "**Correct streak:** reset",
        ]
        embed.add_field(
            name="Result",
            value="\n".join(feedback_lines),
            inline=False,
        )

        await interaction.response.edit_message(embed=embed, view=self)

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Progress / topic-toggle view
# ---------------------------------------------------------------------------


def _progress_embed(topic_list: list[dict]) -> discord.Embed:
    active_count = sum(1 for t in topic_list if t["active"])
    total_cards = sum(t["card_count"] or 0 for t in topic_list if t["active"])
    due_cards = sum(t["due_count"] or 0 for t in topic_list if t["active"])

    embed = discord.Embed(
        title="Study Progress",
        description=(
            f"Toggle topics on/off to control which questions you receive.\n"
            f"**{active_count}/{len(topic_list)}** topics active  •  "
            f"**{total_cards}** cards  •  **{due_cards}** due today"
        ),
        colour=COLOUR_INFO,
    )
    for t in topic_list:
        icon = "✅" if t["active"] else "❌"
        cards = t["card_count"] or 0
        due = t["due_count"] or 0
        embed.add_field(
            name=f"{icon} {t['name']}",
            value=f"{cards} card(s) | {due} due" + ("" if t["active"] else " | *inactive*"),
            inline=True,
        )
    embed.set_footer(text="@mention the bot or DM it to update your progress in plain English")
    return embed


class ProgressView(discord.ui.View):
    """Interactive view for toggling topic active states."""

    def __init__(self, topic_list: list[dict]) -> None:
        super().__init__(timeout=300)
        self.topic_list = topic_list
        self._build_buttons()

    def _build_buttons(self) -> None:
        self.clear_items()
        # One button per topic (up to 20; rows 0-3)
        for i, topic in enumerate(self.topic_list[:20]):
            row = i // 5
            label = topic["name"]
            if len(label) > 20:
                label = label[:19] + "…"
            style = (
                discord.ButtonStyle.success if topic["active"] else discord.ButtonStyle.secondary
            )
            btn = discord.ui.Button(
                label=label,
                style=style,
                row=row,
                custom_id=f"toggle_{topic['id']}",
            )
            btn.callback = self._make_toggle_callback(topic["id"])
            self.add_item(btn)

        # Enable All / Disable All on the last row (row 4)
        enable_all = discord.ui.Button(
            label="Enable All", style=discord.ButtonStyle.primary, row=4, custom_id="enable_all"
        )
        enable_all.callback = self._enable_all_callback
        self.add_item(enable_all)

        disable_all = discord.ui.Button(
            label="Disable All", style=discord.ButtonStyle.danger, row=4, custom_id="disable_all"
        )
        disable_all.callback = self._disable_all_callback
        self.add_item(disable_all)

    def _make_toggle_callback(self, topic_id: int):
        async def callback(interaction: discord.Interaction) -> None:
            # Find current state and flip it
            topic = next((t for t in self.topic_list if t["id"] == topic_id), None)
            if topic is None:
                await interaction.response.defer()
                return
            new_active = not bool(topic["active"])
            await db.set_topic_active(topic_id, new_active)
            # Refresh topic list
            self.topic_list = await db.get_topics()
            self._build_buttons()
            await interaction.response.edit_message(
                embed=_progress_embed(self.topic_list), view=self
            )
        return callback

    async def _enable_all_callback(self, interaction: discord.Interaction) -> None:
        await db.set_all_topics_active(True)
        self.topic_list = await db.get_topics()
        self._build_buttons()
        await interaction.response.edit_message(
            embed=_progress_embed(self.topic_list), view=self
        )

    async def _disable_all_callback(self, interaction: discord.Interaction) -> None:
        await db.set_all_topics_active(False)
        self.topic_list = await db.get_topics()
        self._build_buttons()
        await interaction.response.edit_message(
            embed=_progress_embed(self.topic_list), view=self
        )

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class StudyCog(commands.Cog, name="Study"):
    """All study-related slash commands."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /study
    # ------------------------------------------------------------------

    @app_commands.command(name="study", description="Get a flashcard to study right now.")
    async def study(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)

        due = await db.get_due_cards(limit=1)
        if due:
            card = due[0]
            source = "due"
        else:
            card = await db.get_random_card()
            source = "random"

        if card is None:
            topics = await db.get_topics()
            inactive = [t for t in topics if not t["active"]]
            if topics and all(not t["active"] for t in topics):
                description = (
                    "All your topics are currently inactive — you won't be asked questions "
                    "until you enable at least one.\n\n"
                    "Use `/progress` to toggle topics on, or just tell me (via @mention or DM) "
                    "which topics you've covered."
                )
            elif not topics:
                description = (
                    "You have no flashcards yet!\n\n"
                    "Add a topic with `/add_topic`, then add cards with `/add_question`."
                )
            else:
                description = (
                    "No cards are available right now.\n\n"
                    f"{len(inactive)} topic(s) are inactive. Use `/progress` to enable them."
                )
            embed = discord.Embed(
                title="No cards available",
                description=description,
                colour=COLOUR_WARNING,
            )
            await interaction.followup.send(embed=embed)
            return

        embed = _card_embed(card)
        if source == "random":
            embed.set_footer(
                text="No cards are due right now – here is a random card. "
                'Click "Show Answer" when ready.'
            )

        view = ShowAnswerView(card)
        await interaction.followup.send(embed=embed, view=view)

    # ------------------------------------------------------------------
    # /add_topic
    # ------------------------------------------------------------------

    @app_commands.command(name="add_topic", description="Add a new study topic.")
    @app_commands.describe(
        name="Short name for the topic (e.g. 'Python Basics')",
        description="Optional longer description of the topic",
    )
    async def add_topic(
        self,
        interaction: discord.Interaction,
        name: str,
        description: str = "",
    ) -> None:
        await interaction.response.defer(thinking=True)
        try:
            topic_id = await db.add_topic(name, description)
        except ValueError as exc:
            await interaction.followup.send(
                embed=discord.Embed(
                    description=f"Could not add topic: {exc}",
                    colour=COLOUR_ERROR,
                )
            )
            return

        embed = discord.Embed(
            title="Topic added",
            description=f"**{name}** (ID {topic_id})",
            colour=COLOUR_SUCCESS,
        )
        if description:
            embed.add_field(name="Description", value=description, inline=False)
        embed.set_footer(text="Add cards with /add_question")
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # /add_question
    # ------------------------------------------------------------------

    @app_commands.command(
        name="add_question", description="Add a question/answer card to a topic."
    )
    @app_commands.describe(
        topic="Name of the topic this card belongs to",
        question="The question or prompt",
        answer="The answer or explanation",
    )
    async def add_question(
        self,
        interaction: discord.Interaction,
        topic: str,
        question: str,
        answer: str,
    ) -> None:
        await interaction.response.defer(thinking=True)

        topic_row = await db.get_topic_by_name(topic)
        if topic_row is None:
            # List available topics to help the user
            topics = await db.get_topics()
            names = ", ".join(f"`{t['name']}`" for t in topics) if topics else "none yet"
            await interaction.followup.send(
                embed=discord.Embed(
                    description=(
                        f"Topic **{topic}** not found.\n"
                        f"Available topics: {names}\n\n"
                        "Create a new topic with `/add_topic`."
                    ),
                    colour=COLOUR_ERROR,
                )
            )
            return

        card_id = await db.add_card(topic_row["id"], question, answer)
        embed = discord.Embed(
            title="Card added",
            colour=COLOUR_SUCCESS,
        )
        embed.add_field(name="Topic", value=topic_row["name"], inline=True)
        embed.add_field(name="Card ID", value=str(card_id), inline=True)
        embed.add_field(name="Question", value=question, inline=False)
        embed.add_field(name="Answer", value=answer, inline=False)
        embed.set_footer(text="Card is due for review today.")
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # /topics
    # ------------------------------------------------------------------

    @app_commands.command(
        name="topics", description="List all topics with card and due-card counts."
    )
    async def topics(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)

        topic_list = await db.get_topics()
        if not topic_list:
            await interaction.followup.send(
                embed=discord.Embed(
                    description="No topics yet. Create one with `/add_topic`.",
                    colour=COLOUR_WARNING,
                )
            )
            return

        embed = discord.Embed(title="Study Topics", colour=COLOUR_INFO)
        for t in topic_list:
            due = t["due_count"] or 0
            total = t["card_count"] or 0
            status = "✅ Active" if t["active"] else "❌ Inactive"
            value_lines = [
                f"Status: **{status}** | Cards: **{total}** | Due: **{due}**",
            ]
            if t["description"]:
                value_lines.insert(0, t["description"])
            embed.add_field(
                name=t["name"],
                value="\n".join(value_lines),
                inline=False,
            )
        active_count = sum(1 for t in topic_list if t["active"])
        embed.set_footer(
            text=f"{active_count}/{len(topic_list)} topic(s) active  •  use /progress to toggle"
        )
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # /stats
    # ------------------------------------------------------------------

    @app_commands.command(name="stats", description="Show overall study statistics.")
    async def stats(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)

        s = await db.get_stats()

        embed = discord.Embed(title="Study Statistics", colour=COLOUR_INFO)
        embed.add_field(name="Total Cards", value=str(s["total_cards"]), inline=True)
        embed.add_field(name="Due Now", value=str(s["due_count"]), inline=True)
        embed.add_field(name="Topics", value=str(s["total_topics"]), inline=True)
        embed.add_field(
            name="Reviews Today", value=str(s["reviews_today"]), inline=True
        )
        streak = s["review_streak"]
        streak_str = f"{streak} day{'s' if streak != 1 else ''}"
        embed.add_field(name="Review Streak", value=streak_str, inline=True)

        if s["topics"]:
            topic_lines = []
            for t in s["topics"]:
                due = t["due_count"] or 0
                total = t["card_count"] or 0
                topic_lines.append(
                    f"**{t['name']}** — {total} card(s), {due} due"
                )
            embed.add_field(
                name="By Topic",
                value="\n".join(topic_lines) or "—",
                inline=False,
            )

        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # /settings
    # ------------------------------------------------------------------

    @app_commands.command(name="settings", description="Show current bot settings.")
    async def settings(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)

        s = await db.get_settings()

        embed = discord.Embed(title="Bot Settings", colour=COLOUR_INFO)
        embed.add_field(
            name="Study Hours",
            value=f"{s['daily_start_hour']:02d}:00 – {s['daily_end_hour']:02d}:00",
            inline=True,
        )
        embed.add_field(
            name="Questions per Day",
            value=str(s["questions_per_day"]),
            inline=True,
        )
        embed.add_field(
            name="Status",
            value="Active" if s["active"] else "Paused",
            inline=True,
        )
        channel_str = (
            f"<#{s['channel_id']}>" if s["channel_id"] else "Not set – use `/set_channel`"
        )
        embed.add_field(name="Study Channel", value=channel_str, inline=False)
        await interaction.followup.send(embed=embed)

    # ------------------------------------------------------------------
    # /set_schedule
    # ------------------------------------------------------------------

    @app_commands.command(
        name="set_schedule",
        description="Configure the daily question schedule.",
    )
    @app_commands.describe(
        start_hour="Hour of day to start sending questions (0-23)",
        end_hour="Hour of day to stop sending questions (0-23)",
        questions_per_day="Maximum number of questions to send per day",
    )
    async def set_schedule(
        self,
        interaction: discord.Interaction,
        start_hour: int,
        end_hour: int,
        questions_per_day: int,
    ) -> None:
        if not (0 <= start_hour <= 23 and 0 <= end_hour <= 23):
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Hours must be between 0 and 23.",
                    colour=COLOUR_ERROR,
                ),
                ephemeral=True,
            )
            return

        if start_hour >= end_hour:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Start hour must be before end hour.",
                    colour=COLOUR_ERROR,
                ),
                ephemeral=True,
            )
            return

        if questions_per_day < 1:
            await interaction.response.send_message(
                embed=discord.Embed(
                    description="Questions per day must be at least 1.",
                    colour=COLOUR_ERROR,
                ),
                ephemeral=True,
            )
            return

        await db.update_settings(
            daily_start_hour=start_hour,
            daily_end_hour=end_hour,
            questions_per_day=questions_per_day,
        )

        embed = discord.Embed(
            title="Schedule updated",
            colour=COLOUR_SUCCESS,
        )
        embed.add_field(
            name="Study Hours",
            value=f"{start_hour:02d}:00 – {end_hour:02d}:00",
            inline=True,
        )
        embed.add_field(
            name="Questions per Day",
            value=str(questions_per_day),
            inline=True,
        )
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /set_channel
    # ------------------------------------------------------------------

    @app_commands.command(
        name="set_channel",
        description="Set the current channel as the study channel for daily questions.",
    )
    async def set_channel(self, interaction: discord.Interaction) -> None:
        await db.update_settings(channel_id=interaction.channel_id)
        embed = discord.Embed(
            title="Study channel set",
            description=(
                f"Daily questions will be sent to <#{interaction.channel_id}>.\n"
                "Make sure the bot has permission to send messages here."
            ),
            colour=COLOUR_SUCCESS,
        )
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /pause
    # ------------------------------------------------------------------

    @app_commands.command(name="pause", description="Pause daily automatic questions.")
    async def pause(self, interaction: discord.Interaction) -> None:
        await db.update_settings(active=0)
        embed = discord.Embed(
            title="Daily questions paused",
            description="Use `/resume` to start them again.",
            colour=COLOUR_WARNING,
        )
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /resume
    # ------------------------------------------------------------------

    @app_commands.command(
        name="resume", description="Resume daily automatic questions."
    )
    async def resume(self, interaction: discord.Interaction) -> None:
        await db.update_settings(active=1)
        embed = discord.Embed(
            title="Daily questions resumed",
            description="The bot will send questions during your configured study hours.",
            colour=COLOUR_SUCCESS,
        )
        await interaction.response.send_message(embed=embed)

    # ------------------------------------------------------------------
    # /progress
    # ------------------------------------------------------------------

    @app_commands.command(
        name="progress",
        description="View and toggle which topics are active for study.",
    )
    async def progress(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        topic_list = await db.get_topics()
        if not topic_list:
            await interaction.followup.send(
                embed=discord.Embed(
                    description="No topics yet. Run the seed script or use `/add_topic`.",
                    colour=COLOUR_WARNING,
                )
            )
            return
        embed = _progress_embed(topic_list)
        view = ProgressView(topic_list)
        await interaction.followup.send(embed=embed, view=view)

    # ------------------------------------------------------------------
    # /import_topic
    # ------------------------------------------------------------------

    @app_commands.command(
        name="import_topic",
        description="Get help on bulk-importing questions into a topic.",
    )
    async def import_topic(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="Bulk Importing Questions",
            colour=COLOUR_INFO,
        )
        embed.description = (
            "There is no file-upload import yet, but you can add many cards quickly "
            "using the `/add_question` command.\n\n"
            "**Workflow:**\n"
            "1. Create a topic: `/add_topic name:Python Basics description:Core Python concepts`\n"
            "2. Add cards one by one:\n"
            "   `/add_question topic:Python Basics question:What is a list? answer:An ordered, mutable collection.`\n"
            "   `/add_question topic:Python Basics question:What does len() do? answer:Returns the number of items in a sequence.`\n\n"
            "**Tip:** You can script this using a Discord bot token and the HTTP API "
            "if you have many cards to import – send a POST request to the slash-command "
            "interaction endpoint for each card."
        )
        embed.add_field(
            name="Available commands",
            value=(
                "`/add_topic` – create a topic\n"
                "`/add_question` – add a card\n"
                "`/topics` – list topics with counts\n"
                "`/study` – study a card right now"
            ),
            inline=False,
        )
        await interaction.response.send_message(embed=embed)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(StudyCog(bot))
