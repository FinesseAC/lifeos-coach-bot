import asyncio
import logging
from collections import defaultdict
from datetime import datetime, timedelta
from functools import wraps
from typing import Callable, Any

from telegram import Update
from telegram.ext import ContextTypes

from src.config import AUTHORIZED_USER_IDS

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(
        self,
        commands_per_minute: int = 10,
        api_calls_per_minute: int = 5,
        global_messages_per_second: int = 30
    ):
        self.commands_per_minute = commands_per_minute
        self.api_calls_per_minute = api_calls_per_minute
        self.global_messages_per_second = global_messages_per_second
        
        self.user_commands: dict[int, list[datetime]] = defaultdict(list)
        self.user_api_calls: dict[int, list[datetime]] = defaultdict(list)
        self.global_messages: list[datetime] = []
        self._lock = asyncio.Lock()
    
    def _clean_old_entries(self, entries: list[datetime], window_seconds: int) -> list[datetime]:
        cutoff = datetime.utcnow() - timedelta(seconds=window_seconds)
        return [t for t in entries if t > cutoff]
    
    def is_admin(self, user_id: int) -> bool:
        if not AUTHORIZED_USER_IDS:
            return False
        return user_id in AUTHORIZED_USER_IDS
    
    async def check_command_limit(self, user_id: int) -> tuple[bool, int]:
        if self.is_admin(user_id):
            return True, 0
        
        async with self._lock:
            self.user_commands[user_id] = self._clean_old_entries(
                self.user_commands[user_id], 60
            )
            
            if len(self.user_commands[user_id]) >= self.commands_per_minute:
                oldest = min(self.user_commands[user_id])
                retry_after = 60 - (datetime.utcnow() - oldest).seconds
                logger.warning(f"Rate limit hit for user {user_id}: commands")
                return False, max(1, retry_after)
            
            self.user_commands[user_id].append(datetime.utcnow())
            return True, 0
    
    async def check_api_limit(self, user_id: int) -> tuple[bool, int]:
        if self.is_admin(user_id):
            return True, 0
        
        async with self._lock:
            self.user_api_calls[user_id] = self._clean_old_entries(
                self.user_api_calls[user_id], 60
            )
            
            if len(self.user_api_calls[user_id]) >= self.api_calls_per_minute:
                oldest = min(self.user_api_calls[user_id])
                retry_after = 60 - (datetime.utcnow() - oldest).seconds
                logger.warning(f"Rate limit hit for user {user_id}: API calls")
                return False, max(1, retry_after)
            
            self.user_api_calls[user_id].append(datetime.utcnow())
            return True, 0
    
    async def check_global_limit(self) -> tuple[bool, int]:
        async with self._lock:
            self.global_messages = self._clean_old_entries(self.global_messages, 1)
            
            if len(self.global_messages) >= self.global_messages_per_second:
                return False, 1
            
            self.global_messages.append(datetime.utcnow())
            return True, 0
    
    def get_stats(self) -> dict:
        return {
            "active_users": len(self.user_commands),
            "total_commands_tracked": sum(len(v) for v in self.user_commands.values()),
            "total_api_calls_tracked": sum(len(v) for v in self.user_api_calls.values()),
            "global_messages_last_second": len(self.global_messages)
        }


rate_limiter = RateLimiter()


def rate_limit(func: Callable) -> Callable:
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs) -> Any:
        user_id = update.effective_user.id if update.effective_user else 0
        
        allowed, retry_after = await rate_limiter.check_command_limit(user_id)
        if not allowed:
            if update.message:
                await update.message.reply_text(
                    f"Please wait {retry_after} seconds before trying again."
                )
            return None
        
        global_allowed, global_retry = await rate_limiter.check_global_limit()
        if not global_allowed:
            await asyncio.sleep(global_retry)
        
        return await func(update, context, *args, **kwargs)
    
    return wrapper


def api_rate_limit(func: Callable) -> Callable:
    @wraps(func)
    async def wrapper(*args, **kwargs) -> Any:
        user_id = kwargs.get('user_id', 0)
        if not user_id and args:
            for arg in args:
                if isinstance(arg, dict) and 'user_id' in arg:
                    user_id = arg['user_id']
                    break
        
        allowed, retry_after = await rate_limiter.check_api_limit(user_id)
        if not allowed:
            from src.brain import CoachResponse
            return CoachResponse(
                reply=f"Please wait {retry_after} seconds before sending another message.",
                needs_clarification=False,
                tasks=[],
                today=[]
            )
        
        return await func(*args, **kwargs)
    
    return wrapper
