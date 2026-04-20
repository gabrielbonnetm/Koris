import sys
import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler
from loguru import logger

from broker.alpaca_client import PaperTradingSimulator
from dashboard.app import create_app
from core.engine import TradingEngine
from config import settings


_engine = TradingEngine()


def run_trading_cycle():
    try:
        _engine.run_cycle()
    except Exception as exc:
        logger.exception(f"Trading cycle error: {exc}")


def reset_daily_stats():
    try:
        PaperTradingSimulator().reset_daily_stats()
    except Exception as exc:
        logger.exception(f"Daily reset error: {exc}")


def main():
    logger.remove()
    logger.add(sys.stderr, level="INFO", colorize=True, format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}")
    logger.add("logs/investai.log", rotation="1 day", retention="7 days", level="DEBUG")

    scheduler = BackgroundScheduler(timezone="America/New_York")
    scheduler.add_job(
        run_trading_cycle,
        "cron",
        day_of_week="mon-fri",
        hour="9-15",
        minute=f"*/{settings.cycle_interval_minutes}",
        id="trading_cycle",
    )
    scheduler.add_job(
        reset_daily_stats,
        "cron",
        day_of_week="mon-fri",
        hour=9,
        minute=30,
        id="daily_reset",
    )
    scheduler.start()
    logger.info(f"Scheduler started — trading cycle runs every {settings.cycle_interval_minutes} min (market hours)")

    app = create_app()
    logger.info(f"Dashboard at http://{settings.dashboard_host}:{settings.dashboard_port}")
    uvicorn.run(app, host=settings.dashboard_host, port=settings.dashboard_port)


if __name__ == "__main__":
    main()
