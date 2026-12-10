"""Offline tests: slot maths, schedule parsing, atomic booking, reminders.

    python -m unittest -v tests.test_booking
"""
from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("BOT_TOKEN", "1:test")

from bot import db as dbmod  # noqa: E402
from bot.config import load_config  # noqa: E402
from bot.db import Database  # noqa: E402
from bot.services import booking as bookmod  # noqa: E402
from bot.services.booking import Booking, BookingError  # noqa: E402
from bot.slots import free_slots, parse_schedule, to_ts  # noqa: E402

UTC = timezone.utc
MON = date(2030, 1, 7)  # a Monday


class SlotsTest(unittest.TestCase):
    def test_parse_schedule(self):
        s = parse_schedule("пн-пт 10:00-14:00 15:00-20:00; сб 11-18")
        self.assertEqual(s[0], [[600, 840], [900, 1200]])
        self.assertEqual(s[4], s[0])
        self.assertEqual(s[5], [[660, 1080]])
        self.assertNotIn(6, s)
        self.assertEqual(parse_schedule("пн, ср, пт 9-12")[2], [[540, 720]])
        for bad in ("", "пн 20-10", "xx 10-20", "пн-пт", "пн 10-14 13-18", "пт-пн 10-20", "пн 10-25"):
            self.assertIsNone(parse_schedule(bad), bad)

    def test_free_slots_respect_hours_breaks_and_busy(self):
        sched = parse_schedule("пн 10-14 15-17")
        busy = [(to_ts(MON, 11 * 60, UTC), to_ts(MON, 12 * 60, UTC))]
        slots = free_slots(MON, sched, busy, 60, 30, 0, 0, UTC)
        times = [datetime.fromtimestamp(t, UTC).strftime("%H:%M") for t in slots]
        # 10:30 would overlap 11:00; 13:30 would cross the 14:00 break; 16:30 would end after 17:00
        self.assertEqual(times, ["10:00", "12:00", "12:30", "13:00", "15:00", "15:30", "16:00"])

    def test_lead_time_and_day_off(self):
        sched = parse_schedule("пн 10-12")
        now_ts = to_ts(MON, 10 * 60 + 10, UTC)
        self.assertEqual(len(free_slots(MON, sched, [], 30, 30, now_ts, 60, UTC)), 1)  # only 11:30 left
        self.assertEqual(free_slots(MON, sched, [], 30, 30, 0, 0, UTC, day_off=True), [])


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))
        return SimpleNamespace(message_id=len(self.sent))


CLIENT, CLIENT2, MASTER_USER, ADMIN = 10, 11, 20, 99


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(os.path.join(tempfile.mkdtemp(), "b.db"))
        await self.db.connect()
        self.cfg = replace(load_config(), tz=UTC, admin_ids=frozenset({ADMIN}), lead_min=0, cancel_until_h=2,
                           max_active=3, remind_hours=(24, 2), horizon_days=14, slot_step=30)
        self.bot = FakeBot()
        self.svc = Booking(self.bot, self.db, self.cfg)
        self.cut = await self.db.add_service("Стрижка", "✂️", 1500, 60)
        week = parse_schedule("пн-вс 10-20")
        self.m1 = await self.db.add_master("Алексей", "", week)
        self.m2 = await self.db.add_master("Марина", "", week)
        await self.db.update_master(self.m1, user_id=MASTER_USER)
        for u in (CLIENT, CLIENT2):
            await self.db.upsert_client(u, f"C{u}", None)
        # freeze "now" at 08:00 UTC of a fixed day, so tomorrow is fully free
        self.now = int(datetime(2030, 1, 7, 8, tzinfo=UTC).timestamp())
        self.patches = [mock.patch.object(dbmod, "now", lambda: self.now),
                        mock.patch.object(bookmod, "now", lambda: self.now),
                        mock.patch("bot.slots.datetime", wraps=datetime)]
        for p in self.patches[:2]:
            p.start()
        self.svc.today = lambda: date(2030, 1, 7)

    async def asyncTearDown(self):
        for p in self.patches[:2]:
            p.stop()
        await self.db.close()

    def at(self, hour: int, minute: int = 0, day: date = date(2030, 1, 8)) -> int:
        return to_ts(day, hour * 60 + minute, UTC)


class BookingTest(Base):
    async def test_book_and_slot_disappears(self):
        ts = self.at(12)
        b = await self.svc.book(CLIENT, self.cut, self.m1, ts)
        self.assertEqual((b["master_id"], b["start_ts"], b["price"]), (self.m1, ts, 1500))
        slots = await self.svc.slots(self.cut, self.m1, date(2030, 1, 8))
        self.assertNotIn(ts, slots)
        self.assertNotIn(self.at(11, 30), slots)  # 11:30–12:30 would overlap
        self.assertIn(self.at(13), slots)
        self.assertTrue(any(uid == MASTER_USER and "Новая запись" in t for uid, t in self.bot.sent))
        self.assertTrue(any(uid == ADMIN for uid, _ in self.bot.sent))

    async def test_double_booking_impossible(self):
        ts = self.at(12)
        await self.svc.book(CLIENT, self.cut, self.m1, ts)
        with self.assertRaises(BookingError):
            await self.svc.book(CLIENT2, self.cut, self.m1, ts)

    async def test_parallel_clients_same_slot(self):
        ts = self.at(15)
        await self.db.update_master(self.m2, active=0)  # only one master
        clients = list(range(100, 110))
        for c in clients:
            await self.db.upsert_client(c, "x", None)
        res = await asyncio.gather(*(self.svc.book(c, self.cut, self.m1, ts) for c in clients),
                                   return_exceptions=True)
        self.assertEqual(sum(not isinstance(r, Exception) for r in res), 1)

    async def test_any_master_falls_back_to_second(self):
        ts = self.at(12)
        await self.svc.book(CLIENT, self.cut, self.m1, ts)
        b = await self.svc.book(CLIENT2, self.cut, 0, ts)
        self.assertEqual(b["master_id"], self.m2)
        self.assertNotIn(ts, await self.svc.slots(self.cut, 0, date(2030, 1, 8)))  # both busy now

    async def test_active_limit(self):
        for h in (10, 12, 14):
            await self.svc.book(CLIENT, self.cut, self.m1, self.at(h))
        with self.assertRaises(BookingError) as e:
            await self.svc.book(CLIENT, self.cut, self.m1, self.at(16))
        self.assertIn("максимум", str(e.exception))

    async def test_day_off_and_service_mapping(self):
        await self.db.toggle_day_off(self.m1, "2030-01-08")
        self.assertEqual(await self.svc.slots(self.cut, self.m1, date(2030, 1, 8)), {})
        await self.db.toggle_master_service(self.m2, self.cut)
        self.assertEqual([m["id"] for m in await self.db.masters(service_id=self.cut)], [self.m1])

    async def test_cancel_rules(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))
        with self.assertRaises(BookingError):
            await self.svc.cancel_by_client(b["id"], CLIENT2)  # someone else's
        await self.svc.cancel_by_client(b["id"], CLIENT)
        self.assertEqual((await self.db.get_booking(b["id"]))["status"], "cancelled")
        self.assertIn(self.at(12), await self.svc.slots(self.cut, self.m1, date(2030, 1, 8)))  # freed
        soon = await self.svc.book(CLIENT, self.cut, self.m1, self.at(10, 0, date(2030, 1, 7)))  # in 2h: still ok
        self.now += 60  # 1h59m before: too late
        with self.assertRaises(BookingError) as e:
            await self.svc.cancel_by_client(soon["id"], CLIENT)
        self.assertIn("телефону", str(e.exception))

    async def test_reschedule_to_overlapping_time(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))
        nb = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12, 30), replace_id=b["id"])
        self.assertEqual((await self.db.get_booking(b["id"]))["status"], "cancelled")
        self.assertEqual(nb["start_ts"], self.at(12, 30))
        with self.assertRaises(BookingError):  # the old booking can't be "moved" twice
            await self.svc.book(CLIENT, self.cut, self.m1, self.at(15), replace_id=b["id"])

    async def test_staff_cancel_notifies_client(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))
        self.assertTrue(await self.svc.cancel_by_staff(b["id"], "master"))
        self.assertTrue(any(uid == CLIENT and "отменена салоном" in t for uid, t in self.bot.sent))
        self.assertFalse(await self.svc.cancel_by_staff(b["id"], "master"))


class RemindersTest(Base):
    def reminders(self):
        return [t for uid, t in self.bot.sent if uid == CLIENT and "Напоминание" in t]

    async def test_24h_and_2h_reminders_once(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))  # tomorrow 12:00, booked 28h ahead
        await self.svc.tick()
        self.assertEqual(self.reminders(), [])
        self.now = b["start_ts"] - 24 * 3600 + 60
        await self.svc.tick()
        await self.svc.tick()
        self.assertEqual(len(self.reminders()), 1)
        self.now = b["start_ts"] - 2 * 3600 + 60
        await self.svc.tick()
        self.assertEqual(len(self.reminders()), 2)

    async def test_late_booking_gets_only_2h_reminder(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(14, 0, date(2030, 1, 7)))  # today, 6h ahead
        self.now = b["start_ts"] - 2 * 3600 + 60
        await self.svc.tick()
        self.assertEqual(len(self.reminders()), 1)

    async def test_after_downtime_only_closest_reminder(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))
        self.now = b["start_ts"] - 3600  # bot was down during both moments
        await self.svc.tick()
        self.assertEqual(len(self.reminders()), 1)

    async def test_feedback_after_visit(self):
        b = await self.svc.book(CLIENT, self.cut, self.m1, self.at(12))
        self.now = b["end_ts"] + 3700
        await self.svc.tick()
        self.assertEqual((await self.db.get_booking(b["id"]))["status"], "done")
        self.assertTrue(any("оценку" in t for _, t in self.bot.sent))
        self.assertTrue(await self.db.rate(b["id"], CLIENT, 5))
        self.assertFalse(await self.db.rate(b["id"], CLIENT, 1))  # once
        self.assertFalse(await self.db.rate(b["id"], CLIENT2, 5))


class MasterLinkTest(Base):
    async def test_link_is_single_use(self):
        token = (await self.db.get_master(self.m2))["token"]
        self.assertIsNotNone(await self.db.link_master(token, 555))
        self.assertIsNone(await self.db.link_master(token, 556))
        self.assertEqual((await self.db.master_by_user(555))["id"], self.m2)


if __name__ == "__main__":
    unittest.main()
