import logging
from datetime import datetime, time, timedelta
import pytz
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters, ContextTypes
)

from src.config import TELEGRAM_BOT_TOKEN, DEFAULT_TIMEZONE, DEFAULT_MORNING_TIME
from src.storage import storage
from src.formatters import format_morning_ping
from src.handlers import (
    cmd_start, cmd_help, cmd_ping, cmd_status, cmd_list,
    cmd_done, cmd_park, cmd_kill, cmd_dump, cmd_setup, cmd_top3,
    cmd_review, cmd_timezone, cmd_morningtime, cmd_snooze,
    cmd_export, cmd_import, cmd_force_morning,
    handle_text_message, handle_voice_message, handle_task_callback,
    is_authorized
)

logger = logging.getLogger(__name__)

_scheduled_jobs: dict[int, str] = {}
_app_instance: Application | None = None


async def morning_ping_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = context.job.data.get("user_id")
    if not user_id:
        return
    
    try:
        state = await storage.get_state(user_id)
        
        snooze_until = state.get("snooze_until_iso")
        if snooze_until:
            snooze_dt = datetime.fromisoformat(snooze_until.replace("Z", "+00:00"))
            if datetime.utcnow() < snooze_dt.replace(tzinfo=None):
                logger.info(f"User {user_id} is snoozed until {snooze_until}")
                return
        
        chat_id = state.get("profile", {}).get("chat_id")
        if not chat_id:
            logger.warning(f"No chat_id for user {user_id}")
            return
        
        await context.bot.send_message(chat_id=chat_id, text=format_morning_ping())
        logger.info(f"Sent morning ping to user {user_id}")
        
    except Exception as e:
        logger.error(f"Failed to send morning ping to {user_id}: {e}")


def parse_morning_time(time_str: str) -> tuple[int, int]:
    try:
        parts = time_str.split(":")
        return int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return 6, 0


async def schedule_morning_job(app: Application, user_id: int, state: dict, force_reschedule: bool = False) -> None:
    profile = state.get("profile", {})
    tz_name = profile.get("timezone", DEFAULT_TIMEZONE)
    morning_time_str = profile.get("morning_time", DEFAULT_MORNING_TIME)
    
    schedule_key = f"{tz_name}_{morning_time_str}"
    
    if user_id in _scheduled_jobs and not force_reschedule:
        if _scheduled_jobs[user_id] == schedule_key:
            return
    
    job_name = f"morning_ping_{user_id}"
    existing_jobs = app.job_queue.get_jobs_by_name(job_name)
    for job in existing_jobs:
        job.schedule_removal()
    
    try:
        tz = pytz.timezone(tz_name)
    except pytz.UnknownTimeZoneError:
        tz = pytz.timezone(DEFAULT_TIMEZONE)
    
    hour, minute = parse_morning_time(morning_time_str)
    
    job_time = time(hour=hour, minute=minute, tzinfo=tz)
    
    app.job_queue.run_daily(
        morning_ping_job,
        time=job_time,
        data={"user_id": user_id},
        name=job_name
    )
    
    _scheduled_jobs[user_id] = schedule_key
    logger.info(f"Scheduled morning ping for user {user_id} at {morning_time_str} {tz_name}")


async def reschedule_user_morning_job(user_id: int, state: dict) -> None:
    global _app_instance
    if _app_instance is None:
        logger.warning(f"Cannot reschedule job for user {user_id}: app not initialized")
        return
    await schedule_morning_job(_app_instance, user_id, state, force_reschedule=True)


async def post_init(app: Application) -> None:
    global _app_instance
    _app_instance = app
    logger.info("Bot starting up, scheduling existing user jobs...")
    
    try:
        users = await storage.list_users()
        for user_id in users:
            if is_authorized(user_id):
                state = await storage.get_state(user_id)
                await schedule_morning_job(app, user_id, state)
        
        logger.info(f"Scheduled jobs for {len(_scheduled_jobs)} users")
    except Exception as e:
        logger.error(f"Failed to schedule jobs on startup: {e}")


def create_application() -> Application:
    if not TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is not set")
    
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).post_init(post_init).build()
    
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(CommandHandler("park", cmd_park))
    app.add_handler(CommandHandler("kill", cmd_kill))
    app.add_handler(CommandHandler("dump", cmd_dump))
    app.add_handler(CommandHandler("setup", cmd_setup))
    app.add_handler(CommandHandler("top3", cmd_top3))
    app.add_handler(CommandHandler("review", cmd_review))
    app.add_handler(CommandHandler("timezone", cmd_timezone))
    app.add_handler(CommandHandler("morningtime", cmd_morningtime))
    app.add_handler(CommandHandler("snooze", cmd_snooze))
    app.add_handler(CommandHandler("export", cmd_export))
    app.add_handler(CommandHandler("import", cmd_import))
    app.add_handler(CommandHandler("force_morning", cmd_force_morning))
    
    app.add_handler(CallbackQueryHandler(handle_task_callback))
    
    app.add_handler(MessageHandler(filters.VOICE, handle_voice_message))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    return app


async def run_bot() -> None:
    app = create_application()
    logger.info("Starting LifeOS Coach bot...")
    await app.run_polling(drop_pending_updates=True)
