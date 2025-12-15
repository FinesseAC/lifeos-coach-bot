import pytest
from src.utils.validators import (
    sanitize_text_input,
    validate_timezone,
    validate_time_format,
    validate_task_id,
    validate_duration,
    validate_priority
)


class TestSanitizeTextInput:
    def test_strips_whitespace(self):
        assert sanitize_text_input("  hello  ") == "hello"
    
    def test_truncates_long_text(self):
        result = sanitize_text_input("a" * 5000, max_length=100)
        assert len(result) == 100
    
    def test_removes_null_bytes(self):
        assert sanitize_text_input("hello\x00world") == "helloworld"
    
    def test_handles_empty_string(self):
        assert sanitize_text_input("") == ""
    
    def test_handles_none(self):
        assert sanitize_text_input(None) == ""


class TestValidateTimezone:
    def test_valid_timezone(self):
        valid, result = validate_timezone("America/New_York")
        assert valid is True
        assert result == "America/New_York"
    
    def test_invalid_timezone_with_suggestion(self):
        valid, result = validate_timezone("New_York")
        assert valid is False
        assert "Did you mean" in result or "Invalid timezone" in result
    
    def test_completely_invalid_timezone(self):
        valid, result = validate_timezone("xyz123")
        assert valid is False


class TestValidateTimeFormat:
    def test_valid_time(self):
        valid, result = validate_time_format("06:30")
        assert valid is True
        assert result == (6, 30)
    
    def test_valid_single_digit_hour(self):
        valid, result = validate_time_format("6:30")
        assert valid is True
        assert result == (6, 30)
    
    def test_invalid_time(self):
        valid, result = validate_time_format("25:00")
        assert valid is False
    
    def test_invalid_format(self):
        valid, result = validate_time_format("abc")
        assert valid is False


class TestValidateTaskId:
    def test_valid_uuid(self):
        valid, result = validate_task_id("a1b2c3d4-e5f6-7890-abcd-ef1234567890")
        assert valid is True
    
    def test_valid_short_id(self):
        valid, result = validate_task_id("a1b2c3d4")
        assert valid is True
    
    def test_invalid_id(self):
        valid, result = validate_task_id("xyz!")
        assert valid is False


class TestValidateDuration:
    def test_valid_days(self):
        valid, result = validate_duration("2d")
        assert valid is True
        assert result == 2 * 86400
    
    def test_valid_hours(self):
        valid, result = validate_duration("12h")
        assert valid is True
        assert result == 12 * 3600
    
    def test_valid_minutes(self):
        valid, result = validate_duration("30m")
        assert valid is True
        assert result == 30 * 60
    
    def test_invalid_duration(self):
        valid, result = validate_duration("abc")
        assert valid is False


class TestValidatePriority:
    def test_valid_priority(self):
        valid, result = validate_priority(3)
        assert valid is True
        assert result == 3
    
    def test_invalid_priority_too_low(self):
        valid, result = validate_priority(0)
        assert valid is False
    
    def test_invalid_priority_too_high(self):
        valid, result = validate_priority(10)
        assert valid is False
