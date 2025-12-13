import asyncio
import logging
import sys

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    stream=sys.stdout
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)


def main():
    from src.config import TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, AUTHORIZED_USER_IDS
    
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is not set. Please add it to your Secrets.")
        sys.exit(1)
    
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. Please add it to your Secrets.")
        sys.exit(1)
    
    logger.info(f"Authorized users: {AUTHORIZED_USER_IDS if AUTHORIZED_USER_IDS else 'ALL (no restriction)'}")
    
    from src.bot import create_application
    
    app = create_application()
    logger.info("Starting LifeOS Coach Telegram bot...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
