from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timezone, tzinfo

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str
    admin_ids: frozenset[int]
    tz: tzinfo
    salon_name: str
    salon_address: str
    salon_phone: str
    slot_step: int          # minutes between possible start times
    horizon_days: int       # how far ahead clients can book
    lead_min: int           # earliest booking: now + lead
    cancel_until_h: int     # clients can cancel/reschedule up to N hours before
    max_active: int         # active bookings per client
    remind_hours: tuple[int, ...]


def _tz(name: str) -> tzinfo:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        return timezone.utc


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан (см. .env.example)")
    return Config(
        bot_token=token,
        db_path=os.getenv("DB_PATH", "booking.db"),
        admin_ids=frozenset(int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x),
        tz=_tz(os.getenv("TZ_NAME", "Europe/Moscow")),
        salon_name=os.getenv("SALON_NAME", "Barber Book"),
        salon_address=os.getenv("SALON_ADDRESS", "ул. Примерная, 1"),
        salon_phone=os.getenv("SALON_PHONE", "+7 900 000-00-00"),
        slot_step=int(os.getenv("SLOT_STEP", "30")),
        horizon_days=int(os.getenv("HORIZON_DAYS", "14")),
        lead_min=int(os.getenv("LEAD_MIN", "60")),
        cancel_until_h=int(os.getenv("CANCEL_UNTIL_H", "2")),
        max_active=int(os.getenv("MAX_ACTIVE", "3")),
        remind_hours=tuple(int(x) for x in os.getenv("REMIND_HOURS", "24,2").split(",") if x),
    )
