import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from aiogram import Bot

from config import config
from analyzer import generate_report
from utils import send_long

logger = logging.getLogger(__name__)


async def _auto_report(bot: Bot):
    logger.info("Auto-report job started")
    try:
        report = await generate_report()
        if report:
            await send_long(bot, config.RECIPIENT_ID, report)
            logger.info("Auto-report sent")
        else:
            logger.info("No data for auto-report")
    except Exception as e:
        logger.exception("Auto-report error: %s", e)


async def start_scheduler(bot: Bot) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    triggers = {
        "daily":      CronTrigger(hour=9, minute=0),
        "every3days": CronTrigger(day="*/3", hour=9, minute=0),
        "weekly":     CronTrigger(day_of_week="mon", hour=9, minute=0),
    }
    trigger = triggers.get(config.REPORT_SCHEDULE)
    if trigger:
        scheduler.add_job(_auto_report, trigger, args=[bot], id="auto_report", replace_existing=True)
        logger.info("Auto-report scheduled: %s", config.REPORT_SCHEDULE)
    else:
        logger.info("Manual-only mode")
    scheduler.start()
    return scheduler
