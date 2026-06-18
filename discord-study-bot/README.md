# Discord Study Bot

A Discord bot that helps you study using **spaced repetition** — it sends you flashcard questions throughout the day and schedules future reviews based on how well you recalled each answer.

## Setup

### 1. Create a Discord Bot Application

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. Navigate to the **Bot** tab and click **Add Bot**.
3. Under **Token**, click **Reset Token** and copy it.
4. Under **Privileged Gateway Intents**, enable **Server Members Intent** (optional — only needed if you want the bot to address you by name).
5. Under **OAuth2 → URL Generator**, select the `bot` and `applications.commands` scopes, then the **Send Messages** and **Read Message History** bot permissions. Open the generated URL to invite the bot to your server.

### 2. Configure the bot

```bash
cd discord-study-bot
cp .env.example .env
# Edit .env and paste your token:
#   DISCORD_TOKEN=your_actual_token_here
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the bot

```bash
python bot.py
```

The bot will create `study_bot.db` in the current directory on first run.

---

## Slash Commands

| Command | Description |
|---|---|
| `/study` | Get a flashcard right now (prioritises due cards) |
| `/add_topic name: description:` | Create a new study topic |
| `/add_question topic: question: answer:` | Add a flashcard to a topic |
| `/topics` | List all topics with card and due-card counts |
| `/stats` | Show overall statistics and review streak |
| `/settings` | Show current schedule settings |
| `/set_channel` | Set the current channel for daily questions |
| `/set_schedule start_hour: end_hour: questions_per_day:` | Configure when and how many questions to send |
| `/pause` | Pause automatic daily questions |
| `/resume` | Resume automatic daily questions |
| `/import_topic` | Help text for adding many cards at once |

---

## How Spaced Repetition Works

After each answer you rate your recall on a 4-point scale:

| Button | Quality | Meaning |
|---|---|---|
| **Forgot (0)** | 0 | Complete blackout |
| **Hard (3)** | 3 | Correct but difficult |
| **Good (4)** | 4 | Correct after a hesitation |
| **Perfect (5)** | 5 | Instantly recalled |

The bot uses the **SM-2 algorithm** (the same one behind Anki) to schedule the next review:

- **First correct answer** → review again in 1 day
- **Second correct answer** → review again in 6 days
- **Subsequent correct answers** → interval multiplies by the card's *ease factor* (starts at 2.5)
- **Wrong answer** → reset to 1-day interval and start the streak over
- Cards you always nail get pushed further and further out; cards you struggle with keep coming back soon.

---

## Example Workflow

```
# 1. Create a topic
/add_topic name:Python Basics description:Core Python language features

# 2. Add some cards
/add_question topic:Python Basics question:What is a list comprehension? answer:A concise way to create lists: [expr for item in iterable if condition]
/add_question topic:Python Basics question:What does *args do in a function definition? answer:Collects extra positional arguments into a tuple.

# 3. Configure the bot
/set_channel          ← run this in your study channel
/set_schedule start_hour:9 end_hour:21 questions_per_day:10

# 4. Study
/study                ← get a card right now
```

The bot will then automatically send questions throughout the day between 09:00 and 21:00 UTC, up to 10 per day.

---

## File Layout

```
discord-study-bot/
├── bot.py               # Entry point
├── database.py          # Async SQLite layer (aiosqlite)
├── spaced_repetition.py # SM-2 algorithm
├── cogs/
│   ├── study.py         # All slash commands + interactive buttons
│   └── scheduler.py     # APScheduler background job
├── requirements.txt
└── .env.example
```
