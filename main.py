import asyncio
import logging
import signal
import sys
from aiohttp import web

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    stream=sys.stdout
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logging.getLogger("aiohttp").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

shutdown_event = asyncio.Event()
_telegram_app = None


async def health_handler(request: web.Request) -> web.Response:
    from src.storage import storage
    from src.scheduler import get_scheduled_jobs_count
    
    health_status = {
        "status": "healthy",
        "components": {
            "telegram_bot": "running" if _telegram_app else "stopped",
            "database": "unknown",
            "scheduled_jobs": get_scheduled_jobs_count()
        }
    }
    
    try:
        test_state = await storage.get_state(0)
        health_status["components"]["database"] = "connected"
    except Exception as e:
        health_status["components"]["database"] = f"error: {str(e)[:50]}"
        health_status["status"] = "degraded"
    
    import json
    return web.Response(
        text=json.dumps(health_status, indent=2),
        content_type="application/json",
        status=200 if health_status["status"] == "healthy" else 503
    )


async def metrics_handler(request: web.Request) -> web.Response:
    from src.metrics import metrics
    
    prometheus_output = metrics.export_prometheus()
    return web.Response(
        text=prometheus_output,
        content_type="text/plain; version=0.0.4; charset=utf-8"
    )


async def ready_handler(request: web.Request) -> web.Response:
    if _telegram_app and not shutdown_event.is_set():
        return web.Response(text="ready", status=200)
    return web.Response(text="not ready", status=503)


async def start_http_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/health", health_handler)
    app.router.add_get("/metrics", metrics_handler)
    app.router.add_get("/ready", ready_handler)
    app.router.add_get("/", lambda r: web.Response(text="LifeOS Coach Bot"))
    
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", 8080)
    await site.start()
    logger.info("HTTP server started on port 8080 (/health, /metrics, /ready)")
    return runner


def handle_shutdown_signal(sig):
    logger.info(f"Received shutdown signal: {sig.name}")
    shutdown_event.set()


async def run_bot():
    global _telegram_app
    
    from src.config import TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, AUTHORIZED_USER_IDS
    
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is not set. Please add it to your Secrets.")
        sys.exit(1)
    
    if not GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY (or GOOGLE_API_KEY) is not set. Please add it to your Secrets.")
        sys.exit(1)
    
    logger.info(f"Authorized users: {AUTHORIZED_USER_IDS if AUTHORIZED_USER_IDS else 'ALL (no restriction)'}")
    
    http_runner = None
    
    try:
        http_runner = await start_http_server()
        
        from src.bot import create_application
        
        _telegram_app = create_application()
        
        loop = asyncio.get_event_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda s=sig: handle_shutdown_signal(s))
        
        logger.info("Starting LifeOS Coach Telegram bot...")
        
        async with _telegram_app:
            await _telegram_app.initialize()
            await _telegram_app.start()
            await _telegram_app.updater.start_polling(drop_pending_updates=True)
            
            logger.info("Bot is running. Waiting for shutdown signal...")
            await shutdown_event.wait()
            
            logger.info("Initiating graceful shutdown...")
            
            await _telegram_app.updater.stop()
            await _telegram_app.stop()
            
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        raise
    finally:
        if http_runner:
            logger.info("Stopping HTTP server...")
            await http_runner.cleanup()
        
        _telegram_app = None
        logger.info("Shutdown complete")


def main():
    try:
        asyncio.run(run_bot())
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception as e:
        logger.error(f"Unhandled exception: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
