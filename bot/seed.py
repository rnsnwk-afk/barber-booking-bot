"""Demo salon: services, two masters with schedules.   python -m bot.seed"""
from __future__ import annotations

import asyncio

from bot.config import load_config
from bot.db import Database
from bot.slots import parse_schedule

SERVICES = [
    ("✂️", "Мужская стрижка", 1500, 60),
    ("💈", "Стрижка машинкой", 900, 30),
    ("🧔", "Оформление бороды", 800, 30),
    ("🔥", "Стрижка + борода", 2100, 90),
    ("👶", "Детская стрижка", 1000, 45),
]
MASTERS = [
    ("Алексей", "Барбер, 7 лет опыта. Фейды, классика, борода", "пн-пт 10:00-14:00 15:00-20:00; сб 11-18"),
    ("Марина", "Топ-мастер. Сложные и длинные стрижки", "вт-вс 12-21"),
]


async def main() -> None:
    db = Database(load_config().db_path)
    await db.connect()
    try:
        if await db.services(only_active=False):
            print("Already seeded")
            return
        for emoji, title, price, minutes in SERVICES:
            await db.add_service(title, emoji, price, minutes)
        for name, bio, sched in MASTERS:
            await db.add_master(name, bio, parse_schedule(sched))
        print(f"Seeded {len(SERVICES)} services, {len(MASTERS)} masters")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
