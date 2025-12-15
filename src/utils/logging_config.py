import os
import re
import sys
import json
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime


class SensitiveDataFilter(logging.Filter):
    PATTERNS = [
        (re.compile(r'(TELEGRAM_BOT_TOKEN[=:]\s*)[^\s]+', re.I), r'\1[REDACTED]'),
        (re.compile(r'(GEMINI_API_KEY[=:]\s*)[^\s]+', re.I), r'\1[REDACTED]'),
        (re.compile(r'(DATABASE_URL[=:]\s*)[^\s]+', re.I), r'\1[REDACTED]'),
        (re.compile(r'(token[=:]\s*)[^\s]{20,}', re.I), r'\1[REDACTED]'),
        (re.compile(r'(api_key[=:]\s*)[^\s]{20,}', re.I), r'\1[REDACTED]'),
        (re.compile(r'(password[=:]\s*)[^\s]+', re.I), r'\1[REDACTED]'),
        (re.compile(r'\b\d{9,12}\b'), '[USER_ID]'),
    ]
    
    def filter(self, record: logging.LogRecord) -> bool:
        if record.msg:
            msg = str(record.msg)
            for pattern, replacement in self.PATTERNS:
                msg = pattern.sub(replacement, msg)
            record.msg = msg
        
        if record.args:
            new_args = []
            for arg in record.args:
                arg_str = str(arg)
                for pattern, replacement in self.PATTERNS:
                    arg_str = pattern.sub(replacement, arg_str)
                new_args.append(arg_str)
            record.args = tuple(new_args)
        
        return True


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno
        }
        
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data)


def get_log_level() -> int:
    env = os.getenv("ENVIRONMENT", "development").lower()
    level_str = os.getenv("LOG_LEVEL", "INFO" if env == "development" else "WARNING")
    return getattr(logging, level_str.upper(), logging.INFO)


def setup_logging(
    app_name: str = "lifeos",
    log_dir: str = "/tmp/logs",
    max_bytes: int = 10 * 1024 * 1024,
    backup_count: int = 5
) -> logging.Logger:
    env = os.getenv("ENVIRONMENT", "development").lower()
    log_level = get_log_level()
    
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)
    
    if env == "production":
        console_handler.setFormatter(JSONFormatter())
    else:
        console_handler.setFormatter(logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        ))
    
    console_handler.addFilter(SensitiveDataFilter())
    root_logger.addHandler(console_handler)
    
    try:
        os.makedirs(log_dir, exist_ok=True)
        file_handler = RotatingFileHandler(
            os.path.join(log_dir, f"{app_name}.log"),
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        file_handler.setLevel(log_level)
        
        if env == "production":
            file_handler.setFormatter(JSONFormatter())
        else:
            file_handler.setFormatter(logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            ))
        
        file_handler.addFilter(SensitiveDataFilter())
        root_logger.addHandler(file_handler)
    except (OSError, PermissionError) as e:
        root_logger.warning(f"Could not create file handler: {e}")
    
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)
    logging.getLogger("aiohttp").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    
    app_logger = logging.getLogger(app_name)
    app_logger.info(f"Logging configured: level={logging.getLevelName(log_level)}, env={env}")
    
    return app_logger
