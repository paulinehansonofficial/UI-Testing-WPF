"""
Conversational interface cog.

Listens for @mentions and DMs so the user can tell the bot which FOR508
topics they've covered using plain English.  No extra API key required —
intent and topic matching is done with regex and keyword lists.

Examples of supported messages:
  "I've covered memory forensics and windows artifacts"
  "I haven't done threat hunting yet"
  "I've finished the whole course, enable everything"
  "disable lateral movement for now"
  "what topics do I have active?"
  "reset everything back to inactive"
"""

from __future__ import annotations

import logging
import re
from typing import Any

import discord
from discord.ext import commands

import database as db

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------

# Matches phrases meaning "I have covered / want to enable"
_ENABLE_RE = re.compile(
    r"\b(covered?|finished?|done|completed?|studied?|learned?|know|"
    r"enabl\w*|activat\w*|up to|reached?|moving on|starting|started|"
    r"begin\w*|on to|ready for|just did|just finished)\b",
    re.IGNORECASE,
)

# Matches phrases meaning "I have NOT covered / want to disable"
_DISABLE_RE = re.compile(
    r"\b(haven'?t|not yet|not covered|not done|not finished|"
    r"disabl\w*|deactivat\w*|skip\w*|remov\w*|exclud\w*|ignor\w*)\b",
    re.IGNORECASE,
)

# Matches "all topics / everything" as a scope modifier
_ALL_RE = re.compile(
    r"\b(all|everything|every topic|all topics|entire course|whole course|"
    r"all of it|the lot)\b",
    re.IGNORECASE,
)

# Matches "show me / what are / list" status queries
_STATUS_RE = re.compile(
    r"\b(what|which|show|list|status|progress|my topics|current|"
    r"what topics|how many|what have)\b",
    re.IGNORECASE,
)

# Matches "reset / start fresh" intent (disable everything)
_RESET_RE = re.compile(
    r"\b(reset|start fresh|start over|disable all|deactivate all|"
    r"clear all|wipe|none|nothing)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Topic keyword mapping
# Each entry: (canonical_name_fragment, [keywords…])
# Keywords are matched case-insensitively anywhere in the message.
# More specific phrases are listed first so they win over single-word matches.
# ---------------------------------------------------------------------------

_TOPIC_KEYWORDS: list[tuple[str, list[str]]] = [
    (
        "Memory Forensics",
        [
            "memory forensics",
            "memory analysis",
            "volatility",
            "process inject",
            "dkom",
            "malfind",
            "process hollow",
            "vad tree",
            "eprocess",
            "memory",
        ],
    ),
    (
        "Windows Artifact Analysis",
        [
            "windows artifact",
            "artifact analysis",
            "shimcache",
            "shim cache",
            "amcache",
            "prefetch",
            "shellbag",
            "shell bag",
            "userassist",
            "user assist",
            "jump list",
            "jumplist",
            "lnk file",
            "recent docs",
            "bam ",       # trailing space avoids matching "bamboo" etc.
            "typedpath",
            "runmru",
            "artifact",
        ],
    ),
    (
        "NTFS & Disk Forensics",
        [
            "ntfs",
            "disk forensics",
            "master file table",
            "mft",
            "usn journal",
            "usnJrnl",
            "logfile",
            "$logfile",
            "alternate data stream",
            "ads ",
            "zone.identifier",
            "mark of the web",
            "motw",
            "file system",
            "filesystem",
            "timestomp",
            "slack space",
        ],
    ),
    (
        "Windows Event Log Forensics",
        [
            "event log",
            "event logs",
            "evtx",
            "event id",
            "logon type",
            "security log",
            "4624",
            "4625",
            "4688",
            "powershell log",
            "script block",
        ],
    ),
    (
        "Threat Hunting",
        [
            "threat hunt",
            "hunting",
            "mitre att",
            "att&ck",
            "attck",
            "lolbin",
            "living off the land",
            "ioc",
            "ttp",
            "beaconing",
            "beacon",
            "kerberoast",
            "as-rep",
            "asrep",
            "pyramid of pain",
            "stack count",
            "frequency analysis",
        ],
    ),
    (
        "Incident Response",
        [
            "incident response",
            "dfir",
            "picerl",
            "order of volatility",
            "triage",
            "velociraptor",
            "kape",
            "forensic image",
            "live response",
            "dead.box",
            "containment",
            "eradication",
            "dwell time",
        ],
    ),
    (
        "Lateral Movement & Persistence",
        [
            "lateral movement",
            "lateral",
            "pass.the.hash",
            "pass the hash",
            "pth",
            "pass.the.ticket",
            "pass the ticket",
            "golden ticket",
            "silver ticket",
            "psexec",
            "psexesvc",
            "dcsync",
            "dc sync",
            "wmi persist",
            "persistence",
            "lsass",
            "mimikatz",
            "kerberos ticket",
        ],
    ),
    (
        "Anti-Forensics Detection",
        [
            "anti-forensic",
            "antiforensic",
            "anti forensic",
            "timestomp",
            "log clear",
            "event log clear",
            "vss",
            "shadow copy",
            "secure delete",
            "sdelete",
            "file wip",
        ],
    ),
]


def _find_matching_topics(
    text: str, all_topics: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """
    Return the subset of *all_topics* whose name or keywords appear in *text*.

    Builds a lookup from normalised topic names to topic dicts, then checks
    each keyword list.  Returns topics in the order they first appear in
    *all_topics* (preserves DB order).
    """
    text_lower = text.lower()
    matched_ids: set[int] = set()
    result: list[dict[str, Any]] = []

    # Build a normalised name → topic dict map
    name_map: dict[str, dict[str, Any]] = {
        t["name"].lower(): t for t in all_topics
    }

    for canonical_fragment, keywords in _TOPIC_KEYWORDS:
        # Find the matching topic by partial name match
        topic = next(
            (
                t
                for name, t in name_map.items()
                if canonical_fragment.lower() in name
            ),
            None,
        )
        if topic is None:
            continue
        if topic["id"] in matched_ids:
            continue

        for kw in keywords:
            if kw.lower() in text_lower:
                matched_ids.add(topic["id"])
                result.append(topic)
                break

    return result


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------


def _topic_list_str(topics: list[dict[str, Any]]) -> str:
    return "\n".join(f"  • **{t['name']}**" for t in topics)


async def _build_status_reply(all_topics: list[dict[str, Any]]) -> str:
    active = [t for t in all_topics if t["active"]]
    inactive = [t for t in all_topics if not t["active"]]
    lines = ["Here's your current study progress:\n"]
    for t in all_topics:
        icon = "✅" if t["active"] else "❌"
        lines.append(f"{icon} **{t['name']}** ({t['card_count'] or 0} cards)")
    if not active:
        lines.append(
            "\nNo topics are active yet — tell me which ones you've covered "
            "and I'll enable them for you."
        )
    else:
        due = sum(t["due_count"] or 0 for t in active)
        lines.append(
            f"\n**{len(active)}** topic(s) active, **{due}** card(s) due today."
        )
    lines.append("\nUse `/progress` to toggle topics interactively.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class ConversationCog(commands.Cog, name="Conversation"):
    """Handles natural-language @mentions and DMs for topic management."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        # Ignore messages from bots (including ourselves)
        if message.author.bot:
            return

        is_dm = isinstance(message.channel, discord.DMChannel)
        is_mention = self.bot.user in message.mentions  # type: ignore[operator]

        if not (is_dm or is_mention):
            return

        # Strip the mention prefix to get the actual content
        content = message.content
        if self.bot.user:
            content = content.replace(f"<@{self.bot.user.id}>", "").strip()
            content = content.replace(f"<@!{self.bot.user.id}>", "").strip()

        if not content:
            await message.channel.send(
                "Hey! Tell me which FOR508 topics you've covered and I'll enable them "
                "for you — or use `/progress` to toggle them interactively."
            )
            return

        all_topics = await db.get_topics()
        if not all_topics:
            await message.channel.send(
                "There are no topics loaded yet. Run `seed_for508.py` first, "
                "or add topics with `/add_topic`."
            )
            return

        # --- Determine intent ---

        wants_status = bool(_STATUS_RE.search(content))
        wants_reset = bool(_RESET_RE.search(content))
        wants_all = bool(_ALL_RE.search(content))
        has_disable = bool(_DISABLE_RE.search(content))
        has_enable = bool(_ENABLE_RE.search(content))

        # Status query — highest priority
        if wants_status and not has_enable and not has_disable:
            reply = await _build_status_reply(all_topics)
            await message.channel.send(reply)
            return

        # Reset everything → disable all
        if wants_reset:
            await db.set_all_topics_active(False)
            await message.channel.send(
                "Done — all topics have been set to **inactive**. "
                "Tell me which ones you've covered when you're ready to start studying them."
            )
            return

        # Enable / disable ALL topics
        if wants_all:
            if has_disable and not has_enable:
                await db.set_all_topics_active(False)
                await message.channel.send(
                    "Got it — I've **disabled all** topics. "
                    "Let me know when you've covered some and I'll re-enable them."
                )
            else:
                await db.set_all_topics_active(True)
                all_topics = await db.get_topics()
                total_due = sum(t["due_count"] or 0 for t in all_topics)
                await message.channel.send(
                    f"Got it — I've **enabled all {len(all_topics)} topics**. "
                    f"You have **{total_due}** card(s) due today. Good luck!"
                )
            return

        # Find specific topics mentioned in the message
        matched = _find_matching_topics(content, all_topics)

        if not matched:
            # Couldn't identify any topic — give a helpful nudge
            topic_names = ", ".join(f"**{t['name']}**" for t in all_topics)
            await message.channel.send(
                f"I couldn't work out which topic(s) you meant. "
                f"Here are the available topics: {topic_names}.\n\n"
                f"Try something like: \"I've covered Memory Forensics and Threat Hunting\" "
                f"— or use `/progress` to toggle topics with buttons."
            )
            return

        # Apply the action to each matched topic
        # Default is to enable unless there's a clear disable signal with no enable signal
        enable = not (has_disable and not has_enable)

        changed_names = []
        for topic in matched:
            await db.set_topic_active(topic["id"], enable)
            changed_names.append(topic["name"])

        # Refresh for updated counts
        all_topics = await db.get_topics()
        active_topics = [t for t in all_topics if t["active"]]

        action_word = "enabled" if enable else "disabled"
        topic_bullets = _topic_list_str(matched)

        if enable:
            total_due = sum(
                t["due_count"] or 0
                for t in all_topics
                if t["id"] in {m["id"] for m in matched}
            )
            reply = (
                f"Got it! I've **{action_word}** {len(matched)} topic(s):\n"
                f"{topic_bullets}\n\n"
                f"You now have **{total_due}** card(s) due from these topics. "
                f"Use `/study` to dive in, or `/progress` to see all your topics."
            )
        else:
            reply = (
                f"Got it! I've **{action_word}** {len(matched)} topic(s):\n"
                f"{topic_bullets}\n\n"
                f"You won't be asked questions from these until you re-enable them. "
                f"**{len(active_topics)}** topic(s) still active."
            )

        await message.channel.send(reply)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ConversationCog(bot))
