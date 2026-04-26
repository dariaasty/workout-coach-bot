# Workout Coach Bot

Telegram bot for logging workouts with buttons, storing history in SQLite, and generating simple next-workout guidance from previous sessions.

## What It Does

- Creates a workout for today or yesterday
- Lets you mix blocks inside one workout: upper, lower, back, cardio
- Uses exercise buttons seeded from your existing `Тренировки` chat history
- Lets you add new custom exercises from Telegram
- Saves sets with weight and reps
- Saves free-form notes for an exercise or cardio
- Shows the latest workout summary
- Generates a simple recommendation for the next workout

## Tech

- Python 3.9+
- `python-telegram-bot`
- SQLite

## Quick Start

1. Create a Telegram bot with [@BotFather](https://t.me/BotFather) and get a token.
2. Copy `.env.example` to `.env` and fill in the token.
3. Optionally set `TELEGRAM_OWNER_ID` if you want to lock the bot to your account.
4. Install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

5. Run:

```bash
python3 main.py
```

## Commands

- `/start` - open the main menu
- `/menu` - show the main menu again
- `/cancel` - clear the current note flow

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
