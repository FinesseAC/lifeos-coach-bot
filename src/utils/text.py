import re
from datetime import datetime, timedelta


def parse_duration(duration_str: str) -> timedelta | None:
    duration_str = duration_str.strip().lower()
    
    patterns = [
        (r"^(\d+)\s*d(?:ays?)?$", lambda m: timedelta(days=int(m.group(1)))),
        (r"^(\d+)\s*h(?:ours?)?$", lambda m: timedelta(hours=int(m.group(1)))),
        (r"^(\d+)\s*m(?:in(?:utes?)?)?$", lambda m: timedelta(minutes=int(m.group(1)))),
        (r"^(\d+)\s*w(?:eeks?)?$", lambda m: timedelta(weeks=int(m.group(1)))),
    ]
    
    for pattern, converter in patterns:
        match = re.match(pattern, duration_str)
        if match:
            return converter(match)
    
    return None


def parse_time(time_str: str) -> tuple[int, int] | None:
    time_str = time_str.strip()
    
    patterns = [
        r"^(\d{1,2}):(\d{2})$",
        r"^(\d{1,2})(\d{2})$",
    ]
    
    for pattern in patterns:
        match = re.match(pattern, time_str)
        if match:
            hour = int(match.group(1))
            minute = int(match.group(2))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return (hour, minute)
    
    return None


def truncate_text(text: str, max_length: int = 100) -> str:
    if len(text) <= max_length:
        return text
    return text[:max_length - 3] + "..."


def sanitize_for_telegram(text: str) -> str:
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    for char in special_chars:
        text = text.replace(char, f"\\{char}")
    return text


def format_task_id_short(task_id: str) -> str:
    return task_id[:8] if len(task_id) > 8 else task_id
