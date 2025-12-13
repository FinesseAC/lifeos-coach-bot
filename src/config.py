import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
DATABASE_URL = os.getenv("DATABASE_URL", "")

AUTHORIZED_USER_IDS_RAW = os.getenv("AUTHORIZED_USER_IDS", "")
AUTHORIZED_USER_IDS: set[int] = set()
if AUTHORIZED_USER_IDS_RAW:
    for uid in AUTHORIZED_USER_IDS_RAW.split(","):
        uid = uid.strip()
        if uid.isdigit():
            AUTHORIZED_USER_IDS.add(int(uid))

DEFAULT_TIMEZONE = os.getenv("TIMEZONE", "America/New_York")
DEFAULT_MORNING_TIME = os.getenv("MORNING_TIME", "06:00")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

MAX_VOICE_DURATION_SECONDS = 90
MAX_VOICE_FILE_SIZE_MB = 5

STATE_VERSION = 1


def get_default_state(user_id: int, chat_id: int) -> dict:
    from datetime import datetime, date
    return {
        "state_version": STATE_VERSION,
        "profile": {
            "user_id": user_id,
            "chat_id": chat_id,
            "timezone": DEFAULT_TIMEZONE,
            "morning_time": DEFAULT_MORNING_TIME,
            "north_star": {
                "income12m": 0,
                "profit12m": 0,
                "savingsTarget": 0,
                "hoursPerWeek": 0,
                "familyBlocks": ""
            },
            "constraint": ""
        },
        "weekly": {
            "weekOfISO": date.today().isoformat(),
            "top3": [],
            "domino": "",
            "scorecard": [],
            "stop_doing": [],
            "parking_lot": []
        },
        "daily": {
            "dateISO": date.today().isoformat(),
            "today_actions": [],
            "strike_count": 0
        },
        "tasks": [],
        "dedupe": {
            "processed_message_ids": [],
            "processed_voice_file_ids": []
        },
        "snooze_until_iso": None
    }
