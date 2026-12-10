from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime, timedelta

from aiogram import Bot

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import Database, SlotTaken, now
from bot.services.tg import tg_call
from bot.slots import day_start, free_slots, normalize_schedule

log = logging.getLogger(__name__)


class BookingError(Exception):
    """User-facing error: the message is shown as is."""


class Booking:
    def __init__(self, bot: Bot, db: Database, cfg: Config) -> None:
        self.bot, self.db, self.cfg = bot, db, cfg

    def today(self) -> date:
        return datetime.now(self.cfg.tz).date()

    def days(self) -> list[date]:
        t = self.today()
        return [t + timedelta(days=i) for i in range(self.cfg.horizon_days)]

    # ---- availability ---------------------------------------------------------------
    async def master_slots(self, master, service, d: date, exclude: int | None = None) -> list[int]:
        start = int(day_start(d, self.cfg.tz).timestamp())
        busy = await self.db.busy(master["id"], start, start + 2 * 86400, exclude)
        off = d.isoformat() in await self.db.days_off(master["id"])
        return free_slots(d, normalize_schedule(json.loads(master["schedule"])), busy, service["duration"],
                          self.cfg.slot_step, now(), self.cfg.lead_min, self.cfg.tz, day_off=off)

    async def candidates(self, service_id: int, master_id: int):
        """Masters who can do the service (one, or all for "any master")."""
        masters = await self.db.masters(service_id=service_id)
        return [m for m in masters if not master_id or m["id"] == master_id]

    async def slots(self, service_id: int, master_id: int, d: date, exclude: int | None = None) -> dict[int, int]:
        """{start_ts: master_id}; for "any master" the first free master wins."""
        service = await self.db.get_service(service_id)
        out: dict[int, int] = {}
        if not service or not service["active"]:
            return out
        for m in await self.candidates(service_id, master_id):
            for ts in await self.master_slots(m, service, d, exclude):
                out.setdefault(ts, m["id"])
        return dict(sorted(out.items()))

    async def open_days(self, service_id: int, master_id: int, exclude: int | None = None) -> list[tuple[date, int]]:
        """exclude = booking being rescheduled: its own time counts as free."""
        return [(d, len(await self.slots(service_id, master_id, d, exclude))) for d in self.days()]

    # ---- booking -------------------------------------------------------------------
    async def book(self, user_id: int, service_id: int, master_id: int, ts: int, replace_id: int | None = None):
        """Re-validate the slot against the current schedule, then book atomically."""
        service = await self.db.get_service(service_id)
        if not service or not service["active"]:
            raise BookingError(texts.ERR_SERVICE)
        d = datetime.fromtimestamp(ts, self.cfg.tz).date()
        free = await self.slots(service_id, master_id, d, replace_id)
        if ts not in free:
            raise BookingError(texts.ERR_TAKEN)
        # "any master": try every free master for this time, the first one that sticks wins
        order = [free[ts]] if master_id else [m["id"] for m in await self.candidates(service_id, 0)
                                              if ts in await self.master_slots(m, service, d, replace_id)]
        last, bid = None, None
        for mid in order:
            try:
                bid = await self.db.book(user_id, mid, service_id, ts, ts + service["duration"] * 60,
                                         service["price"], self.cfg.max_active, replace_id)
                break
            except SlotTaken as e:
                last = str(e)
                if last in ("limit", "gone"):
                    break
        if bid is None:
            raise BookingError(texts.ERR_LIMIT.format(n=self.cfg.max_active) if last == "limit"
                               else texts.ERR_GONE if last == "gone" else texts.ERR_TAKEN)
        b = await self.db.get_booking(bid)
        await self.notify_master(b, texts.master_new(b, self.cfg.tz, rescheduled=bool(replace_id)))
        return b

    async def cancel_by_client(self, bid: int, user_id: int) -> str:
        b = await self.db.get_booking(bid)
        if not b or b["client_id"] != user_id or b["status"] != "active":
            raise BookingError(texts.ERR_NOT_FOUND)
        if b["start_ts"] - now() < self.cfg.cancel_until_h * 3600:
            raise BookingError(texts.err_too_late(self.cfg.cancel_until_h, self.cfg.salon_phone))
        if not await self.db.cancel(bid, "client"):
            raise BookingError(texts.ERR_NOT_FOUND)
        await self.notify_master(b, texts.master_cancelled(b, self.cfg.tz))
        return texts.CANCELLED_OK

    def can_change(self, b) -> bool:
        return b["start_ts"] - now() >= self.cfg.cancel_until_h * 3600

    async def cancel_by_staff(self, bid: int, by: str) -> bool:
        b = await self.db.get_booking(bid)
        if not b or not await self.db.cancel(bid, by):
            return False
        await tg_call(lambda: self.bot.send_message(b["client_id"], texts.client_cancelled_by_salon(b, self.cfg),
                                                    reply_markup=kb.rebook()), "cancel notice")
        return True

    async def notify_master(self, b, html: str) -> None:
        targets = {b["master_user"]} if b["master_user"] else set()
        targets |= set(self.cfg.admin_ids)
        for uid in targets:
            await tg_call(lambda uid=uid: self.bot.send_message(uid, html), f"notify {uid}")

    # ---- background: reminders & feedback ------------------------------------------------
    async def tick(self) -> None:
        horizon = max(self.cfg.remind_hours, default=0) * 3600
        for b in await self.db.upcoming(now() + horizon):
            for h in sorted(self.cfg.remind_hours, reverse=True):
                moment = b["start_ts"] - h * 3600
                if now() < moment:
                    continue
                if not await self.db.mark_reminded(b["id"], h):
                    continue
                if b["created_at"] > moment:
                    continue  # booked inside this window: the confirmation was enough
                if any(now() >= b["start_ts"] - x * 3600 for x in self.cfg.remind_hours if x < h):
                    continue  # a closer reminder is also due (e.g. after downtime): send only that one
                await tg_call(lambda b=b: self.bot.send_message(
                    b["client_id"], texts.reminder(b, self.cfg), reply_markup=kb.reminder(b["id"],
                                                                                          self.can_change(b))),
                    f"reminder {b['id']}")
        for b in await self.db.finished():
            if await self.db.close_visit(b["id"]):
                await tg_call(lambda b=b: self.bot.send_message(b["client_id"], texts.feedback(b),
                                                                reply_markup=kb.rating(b["id"])), "feedback")

    async def run_jobs(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("booking jobs failed")
            await asyncio.sleep(30)
