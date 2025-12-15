import pytest
import asyncio
from datetime import datetime, timedelta
from src.middleware.rate_limiter import RateLimiter


@pytest.fixture
def limiter():
    return RateLimiter(commands_per_minute=3, api_calls_per_minute=2, global_messages_per_second=5)


@pytest.mark.asyncio
async def test_command_limit_allows_under_threshold(limiter):
    allowed, _ = await limiter.check_command_limit(12345)
    assert allowed is True


@pytest.mark.asyncio
async def test_command_limit_blocks_over_threshold(limiter):
    user_id = 99999
    for _ in range(3):
        await limiter.check_command_limit(user_id)
    
    allowed, retry_after = await limiter.check_command_limit(user_id)
    assert allowed is False
    assert retry_after > 0


@pytest.mark.asyncio
async def test_api_limit_allows_under_threshold(limiter):
    allowed, _ = await limiter.check_api_limit(12345)
    assert allowed is True


@pytest.mark.asyncio
async def test_api_limit_blocks_over_threshold(limiter):
    user_id = 88888
    for _ in range(2):
        await limiter.check_api_limit(user_id)
    
    allowed, retry_after = await limiter.check_api_limit(user_id)
    assert allowed is False
    assert retry_after > 0


@pytest.mark.asyncio
async def test_global_limit_allows_under_threshold(limiter):
    allowed, _ = await limiter.check_global_limit()
    assert allowed is True


@pytest.mark.asyncio
async def test_stats_tracks_users(limiter):
    await limiter.check_command_limit(111)
    await limiter.check_command_limit(222)
    
    stats = limiter.get_stats()
    assert stats["active_users"] == 2
    assert stats["total_commands_tracked"] >= 2


@pytest.mark.asyncio
async def test_old_entries_expire(limiter):
    user_id = 77777
    limiter.user_commands[user_id] = [datetime.utcnow() - timedelta(seconds=120)]
    
    allowed, _ = await limiter.check_command_limit(user_id)
    assert allowed is True
