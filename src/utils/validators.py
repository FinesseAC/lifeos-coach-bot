import re
import pytz
import logging

logger = logging.getLogger(__name__)


def sanitize_text_input(text: str | None, max_length: int = 4000) -> str:
    if text is None or not text:
        return ""
    
    text = str(text).strip()[:max_length]
    text = text.replace('\x00', '')
    
    return text


def validate_timezone(tz_str: str) -> tuple[bool, str]:
    try:
        pytz.timezone(tz_str)
        return True, tz_str
    except Exception:
        all_timezones = pytz.all_timezones
        matches = [tz for tz in all_timezones if tz_str.lower() in tz.lower()]
        if matches:
            suggestions = ', '.join(matches[:3])
            return False, f"Invalid timezone. Did you mean: {suggestions}?"
        return False, "Invalid timezone. Use format like 'America/New_York'"


def validate_time_format(time_str: str) -> tuple[bool, str | tuple[int, int]]:
    pattern = r'^([01]?[0-9]|2[0-3]):([0-5][0-9])$'
    match = re.match(pattern, time_str.strip())
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2))
        return True, (hour, minute)
    return False, "Invalid time format. Use HH:MM (e.g., 06:30)"


def validate_task_id(task_id: str) -> tuple[bool, str]:
    uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    short_pattern = r'^[0-9a-f]{4,8}$'
    
    task_id = task_id.strip().lower()
    
    if re.match(uuid_pattern, task_id) or re.match(short_pattern, task_id):
        return True, task_id
    return False, "Invalid task ID format"


def validate_duration(duration_str: str) -> tuple[bool, str | int]:
    pattern = r'^(\d+)\s*(d|h|m|day|days|hour|hours|min|mins|minute|minutes)$'
    match = re.match(pattern, duration_str.strip().lower())
    
    if not match:
        return False, "Invalid duration. Use format like '2d', '12h', '30m'"
    
    value = int(match.group(1))
    unit = match.group(2)
    
    if unit in ('d', 'day', 'days'):
        return True, value * 86400
    elif unit in ('h', 'hour', 'hours'):
        return True, value * 3600
    elif unit in ('m', 'min', 'mins', 'minute', 'minutes'):
        return True, value * 60
    
    return False, "Invalid duration unit"


def validate_priority(priority: int) -> tuple[bool, str | int]:
    if 1 <= priority <= 5:
        return True, priority
    return False, "Priority must be between 1 and 5"
