from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

from bot.slots import WEEKDAYS_FULL, fmt_dt, fmt_time, format_schedule, human_date
from bot.ui import LINE, e, plural


def h(t: Any) -> str:
    return escape(str(t or ""), quote=False)


def rub(n: int) -> str:
    return f"{n:,} ₽".replace(",", " ")


def dur(m: int) -> str:
    return f"{m // 60} ч {m % 60} мин".replace(" 0 мин", "") if m >= 60 else f"{m} мин"


def stars(r: float | None) -> str:
    return f"{r:.1f} ⭐" if r else "—"


# ---- client ---------------------------------------------------------------------
def welcome(cfg: Any, name: str, upcoming: Any) -> str:
    nxt = ""
    if upcoming:
        nxt = (f"\n\n{e('🗓')} <b>Ближайшая запись:</b> {fmt_dt(upcoming['start_ts'], cfg.tz)}\n"
               f"{h(upcoming['service'])} · мастер {h(upcoming['master'])}")
    return (f"{e('💈')} <b>{h(cfg.salon_name)}</b>\n<i>онлайн-запись без звонков</i>\n{LINE}\n"
            f"Привет, <b>{h(name)}</b>! {e('👋')}\n\n"
            f"{e('✂️')} Выбери услугу, мастера и удобное время: это займёт 20 секунд.\n"
            f"{e('🔔')} Напомним о визите за день и за 2 часа."
            f"{nxt}")


def services(rows: list) -> str:
    lines = [f"{h(s['emoji'])} <b>{h(s['title'])}</b>\n     {rub(s['price'])} · {dur(s['duration'])}" for s in rows]
    return f"{e('✂️')} <b>Услуги и цены</b>\n{LINE}\n" + "\n".join(lines)


def contacts(cfg: Any) -> str:
    return (f"{e('💈')} <b>{h(cfg.salon_name)}</b>\n{LINE}\n"
            f"{e('📍')} {h(cfg.salon_address)}\n{e('📞')} {h(cfg.salon_phone)}\n\n"
            f"Записаться проще всего прямо здесь, в боте {e('👇')}")


STEP_SERVICE = f"{e('✂️')} <b>Запись</b> · шаг 1/4\n{LINE}\nВыбери услугу:"


def step_master(service: Any) -> str:
    return (f"{e('👤')} <b>Запись</b> · шаг 2/4\n{LINE}\n{h(service['emoji'])} {h(service['title'])} · "
            f"{rub(service['price'])} · {dur(service['duration'])}\n\nК какому мастеру?")


def step_day(service: Any, master: Any | None) -> str:
    who = h(master["name"]) if master else "любой свободный"
    return (f"{e('🗓')} <b>Запись</b> · шаг 3/4\n{LINE}\n{h(service['emoji'])} {h(service['title'])}\n"
            f"{e('👤')} Мастер: <b>{who}</b>\n\nВыбери день (цифра = свободных окон):")


def step_time(service: Any, master: Any | None, d: Any, today: Any, n: int) -> str:
    who = h(master["name"]) if master else "любой свободный"
    return (f"{e('🕐')} <b>Запись</b> · шаг 4/4\n{LINE}\n{h(service['emoji'])} {h(service['title'])}\n"
            f"{e('👤')} Мастер: <b>{who}</b>\n{e('🗓')} <b>{human_date(d, today).capitalize()}</b>\n\n"
            + (f"Свободно {plural(n, 'окно', 'окна', 'окон')}. Выбери время:" if n else
               f"{e('🙅')} На этот день всё занято, выбери другой."))


def confirm(service: Any, master: Any, ts: int, cfg: Any, reschedule: bool) -> str:
    head = "Перенос записи" if reschedule else "Проверь запись"
    end = ts + service["duration"] * 60
    return (f"{e('📝')} <b>{head}</b>\n{LINE}\n"
            f"{h(service['emoji'])} <b>{h(service['title'])}</b>\n"
            f"{e('👤')} Мастер: <b>{h(master['name'])}</b>\n"
            f"{e('🗓')} <b>{fmt_dt(ts, cfg.tz).capitalize()}</b> – {fmt_time(end, cfg.tz)}\n"
            f"{e('💰')} {rub(service['price'])}\n"
            f"{e('📍')} {h(cfg.salon_address)}")


ASK_PHONE = (f"{e('📞')} <b>Последний штрих</b>\n\nОставь номер, чтобы мастер мог связаться, если что-то изменится. "
             f"Нажми кнопку внизу {e('👇')}\n<i>Номер видят только мастер и администратор.</i>")
PHONE_FOREIGN = f"{e('⚠️')} Это не твой контакт. Нажми кнопку «Отправить мой номер»."
PHONE_SKIPPED = "Хорошо, без номера."


def booked(b: Any, cfg: Any) -> str:
    return (f"{e('✅')} <b>Ты записан!</b>\n{LINE}\n"
            f"{h(b['service_emoji'])} <b>{h(b['service'])}</b>\n"
            f"{e('👤')} Мастер: <b>{h(b['master'])}</b>\n"
            f"{e('🗓')} <b>{fmt_dt(b['start_ts'], cfg.tz).capitalize()}</b>\n"
            f"{e('💰')} {rub(b['price'])}\n{e('📍')} {h(cfg.salon_address)}\n\n"
            f"{e('🔔')} Напомним заранее. Перенести или отменить можно в «Моих записях».")


def my_bookings(rows: list, cfg: Any) -> str:
    if not rows:
        return f"{e('🗓')} <b>Мои записи</b>\n\n{e('📭')} Активных записей нет."
    lines = [f"<b>{i}.</b> {fmt_dt(b['start_ts'], cfg.tz).capitalize()}\n"
             f"    {h(b['service_emoji'])} {h(b['service'])} · {h(b['master'])} · {rub(b['price'])}"
             for i, b in enumerate(rows, 1)]
    return f"{e('🗓')} <b>Мои записи</b>\n{LINE}\n" + "\n".join(lines) + "\n\nНажми на запись, чтобы перенести или отменить."


def booking_card(b: Any, cfg: Any, can_change: bool) -> str:
    note = "" if can_change else (f"\n\n{e('⚠️')} До визита меньше {cfg.cancel_until_h} ч: перенести или отменить "
                                  f"можно только по телефону {h(cfg.salon_phone)}")
    return (f"{e('📝')} <b>Запись #{b['id']}</b>\n{LINE}\n{h(b['service_emoji'])} <b>{h(b['service'])}</b>\n"
            f"{e('👤')} Мастер: <b>{h(b['master'])}</b>\n{e('🗓')} <b>{fmt_dt(b['start_ts'], cfg.tz).capitalize()}</b>\n"
            f"{e('💰')} {rub(b['price'])}{note}")


CONFIRM_CANCEL = f"{e('⚠️')} Точно отменить запись?"
CANCELLED_OK = "Запись отменена"
ERR_SERVICE = "Эта услуга сейчас недоступна"
ERR_TAKEN = "Это время только что заняли, выбери другое"
ERR_LIMIT = "У тебя уже {n} активных записи, это максимум"
ERR_GONE = "Исходная запись уже изменена"
ERR_NOT_FOUND = "Запись не найдена"


def err_too_late(hours: int, phone: str) -> str:
    return f"До визита меньше {hours} ч: перенос или отмену делай по телефону {phone}"


def reminder(b: Any, cfg: Any) -> str:
    return (f"{e('🔔')} <b>Напоминание о записи</b>\n{LINE}\n"
            f"{h(b['service_emoji'])} {h(b['service'])} · мастер <b>{h(b['master'])}</b>\n"
            f"{e('🗓')} <b>{fmt_dt(b['start_ts'], cfg.tz).capitalize()}</b>\n{e('📍')} {h(cfg.salon_address)}\n\n"
            f"Ждём тебя! {e('💈')}")


def feedback(b: Any) -> str:
    return (f"{e('✨')} Спасибо, что пришёл! Как тебе <b>{h(b['service'])}</b> у мастера <b>{h(b['master'])}</b>?\n"
            f"Поставь оценку, это займёт секунду {e('👇')}")


def thanks(r: int) -> str:
    return f"{e('🙌')} Спасибо за оценку {'⭐' * r}! Будем рады видеть снова." if r >= 4 else \
        f"{e('🙌')} Спасибо за честную оценку. Мы обязательно разберёмся и станем лучше."


def client_cancelled_by_salon(b: Any, cfg: Any) -> str:
    return (f"{e('⚠️')} <b>Запись отменена салоном</b>\n{h(b['service'])} · {fmt_dt(b['start_ts'], cfg.tz)}\n\n"
            f"Извини за неудобства! Выбери другое время, или звони: {h(cfg.salon_phone)}")


# ---- master ----------------------------------------------------------------------
def _client(b: Any) -> str:
    name = h(b["client_name"] or "Клиент")
    link = f'<a href="tg://user?id={b["client_id"]}">{name}</a>'
    un = f" @{h(b['client_username'])}" if b["client_username"] else ""
    phone = f" · <code>{h(b['client_phone'])}</code>" if b["client_phone"] else ""
    return f"{link}{un}{phone}"


def master_new(b: Any, tz: Any, rescheduled: bool = False) -> str:
    head = "Перенос записи" if rescheduled else "Новая запись"
    return (f"{e('🔔')} <b>{head}</b> · мастер {h(b['master'])}\n{LINE}\n"
            f"{e('🗓')} <b>{fmt_dt(b['start_ts'], tz).capitalize()}</b>\n"
            f"{h(b['service_emoji'])} {h(b['service'])} · {rub(b['price'])}\n{e('👤')} {_client(b)}")


def master_cancelled(b: Any, tz: Any) -> str:
    return (f"{e('❌')} <b>Клиент отменил запись</b> · мастер {h(b['master'])}\n"
            f"{fmt_dt(b['start_ts'], tz).capitalize()} · {h(b['service'])}\n{e('👤')} {_client(b)}")


def master_linked(name: str) -> str:
    return (f"{e('✅')} Готово! Ты подключён как мастер <b>{h(name)}</b>.\n"
            f"Новые записи и отмены будут приходить сюда. Панель мастера: /master")
MASTER_BAD_LINK = f"{e('❌')} Ссылка недействительна или уже использована. Попроси у администратора новую."
NOT_MASTER = f"{e('🙅')} Ты не подключён как мастер."


def schedule_day(title: str, rows: list, tz: Any) -> str:
    if not rows:
        return f"{e('🗓')} <b>{h(title)}</b>\n\n{e('☕')} Записей нет."
    status = {"active": "", "done": " ✅", "no_show": " 🙅"}
    lines = [f"<b>{fmt_time(b['start_ts'], tz)}–{fmt_time(b['end_ts'], tz)}</b>{status.get(b['status'], '')}  "
             f"{h(b['service_emoji'])} {h(b['service'])}\n     {_client(b)}" for b in rows]
    total = sum(b["price"] for b in rows if b["status"] != "no_show")
    return (f"{e('🗓')} <b>{h(title)}</b> · {plural(len(rows), 'запись', 'записи', 'записей')}\n{LINE}\n"
            + "\n".join(lines) + f"\n{LINE}\n{e('💰')} {rub(total)}")


def master_panel(m: Any) -> str:
    return f"{e('✂️')} <b>Панель мастера · {h(m['name'])}</b>\n{LINE}\nРасписание, выходные и записи {e('👇')}"


def days_off(m: Any) -> str:
    return (f"{e('☕')} <b>Выходные · {h(m['name'])}</b>\n{LINE}\nНажми на день, чтобы сделать его выходным "
            f"(🚫) или вернуть рабочим.\n<i>Существующие записи не отменяются: перенеси их сам.</i>")


def booking_staff(b: Any, tz: Any) -> str:
    st = {"active": "активна", "done": "состоялась", "no_show": "клиент не пришёл", "cancelled": "отменена"}
    return (f"{e('📝')} <b>Запись #{b['id']}</b> · {st.get(b['status'], b['status'])}\n{LINE}\n"
            f"{e('🗓')} {fmt_dt(b['start_ts'], tz).capitalize()}\n{h(b['service_emoji'])} {h(b['service'])} · "
            f"{rub(b['price'])}\n{e('✂️')} {h(b['master'])}\n{e('👤')} {_client(b)}")


# ---- admin -----------------------------------------------------------------------
ADMIN = f"{e('⚙️')} <b>Администратор</b>\n{LINE}\nУправление салоном {e('👇')}"


def admin_services(rows: list) -> str:
    lines = [f"{'🟢' if s['active'] else '⚪️'} {h(s['emoji'])} {h(s['title'])} · {rub(s['price'])} · {dur(s['duration'])}"
             for s in rows]
    return f"{e('✂️')} <b>Услуги</b>\n{LINE}\n" + ("\n".join(lines) or "Пока нет.") + "\n\nНажми, чтобы изменить."


def admin_service(s: Any) -> str:
    return (f"{h(s['emoji'])} <b>{h(s['title'])}</b>\n{LINE}\n{e('💰')} {rub(s['price'])}\n"
            f"{e('⏳')} {dur(s['duration'])}\nСтатус: {'🟢 доступна' if s['active'] else '⚪️ скрыта'}")


ASK_SERVICE = (f"{e('✂️')} <b>Новая услуга</b>\n\nФормат: <b>эмодзи Название; цена; минуты</b>\n"
               f"<code>✂️ Мужская стрижка; 1500; 60</code>\n<i>/cancel — отмена</i>")
ASK_SERVICE_EDIT = f"{e('💰')} Новые цена и длительность: <code>1700 60</code>"
BAD_SERVICE = f"{e('❌')} Формат: <code>✂️ Мужская стрижка; 1500; 60</code> (длительность 10–600 мин)"


def admin_masters(rows: list) -> str:
    lines = [f"{'🟢' if m['active'] else '⚪️'} {h(m['name'])} · {'Telegram подключён' if m['user_id'] else 'без Telegram'}"
             for m in rows]
    return f"{e('👥')} <b>Мастера</b>\n{LINE}\n" + ("\n".join(lines) or "Пока нет.")


def admin_master(m: Any, link: str, services_on: int, total: int, schedule: dict) -> str:
    tg = "подключён ✅" if m["user_id"] else "не подключён"
    return (f"{e('👤')} <b>{h(m['name'])}</b>\n{LINE}\n{h(m['bio'])}\n\n"
            f"Telegram: <b>{tg}</b>\nУслуг: <b>{services_on}/{total}</b>\n\n"
            f"{e('🗓')} <b>График</b>\n<code>{h(format_schedule(schedule))}</code>\n\n"
            f"{e('🔗')} Ссылка для подключения мастера (одноразовая):\n<code>{h(link)}</code>")


ASK_MASTER = (f"{e('👤')} <b>Новый мастер</b>\n\nОтправь имя и короткое описание через точку с запятой:\n"
              f"<code>Алексей; Барбер, 7 лет опыта, фейды и борода</code>\n<i>/cancel — отмена</i>")
ASK_SCHEDULE = (f"{e('🗓')} <b>График работы</b>\n\nПример:\n<code>пн-пт 10:00-14:00 15:00-20:00; сб 11-18</code>\n"
                f"Несколько интервалов = перерыв между ними. Не указанные дни считаются выходными.\n<i>/cancel — отмена</i>")
BAD_SCHEDULE = f"{e('❌')} Не понял график. Пример: <code>пн-пт 10-20; сб 11-18</code>"


def admin_day(d: Any, today: Any, rows: list, tz: Any) -> str:
    return schedule_day(f"Все записи · {human_date(d, today)}", rows, tz)


def admin_stats(st: dict, days: int) -> str:
    by = st["by"]
    n = lambda k: by.get(k, (0, 0))[0]  # noqa: E731
    revenue = by.get("done", (0, 0))[1]
    expected = by.get("active", (0, 0))[1]
    total = sum(v[0] for v in by.values())
    masters = "\n".join(f"• {h(m['name'])}: {m['n']} зап. · {stars(m['rating'])}" for m in st["masters"]) or "—"
    return (f"{e('📈')} <b>Статистика за {days} дней</b>\n{LINE}\n"
            f"{e('📝')} Создано записей: <b>{total}</b>\n"
            f"{e('✅')} Состоялось: <b>{n('done')}</b> · {e('🗓')} Предстоит: <b>{n('active')}</b>\n"
            f"{e('❌')} Отмен: <b>{n('cancelled')}</b> · {e('🙅')} Не пришли: <b>{n('no_show')}</b>\n"
            f"{e('💰')} Выручка: <b>{rub(revenue)}</b> · ожидается: <b>{rub(expected)}</b>\n"
            f"{e('👥')} Клиентов в базе: <b>{st['clients']}</b>\n\n{e('✂️')} <b>Мастера</b>\n{masters}")


SAVED = f"{e('✅')} Сохранено"
CANCELLED_INPUT = f"{e('❌')} Отменено"


def weekday_full(d: datetime) -> str:
    return WEEKDAYS_FULL[d.weekday()]
