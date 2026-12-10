from __future__ import annotations

import contextlib
from datetime import datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kb
from bot import texts
from bot.config import Config
from bot.db import Database
from bot.services.booking import Booking, BookingError

router = Router(name="client")
router.message.filter(F.chat.type == "private")


class Flow(StatesGroup):
    phone = State()


async def edit(call: CallbackQuery, html: str, markup=None) -> None:
    with contextlib.suppress(TelegramBadRequest):  # "message is not modified"
        await call.message.edit_text(html, reply_markup=markup, disable_web_page_preview=True)


async def menu_html(user, db: Database, cfg: Config):
    upcoming = await db.client_bookings(user.id)
    is_master = bool(await db.master_by_user(user.id))
    return (texts.welcome(cfg, user.first_name or "друг", upcoming[0] if upcoming else None),
            kb.main(is_master, user.id in cfg.admin_ids))


# ---- start / menu --------------------------------------------------------------------
@router.message(CommandStart(deep_link=True, magic=F.args.regexp(r"^m_([\w-]{8,})$")))
async def link_master(message: Message, command: CommandObject, db: Database, cfg: Config) -> None:
    m = await db.link_master(command.args[2:], message.from_user.id)
    if not m:
        await message.answer(texts.MASTER_BAD_LINK)
        return
    await message.answer(texts.master_linked(m["name"]), reply_markup=kb.master_panel())


@router.message(CommandStart())
async def start(message: Message, db: Database, cfg: Config, state: FSMContext) -> None:
    await state.clear()
    html, markup = await menu_html(message.from_user, db, cfg)
    await message.answer(html, reply_markup=markup)


@router.message(Command("cancel"))
async def cancel_cmd(message: Message, state: FSMContext, db: Database, cfg: Config) -> None:
    await state.clear()
    html, markup = await menu_html(message.from_user, db, cfg)
    await message.answer(texts.CANCELLED_INPUT, reply_markup=kb.remove())
    await message.answer(html, reply_markup=markup)


@router.callback_query(F.data == "menu")
async def menu(call: CallbackQuery, db: Database, cfg: Config, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    await edit(call, *(await menu_html(call.from_user, db, cfg)))


@router.callback_query(F.data == "noop")
async def noop(call: CallbackQuery) -> None:
    await call.answer("Свободных окон нет")


@router.callback_query(F.data == "prices")
async def prices(call: CallbackQuery, db: Database) -> None:
    await call.answer()
    await edit(call, texts.services(await db.services()), kb.markup_book())


@router.callback_query(F.data == "contacts")
async def contacts(call: CallbackQuery, cfg: Config) -> None:
    await call.answer()
    await edit(call, texts.contacts(cfg), kb.markup_book())


# ---- booking flow ----------------------------------------------------------------------
@router.callback_query(F.data == "book")
async def book(call: CallbackQuery, db: Database, state: FSMContext) -> None:
    await state.clear()  # a fresh booking is never a reschedule
    await call.answer()
    await edit(call, texts.STEP_SERVICE, kb.services(await db.services()))


@router.callback_query(F.data.regexp(r"^b:s:(\d+)$"))
async def pick_service(call: CallbackQuery, db: Database, state: FSMContext) -> None:
    sid = int(call.data.split(":")[2])
    service = await db.get_service(sid)
    if not service or not service["active"]:
        await call.answer(texts.ERR_SERVICE, show_alert=True)
        return
    await call.answer()
    await edit(call, texts.step_master(service), kb.masters(sid, await db.masters(service_id=sid)))


@router.callback_query(F.data.regexp(r"^b:m:(\d+):(\d+)$"))
async def pick_master(call: CallbackQuery, db: Database, svc: Booking, state: FSMContext) -> None:
    _, _, sid, mid = call.data.split(":")
    sid, mid = int(sid), int(mid)
    service = await db.get_service(sid)
    master = await db.get_master(mid) if mid else None
    if not service:
        await call.answer(texts.ERR_SERVICE, show_alert=True)
        return
    await call.answer()
    replace = (await state.get_data()).get("replace")
    await edit(call, texts.step_day(service, master),
               kb.days(sid, mid, await svc.open_days(sid, mid, replace), svc.today()))


@router.callback_query(F.data.regexp(r"^b:d:(\d+):(\d+):(\d{8})$"))
async def pick_day(call: CallbackQuery, db: Database, svc: Booking, cfg: Config, state: FSMContext) -> None:
    _, _, sid, mid, ymd = call.data.split(":")
    sid, mid = int(sid), int(mid)
    d = datetime.strptime(ymd, "%Y%m%d").date()
    if d not in svc.days():
        await call.answer("Этот день недоступен", show_alert=True)
        return
    slots = await svc.slots(sid, mid, d, (await state.get_data()).get("replace"))
    await call.answer()
    await edit(call, texts.step_time(await db.get_service(sid), await db.get_master(mid) if mid else None, d,
                                     svc.today(), len(slots)), kb.times(sid, mid, slots, cfg.tz, d))


@router.callback_query(F.data.regexp(r"^b:t:(\d+):(\d+):(\d+)$"))
async def pick_time(call: CallbackQuery, db: Database, svc: Booking, cfg: Config, state: FSMContext) -> None:
    _, _, sid, mid, ts = call.data.split(":")
    sid, mid, ts = int(sid), int(mid), int(ts)
    d = datetime.fromtimestamp(ts, cfg.tz).date()
    replace = (await state.get_data()).get("replace")
    slots = await svc.slots(sid, mid, d, replace)
    if ts not in slots:
        await call.answer(texts.ERR_TAKEN, show_alert=True)
        await edit(call, texts.step_time(await db.get_service(sid), await db.get_master(mid) if mid else None, d,
                                         svc.today(), len(slots)), kb.times(sid, mid, slots, cfg.tz, d))
        return
    await call.answer()
    master = await db.get_master(slots[ts])
    await edit(call, texts.confirm(await db.get_service(sid), master, ts, cfg, bool(replace)),
               kb.confirm(sid, master["id"], ts, 0 if mid else 1))


@router.callback_query(F.data.regexp(r"^b:ok:(\d+):(\d+):(\d+):([01])$"))
async def confirm(call: CallbackQuery, db: Database, svc: Booking, cfg: Config, state: FSMContext) -> None:
    _, _, sid, mid, ts, any_m = call.data.split(":")
    user = call.from_user
    await db.upsert_client(user.id, user.full_name, user.username)
    replace = (await state.get_data()).get("replace")
    try:
        b = await svc.book(user.id, int(sid), 0 if any_m == "1" else int(mid), int(ts), replace_id=replace)
    except BookingError as e:
        await call.answer(str(e), show_alert=True)
        return
    await state.clear()
    await call.answer("✅ Записано!")
    await edit(call, texts.booked(b, cfg), kb.after_booking())
    client = await db.get_client(user.id)
    if not client["phone"]:
        await state.set_state(Flow.phone)
        await call.message.answer(texts.ASK_PHONE, reply_markup=kb.ask_phone())


@router.message(Flow.phone, F.contact)
async def got_phone(message: Message, db: Database, state: FSMContext) -> None:
    # only the user's own contact: a forwarded/shared card of someone else is rejected
    if message.contact.user_id != message.from_user.id:
        await message.answer(texts.PHONE_FOREIGN, reply_markup=kb.ask_phone())
        return
    await db.set_phone(message.from_user.id, message.contact.phone_number)
    await state.clear()
    await message.answer(texts.SAVED, reply_markup=kb.remove())


@router.message(Flow.phone)
async def skip_phone(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.PHONE_SKIPPED, reply_markup=kb.remove())


# ---- my bookings ------------------------------------------------------------------------
@router.callback_query(F.data == "my")
async def my(call: CallbackQuery, db: Database, cfg: Config, state: FSMContext) -> None:
    await state.clear()
    await call.answer()
    rows = await db.client_bookings(call.from_user.id)
    await edit(call, texts.my_bookings(rows, cfg), kb.my(rows, cfg.tz))


async def own_booking(call: CallbackQuery, db: Database, bid: int):
    b = await db.get_booking(bid)
    if not b or b["client_id"] != call.from_user.id or b["status"] != "active":
        await call.answer(texts.ERR_NOT_FOUND, show_alert=True)
        return None
    return b


@router.callback_query(F.data.regexp(r"^bk:(\d+)$"))
async def booking_card(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    b = await own_booking(call, db, int(call.data[3:]))
    if b:
        await call.answer()
        can = svc.can_change(b)
        if call.message.text and "Напоминание" in call.message.text:
            await call.message.answer(texts.booking_card(b, cfg, can), reply_markup=kb.booking(b["id"], can))
        else:
            await edit(call, texts.booking_card(b, cfg, can), kb.booking(b["id"], can))


@router.callback_query(F.data.regexp(r"^bk:yes:(\d+)$"))
async def will_come(call: CallbackQuery) -> None:
    await call.answer("Отлично, ждём! 💈")
    with contextlib.suppress(TelegramBadRequest):
        await call.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data.regexp(r"^bk:x:(\d+)$"))
async def ask_cancel(call: CallbackQuery, db: Database) -> None:
    b = await own_booking(call, db, int(call.data.split(":")[2]))
    if b:
        await call.answer()
        await call.message.edit_reply_markup(reply_markup=kb.confirm_cancel(b["id"]))


@router.callback_query(F.data.regexp(r"^bk:xx:(\d+)$"))
async def do_cancel(call: CallbackQuery, db: Database, svc: Booking, cfg: Config) -> None:
    try:
        toast = await svc.cancel_by_client(int(call.data.split(":")[2]), call.from_user.id)
    except BookingError as e:
        await call.answer(str(e), show_alert=True)
        return
    await call.answer(toast)
    rows = await db.client_bookings(call.from_user.id)
    await edit(call, texts.my_bookings(rows, cfg), kb.my(rows, cfg.tz))


@router.callback_query(F.data.regexp(r"^bk:mv:(\d+)$"))
async def move(call: CallbackQuery, db: Database, svc: Booking, state: FSMContext) -> None:
    b = await own_booking(call, db, int(call.data.split(":")[2]))
    if not b:
        return
    if not svc.can_change(b):
        await call.answer(texts.err_too_late(svc.cfg.cancel_until_h, svc.cfg.salon_phone), show_alert=True)
        return
    await call.answer()
    await state.update_data(replace=b["id"])  # the next confirmed slot replaces this booking atomically
    sid, mid = b["service_id"], b["master_id"]
    await edit(call, texts.step_day(await db.get_service(sid), await db.get_master(mid)),
               kb.days(sid, mid, await svc.open_days(sid, mid, b["id"]), svc.today()))


@router.callback_query(F.data.regexp(r"^rate:(\d+):([1-5])$"))
async def rate(call: CallbackQuery, db: Database) -> None:
    _, bid, r = call.data.split(":")
    if not await db.rate(int(bid), call.from_user.id, int(r)):
        await call.answer("Оценка уже есть, спасибо!")
        return
    await call.answer()
    await edit(call, texts.thanks(int(r)))
