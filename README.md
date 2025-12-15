# LifeOS Coach - Telegram Bot

A production-grade Telegram bot providing "no-BS" executive coaching with AI-powered task extraction and accountability features.

## Features

- **AI Coaching**: Text and voice message analysis using Google Gemini
- **Task Extraction**: Automatic categorization into 7 life domains
- **Weekly Planning**: Top 3 outcomes tracking with weekly reviews
- **Morning Pings**: Daily accountability reminders with timezone support
- **Brain Dump**: Triage chaotic thoughts into actionable tasks
- **GDPR Compliant**: Full data export functionality

## Quick Start

1. Copy `.env.example` to `.env` and configure:
   ```bash
   cp .env.example .env
   ```

2. Set required environment variables:
   - `TELEGRAM_BOT_TOKEN` - Get from [@BotFather](https://t.me/BotFather)
   - `GEMINI_API_KEY` - Get from [Google AI Studio](https://aistudio.google.com/)

3. Run the bot:
   ```bash
   python main.py
   ```

## Production Deployment

### Deployment Checklist

- [ ] Set `ENVIRONMENT=production` for structured JSON logging
- [ ] Configure `AUTHORIZED_USER_IDS` to restrict access
- [ ] Set up PostgreSQL database with `DATABASE_URL`
- [ ] Configure monitoring to scrape `/metrics` endpoint
- [ ] Set up alerts for health check failures

### Health Check Endpoints

The bot exposes HTTP endpoints on port 8080:

| Endpoint | Description |
|----------|-------------|
| `/health` | Component status (bot, database, scheduler) |
| `/metrics` | Prometheus-format metrics |
| `/ready` | Kubernetes-style readiness probe |

### Monitoring & Metrics

Prometheus metrics available at `/metrics`:

- `lifeos_uptime_seconds` - Bot uptime
- `lifeos_api_calls_total` - API calls by operation and status
- `lifeos_api_response_time_*` - Response time statistics
- `lifeos_commands_total` - Commands used by type
- `lifeos_tasks_total` - Task actions (created, completed, parked, killed)
- `lifeos_messages_total` - Messages processed by type
- `lifeos_active_users_total` - Unique active users

### Rate Limiting

Built-in protection against abuse:

- **10 commands per minute** per user
- **5 AI API calls per minute** per user  
- **30 messages per second** global limit
- Authorized users bypass rate limits

### Graceful Shutdown

The bot handles SIGTERM and SIGINT signals:

1. Stops accepting new updates
2. Completes in-flight requests
3. Closes database connections
4. Shuts down HTTP server
5. Exits cleanly

For Kubernetes/Docker:
```yaml
terminationGracePeriodSeconds: 30
```

### GDPR Compliance

Users can export all their data using `/export`:
- Complete task history
- Profile and settings
- Timestamps and versioning
- Downloadable JSON file

## Commands

| Command | Description |
|---------|-------------|
| `/start` | Begin coaching |
| `/help` | Show all commands |
| `/setup` | Configure goals |
| `/status` | View current status |
| `/list` | List active tasks |
| `/done <id>` | Complete a task |
| `/park <id>` | Park for later |
| `/kill <id>` | Delete a task |
| `/dump <text>` | Brain dump triage |
| `/top3` | Set weekly outcomes |
| `/review` | Weekly review |
| `/timezone` | Set timezone |
| `/morningtime` | Set wake-up time |
| `/snooze` | Pause notifications |
| `/export` | Download your data |
| `/health` | Bot status (admin) |

## Voice Messages

- Maximum duration: 90 seconds
- Maximum file size: 5MB
- Supported format: OGG/Opus (Telegram native)
- Requires ffmpeg for conversion

## Development

### Running Tests

```bash
python -m pytest tests/ -v
```

### Project Structure

```
├── main.py                 # Entry point with HTTP server
├── src/
│   ├── bot.py             # Telegram bot configuration
│   ├── handlers.py        # Command and message handlers
│   ├── brain.py           # Gemini AI integration
│   ├── storage.py         # PostgreSQL/KV storage
│   ├── scheduler.py       # Morning ping scheduling
│   ├── metrics.py         # Prometheus metrics
│   ├── formatters.py      # Message formatting
│   ├── config.py          # Configuration
│   ├── middleware/
│   │   └── rate_limiter.py
│   └── utils/
│       ├── validators.py
│       ├── audio.py
│       ├── text.py
│       └── logging_config.py
└── tests/
    ├── test_rate_limiter.py
    └── test_validators.py
```

## License

MIT
