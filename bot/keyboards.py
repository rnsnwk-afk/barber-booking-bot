from __future__ import annotations

from datetime import date, datetime

from aiogram.types import InlineKeyboardMarkup as Kb
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove

from bot.slots import WEEKDAYS, fmt_time
from bot.ui import DANGER, PRIMARY, SUCCESS, btn, markup

NOOP = "noop"


def ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def main(is_master: bool, is_admin: bool) -> Kb:
    rows = [[btn("Записаться", "✂️", style=SUCCESS, callback_data="book")],
            [btn("Мои записи", "🗓", style=PRIMARY, callback_data="my"),
             btn("Услуги и цены", "💰", callback_data="prices")],
            [btn("Контакты", "📍", callback_data="contacts")]]
    staff = []
    if is_master:
        staff.append(btn("Панель мастера", "✂️", callback_data="ms"))
    if is_admin:
        staff.append(btn("Администратор", "⚙️", callback_data="ad"))
    if staff:
        rows.append(staff)
    return markup(*rows)


def markup_book() -> Kb:
    return markup([btn("Записаться", "✂️", style=SUCCESS, callback_data="book")],
                  [btn("Меню", "⬅️", callback_data="menu")])


def back_menu() -> Kb:
    return markup([btn("Меню", "⬅️", callback_data="menu")])


def services(rows) -> Kb:
    out = [[btn(f"{s['title']} · {s['price']} ₽", s["emoji"], callback_data=f"b:s:{s['id']}")] for s in rows]
    out.append([btn("Меню", "⬅️", callback_data="menu")])
    return markup(*out)


def masters(sid: int, rows) -> Kb:
    out = [[btn("Любой свободный мастер", "⚡", style=PRIMARY, callback_data=f"b:m:{sid}:0")]]
    out += [[btn(m["name"], "👤", callback_data=f"b:m:{sid}:{m['id']}")] for m in rows]
    out.append([btn("Назад", "⬅️", callback_data="book")])
    return markup(*out)


def days(sid: int, mid: int, open_days: list[tuple[date, int]], today: date) -> Kb:
    btns = []
    for d, n in open_days:
        label = "Сегодня" if d == today else f"{WEEKDAYS[d.weekday()].capitalize()} {d.day:02d}.{d.month:02d}"
        if n:
            btns.append(btn(f"{label} · {n}", None, callback_data=f"b:d:{sid}:{mid}:{ymd(d)}"))
        else:
            btns.append(btn(f"{label} ✕", None, callback_data=NOOP))
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([btn("Назад", "⬅️", callback_data=f"b:s:{sid}")])
    return markup(*rows)


def times(sid: int, mid: int, slots: dict[int, int], tz, d: date) -> Kb:
    btns = [btn(fmt_time(ts, tz), None, callback_data=f"b:t:{sid}:{mid}:{ts}") for ts in slots]
    rows = [btns[i:i + 4] for i in range(0, len(btns), 4)]
    rows.append([btn("Другой день", "🗓", callback_data=f"b:m:{sid}:{mid}")])
    return markup(*rows)


def confirm(sid: int, mid: int, ts: int, any_master: int) -> Kb:
    return markup([btn("Подтвердить запись", "✅", style=SUCCESS, callback_data=f"b:ok:{sid}:{mid}:{ts}:{any_master}")],
                  [btn("Другое время", "🕐", callback_data=f"b:m:{sid}:{0 if any_master else mid}"),
                   btn("Отмена", "❌", style=DANGER, callback_data="menu")])


def ask_phone() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📞 Отправить мой номер", request_contact=True)],
                                         [KeyboardButton(text="Пропустить")]],
                               resize_keyboard=True, one_time_keyboard=True)


def remove() -> ReplyKeyboardRemove:
    return ReplyKeyboardRemove()


def after_booking() -> Kb:
    return markup([btn("Мои записи", "🗓", callback_data="my"), btn("Меню", "⬅️", callback_data="menu")])


def my(rows, tz) -> Kb:
    out = [[btn(f"{datetime.fromtimestamp(b['start_ts'], tz):%d.%m %H:%M} · {b['service']}", b["service_emoji"],
                callback_data=f"bk:{b['id']}")] for b in rows]
    out.append([btn("Новая запись", "✂️", style=SUCCESS, callback_data="book")])
    out.append([btn("Меню", "⬅️", callback_data="menu")])
    return markup(*out)


def booking(bid: int, can_change: bool) -> Kb:
    rows = []
    if can_change:
        rows.append([btn("Перенести", "🔁", style=PRIMARY, callback_data=f"bk:mv:{bid}"),
                     btn("Отменить", "❌", style=DANGER, callback_data=f"bk:x:{bid}")])
    rows.append([btn("Мои записи", "⬅️", callback_data="my")])
    return markup(*rows)


def confirm_cancel(bid: int) -> Kb:
    return markup([btn("Да, отменить", "❌", style=DANGER, callback_data=f"bk:xx:{bid}"),
                   btn("Нет", "⬅️", callback_data=f"bk:{bid}")])


def reminder(bid: int, can_change: bool) -> Kb:
    rows = [[btn("Приду!", "✅", style=SUCCESS, callback_data=f"bk:yes:{bid}")]]
    if can_change:
        rows[0].append(btn("Перенести / отменить", "🔁", callback_data=f"bk:{bid}"))
    return markup(*rows)


def rating(bid: int) -> Kb:
    return markup([btn("⭐" * i, None, callback_data=f"rate:{bid}:{i}") for i in range(1, 4)],
                  [btn("⭐" * i, None, callback_data=f"rate:{bid}:{i}") for i in range(4, 6)])


def rebook() -> Kb:
    return markup([btn("Записаться снова", "✂️", style=SUCCESS, callback_data="book")])


# ---- master --------------------------------------------------------------------------
def master_panel() -> Kb:
    return markup([btn("Сегодня", "🗓", style=PRIMARY, callback_data="ms:day:0"),
                   btn("Завтра", "🗓", callback_data="ms:day:1")],
                  [btn("Неделя", "📊", callback_data="ms:week"), btn("Выходные", "☕", callback_data="ms:off")],
                  [btn("Меню", "⬅️", callback_data="menu")])


def staff_day(rows, back: str, tz) -> Kb:
    out = [[btn(f"{fmt_time(b['start_ts'], tz)} · {b['client_name'] or 'клиент'}", None,
                callback_data=f"sb:{b['id']}")] for b in rows]
    out.append([btn("Назад", "⬅️", callback_data=back)])
    return markup(*out)


def staff_booking(b, back: str) -> Kb:
    rows = []
    if b["status"] == "active":
        rows.append([btn("Состоялась", "✅", style=SUCCESS, callback_data=f"sb:done:{b['id']}"),
                     btn("Не пришёл", "🙅", callback_data=f"sb:noshow:{b['id']}")])
        rows.append([btn("Отменить запись", "❌", style=DANGER, callback_data=f"sb:cancel:{b['id']}")])
    rows.append([btn("Назад", "⬅️", callback_data=back)])
    return markup(*rows)


def staff_confirm_cancel(bid: int) -> Kb:
    return markup([btn("Да, отменить и уведомить клиента", "❌", style=DANGER, callback_data=f"sb:cancelok:{bid}")],
                  [btn("Нет", "⬅️", callback_data=f"sb:{bid}")])


def days_off(open_days: list[date], off: set[str], prefix: str, back: str) -> Kb:
    btns = [btn(f"{'🚫 ' if d.isoformat() in off else ''}{WEEKDAYS[d.weekday()].capitalize()} {d.day:02d}.{d.month:02d}",
                None, callback_data=f"{prefix}:{ymd(d)}") for d in open_days]
    rows = [btns[i:i + 3] for i in range(0, len(btns), 3)]
    rows.append([btn("Назад", "⬅️", callback_data=back)])
    return markup(*rows)


# ---- admin -------------------------------------------------------------------------
def admin() -> Kb:
    return markup([btn("Записи по дням", "🗓", style=PRIMARY, callback_data="ad:day:0")],
                  [btn("Услуги", "✂️", callback_data="ad:svc"), btn("Мастера", "👥", callback_data="ad:ms")],
                  [btn("Статистика", "📈", style=SUCCESS, callback_data="ad:stats")],
                  [btn("Меню", "⬅️", callback_data="menu")])


def back_admin() -> Kb:
    return markup([btn("Администратор", "⬅️", callback_data="ad")])


def admin_day(offset: int, rows, tz) -> Kb:
    out = [[btn(f"{fmt_time(b['start_ts'], tz)} · {b['master']} · {b['client_name'] or 'клиент'}", None,
                callback_data=f"sb:{b['id']}")] for b in rows]
    out.append([btn("◀", None, callback_data=f"ad:day:{offset - 1}"), btn("Сегодня", None, callback_data="ad:day:0"),
                btn("▶", None, callback_data=f"ad:day:{offset + 1}")])
    out.append([btn("Администратор", "⬅️", callback_data="ad")])
    return markup(*out)


def admin_services(rows) -> Kb:
    out = [[btn(f"{'🟢' if s['active'] else '⚪️'} {s['title']}", None, callback_data=f"ad:svc:{s['id']}")] for s in rows]
    out.append([btn("Новая услуга", "➕", style=SUCCESS, callback_data="ad:svcnew")])
    out.append([btn("Администратор", "⬅️", callback_data="ad")])
    return markup(*out)


def admin_service(s) -> Kb:
    return markup([btn("Цена и время", "💰", callback_data=f"ad:svcedit:{s['id']}"),
                   btn("Скрыть" if s["active"] else "Показать", "🚫" if s["active"] else "✅",
                       callback_data=f"ad:svctoggle:{s['id']}")],
                  [btn("Услуги", "⬅️", callback_data="ad:svc")])


def admin_masters(rows) -> Kb:
    out = [[btn(f"{'🟢' if m['active'] else '⚪️'} {m['name']}", "👤", callback_data=f"ad:ms:{m['id']}")] for m in rows]
    out.append([btn("Новый мастер", "➕", style=SUCCESS, callback_data="ad:msnew")])
    out.append([btn("Администратор", "⬅️", callback_data="ad")])
    return markup(*out)


def admin_master(m) -> Kb:
    mid = m["id"]
    return markup([btn("График", "🗓", callback_data=f"ad:mssched:{mid}"),
                   btn("Услуги мастера", "✂️", callback_data=f"ad:mssvc:{mid}")],
                  [btn("Выходные", "☕", callback_data=f"ad:msoff:{mid}"),
                   btn("Уволить" if m["active"] else "Вернуть", "🚫" if m["active"] else "✅",
                       style=DANGER if m["active"] else SUCCESS, callback_data=f"ad:mstoggle:{mid}")],
                  [btn("Мастера", "⬅️", callback_data="ad:ms")])


def master_services(mid: int, services, on: set[int]) -> Kb:
    out = [[btn(f"{'✅' if s['id'] in on else '▫️'} {s['title']}", None, callback_data=f"ad:mssvct:{mid}:{s['id']}")]
           for s in services]
    out.append([btn("К мастеру", "⬅️", callback_data=f"ad:ms:{mid}")])
    return markup(*out)


def cancel_input() -> Kb:
    return markup([btn("Отмена", "❌", callback_data="menu")])
