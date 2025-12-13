"""
Unit tests for error handling functions in src/brain.py.
Tests cover custom exceptions, error classification, retry logic, and fallback responses.
"""

import pytest
import asyncio
import json
from unittest.mock import Mock, patch, MagicMock
import httpx

from src.brain import (
    GeminiRateLimitError,
    GeminiNetworkError,
    GeminiTimeoutError,
    GeminiAPIError,
    classify_error,
    _fallback_response,
    _get_error_type,
    CoachResponse,
    ExtractedTask,
    Domain,
    coach_from_text,
    coach_from_audio,
    triage_dump,
    build_prompt,
    RETRYABLE_EXCEPTIONS,
    MAX_RETRIES,
)


class TestCustomExceptions:
    """Test custom exception types."""
    
    def test_rate_limit_error_creation(self):
        error = GeminiRateLimitError("Rate limit exceeded")
        assert str(error) == "Rate limit exceeded"
        assert isinstance(error, Exception)
    
    def test_network_error_creation(self):
        error = GeminiNetworkError("Connection failed")
        assert str(error) == "Connection failed"
        assert isinstance(error, Exception)
    
    def test_timeout_error_creation(self):
        error = GeminiTimeoutError("Request timed out")
        assert str(error) == "Request timed out"
        assert isinstance(error, Exception)
    
    def test_api_error_creation(self):
        error = GeminiAPIError("API returned error")
        assert str(error) == "API returned error"
        assert isinstance(error, Exception)
    
    def test_exceptions_are_independent(self):
        """Ensure each exception type is distinct."""
        rate_limit = GeminiRateLimitError("test")
        network = GeminiNetworkError("test")
        timeout = GeminiTimeoutError("test")
        api = GeminiAPIError("test")
        
        assert not isinstance(rate_limit, GeminiNetworkError)
        assert not isinstance(network, GeminiTimeoutError)
        assert not isinstance(timeout, GeminiAPIError)
        assert not isinstance(api, GeminiRateLimitError)
    
    def test_exceptions_in_retryable_list(self):
        """Verify retryable exceptions are configured correctly."""
        assert GeminiRateLimitError in RETRYABLE_EXCEPTIONS
        assert GeminiNetworkError in RETRYABLE_EXCEPTIONS
        assert GeminiTimeoutError in RETRYABLE_EXCEPTIONS
        assert json.JSONDecodeError in RETRYABLE_EXCEPTIONS


class TestClassifyError:
    """Test the classify_error function."""
    
    def test_classify_httpx_timeout(self):
        error = httpx.TimeoutException("Connection timed out")
        result = classify_error(error)
        assert isinstance(result, GeminiTimeoutError)
    
    def test_classify_asyncio_timeout(self):
        error = asyncio.TimeoutError()
        result = classify_error(error)
        assert isinstance(result, GeminiTimeoutError)
    
    def test_classify_httpx_connect_error(self):
        error = httpx.ConnectError("Failed to connect")
        result = classify_error(error)
        assert isinstance(result, GeminiNetworkError)
    
    def test_classify_connection_error(self):
        error = ConnectionError("Connection refused")
        result = classify_error(error)
        assert isinstance(result, GeminiNetworkError)
    
    def test_classify_rate_limit_from_message(self):
        error = Exception("Rate limit exceeded, please retry")
        result = classify_error(error)
        assert isinstance(result, GeminiRateLimitError)
    
    def test_classify_quota_exceeded(self):
        error = Exception("Quota exceeded for this project")
        result = classify_error(error)
        assert isinstance(result, GeminiRateLimitError)
    
    def test_classify_timeout_from_message(self):
        error = Exception("Request timeout after 30 seconds")
        result = classify_error(error)
        assert isinstance(result, GeminiTimeoutError)
    
    def test_classify_network_from_message(self):
        error = Exception("Network connection failed")
        result = classify_error(error)
        assert isinstance(result, GeminiNetworkError)
    
    def test_classify_503_service_unavailable(self):
        error = Exception("503 Service Unavailable")
        result = classify_error(error)
        assert isinstance(result, GeminiNetworkError)
    
    def test_classify_502_bad_gateway(self):
        error = Exception("502 Bad Gateway")
        result = classify_error(error)
        assert isinstance(result, GeminiNetworkError)
    
    def test_classify_504_gateway_timeout(self):
        error = Exception("504 Gateway Timeout")
        result = classify_error(error)
        assert isinstance(result, GeminiTimeoutError)
    
    def test_classify_unknown_error(self):
        error = Exception("Something completely random happened")
        result = classify_error(error)
        assert isinstance(result, GeminiAPIError)
    
    def test_classify_preserves_original_message(self):
        original_msg = "Original error message"
        error = Exception(original_msg)
        result = classify_error(error)
        assert original_msg in str(result)


class TestGetErrorType:
    """Test the _get_error_type function."""
    
    def test_rate_limit_error_type(self):
        error = GeminiRateLimitError("test")
        assert _get_error_type(error) == "rate_limit"
    
    def test_timeout_error_type(self):
        error = GeminiTimeoutError("test")
        assert _get_error_type(error) == "timeout"
    
    def test_network_error_type(self):
        error = GeminiNetworkError("test")
        assert _get_error_type(error) == "network"
    
    def test_api_error_type(self):
        error = GeminiAPIError("test")
        assert _get_error_type(error) == "api"
    
    def test_unknown_error_type(self):
        error = ValueError("test")
        assert _get_error_type(error) == "unknown"
    
    def test_generic_exception_type(self):
        error = Exception("test")
        assert _get_error_type(error) == "unknown"


class TestFallbackResponse:
    """Test the _fallback_response function."""
    
    def test_fallback_returns_coach_response(self):
        result = _fallback_response()
        assert isinstance(result, CoachResponse)
    
    def test_fallback_rate_limit_message(self):
        result = _fallback_response("test error", "rate_limit")
        assert "wait" in result.brutal_truth[0].lower()
        assert result.needs_clarification is True
    
    def test_fallback_timeout_message(self):
        result = _fallback_response("test error", "timeout")
        assert "long" in result.brutal_truth[0].lower() or "timeout" in result.brutal_truth[0].lower()
    
    def test_fallback_network_message(self):
        result = _fallback_response("test error", "network")
        assert "connect" in result.brutal_truth[0].lower()
    
    def test_fallback_api_message(self):
        result = _fallback_response("test error", "api")
        assert "wrong" in result.brutal_truth[0].lower() or "try again" in result.brutal_truth[0].lower()
    
    def test_fallback_unknown_message(self):
        result = _fallback_response("test error", "unknown")
        assert len(result.brutal_truth) > 0
    
    def test_fallback_includes_error_message(self):
        error_msg = "Specific error details here"
        result = _fallback_response(error_msg, "api")
        assert result.error_message == error_msg
    
    def test_fallback_empty_error_message(self):
        result = _fallback_response("", "api")
        assert result.error_message is None
    
    def test_fallback_has_required_fields(self):
        result = _fallback_response()
        assert hasattr(result, 'brutal_truth')
        assert hasattr(result, 'decision')
        assert hasattr(result, 'this_week')
        assert hasattr(result, 'today')
        assert hasattr(result, 'parking_lot')
        assert hasattr(result, 'tasks')
        assert hasattr(result, 'needs_clarification')
        assert hasattr(result, 'forced_choice_question')
    
    def test_fallback_today_has_action(self):
        result = _fallback_response()
        assert len(result.today) > 0
    
    def test_fallback_has_forced_choice_question(self):
        result = _fallback_response()
        assert result.forced_choice_question is not None
        assert len(result.forced_choice_question) > 0


class TestCoachResponseModel:
    """Test the CoachResponse Pydantic model."""
    
    def test_create_minimal_response(self):
        response = CoachResponse()
        assert response.brutal_truth == []
        assert response.decision == ""
        assert response.tasks == []
    
    def test_create_full_response(self):
        response = CoachResponse(
            brutal_truth=["Truth 1", "Truth 2"],
            decision="Make a decision",
            this_week=["Goal 1", "Goal 2", "Goal 3"],
            today=["Action 1"],
            parking_lot=["Later item"],
            tasks=[ExtractedTask(text="Do something", domain=Domain.BUSINESS)],
            needs_clarification=False,
            forced_choice_question=None,
            transcription="Audio text here",
            error_message=None
        )
        assert len(response.brutal_truth) == 2
        assert len(response.tasks) == 1
        assert response.transcription == "Audio text here"
    
    def test_response_with_error_message(self):
        response = CoachResponse(error_message="API failed")
        assert response.error_message == "API failed"


class TestExtractedTaskModel:
    """Test the ExtractedTask Pydantic model."""
    
    def test_create_minimal_task(self):
        task = ExtractedTask(text="Do something")
        assert task.text == "Do something"
        assert task.domain == Domain.BUSINESS
        assert task.priority == 3
        assert task.due_date is None
    
    def test_create_full_task(self):
        task = ExtractedTask(
            text="Call accountant",
            domain=Domain.MONEY,
            priority=1,
            due_date="2024-01-15"
        )
        assert task.domain == Domain.MONEY
        assert task.priority == 1
        assert task.due_date == "2024-01-15"
    
    def test_priority_bounds(self):
        task_low = ExtractedTask(text="test", priority=1)
        task_high = ExtractedTask(text="test", priority=5)
        assert task_low.priority == 1
        assert task_high.priority == 5
    
    def test_all_domains(self):
        domains = [Domain.HEALTH, Domain.FAMILY, Domain.MONEY, 
                   Domain.BUSINESS, Domain.SPIRITUAL, Domain.HOME, Domain.RELATIONSHIPS]
        for domain in domains:
            task = ExtractedTask(text="test", domain=domain)
            assert task.domain == domain


class TestBuildPrompt:
    """Test the build_prompt function."""
    
    def test_build_prompt_empty_state(self):
        prompt = build_prompt("Hello", {})
        assert "Hello" in prompt
        assert "No prior context" in prompt
    
    def test_build_prompt_with_north_star(self):
        state = {
            "profile": {
                "north_star": {
                    "income12m": 100000,
                    "profit12m": 50000,
                    "savingsTarget": 20000,
                    "hoursPerWeek": 40
                }
            }
        }
        prompt = build_prompt("Test message", state)
        assert "100000" in prompt or "Income goal" in prompt
    
    def test_build_prompt_with_constraint(self):
        state = {"profile": {"constraint": "Not enough leads"}}
        prompt = build_prompt("Test", state)
        assert "constraint" in prompt.lower()
    
    def test_build_prompt_with_strike_count(self):
        state = {"daily": {"strike_count": 2}}
        prompt = build_prompt("Test", state)
        assert "vague" in prompt.lower() or "firmer" in prompt.lower()
    
    def test_build_prompt_audio_mode(self):
        prompt = build_prompt("Transcribed text", {}, is_audio=True)
        assert "voice message" in prompt.lower() or "transcri" in prompt.lower()
    
    def test_build_prompt_with_top3(self):
        state = {
            "weekly": {
                "top3": [
                    {"outcome": "Close deal"},
                    {"outcome": "Ship feature"}
                ]
            }
        }
        prompt = build_prompt("Test", state)
        assert "Close deal" in prompt or "top 3" in prompt.lower()


class TestRetryConfiguration:
    """Test retry configuration values."""
    
    def test_max_retries_is_reasonable(self):
        assert MAX_RETRIES >= 2
        assert MAX_RETRIES <= 10
    
    def test_retryable_exceptions_not_empty(self):
        assert len(RETRYABLE_EXCEPTIONS) > 0
    
    def test_json_decode_error_is_retryable(self):
        assert json.JSONDecodeError in RETRYABLE_EXCEPTIONS


@pytest.mark.asyncio
class TestAsyncCoachFunctions:
    """Test async coaching functions with mocked API calls."""
    
    async def test_coach_from_text_empty_input(self):
        result = await coach_from_text("", {})
        assert isinstance(result, CoachResponse)
        assert result.needs_clarification is True
    
    async def test_coach_from_text_whitespace_input(self):
        result = await coach_from_text("   ", {})
        assert isinstance(result, CoachResponse)
        assert result.needs_clarification is True
    
    @patch('src.brain.get_client')
    async def test_coach_from_text_api_error(self, mock_get_client):
        mock_client = Mock()
        mock_client.models.generate_content.side_effect = Exception("API Error")
        mock_get_client.return_value = mock_client
        
        result = await coach_from_text("Help me", {"profile": {}})
        assert isinstance(result, CoachResponse)
        assert result.error_message is not None or result.needs_clarification is True
    
    @patch('src.brain.get_client')
    async def test_coach_from_text_rate_limit(self, mock_get_client):
        mock_client = Mock()
        mock_client.models.generate_content.side_effect = GeminiRateLimitError("Rate limited")
        mock_get_client.return_value = mock_client
        
        result = await coach_from_text("Help me", {})
        assert isinstance(result, CoachResponse)
    
    async def test_triage_dump_empty_input(self):
        result = await triage_dump("", {})
        assert isinstance(result, CoachResponse)
        assert result.needs_clarification is True
    
    @patch('src.brain.get_client')
    async def test_triage_dump_api_error(self, mock_get_client):
        mock_client = Mock()
        mock_client.models.generate_content.side_effect = GeminiNetworkError("Network down")
        mock_get_client.return_value = mock_client
        
        result = await triage_dump("Call mom, finish report, exercise", {})
        assert isinstance(result, CoachResponse)


class TestErrorMessageContent:
    """Test that error messages are user-friendly."""
    
    def test_rate_limit_message_is_helpful(self):
        result = _fallback_response("", "rate_limit")
        message = result.brutal_truth[0].lower()
        assert "wait" in message or "minute" in message or "requests" in message
    
    def test_timeout_message_is_helpful(self):
        result = _fallback_response("", "timeout")
        message = result.brutal_truth[0].lower()
        assert "long" in message or "timeout" in message or "try" in message
    
    def test_network_message_is_helpful(self):
        result = _fallback_response("", "network")
        message = result.brutal_truth[0].lower()
        assert "connect" in message or "network" in message
    
    def test_messages_dont_expose_internals(self):
        """Ensure error messages don't leak technical details."""
        for error_type in ["rate_limit", "timeout", "network", "api", "unknown"]:
            result = _fallback_response("Internal stack trace here", error_type)
            message = result.brutal_truth[0].lower()
            assert "stack" not in message
            assert "traceback" not in message
            assert "exception" not in message


class TestDomainEnum:
    """Test Domain enum values."""
    
    def test_all_domains_exist(self):
        expected = ["Health", "Family", "Money", "Business", "Spiritual", "Home", "Relationships"]
        actual = [d.value for d in Domain]
        assert sorted(actual) == sorted(expected)
    
    def test_domain_string_representation(self):
        assert Domain.HEALTH.value == "Health"
        assert Domain.BUSINESS.value == "Business"
