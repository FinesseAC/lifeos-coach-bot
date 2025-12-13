import json
import logging
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from google import genai
from google.genai import types

from src.config import GEMINI_API_KEY, GEMINI_MODEL

logger = logging.getLogger(__name__)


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


def get_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY not set")
    return genai.Client(api_key=GEMINI_API_KEY)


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
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type((json.JSONDecodeError, ValueError))
)
def _call_gemini(prompt: str, client: genai.Client) -> CoachResponse:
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
    
    text = response.text.strip()
    
    try:
        data = json.loads(text)
        return CoachResponse(**data)
    except (json.JSONDecodeError, Exception) as e:
        logger.warning(f"Failed to parse Gemini response: {e}")
        raise


def _fallback_response(error_msg: str = "") -> CoachResponse:
    return CoachResponse(
        brutal_truth=["I couldn't process that properly. Let's try again."],
        decision="Please rephrase your message clearly.",
        this_week=[],
        today=["Send me a clear, specific message about what you're working on."],
        parking_lot=[],
        tasks=[],
        needs_clarification=True,
        forced_choice_question="What's the ONE thing you need to decide right now?"
    )


async def coach_from_text(user_text: str, state: dict) -> CoachResponse:
    if not user_text.strip():
        return _fallback_response("Empty message")
    
    try:
        client = get_client()
        prompt = build_prompt(user_text, state, is_audio=False)
        return _call_gemini(prompt, client)
    except Exception as e:
        logger.error(f"Gemini call failed: {e}")
        return _fallback_response(str(e))


async def coach_from_audio(audio_path: str, state: dict) -> CoachResponse:
    try:
        client = get_client()
        
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        
        audio_prompt = "Transcribe this audio message, then provide executive coaching based on what the user said."
        
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type="audio/mpeg"),
                audio_prompt
            ],
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.7,
            )
        )
        
        transcription_text = response.text.strip()
        
        prompt = build_prompt(transcription_text, state, is_audio=True)
        coach_response = _call_gemini(prompt, client)
        coach_response.transcription = transcription_text
        
        return coach_response
        
    except Exception as e:
        logger.error(f"Audio processing failed: {e}")
        return _fallback_response(str(e))


async def triage_dump(dump_text: str, state: dict) -> CoachResponse:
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
        return _call_gemini(triage_prompt, client)
    except Exception as e:
        logger.error(f"Triage failed: {e}")
        return _fallback_response(str(e))
