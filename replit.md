# LifeOS Coach - Telegram Bot

## Overview

LifeOS Coach is a production-grade Telegram bot that provides "no-BS" executive coaching. The bot accepts text messages and voice notes, uses Google Gemini AI to analyze input and extract actionable tasks, and helps users stay focused on their goals through structured coaching responses and daily accountability pings.

Key capabilities:
- Text and voice message processing with AI-powered coaching responses
- Automatic task extraction categorized into 7 life domains (Health, Family, Money, Business, Spiritual, Home, Relationships)
- Weekly planning with top 3 outcomes tracking
- Daily morning ping reminders for accountability
- Brain dump triage for organizing chaotic thoughts
- Persistent user state storage with PostgreSQL or fallback options

## User Preferences

Preferred communication style: Simple, everyday language.

## System Architecture

### Application Type
This is a **background worker bot** with an auxiliary HTTP server. It uses Telegram's polling mechanism for messages and exposes health/metrics endpoints on port 8080.

### Core Components

**Entry Point (`main.py`)**
- Validates required environment variables (TELEGRAM_BOT_TOKEN, GEMINI_API_KEY)
- Starts HTTP server on port 8080 for health checks and Prometheus metrics
- Implements graceful shutdown with signal handlers (SIGTERM, SIGINT)
- Runs the Telegram bot with proper lifecycle management

**Bot Layer (`src/bot.py`)**
- Configures the python-telegram-bot Application with command and message handlers
- Manages scheduled jobs for morning ping reminders
- Routes incoming updates to appropriate handlers

**Handler Layer (`src/handlers.py`)**
- Implements all Telegram command handlers (/start, /help, /setup, /list, /done, /health, etc.)
- Processes text and voice messages
- Manages user authorization checks
- Orchestrates state updates and AI interactions

**Scheduler (`src/scheduler.py`)**
- Manages morning ping scheduling with timezone support
- Implements retry logic with tenacity for network resilience
- Records metrics for morning ping delivery

**AI Brain (`src/brain.py`)**
- Integrates with Google Gemini API for:
  - Text analysis and coaching response generation
  - Voice note transcription
  - Task extraction with structured JSON output
- Uses Pydantic models for strict schema validation (CoachResponse, ExtractedTask)
- Implements retry logic with tenacity for API resilience

**Storage Layer (`src/storage.py`)**
- Abstract StorageBackend interface for storage-agnostic design
- Primary: PostgreSQL backend when DATABASE_URL is configured
- Fallback: Replit Key-Value store or in-memory storage
- Per-user asyncio locks for atomic state updates
- ThreadPoolExecutor for non-blocking database operations
- State versioning with migration support
- Deduplication tracking for processed messages

**Metrics (`src/metrics.py`)**
- Prometheus-compatible metrics collector
- Tracks API calls, response times, success/failure rates
- User engagement metrics (commands, tasks, messages)
- Export via /metrics HTTP endpoint

**Middleware (`src/middleware/rate_limiter.py`)**
- Token bucket rate limiting algorithm
- Per-user command limits (10/minute default)
- Per-user API call limits (5/minute default)
- Global message throttling (30/second default)
- Admin bypass support

**Validators (`src/utils/validators.py`)**
- Input sanitization for text messages
- Timezone validation with suggestions
- Time format validation (HH:MM)
- Task ID and duration validation

### HTTP Endpoints (Port 8080)
- `/health` - Health check with component status (bot, database, scheduler)
- `/metrics` - Prometheus-format metrics export
- `/ready` - Kubernetes-style readiness probe

### Data Model
User state is stored as a JSON blob containing:
- Profile (timezone, morning time, north star goals)
- Weekly plan (top 3 outcomes, domino task)
- Active tasks with domain categorization
- Deduplication records for message/voice file IDs
- State version for migrations

### Audio Processing
- Voice notes arrive as OGG/Opus format from Telegram
- Converted to MP3 using ffmpeg subprocess for Gemini compatibility
- Temporary files managed in /tmp with cleanup

### Configuration (`src/config.py`)
- All secrets loaded via environment variables (never hardcoded)
- Supports TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, DATABASE_URL
- Optional AUTHORIZED_USER_IDS for access control
- Configurable timezone and morning ping time

## External Dependencies

### APIs and Services
- **Telegram Bot API**: Primary interface via python-telegram-bot v21+ (async)
- **Google Gemini API**: AI processing via google-genai SDK for coaching responses and transcription

### Database
- **PostgreSQL**: Primary persistent storage when DATABASE_URL is set (via psycopg2-binary)
- **Replit KV**: Fallback storage when PostgreSQL unavailable

### System Dependencies
- **ffmpeg**: Required for voice note conversion (OGG to MP3)

### Python Packages
- `python-telegram-bot>=21.0`: Async Telegram bot framework with job queue
- `google-genai>=1.0.0`: Gemini AI SDK
- `pydantic>=2.0`: Data validation and structured outputs
- `psycopg2-binary>=2.9`: PostgreSQL adapter
- `tenacity>=8.0`: Retry/backoff for API calls
- `pytz>=2024.1`: Timezone handling
- `python-dotenv>=1.0.0`: Environment variable loading
- `aiohttp>=3.0`: HTTP server for health/metrics endpoints

## Deployment

### Deployment Target
- Type: `vm` (always-on virtual machine)
- The bot requires persistent running for polling and scheduled jobs

### Production Features
- Graceful shutdown handling (SIGTERM/SIGINT)
- Health check endpoints for monitoring
- Prometheus metrics for observability
- Rate limiting for abuse prevention
- Retry logic for network resilience
