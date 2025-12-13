import json
import logging
import asyncio
import httpx
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
from tenacity import (
    retry, 
    stop_after_attempt, 
    wait_exponential_jitter,
    retry_if_exception_type,
    before_sleep_log,
    RetryError
)
from google import genai
from google.genai import types
from google.genai.errors import APIError, ClientError, ServerError

from src.config import GEMINI_API_KEY, GEMINI_MODEL

logger = logging.getLogger(__name__)


class GeminiRateLimitError(Exception):
    """Raised when Gemini API rate limit is hit."""
    pass


class GeminiNetworkError(Exception):
    """Raised for network-related errors."""
    pass


class GeminiTimeoutError(Exception):
    """Raised when API call times out."""
    pass


class GeminiAPIError(Exception):
    """Raised for general API errors."""
    pass


class Domain(str, Enum):
    HEALTH = "Health"
    FAMILY = "Family"
    MONEY = "Money"
    BUSINESS = "Business"
    SPIRITUAL = "Spiritual"
    HOME = "Home"
    RELATIONSHIPS = "Relationships"


class ExtractedTask(BaseModel):
    text: str = Field(description="The task description")
    domain: Domain = Field(default=Domain.BUSINESS, description="Life domain category")
    priority: int = Field(default=3, ge=1, le=5, description="Priority 1-5, where 1 is highest")
    due_date: Optional[str] = Field(default=None, description="ISO date string if mentioned")


class CoachResponse(BaseModel):
    brutal_truth: list[str] = Field(default_factory=list, description="1-3 direct observations")
    decision: str = Field(default="", description="The one key decision or insight")
    this_week: list[str] = Field(default_factory=list, description="Top 3 measurable outcomes for this week")
    today: list[str] = Field(default_factory=list, description="Next 1-3 actions for today")
    parking_lot: list[str] = Field(default_factory=list, description="Items explicitly deferred")
    tasks: list[ExtractedTask] = Field(default_factory=list, description="Extracted actionable tasks")
    needs_clarification: bool = Field(default=False, description="True if input was too vague")
    forced_choice_question: Optional[str] = Field(default=None, description="Question for user if clarification needed")
    transcription: Optional[str] = Field(default=None, description="Transcription of audio if applicable")
    error_message: Optional[str] = Field(default=None, description="Error message if processing failed")


SYSTEM_PROMPT = """You are a no-BS executive coach. You are direct, blunt, and hold high standards.
You never insult or harass. When users are vague, you push for specifics.

Your coaching response MUST follow this exact format:
1) BRUTAL TRUTH: 1-3 direct observations about their situation
2) THE DECISION: 1 sentence capturing the key decision or insight
3) THIS WEEK: Top 3 measurable outcomes they should achieve
4) TODAY: Next 1-3 specific actions to take right now
5) PARKING LOT: Items to explicitly defer (not now)

Extract any actionable tasks from the user's input. Categorize them by domain:
Health, Family, Money, Business, Spiritual, Home, Relationships

If the user is vague:
- First strike: Note needs_clarification=true, ask ONE specific clarifying question
- Second strike: Force numbers or deadline, ask ONE question
- Third strike: Give TWO concrete options and force them to pick

Always be specific. "Make more money" is not acceptable. "Close 2 deals worth $50k by Friday" is.

Return your response as valid JSON matching the CoachResponse schema."""


RETRYABLE_EXCEPTIONS = (
    GeminiRateLimitError,
    GeminiNetworkError,
    GeminiTimeoutError,
    json.JSONDecodeError,
    ConnectionError,
    TimeoutError,
)

API_TIMEOUT_SECONDS = 60
MAX_RETRIES = 4
MIN_WAIT_SECONDS = 2
MAX_WAIT_SECONDS = 60


def get_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY not set")
    return genai.Client(api_key=GEMINI_API_KEY)


def classify_error(error: Exception) -> Exception:
    """Classify an error into a specific category for proper handling."""
    error_str = str(error).lower()
    
    if isinstance(error, (httpx.TimeoutException, asyncio.TimeoutError)):
        return GeminiTimeoutError(f"Request timed out: {error}")
    
    if isinstance(error, (httpx.ConnectError, httpx.NetworkError, ConnectionError)):
        return GeminiNetworkError(f"Network error: {error}")
    
    if isinstance(error, (APIError, ClientError, ServerError)):
        if hasattr(error, 'status_code'):
            if error.status_code == 429:
                return GeminiRateLimitError(f"Rate limit exceeded: {error}")
            if error.status_code >= 500:
                return GeminiNetworkError(f"Server error ({error.status_code}): {error}")
            if error.status_code == 408:
                return GeminiTimeoutError(f"Request timeout: {error}")
    
    if "rate" in error_str and "limit" in error_str:
        return GeminiRateLimitError(f"Rate limit: {error}")
    if "timeout" in error_str:
        return GeminiTimeoutError(f"Timeout: {error}")
    if "connect" in error_str or "network" in error_str:
        return GeminiNetworkError(f"Network: {error}")
    if "quota" in error_str:
        return GeminiRateLimitError(f"Quota exceeded: {error}")
    if "503" in error_str or "502" in error_str or "504" in error_str:
        return GeminiNetworkError(f"Service unavailable: {error}")
    
    return GeminiAPIError(f"API error: {error}")


def build_prompt(user_text: str, state: dict, is_audio: bool = False) -> str:
    context_parts = []
    
    profile = state.get("profile", {})
    north_star = profile.get("north_star", {})
    if any(north_star.values()):
        context_parts.append(f"User's North Star: Income goal ${north_star.get('income12m', 0)}/year, "
                           f"Profit ${north_star.get('profit12m', 0)}, "
                           f"Savings target ${north_star.get('savingsTarget', 0)}, "
                           f"Max {north_star.get('hoursPerWeek', 0)} hours/week")
    
    if profile.get("constraint"):
        context_parts.append(f"Primary constraint: {profile['constraint']}")
    
    weekly = state.get("weekly", {})
    top3 = weekly.get("top3", [])
    if top3:
        outcomes = [t.get("outcome", "") for t in top3 if t.get("outcome")]
        if outcomes:
            context_parts.append(f"This week's top 3: {', '.join(outcomes)}")
    
    daily = state.get("daily", {})
    strike_count = daily.get("strike_count", 0)
    if strike_count > 0:
        context_parts.append(f"User has been vague {strike_count} time(s) today. Be firmer.")
    
    active_tasks = [t for t in state.get("tasks", []) if t.get("status") == "active"]
    if active_tasks:
        context_parts.append(f"Active tasks: {len(active_tasks)}")
    
    context = "\n".join(context_parts) if context_parts else "No prior context."
    
    if is_audio:
        return f"""Context about this user:
{context}

The user sent a voice message. First transcribe it, then coach them.
Transcription and message content:
{user_text}

Respond with coaching advice following the exact format. Include the transcription in your response."""
    
    return f"""Context about this user:
{context}

User message:
{user_text}

Respond with coaching advice following the exact format."""


@retry(
    stop=stop_after_attempt(MAX_RETRIES),
    wait=wait_exponential_jitter(initial=MIN_WAIT_SECONDS, max=MAX_WAIT_SECONDS, jitter=2),
    retry=retry_if_exception_type(RETRYABLE_EXCEPTIONS),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True
)
def _call_gemini_with_retry(prompt: str, client: genai.Client) -> CoachResponse:
    """Make a Gemini API call with comprehensive retry logic."""
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=CoachResponse,
                temperature=0.7,
            )
        )
        
        if response.text is None:
            raise GeminiAPIError("Empty response from Gemini API")
        
        text = response.text.strip()
        
        try:
            data = json.loads(text)
            return CoachResponse(**data)
        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse Gemini JSON response: {e}")
            raise
            
    except json.JSONDecodeError:
        raise
    except Exception as e:
        classified = classify_error(e)
        logger.warning(f"Gemini API error (will retry if possible): {type(classified).__name__}: {classified}")
        raise classified from e


@retry(
    stop=stop_after_attempt(MAX_RETRIES),
    wait=wait_exponential_jitter(initial=MIN_WAIT_SECONDS, max=MAX_WAIT_SECONDS, jitter=2),
    retry=retry_if_exception_type(RETRYABLE_EXCEPTIONS),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True
)
def _transcribe_audio_with_retry(audio_bytes: bytes, client: genai.Client) -> str:
    """Transcribe audio with comprehensive retry logic."""
    try:
        audio_prompt = "Transcribe this audio message accurately. Return only the transcription text."
        
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type="audio/mpeg"),
                audio_prompt
            ],
            config=types.GenerateContentConfig(
                temperature=0.3,
            )
        )
        
        if response.text is None:
            raise GeminiAPIError("Empty transcription response")
        
        return response.text.strip()
        
    except Exception as e:
        classified = classify_error(e)
        logger.warning(f"Audio transcription error (will retry if possible): {type(classified).__name__}: {classified}")
        raise classified from e


def _fallback_response(error_msg: str = "", error_type: str = "unknown") -> CoachResponse:
    """Generate a graceful fallback response when API calls fail."""
    
    user_messages = {
        "rate_limit": "I'm getting too many requests right now. Please wait a minute and try again.",
        "timeout": "The request took too long. Please try a shorter message or try again.",
        "network": "I'm having trouble connecting. Please check your connection and try again.",
        "api": "Something went wrong on my end. Please try again in a moment.",
        "unknown": "I couldn't process that properly. Let's try again."
    }
    
    message = user_messages.get(error_type, user_messages["unknown"])
    
    return CoachResponse(
        brutal_truth=[message],
        decision="Please rephrase your message and try again.",
        this_week=[],
        today=["Try sending your message again in a moment."],
        parking_lot=[],
        tasks=[],
        needs_clarification=True,
        forced_choice_question="What's the ONE thing you need to decide right now?",
        error_message=error_msg if error_msg else None
    )


def _get_error_type(error: Exception) -> str:
    """Determine the error type for user-friendly messaging."""
    if isinstance(error, GeminiRateLimitError):
        return "rate_limit"
    if isinstance(error, GeminiTimeoutError):
        return "timeout"
    if isinstance(error, GeminiNetworkError):
        return "network"
    if isinstance(error, GeminiAPIError):
        return "api"
    return "unknown"


async def coach_from_text(user_text: str, state: dict) -> CoachResponse:
    """Process text input and return coaching response with full error handling."""
    if not user_text.strip():
        return _fallback_response("Empty message", "unknown")
    
    try:
        client = get_client()
        prompt = build_prompt(user_text, state, is_audio=False)
        return _call_gemini_with_retry(prompt, client)
        
    except RetryError as e:
        original_error = e.last_attempt.exception() if e.last_attempt else e
        error_type = _get_error_type(original_error)
        logger.error(f"Gemini call failed after {MAX_RETRIES} retries: {original_error}")
        return _fallback_response(str(original_error), error_type)
        
    except GeminiRateLimitError as e:
        logger.error(f"Rate limit hit: {e}")
        return _fallback_response(str(e), "rate_limit")
        
    except GeminiTimeoutError as e:
        logger.error(f"Request timed out: {e}")
        return _fallback_response(str(e), "timeout")
        
    except GeminiNetworkError as e:
        logger.error(f"Network error: {e}")
        return _fallback_response(str(e), "network")
        
    except GeminiAPIError as e:
        logger.error(f"API error: {e}")
        return _fallback_response(str(e), "api")
        
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        return _fallback_response(str(e), "api")
        
    except Exception as e:
        logger.error(f"Unexpected error in coach_from_text: {type(e).__name__}: {e}")
        return _fallback_response(str(e), "unknown")


async def coach_from_audio(audio_path: str, state: dict) -> CoachResponse:
    """Process audio input and return coaching response with full error handling."""
    try:
        client = get_client()
        
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        
        transcription_text = _transcribe_audio_with_retry(audio_bytes, client)
        
        if not transcription_text:
            return _fallback_response("Could not transcribe audio", "api")
        
        prompt = build_prompt(transcription_text, state, is_audio=True)
        coach_response = _call_gemini_with_retry(prompt, client)
        coach_response.transcription = transcription_text
        
        return coach_response
        
    except RetryError as e:
        original_error = e.last_attempt.exception() if e.last_attempt else e
        error_type = _get_error_type(original_error)
        logger.error(f"Audio processing failed after {MAX_RETRIES} retries: {original_error}")
        return _fallback_response(str(original_error), error_type)
        
    except GeminiRateLimitError as e:
        logger.error(f"Rate limit hit during audio processing: {e}")
        return _fallback_response(str(e), "rate_limit")
        
    except GeminiTimeoutError as e:
        logger.error(f"Audio processing timed out: {e}")
        return _fallback_response(str(e), "timeout")
        
    except GeminiNetworkError as e:
        logger.error(f"Network error during audio processing: {e}")
        return _fallback_response(str(e), "network")
        
    except GeminiAPIError as e:
        logger.error(f"API error during audio processing: {e}")
        return _fallback_response(str(e), "api")
        
    except FileNotFoundError as e:
        logger.error(f"Audio file not found: {e}")
        return _fallback_response("Audio file not found", "unknown")
        
    except Exception as e:
        logger.error(f"Unexpected error in coach_from_audio: {type(e).__name__}: {e}")
        return _fallback_response(str(e), "unknown")


async def triage_dump(dump_text: str, state: dict) -> CoachResponse:
    """Process brain dump with full error handling."""
    if not dump_text.strip():
        return _fallback_response("Empty dump", "unknown")
    
    triage_prompt = f"""The user is doing a brain dump. Triage this chaos into:
1) Actionable tasks (extract each one with domain, priority 1-5, and due date if mentioned)
2) Suggested top 3 priorities for this week
3) Items for the parking lot (not now)

Be aggressive about extracting tasks. If something sounds like work, make it a task.

User's dump:
{dump_text}

Context: {json.dumps(state.get('profile', {}))}

Respond with a full coaching response including all extracted tasks."""

    try:
        client = get_client()
        return _call_gemini_with_retry(triage_prompt, client)
        
    except RetryError as e:
        original_error = e.last_attempt.exception() if e.last_attempt else e
        error_type = _get_error_type(original_error)
        logger.error(f"Triage failed after {MAX_RETRIES} retries: {original_error}")
        return _fallback_response(str(original_error), error_type)
        
    except GeminiRateLimitError as e:
        logger.error(f"Rate limit hit during triage: {e}")
        return _fallback_response(str(e), "rate_limit")
        
    except GeminiTimeoutError as e:
        logger.error(f"Triage timed out: {e}")
        return _fallback_response(str(e), "timeout")
        
    except GeminiNetworkError as e:
        logger.error(f"Network error during triage: {e}")
        return _fallback_response(str(e), "network")
        
    except GeminiAPIError as e:
        logger.error(f"API error during triage: {e}")
        return _fallback_response(str(e), "api")
        
    except Exception as e:
        logger.error(f"Unexpected error in triage_dump: {type(e).__name__}: {e}")
        return _fallback_response(str(e), "unknown")
