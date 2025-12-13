# LifeOS Coach - Telegram Bot

A no-BS executive coaching Telegram bot that helps you stay focused, extract actionable tasks, and execute with discipline.

## Features

- **Text & Voice Support**: Send text messages or voice notes for coaching
- **Task Extraction**: Automatically extracts actionable tasks from your messages
- **7 Life Domains**: Tasks categorized into Health, Family, Money, Business, Spiritual, Home, Relationships
- **Weekly Planning**: Set your top 3 weekly outcomes
- **Morning Pings**: Daily wake-up reminders at your preferred time
- **Brain Dumps**: Triage chaos into organized tasks
- **Persistent Storage**: PostgreSQL or Replit KV fallback

## Setup on Replit

### 1. Add Secrets

Go to the **Secrets** tab (lock icon) and add:

| Secret Name | Description |
|-------------|-------------|
| `TELEGRAM_BOT_TOKEN` | Your Telegram bot token from @BotFather |
| `GEMINI_API_KEY` | Your Google Gemini API key |
| `AUTHORIZED_USER_IDS` | Comma-separated Telegram user IDs (optional) |

### 2. Run the Bot

Click the **Run** button. The bot will start polling for messages.

### 3. Test Commands

1. Open Telegram and find your bot
2. Send `/start` to begin
3. Send `/setup` to configure your goals
4. Send `/force_morning` to test the morning ping
5. Send a voice note to test audio transcription

## Commands

| Command | Description |
|---------|-------------|
| `/start` | Begin or restart |
| `/help` | Show all commands |
| `/setup` | Configure North Star goals |
| `/status` | Show weekly top 3 and stats |
| `/dump <text>` | Brain dump for triage |
| `/list` | List active tasks with actions |
| `/done <id>` | Mark task done |
| `/park <id>` | Park a task for later |
| `/kill <id>` | Remove a task |
| `/top3 <outcomes>` | Set weekly outcomes (separate with `|`) |
| `/review` | Weekly review |
| `/timezone <tz>` | Set timezone (e.g., America/New_York) |
| `/morningtime HH:MM` | Set wake-up time |
| `/snooze <duration>` | Pause pings (e.g., 2d, 12h) |
| `/export` | Export state as JSON |
| `/import <json>` | Import state |
| `/force_morning` | Test morning message |
| `/ping` | Health check |

## Deployment as Background Worker

This bot runs as a **background worker** (no web port). To deploy:

1. Go to **Deployments** tab
2. Select **Background Worker** type
3. Click **Deploy**

The bot will run continuously without needing a web server.

## Troubleshooting

### Missing ffmpeg
If voice notes fail, ffmpeg should be auto-installed. Check the console for errors.

### Missing API Key
Ensure `GEMINI_API_KEY` or `GOOGLE_API_KEY` is set in Secrets.

### Unauthorized User
If you get "Not authorized", add your Telegram user ID to `AUTHORIZED_USER_IDS`.
Find your ID by messaging @userinfobot on Telegram.

### PostgreSQL vs KV
- If `DATABASE_URL` exists: Uses PostgreSQL (recommended)
- If missing: Falls back to Replit KV store

## Architecture

```
main.py              # Entry point
src/
  config.py          # Environment variables
  bot.py             # Telegram bot setup
  brain.py           # Gemini AI integration
  storage.py         # Dual-backend storage
  handlers.py        # Command handlers
  formatters.py      # Response formatting
  utils/
    audio.py         # Voice note processing
    jsonsafe.py      # Safe JSON handling
    text.py          # Text utilities
```

## License

MIT
