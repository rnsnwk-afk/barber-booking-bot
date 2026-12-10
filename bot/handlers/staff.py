"""Master panel (/master) and admin panel (/admin)."""
from __future__ import annotations

import contextlib
import json
import re
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import Database, now
from bot.services.booking import Booking
from bot.slots import day_start, human_date, normalize_schedule, parse_schedule

router = Router(name="staff")
router.message.filter(F.chat.type == "private")


class IsAdmin(BaseFilter):
    async def __call__(self, event, cfg: Config) -> bool:
        return event.from_user.id in cfg.admin_ids


class Input(StatesGroup):
    service = State()
    service_edit = State()
    master = State()
    schedule = State()


async def edit(call: CallbackQuery, html: str, markup=None) -> None:
    with contextlib.suppress(TelegramBadRequest):
        await call.message.edit_text(html, reply_markup=markup, disable_web_page_preview=True)


def day_bounds(svc: Booking, offset: int):
    d = svc.today() + timedelta(days=offset)
    start = int(day_start(d, svc.cfg.tz).timestamp())
    return d, start, start + 86400


async def can_see(call: CallbackQuery, b, db: Database, cfg: Config) -> bool:
    """Staff access to a booking: admins see all, a master sees only their own."""
    if call.from_user.id in cfg.admin_ids:
        return True
    m = await db.master_by_user(call.from_user.id)
    return bool(m and b and b["master_id"] == m["id"])


# ---- master ----------------------------------------------------------------------------
@router.message(Command("master"))
async def master_cmd(message: Message, db: Database) -> None:
    m = await db.master_by_user(message.from_user.id)
    if not m:
        await message.answer(texts.NOT_MASTER)
        return
    await message.answer(texts.master_panel(m), reply_markup=kb.master_panel())


@router.callback_query(F.data == "ms")
async def master_panel(call: CallbackQuery, db: Database) -> None:
    m = await db.master_by_user(call.from_user.id)
    if not m:
        await call.answer(texts.NOT_MASTER, show_alert=True)
        return
    await call.answer()
    await edit(call, texts.master_panel(m), kb.master_panel())


@router.callback_query(F.data.regexp(r"^ms:day:([01])$"))
async def master_day(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    m = await db.master_by_user(call.from_user.id)
    if not m:
        await call.answer(texts.NOT_MASTER, show_alert=True)
        return
    d, a, b = day_bounds(svc, int(call.data[-1]))
    rows = await db.master_bookings(m["id"], a, b)
    await call.answer()
    await edit(call, texts.schedule_day(human_date(d, svc.today()).capitalize(), rows, cfg.tz),
               kb.staff_day(rows, "ms", cfg.tz))


@router.callback_query(F.data == "ms:week")
async def master_week(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    m = await db.master_by_user(call.from_user.id)
    if not m:
        await call.answer(texts.NOT_MASTER, show_alert=True)
        return
    _, a, _ = day_bounds(svc, 0)
    rows = await db.master_bookings(m["id"], a, a + 7 * 86400)
    await call.answer()
    await edit(call, texts.schedule_day("Ближайшие 7 дней", rows, cfg.tz), kb.staff_day(rows, "ms", cfg.tz))


async def show_days_off(call: CallbackQuery, db: Database, svc: Booking, mid: int, prefix: str, back: str) -> None:
    m = await db.get_master(mid)
    await edit(call, texts.days_off(m), kb.days_off(svc.days(), await db.days_off(mid), prefix, back))


@router.callback_query(F.data == "ms:off")
async def master_off(call: CallbackQuery, db: Database, svc: Booking) -> None:
    m = await db.master_by_user(call.from_user.id)
    if not m:
        await call.answer(texts.NOT_MASTER, show_alert=True)
        return
    await call.answer()
    await show_days_off(call, db, svc, m["id"], "ms:off", "ms")


@router.callback_query(F.data.regexp(r"^ms:off:(\d{8})$"))
async def master_off_toggle(call: CallbackQuery, db: Database, svc: Booking) -> None:
    m = await db.master_by_user(call.from_user.id)
    if not m:
        await call.answer(texts.NOT_MASTER, show_alert=True)
        return
    d = datetime.strptime(call.data[-8:], "%Y%m%d").date()
    off = await db.toggle_day_off(m["id"], d.isoformat())
    await call.answer("Выходной 🚫" if off else "Рабочий день")
    await show_days_off(call, db, svc, m["id"], "ms:off", "ms")


# ---- a booking from the staff side (master or admin) ---------------------------------------
@router.callback_query(F.data.regexp(r"^sb:(\d+)$"))
async def staff_booking(call: CallbackQuery, db: Database, cfg: Config) -> None:
    b = await db.get_booking(int(call.data[3:]))
    if not await can_see(call, b, db, cfg):
        await call.answer(texts.ERR_NOT_FOUND, show_alert=True)
        return
    await call.answer()
    back = "ad:day:0" if call.from_user.id in cfg.admin_ids else "ms:day:0"
    await edit(call, texts.booking_staff(b, cfg.tz), kb.staff_booking(b, back))


@router.callback_query(F.data.regexp(r"^sb:(done|noshow|cancel|cancelok):(\d+)$"))
async def staff_action(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    _, action, bid = call.data.split(":")
    b = await db.get_booking(int(bid))
    if not await can_see(call, b, db, cfg):
        await call.answer(texts.ERR_NOT_FOUND, show_alert=True)
        return
    if action == "cancel":
        await call.answer()
        await call.message.edit_reply_markup(reply_markup=kb.staff_confirm_cancel(b["id"]))
        return
    if action == "cancelok":
        by = "admin" if call.from_user.id in cfg.admin_ids else "master"
        ok = await svc.cancel_by_staff(b["id"], by)
        await call.answer("Отменено, клиент уведомлён" if ok else texts.ERR_NOT_FOUND, show_alert=not ok)
    else:
        ok = await db.set_status(b["id"], "done" if action == "done" else "no_show")
        await call.answer("Отмечено" if ok else texts.ERR_NOT_FOUND)
    b = await db.get_booking(b["id"])
    back = "ad:day:0" if call.from_user.id in cfg.admin_ids else "ms:day:0"
    await edit(call, texts.booking_staff(b, cfg.tz), kb.staff_booking(b, back))


# ---- admin -------------------------------------------------------------------------------
admin = Router(name="admin")
admin.message.filter(F.chat.type == "private", IsAdmin())
admin.callback_query.filter(IsAdmin())


@admin.message(Command("admin"))
async def admin_cmd(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.ADMIN, reply_markup=kb.admin())


@admin.callback_query(F.data == "ad")
async def admin_cb(call: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await edit(call, texts.ADMIN, kb.admin())


@admin.callback_query(F.data.regexp(r"^ad:day:(-?\d+)$"))
async def admin_day(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    offset = max(-30, min(60, int(call.data.split(":")[2])))
    d, a, b = day_bounds(svc, offset)
    rows = await db.all_bookings(a, b)
    await call.answer()
    await edit(call, texts.admin_day(d, svc.today(), rows, cfg.tz), kb.admin_day(offset, rows, cfg.tz))


@admin.callback_query(F.data == "ad:stats")
async def admin_stats(call: CallbackQuery, db: Database) -> None:
    await call.answer()
    await edit(call, texts.admin_stats(await db.stats(now() - 30 * 86400), 30), kb.back_admin())


# services
@admin.callback_query(F.data == "ad:svc")
async def services(call: CallbackQuery, db: Database, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    rows = await db.services(only_active=False)
    await edit(call, texts.admin_services(rows), kb.admin_services(rows))


@admin.callback_query(F.data.regexp(r"^ad:svc:(\d+)$"))
async def service(call: CallbackQuery, db: Database) -> None:
    s = await db.get_service(int(call.data.split(":")[2]))
    await call.answer()
    await edit(call, texts.admin_service(s), kb.admin_service(s))


@admin.callback_query(F.data.regexp(r"^ad:svctoggle:(\d+)$"))
async def service_toggle(call: CallbackQuery, db: Database) -> None:
    sid = int(call.data.split(":")[2])
    s = await db.get_service(sid)
    await db.update_service(sid, active=0 if s["active"] else 1)
    await call.answer(texts.SAVED)
    s = await db.get_service(sid)
    await edit(call, texts.admin_service(s), kb.admin_service(s))


@admin.callback_query(F.data == "ad:svcnew")
async def service_new(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.set_state(Input.service)
    await edit(call, texts.ASK_SERVICE, kb.cancel_input())


@admin.message(Input.service, F.text)
async def service_input(message: Message, state: FSMContext, db: Database) -> None:
    parts = [p.strip() for p in message.text.split(";")]
    m = re.match(r"^(\S+)\s+(.{2,40})$", parts[0]) if len(parts) == 3 else None
    if not m or not parts[1].isdigit() or not parts[2].isdigit() or not 10 <= int(parts[2]) <= 600:
        await message.answer(texts.BAD_SERVICE)
        return
    await state.clear()
    await db.add_service(m[2], m[1][:4], int(parts[1]), int(parts[2]))
    rows = await db.services(only_active=False)
    await message.answer(texts.admin_services(rows), reply_markup=kb.admin_services(rows))


@admin.callback_query(F.data.regexp(r"^ad:svcedit:(\d+)$"))
async def service_edit(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.set_state(Input.service_edit)
    await state.update_data(sid=int(call.data.split(":")[2]))
    await edit(call, texts.ASK_SERVICE_EDIT, kb.cancel_input())


@admin.message(Input.service_edit, F.text)
async def service_edit_input(message: Message, state: FSMContext, db: Database) -> None:
    m = re.fullmatch(r"\s*(\d{1,6})\s+(\d{2,3})\s*", message.text)
    if not m or not 10 <= int(m[2]) <= 600:
        await message.answer(texts.ASK_SERVICE_EDIT)
        return
    sid = (await state.get_data())["sid"]
    await state.clear()
    await db.update_service(sid, price=int(m[1]), duration=int(m[2]))
    s = await db.get_service(sid)
    await message.answer(texts.admin_service(s), reply_markup=kb.admin_service(s))


# masters
async def master_card(target, db: Database, mid: int, bot_username: str) -> None:
    m = await db.get_master(mid)
    on = await db.master_services(mid)
    total = len(await db.services(only_active=False))
    html = texts.admin_master(m, f"https://t.me/{bot_username}?start=m_{m['token']}", len(on), total,
                              normalize_schedule(json.loads(m["schedule"])))
    if isinstance(target, CallbackQuery):
        await edit(target, html, kb.admin_master(m))
    else:
        await target.answer(html, reply_markup=kb.admin_master(m), disable_web_page_preview=True)


@admin.callback_query(F.data == "ad:ms")
async def masters(call: CallbackQuery, db: Database, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    rows = await db.masters(only_active=False)
    await edit(call, texts.admin_masters(rows), kb.admin_masters(rows))


@admin.callback_query(F.data.regexp(r"^ad:ms:(\d+)$"))
async def master(call: CallbackQuery, db: Database, bot_username: str, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await master_card(call, db, int(call.data.split(":")[2]), bot_username)


@admin.callback_query(F.data.regexp(r"^ad:mstoggle:(\d+)$"))
async def master_toggle(call: CallbackQuery, db: Database, bot_username: str) -> None:
    mid = int(call.data.split(":")[2])
    m = await db.get_master(mid)
    await db.update_master(mid, active=0 if m["active"] else 1)
    await call.answer(texts.SAVED)
    await master_card(call, db, mid, bot_username)


@admin.callback_query(F.data == "ad:msnew")
async def master_new(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.set_state(Input.master)
    await edit(call, texts.ASK_MASTER, kb.cancel_input())


@admin.message(Input.master, F.text)
async def master_input(message: Message, state: FSMContext, db: Database, bot_username: str) -> None:
    name, _, bio = (p.strip() for p in message.text.partition(";"))
    if not 2 <= len(name) <= 30:
        await message.answer(texts.ASK_MASTER)
        return
    await state.clear()
    default = parse_schedule("пн-пт 10-20; сб 11-18")
    mid = await db.add_master(name, bio[:200], default)
    await master_card(message, db, mid, bot_username)


@admin.callback_query(F.data.regexp(r"^ad:mssched:(\d+)$"))
async def schedule(call: CallbackQuery, state: FSMContext) -> None:
    await call.answer()
    await state.set_state(Input.schedule)
    await state.update_data(mid=int(call.data.split(":")[2]))
    await edit(call, texts.ASK_SCHEDULE, kb.cancel_input())


@admin.message(Input.schedule, F.text)
async def schedule_input(message: Message, state: FSMContext, db: Database, bot_username: str) -> None:
    sched = parse_schedule(message.text)
    if sched is None:
        await message.answer(texts.BAD_SCHEDULE)
        return
    mid = (await state.get_data())["mid"]
    await state.clear()
    await db.update_master(mid, schedule=sched)
    await master_card(message, db, mid, bot_username)


@admin.callback_query(F.data.regexp(r"^ad:mssvc:(\d+)$"))
async def master_svc(call: CallbackQuery, db: Database) -> None:
    mid = int(call.data.split(":")[2])
    await call.answer()
    await edit(call, f"✂️ Услуги мастера <b>{texts.h((await db.get_master(mid))['name'])}</b>",
               kb.master_services(mid, await db.services(only_active=False), await db.master_services(mid)))


@admin.callback_query(F.data.regexp(r"^ad:mssvct:(\d+):(\d+)$"))
async def master_svc_toggle(call: CallbackQuery, db: Database) -> None:
    _, _, mid, sid = call.data.split(":")
    await db.toggle_master_service(int(mid), int(sid))
    await call.answer(texts.SAVED)
    await call.message.edit_reply_markup(reply_markup=kb.master_services(
        int(mid), await db.services(only_active=False), await db.master_services(int(mid))))


@admin.callback_query(F.data.regexp(r"^ad:msoff:(\d+)$"))
async def admin_off(call: CallbackQuery, db: Database, svc: Booking) -> None:
    mid = int(call.data.split(":")[2])
    await call.answer()
    await show_days_off(call, db, svc, mid, f"ad:msoffd:{mid}", f"ad:ms:{mid}")


@admin.callback_query(F.data.regexp(r"^ad:msoffd:(\d+):(\d{8})$"))
async def admin_off_toggle(call: CallbackQuery, db: Database, svc: Booking) -> None:
    _, _, mid, ymd = call.data.split(":")
    off = await db.toggle_day_off(int(mid), datetime.strptime(ymd, "%Y%m%d").date().isoformat())
    await call.answer("Выходной 🚫" if off else "Рабочий день")
    await show_days_off(call, db, svc, int(mid), f"ad:msoffd:{mid}", f"ad:ms:{mid}")
