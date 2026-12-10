from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from bot.config import load_config
from bot.db import Database
from bot.handlers import client, staff
from bot.services.booking import Booking
from bot.ui import PremiumFallbackMiddleware


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    db = Database(cfg.db_path)
    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    bot.session.middleware(PremiumFallbackMiddleware())
    jobs: asyncio.Task | None = None
    try:
        await db.connect()
        me = await bot.get_me()
        svc = Booking(bot, db, cfg)

        dp = Dispatcher(storage=MemoryStorage())
        dp["db"], dp["svc"], dp["cfg"], dp["bot_username"] = db, svc, cfg, me.username
        dp.include_routers(staff.admin, staff.router, client.router)

        @dp.errors()
        async def on_error(event: ErrorEvent) -> bool:
            logging.exception("Unhandled error on update %s", event.update.update_id, exc_info=event.exception)
            call = event.update.callback_query
            if call:
                with contextlib.suppress(Exception):
                    await call.answer("Что-то пошло не так, попробуй ещё раз", show_alert=True)
            return True

        await bot.set_my_commands([
            BotCommand(command="start", description="Записаться / мои записи"),
            BotCommand(command="master", description="Панель мастера"),
            BotCommand(command="admin", description="Администратор"),
        ])
        jobs = asyncio.create_task(svc.run_jobs())
        logging.info("Bot @%s started", me.username)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if jobs:
            jobs.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await jobs
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
