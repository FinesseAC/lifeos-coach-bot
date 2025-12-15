import json
import uuid
import logging
from datetime import datetime, date, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from src.config import AUTHORIZED_USER_IDS, MAX_VOICE_DURATION_SECONDS, MAX_VOICE_FILE_SIZE_MB
from src.storage import storage
from src.brain import coach_from_text, coach_from_audio, triage_dump, ExtractedTask
from src.formatters import (
    format_coach_response, format_task_list, format_status,
    format_weekly_review, format_help, format_morning_ping
)
from src.utils.audio import (
    get_temp_path, convert_ogg_to_mp3, cleanup_temp_files, 
    check_voice_limits, is_ffmpeg_available
)
from src.utils.text import parse_duration, parse_time, format_task_id_short
from src.metrics import metrics
from src.scheduler import reschedule_user_morning_job

logger = logging.getLogger(__name__)


def is_authorized(user_id: int) -> bool:
    if not AUTHORIZED_USER_IDS:
        return True
    return user_id in AUTHORIZED_USER_IDS


async def check_auth(update: Update) -> bool:
    user_id = update.effective_user.id
    if not is_authorized(user_id):
        await update.message.reply_text("Not authorized.")
        return False
    return True


def add_tasks_to_state(state: dict, tasks: list[ExtractedTask], source: str = "text") -> dict:
    for task in tasks:
        state["tasks"].append({
            "id": str(uuid.uuid4()),
            "text": task.text,
            "domain": task.domain.value,
            "priority": task.priority,
            "due_date": task.due_date,
            "status": "active",
            "createdAtISO": datetime.utcnow().isoformat(),
            "source": source
        })
    return state


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    metrics.record_command("start", user_id)
    
    state = await storage.get_state(user_id, chat_id)
    state["profile"]["chat_id"] = chat_id
    await storage.save_state(user_id, state)
    
    await reschedule_user_morning_job(user_id, state)
    
    await update.message.reply_text(
        f"Welcome to LifeOS Coach.\n\n"
        f"I'm your no-BS executive coach. I'll help you:\n"
        f"- Extract actionable tasks from your thoughts\n"
        f"- Stay focused on what matters\n"
        f"- Execute with discipline\n\n"
        f"Start with /setup to configure your goals, or just send me what's on your mind.\n\n"
        f"Use /help for all commands."
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    await update.message.reply_text(format_help())


async def cmd_ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("ok")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    await update.message.reply_text(format_status(state))


async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    tasks = [t for t in state.get("tasks", []) if t.get("status") == "active"][:15]
    
    if not tasks:
        await update.message.reply_text("No active tasks. Send me what's on your mind.")
        return
    
    text = format_task_list(state.get("tasks", []))
    
    keyboard = []
    for task in tasks[:10]:
        task_id = task.get("id", "")
        short_id = format_task_id_short(task_id)
        keyboard.append([
            InlineKeyboardButton(f"Done {short_id}", callback_data=f"done_{task_id}"),
            InlineKeyboardButton(f"Park {short_id}", callback_data=f"park_{task_id}"),
            InlineKeyboardButton(f"Kill {short_id}", callback_data=f"kill_{task_id}")
        ])
    
    reply_markup = InlineKeyboardMarkup(keyboard) if keyboard else None
    await update.message.reply_text(text, reply_markup=reply_markup)


async def handle_task_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    
    user_id = update.effective_user.id
    if not is_authorized(user_id):
        return
    
    data = query.data
    action, task_id = data.split("_", 1)
    
    state = await storage.get_state(user_id)
    
    for task in state.get("tasks", []):
        if task.get("id") == task_id:
            if action == "done":
                task["status"] = "done"
                metrics.record_task_completed()
                await query.edit_message_text(f"Marked done: {task.get('text', '')[:50]}")
            elif action == "park":
                task["status"] = "parked"
                metrics.record_task_parked()
                await query.edit_message_text(f"Parked: {task.get('text', '')[:50]}")
            elif action == "kill":
                task["status"] = "killed"
                metrics.record_task_killed()
                await query.edit_message_text(f"Killed: {task.get('text', '')[:50]}")
            break
    
    await storage.save_state(user_id, state)


async def cmd_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    metrics.record_command("done", user_id)
    
    if not context.args:
        await update.message.reply_text("Usage: /done <task_id>")
        return
    
    task_id_prefix = context.args[0].lower()
    state = await storage.get_state(user_id)
    
    for task in state.get("tasks", []):
        if task.get("id", "").lower().startswith(task_id_prefix):
            task["status"] = "done"
            metrics.record_task_completed()
            await storage.save_state(user_id, state)
            await update.message.reply_text(f"Done: {task.get('text', '')[:100]}")
            return
    
    await update.message.reply_text(f"Task not found: {task_id_prefix}")


async def cmd_park(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /park <task_id>")
        return
    
    task_id_prefix = context.args[0].lower()
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    
    for task in state.get("tasks", []):
        if task.get("id", "").lower().startswith(task_id_prefix):
            task["status"] = "parked"
            await storage.save_state(user_id, state)
            await update.message.reply_text(f"Parked: {task.get('text', '')[:100]}")
            return
    
    await update.message.reply_text(f"Task not found: {task_id_prefix}")


async def cmd_kill(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /kill <task_id>")
        return
    
    task_id_prefix = context.args[0].lower()
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    
    for task in state.get("tasks", []):
        if task.get("id", "").lower().startswith(task_id_prefix):
            task["status"] = "killed"
            await storage.save_state(user_id, state)
            await update.message.reply_text(f"Killed: {task.get('text', '')[:100]}")
            return
    
    await update.message.reply_text(f"Task not found: {task_id_prefix}")


async def cmd_dump(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    dump_text = " ".join(context.args) if context.args else ""
    if not dump_text:
        await update.message.reply_text(
            "Usage: /dump <your brain dump>\n\n"
            "Example: /dump I need to call mom, finish the proposal, "
            "buy groceries, schedule dentist, review Q4 numbers, plan vacation"
        )
        return
    
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    
    await update.message.reply_text("Processing your dump...")
    
    state = await storage.get_state(user_id, chat_id)
    response = await triage_dump(dump_text, state)
    
    if response.tasks:
        state = add_tasks_to_state(state, response.tasks, source="dump")
        await storage.save_state(user_id, state)
    
    await update.message.reply_text(format_coach_response(response))


async def cmd_setup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    await update.message.reply_text(
        "SETUP YOUR NORTH STAR\n\n"
        "Send me your answers to these questions (one message):\n\n"
        "1. 12-month income target: $____\n"
        "2. 12-month profit target: $____\n"
        "3. Savings target: $____\n"
        "4. Max hours per week for work: ____\n"
        "5. Family/personal blocked times: ____\n"
        "6. Your #1 constraint (what's holding you back): ____\n\n"
        "Example:\n"
        "Income 500000, Profit 200000, Savings 50000, 45 hours, "
        "weekends off and evenings after 6pm, constraint is lead generation"
    )


async def cmd_top3(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    text = " ".join(context.args) if context.args else ""
    
    if not text:
        await update.message.reply_text(
            "SET YOUR WEEKLY TOP 3\n\n"
            "What are the 3 outcomes that would make this week a win?\n\n"
            "Usage: /top3 <outcome 1> | <outcome 2> | <outcome 3>\n\n"
            "Example:\n"
            "/top3 Close deal with Acme Corp | Ship v2.0 feature | "
            "Complete quarterly review presentation"
        )
        return
    
    outcomes = [o.strip() for o in text.split("|")][:3]
    
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    
    state["weekly"]["top3"] = [
        {"outcome": outcome, "definition_of_done": ""} 
        for outcome in outcomes if outcome
    ]
    state["weekly"]["weekOfISO"] = date.today().isoformat()
    
    await storage.save_state(user_id, state)
    
    response = "TOP 3 SET:\n"
    for i, outcome in enumerate(outcomes, 1):
        response += f"\n{i}. {outcome}"
    
    await update.message.reply_text(response)


async def cmd_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    
    await update.message.reply_text(format_weekly_review(state))


async def cmd_timezone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    state = await storage.get_state(user_id)
    current_tz = state.get("profile", {}).get("timezone", "Not set")
    
    if not context.args:
        await update.message.reply_text(
            f"Current timezone: {current_tz}\n\n"
            "Usage: /timezone <IANA timezone>\n"
            "Example: /timezone America/New_York\n"
            "Example: /timezone Europe/London\n"
            "Example: /timezone Asia/Tokyo"
        )
        return
    
    tz_input = context.args[0]
    
    from src.utils.validators import validate_timezone
    valid, result = validate_timezone(tz_input)
    
    if not valid:
        await update.message.reply_text(f"Current: {current_tz}\n\n{result}")
        return
    
    def updater(state):
        state["profile"]["timezone"] = tz_input
        return state
    
    state = await storage.update_state(user_id, update.effective_chat.id, updater)
    await reschedule_user_morning_job(user_id, state)
    await update.message.reply_text(f"Timezone updated: {current_tz} → {tz_input}")


async def cmd_morningtime(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    if not context.args:
        await update.message.reply_text("Usage: /morningtime HH:MM (e.g., /morningtime 07:30)")
        return
    
    time_str = context.args[0]
    parsed = parse_time(time_str)
    
    if not parsed:
        await update.message.reply_text("Invalid time format. Use HH:MM (e.g., 07:30)")
        return
    
    hour, minute = parsed
    formatted = f"{hour:02d}:{minute:02d}"
    
    user_id = update.effective_user.id
    
    def updater(state):
        state["profile"]["morning_time"] = formatted
        return state
    
    state = await storage.update_state(user_id, update.effective_chat.id, updater)
    await reschedule_user_morning_job(user_id, state)
    await update.message.reply_text(f"Morning ping time set to: {formatted}")


async def cmd_snooze(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    if not context.args:
        await update.message.reply_text(
            "Usage: /snooze <duration>\n"
            "Examples: /snooze 2d (2 days), /snooze 12h (12 hours)"
        )
        return
    
    duration = parse_duration(context.args[0])
    if not duration:
        await update.message.reply_text("Invalid duration. Use format like 2d, 12h, 30m")
        return
    
    snooze_until = datetime.utcnow() + duration
    
    user_id = update.effective_user.id
    
    def updater(state):
        state["snooze_until_iso"] = snooze_until.isoformat()
        return state
    
    await storage.update_state(user_id, update.effective_chat.id, updater)
    await update.message.reply_text(f"Morning pings snoozed until: {snooze_until.strftime('%Y-%m-%d %H:%M')} UTC")


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    metrics.record_command("export", user_id)
    
    state = await storage.get_state(user_id)
    
    export_data = {
        "export_info": {
            "exported_at": datetime.utcnow().isoformat() + "Z",
            "user_id": user_id,
            "data_version": state.get("state_version", 1),
            "format_version": "1.0"
        },
        "user_data": state
    }
    
    state_json = json.dumps(export_data, indent=2, ensure_ascii=False)
    
    from io import BytesIO
    file_bytes = state_json.encode('utf-8')
    bio = BytesIO(file_bytes)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"lifeos_export_{timestamp}.json"
    bio.name = filename
    
    await update.message.reply_document(
        bio, 
        filename=filename,
        caption=f"Your LifeOS data export (GDPR compliant)\nExported: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
    )


async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    text = " ".join(context.args) if context.args else ""
    
    if not text:
        await update.message.reply_text(
            "Usage: /import <json_blob>\n\n"
            "Paste your exported state JSON after the command."
        )
        return
    
    try:
        new_state = json.loads(text)
        from src.storage import migrate_state
        new_state = migrate_state(new_state)
        
        user_id = update.effective_user.id
        await storage.save_state(user_id, new_state)
        
        await update.message.reply_text("State imported successfully.")
    except json.JSONDecodeError:
        await update.message.reply_text("Invalid JSON. Please check your input.")
    except Exception as e:
        await update.message.reply_text(f"Import failed: {str(e)}")


async def cmd_force_morning(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    await update.message.reply_text(format_morning_ping())


async def cmd_health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    if AUTHORIZED_USER_IDS and user_id not in AUTHORIZED_USER_IDS:
        await update.message.reply_text("Admin only command.")
        return
    
    from src.scheduler import get_scheduled_jobs_count
    from src.middleware.rate_limiter import rate_limiter
    
    uptime = metrics.get_uptime_seconds()
    uptime_str = f"{int(uptime // 3600)}h {int((uptime % 3600) // 60)}m"
    
    engagement = metrics.get_engagement_metrics()
    api_metrics = metrics.get_api_metrics()
    rate_stats = rate_limiter.get_stats()
    
    lines = [
        "BOT HEALTH STATUS",
        "",
        f"Uptime: {uptime_str}",
        f"Scheduled jobs: {get_scheduled_jobs_count()}",
        "",
        "ENGAGEMENT:",
        f"  Active users: {engagement.get('unique_active_users', 0)}",
        f"  Commands: {engagement.get('total_commands', 0)}",
        f"  Tasks created: {engagement.get('tasks_created', 0)}",
        f"  Tasks completed: {engagement.get('tasks_completed', 0)}",
        f"  Voice messages: {engagement.get('voice_messages_processed', 0)}",
        "",
        "RATE LIMITER:",
        f"  Tracked users: {rate_stats.get('active_users', 0)}",
        f"  Commands tracked: {rate_stats.get('total_commands_tracked', 0)}",
    ]
    
    if api_metrics:
        lines.append("")
        lines.append("API METRICS:")
        for op, data in api_metrics.items():
            if isinstance(data, dict):
                lines.append(f"  {op}: {data.get('total_calls', 0)} calls, {data.get('success_rate_percent', 0):.0f}% success")
    
    await update.message.reply_text("\n".join(lines))


async def handle_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    message_id = update.message.message_id
    
    if await storage.is_message_processed(user_id, message_id):
        return
    
    await storage.mark_message_processed(user_id, message_id, chat_id)
    
    text = update.message.text
    if not text or text.startswith("/"):
        return
    
    state = await storage.get_state(user_id, chat_id)
    
    response = await coach_from_text(text, state)
    
    if response.needs_clarification:
        today = date.today().isoformat()
        if state["daily"]["dateISO"] != today:
            state["daily"] = {"dateISO": today, "today_actions": [], "strike_count": 0}
        state["daily"]["strike_count"] = state["daily"].get("strike_count", 0) + 1
    
    if response.tasks:
        state = add_tasks_to_state(state, response.tasks, source="text")
    
    if response.today:
        state["daily"]["today_actions"] = response.today
    
    await storage.save_state(user_id, state)
    await update.message.reply_text(format_coach_response(response))


async def handle_voice_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await check_auth(update):
        return
    
    if not is_ffmpeg_available():
        await update.message.reply_text(
            "Voice notes are not available. ffmpeg is not installed on this server."
        )
        return
    
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id
    voice = update.message.voice
    
    if await storage.is_voice_processed(user_id, voice.file_unique_id):
        return
    
    limit_error = check_voice_limits(
        voice.duration, voice.file_size,
        MAX_VOICE_DURATION_SECONDS, MAX_VOICE_FILE_SIZE_MB
    )
    if limit_error:
        await update.message.reply_text(limit_error)
        return
    
    await storage.mark_voice_processed(user_id, voice.file_unique_id, chat_id)
    
    await update.message.reply_text("Processing your voice note...")
    
    ogg_path = None
    mp3_path = None
    
    try:
        file = await context.bot.get_file(voice.file_id)
        ogg_path = get_temp_path(".ogg")
        await file.download_to_drive(ogg_path)
        
        mp3_path, error = convert_ogg_to_mp3(ogg_path)
        if error:
            await update.message.reply_text(f"Audio processing error: {error}")
            return
        
        state = await storage.get_state(user_id, chat_id)
        response = await coach_from_audio(mp3_path, state)
        
        if response.tasks:
            state = add_tasks_to_state(state, response.tasks, source="voice")
        
        if response.today:
            state["daily"]["today_actions"] = response.today
        
        await storage.save_state(user_id, state)
        await update.message.reply_text(format_coach_response(response))
        
    except Exception as e:
        logger.error(f"Voice processing error: {e}")
        await update.message.reply_text(f"Failed to process voice note: {str(e)}")
    finally:
        cleanup_temp_files(ogg_path, mp3_path)
