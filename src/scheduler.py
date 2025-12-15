import logging
from datetime import time, datetime
import pytz
from telegram.ext import Application, ContextTypes
from telegram.error import TelegramError, RetryAfter, NetworkError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from src.config import DEFAULT_TIMEZONE, DEFAULT_MORNING_TIME
from src.storage import storage
from src.formatters import format_morning_ping
from src.metrics import metrics

logger = logging.getLogger(__name__)

_scheduled_jobs: dict[int, str] = {}
_app_instance: Application | None = None


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    retry=retry_if_exception_type((NetworkError, RetryAfter)),
    reraise=True
)
async def _send_morning_ping_with_retry(bot, chat_id: int, message: str) -> None:
    await bot.send_message(chat_id=chat_id, text=message)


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
        
        await _send_morning_ping_with_retry(
            context.bot, 
            chat_id, 
            format_morning_ping()
        )
        metrics.record_morning_ping()
        logger.info(f"Sent morning ping to user {user_id}")
        
    except RetryAfter as e:
        logger.warning(f"Rate limited sending ping to {user_id}, retry after {e.retry_after}s")
    except TelegramError as e:
        logger.error(f"Telegram error sending ping to {user_id}: {e}")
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


def set_app_instance(app: Application) -> None:
    global _app_instance
    _app_instance = app


def get_scheduled_jobs_count() -> int:
    return len(_scheduled_jobs)
