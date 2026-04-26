# Workout Coach Bot

Telegram bot for logging workouts with buttons, storing history in SQLite, and showing readable workout summaries.

## What It Does

- Creates a workout automatically for the current day
- Lets you mix blocks inside one workout: upper, lower, back, cardio
- Uses exercise buttons seeded from your existing `Тренировки` chat history
- Lets you add new custom exercises from Telegram
- Saves sets with preset or manual weight
- Saves reps only from manual input
- Saves notes for an exercise, cardio, or the whole workout
- Shows the latest workout summary
- Supports cardio logging for treadmill only, with manual duration, speed, and incline
- Can generate AI workout analysis and AI workout plans from history

## Tech

- Python 3.9+
- `python-telegram-bot`
- SQLite

## Quick Start

1. Create a Telegram bot with [@BotFather](https://t.me/BotFather) and get a token.
2. Copy `.env.example` to `.env` and fill in the token.
3. Optionally set `TELEGRAM_OWNER_ID` if you want to lock the bot to your account.
4. Add `OPENAI_API_KEY` if you want AI analysis and workout plans.
5. Install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

6. Run:

```bash
python3 main.py
```

## Commands

- `/start` - open the main menu
- `/menu` - show the main menu again
- `/cancel` - clear the current note or manual input flow

## Project Layout

- `main.py` - entry point
- `workout_bot/` - bot code
- `data/` - SQLite database created on first run

## Railway

When we are ready to deploy:

- add the same environment variables in Railway
- set the start command to `python3 main.py`
- keep the bot in polling mode for MVP

For production, Railway volume storage or Postgres would be better than ephemeral SQLite. For MVP and early testing, local SQLite is enough.
