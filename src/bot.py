import logging
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler,
    filters
)

from src.config import TELEGRAM_BOT_TOKEN
from src.storage import storage
from src.scheduler import schedule_morning_job, set_app_instance, get_scheduled_jobs_count

logger = logging.getLogger(__name__)


async def post_init(app: Application) -> None:
    from src.handlers import is_authorized
    set_app_instance(app)
    logger.info("Bot starting up, scheduling existing user jobs...")
    
    try:
        users = await storage.list_users()
        for user_id in users:
            if is_authorized(user_id):
                state = await storage.get_state(user_id)
                await schedule_morning_job(app, user_id, state)
        
        logger.info(f"Scheduled jobs for {get_scheduled_jobs_count()} users")
    except Exception as e:
        logger.error(f"Failed to schedule jobs on startup: {e}")


def create_application() -> Application:
    from src.handlers import (
        cmd_start, cmd_help, cmd_ping, cmd_status, cmd_list,
        cmd_done, cmd_park, cmd_kill, cmd_dump, cmd_setup, cmd_top3,
        cmd_review, cmd_timezone, cmd_morningtime, cmd_snooze,
        cmd_export, cmd_import, cmd_force_morning, cmd_health,
        handle_text_message, handle_voice_message, handle_task_callback
    )
    
    if not TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is not set")
    
    app = Application.builder().token(TELEGRAM_BOT_TOKEN).post_init(post_init).build()
    
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("done", cmd_done))
    app.add_handler(CommandHandler("park", cmd_park))
    app.add_handler(CommandHandler("kill", cmd_kill))
    app.add_handler(CommandHandler("dump", cmd_dump))
    app.add_handler(CommandHandler("setup", cmd_setup))
    app.add_handler(CommandHandler("top3", cmd_top3))
    app.add_handler(CommandHandler("review", cmd_review))
    app.add_handler(CommandHandler("timezone", cmd_timezone))
    app.add_handler(CommandHandler("morningtime", cmd_morningtime))
    app.add_handler(CommandHandler("snooze", cmd_snooze))
    app.add_handler(CommandHandler("export", cmd_export))
    app.add_handler(CommandHandler("import", cmd_import))
    app.add_handler(CommandHandler("force_morning", cmd_force_morning))
    app.add_handler(CommandHandler("health", cmd_health))
    
    app.add_handler(CallbackQueryHandler(handle_task_callback))
    
    app.add_handler(MessageHandler(filters.VOICE, handle_voice_message))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message))
    
    return app


async def run_bot() -> None:
    app = create_application()
    logger.info("Starting LifeOS Coach bot...")
    await app.run_polling(drop_pending_updates=True)
