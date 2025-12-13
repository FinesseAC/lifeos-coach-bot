from src.brain import CoachResponse, ExtractedTask
from src.utils.text import truncate_text, format_task_id_short


def format_coach_response(response: CoachResponse) -> str:
    lines = []
    
    if response.transcription:
        lines.append(f"[Transcription: {truncate_text(response.transcription, 200)}]\n")
    
    if response.brutal_truth:
        lines.append("BRUTAL TRUTH:")
        for truth in response.brutal_truth:
            lines.append(f"  - {truth}")
        lines.append("")
    
    if response.decision:
        lines.append(f"THE DECISION: {response.decision}\n")
    
    if response.this_week:
        lines.append("THIS WEEK:")
        for i, item in enumerate(response.this_week, 1):
            lines.append(f"  {i}. {item}")
        lines.append("")
    
    if response.today:
        lines.append("TODAY:")
        for item in response.today:
            lines.append(f"  - {item}")
        lines.append("")
    
    if response.parking_lot:
        lines.append("PARKING LOT:")
        for item in response.parking_lot:
            lines.append(f"  - {item}")
        lines.append("")
    
    if response.tasks:
        lines.append(f"TASKS EXTRACTED: {len(response.tasks)}")
        for task in response.tasks[:5]:
            lines.append(f"  [{task.domain.value}] {truncate_text(task.text, 60)}")
        if len(response.tasks) > 5:
            lines.append(f"  ... and {len(response.tasks) - 5} more")
        lines.append("")
    
    if response.needs_clarification and response.forced_choice_question:
        lines.append(f"CLARIFICATION NEEDED: {response.forced_choice_question}")
    
    return "\n".join(lines)


def format_task_list(tasks: list[dict], max_tasks: int = 15) -> str:
    if not tasks:
        return "No active tasks."
    
    active = [t for t in tasks if t.get("status") == "active"][:max_tasks]
    
    if not active:
        return "No active tasks."
    
    lines = [f"ACTIVE TASKS ({len(active)}):\n"]
    
    for i, task in enumerate(active, 1):
        task_id = format_task_id_short(task.get("id", "???"))
        domain = task.get("domain", "?")
        priority = task.get("priority", 3)
        text = truncate_text(task.get("text", ""), 50)
        due = task.get("due_date", "")
        due_str = f" (due: {due})" if due else ""
        
        priority_emoji = ["", "P1", "P2", "P3", "P4", "P5"][min(priority, 5)]
        lines.append(f"{i}. [{task_id}] [{domain}] {priority_emoji} {text}{due_str}")
    
    return "\n".join(lines)


def format_status(state: dict) -> str:
    lines = ["STATUS:\n"]
    
    weekly = state.get("weekly", {})
    top3 = weekly.get("top3", [])
    if top3:
        lines.append("THIS WEEK'S TOP 3:")
        for i, item in enumerate(top3, 1):
            outcome = item.get("outcome", "Not set")
            done = item.get("definition_of_done", "")
            lines.append(f"  {i}. {outcome}")
            if done:
                lines.append(f"     Done when: {done}")
        lines.append("")
    else:
        lines.append("THIS WEEK: Not set (use /top3)\n")
    
    daily = state.get("daily", {})
    today_actions = daily.get("today_actions", [])
    if today_actions:
        lines.append("TODAY:")
        for action in today_actions[:5]:
            lines.append(f"  - {action}")
        lines.append("")
    
    tasks = state.get("tasks", [])
    active_count = len([t for t in tasks if t.get("status") == "active"])
    done_count = len([t for t in tasks if t.get("status") == "done"])
    parked_count = len([t for t in tasks if t.get("status") == "parked"])
    
    lines.append(f"TASKS: {active_count} active, {done_count} done, {parked_count} parked")
    
    profile = state.get("profile", {})
    tz = profile.get("timezone", "Not set")
    morning = profile.get("morning_time", "06:00")
    lines.append(f"SCHEDULE: Wake-up at {morning} ({tz})")
    
    snooze = state.get("snooze_until_iso")
    if snooze:
        lines.append(f"SNOOZED until: {snooze}")
    
    return "\n".join(lines)


def format_weekly_review(state: dict) -> str:
    lines = ["WEEKLY REVIEW:\n"]
    
    tasks = state.get("tasks", [])
    done_this_week = [t for t in tasks if t.get("status") == "done"]
    
    lines.append(f"WINS: {len(done_this_week)} tasks completed")
    for task in done_this_week[:5]:
        lines.append(f"  + {truncate_text(task.get('text', ''), 50)}")
    
    weekly = state.get("weekly", {})
    top3 = weekly.get("top3", [])
    if top3:
        lines.append("\nWEEKLY OUTCOMES:")
        for item in top3:
            outcome = item.get("outcome", "")
            if outcome:
                lines.append(f"  - {outcome}")
    
    active = [t for t in tasks if t.get("status") == "active"]
    if active:
        lines.append(f"\nCARRYOVER: {len(active)} tasks still active")
    
    parked = [t for t in tasks if t.get("status") == "parked"]
    if parked:
        lines.append(f"PARKED: {len(parked)} tasks")
    
    lines.append("\nWhat worked? What didn't? What will you do differently?")
    
    return "\n".join(lines)


def format_help() -> str:
    return """LIFEOS COACH COMMANDS:

/start - Begin or restart
/help - Show this help
/setup - Configure your North Star goals
/status - Show weekly top 3, today's tasks, and stats

/dump - Brain dump chaos for triage
/list - List active tasks with actions
/done <id> - Mark task done
/park <id> - Park a task for later  
/kill <id> - Remove a task

/top3 - Set weekly outcomes
/review - Weekly review and reset

/timezone <IANA> - Set timezone (e.g., America/New_York)
/morningtime HH:MM - Set wake-up ping time
/snooze <duration> - Pause pings (e.g., 2d, 12h)
/force_morning - Test morning message

/export - Export your state as JSON
/import - Import state from JSON
/ping - Health check

Just send me text or voice to get coaching."""


def format_morning_ping() -> str:
    return """WAKE UP.

What are your TOP 3 TARGETS for today?

Be specific. Include numbers and deadlines.
Not "work on project" but "Finish proposal draft by 2pm"."""
