"""Live end-to-end test: client = second test account, admin + master = owner account.

    ./run_e2e.sh
"""
from __future__ import annotations

import asyncio
import os
import re

from telethon import TelegramClient, functions, types

BOT = os.environ["BOT_USERNAME"]
STEP = float(os.getenv("STEP", "2.5"))


def ok(cond: bool, what: str) -> None:
    if not cond:
        raise AssertionError(what)
    print(f"  ✓ {what}")


class U:
    def __init__(self, c: TelegramClient) -> None:
        self.c = c

    async def last(self, n: int = 1):
        msgs = await self.c.get_messages(BOT, limit=n)
        return msgs if n > 1 else msgs[0]

    async def send(self, text: str):
        await self.c.send_message(BOT, text)
        await asyncio.sleep(STEP)
        return await self.last()

    @staticmethod
    def buttons(m):
        return [b for row in (m.buttons or []) for b in row]

    def find(self, m, data: str | None = None, text: str | None = None, regex: str | None = None):
        for b in self.buttons(m):
            d = (b.data or b"").decode()
            if (data and (d == data[:-1] if data.endswith("$") else d.startswith(data))) or \
                    (text and text in b.text) or (regex and re.search(regex, d)):
                return b
        raise AssertionError(f"no button {data or text or regex}: {[(b.text, b.data) for b in self.buttons(m)]}")

    async def click(self, m, data: str | None = None, text: str | None = None, regex: str | None = None):
        r = await self.find(m, data, text, regex).click()
        await asyncio.sleep(STEP)
        return r

    async def tap(self, data: str | None = None, text: str | None = None, regex: str | None = None):
        """Click on the latest bot message and return the (edited) latest message."""
        await self.click(await self.last(), data, text, regex)
        return await self.last()


async def book_flow(client: U, service_text: str, master_text: str, skip_days: int = 0):
    """Walk the 4 booking steps; returns (time label, confirm-screen message)."""
    m = await client.send("/start")
    ok("онлайн-запись" in m.raw_text, "главное меню клиента")
    m = await client.tap("book")
    m = await client.tap(text=service_text)
    ok("шаг 2/4" in m.raw_text, f"услуга «{service_text}» → выбор мастера")
    m = await client.tap(text=master_text)
    ok("шаг 3/4" in m.raw_text, f"мастер «{master_text}» → выбор дня")
    open_days = [b for b in client.buttons(m) if (b.data or b"").startswith(b"b:d:")]
    ok(len(open_days) >= 3, f"есть свободные дни: {len(open_days)}")
    day_btn = open_days[1 + skip_days]  # not today: avoid the lead-time edge
    await day_btn.click()
    await asyncio.sleep(STEP)
    m = await client.last()
    ok("шаг 4/4" in m.raw_text, f"день {day_btn.text} → время")
    slot = [b for b in client.buttons(m) if (b.data or b"").startswith(b"b:t:")][0]
    label = slot.text
    await slot.click()
    await asyncio.sleep(STEP)
    return label, day_btn, await client.last()


async def main() -> None:
    admin_c = TelegramClient(os.environ["ADMIN_SESSION"], int(os.environ["API_ID"]), os.environ["API_HASH"])
    client_c = TelegramClient(os.environ["CLIENT_SESSION"], int(os.environ["CLIENT_API_ID"]),
                              os.environ["CLIENT_API_HASH"])
    await admin_c.connect()
    await client_c.connect()
    admin, client = U(admin_c), U(client_c)
    try:
        print("0. Админ подключает себя мастером «Алексей»")
        m = await admin.send("/admin")
        ok("Администратор" in m.raw_text, "панель администратора")
        m = await admin.tap("ad:ms$")
        m = await admin.tap(text="Алексей")
        link = re.search(r"https://t\.me/\S+\?start=(m_[\w-]+)", m.raw_text)
        ok(link is not None, "в карточке мастера есть ссылка-приглашение")
        m = await admin.send(f"/start {link[1]}")
        ok("подключён как мастер" in m.raw_text, "мастер подключён по ссылке")
        m = await admin.send(f"/start {link[1]}")
        ok("недействительна" in m.raw_text, "ссылка одноразовая")
        # cancel leftovers of previous runs so the active-bookings limit doesn't interfere
        for _ in range(5):
            await client.send("/start")
            m = await client.tap("my")
            mine = [b for b in client.buttons(m) if re.match(rb"^bk:\d+$", b.data or b"")]
            if not mine:
                break
            await mine[0].click()
            await asyncio.sleep(STEP)
            await client.tap("bk:x:")
            await client.tap("bk:xx:")

        print("1. Клиент записывается")
        label, day_btn, m = await book_flow(client, "Мужская стрижка", "Алексей")
        ok("Проверь запись" in m.raw_text and "Алексей" in m.raw_text and label in m.raw_text,
           f"экран подтверждения: {label}")
        await client.click(m, "b:ok:")
        ask, m = await client.last(2)
        ok("Ты записан" in m.raw_text, "запись создана")
        ok("номер" in ask.raw_text, "бот просит номер телефона (кнопкой)")
        me = await client_c.get_me()
        await client_c.send_file(BOT, types.InputMediaContact(
            phone_number=me.phone or "", first_name=me.first_name or "", last_name="", vcard=""))
        await asyncio.sleep(STEP)
        ok("Сохранено" in (await client.last()).raw_text, "свой контакт принят")
        m = await client.send("/start")  # the master's notification now shows the phone for new bookings

        print("2. Уведомление мастеру и защита от двойной записи")
        notes = await admin.last(4)
        new = next((x for x in notes if "Новая запись" in x.raw_text), None)
        ok(new is not None and label in new.raw_text, "мастеру пришла новая запись")
        m = await client.send("/start")
        await client.tap("book")
        await client.tap(text="Мужская стрижка")
        m = await client.tap(text="Алексей")
        await client.click(m, (day_btn.data or b"").decode() + "$")
        m = await client.last()
        times_now = [b.text for b in client.buttons(m) if (b.data or b"").startswith(b"b:t:")]
        ok(label not in times_now, f"занятое время {label} больше не предлагается")

        print("3. Админ видит запись в расписании")
        m = await admin.send("/admin")
        m = await admin.tap("ad:day:0")
        for _ in range(14):
            if label in m.raw_text and "Мужская стрижка" in m.raw_text:
                break
            m = await admin.tap(text="▶")
        ok(label in m.raw_text and "Мужская стрижка" in m.raw_text, "запись в «Записях по дням»")

        print("4. Перенос")
        m = await client.send("/start")
        m = await client.tap("my")
        bk = [b for b in client.buttons(m) if re.match(rb"^bk:\d+$", b.data or b"")][0]
        bid = int(bk.data.decode().split(":")[1])
        await bk.click()
        await asyncio.sleep(STEP)
        m = await client.tap("bk:mv:")
        ok("шаг 3/4" in m.raw_text, "перенос → выбор дня")
        days = [b for b in client.buttons(m) if (b.data or b"").startswith(b"b:d:")]
        await days[2].click()
        await asyncio.sleep(STEP)
        m = await client.last()
        new_slot = [b for b in client.buttons(m) if (b.data or b"").startswith(b"b:t:")][-1]
        new_label = new_slot.text
        await new_slot.click()
        await asyncio.sleep(STEP)
        m = await client.last()
        ok("Перенос записи" in m.raw_text, "экран подтверждения переноса")
        m = await client.tap("b:ok:")
        ok("Ты записан" in m.raw_text and new_label in m.raw_text, f"перенесено на {new_label}")
        m = await client.tap("my")
        mine = [b for b in client.buttons(m) if re.match(rb"^bk:\d+$", b.data or b"")]
        ok(len(mine) == 1 and int(mine[0].data.decode().split(":")[1]) != bid, "старая запись заменена новой")
        notes = await admin.last(3)
        ok(any("Перенос записи" in x.raw_text for x in notes), "мастер получил уведомление о переносе")

        print("5. Отмена клиентом")
        await mine[0].click()
        await asyncio.sleep(STEP)
        await client.tap("bk:x:")
        m = await client.tap("bk:xx:")
        ok("Активных записей нет" in m.raw_text, "запись отменена")
        notes = await admin.last(3)
        ok(any("Клиент отменил" in x.raw_text for x in notes), "мастер получил уведомление об отмене")

        print("6. Отмена мастером (клиент уведомлён)")
        label2, _, m = await book_flow(client, "Оформление бороды", "Любой")
        m = await client.tap("b:ok:")
        ok("Ты записан" in m.raw_text, f"запись к любому мастеру на {label2}")
        master_name = "Алексей" if "Алексей" in m.raw_text else "Марина"
        m = await admin.send("/admin")
        m = await admin.tap("ad:day:0")
        for _ in range(14):
            if label2 in m.raw_text and "Оформление бороды" in m.raw_text:
                break
            m = await admin.tap(text="▶")
        await admin.click(m, text=f"{label2} · {master_name}")
        m = await admin.last()
        ok("Запись #" in m.raw_text and "активна" in m.raw_text, "карточка записи у администратора")
        await admin.click(m, "sb:cancel:")
        m = await admin.tap("sb:cancelok:")
        ok("отменена" in m.raw_text, "запись отменена салоном")
        note = await client.last()
        ok("отменена салоном" in note.raw_text, "клиенту пришло уведомление с кнопкой записаться снова")

        print("7. Выходной мастера")
        m = await admin.send("/master")
        ok("Панель мастера" in m.raw_text, "панель мастера")
        m = await admin.tap("ms:off")
        target = [b for b in admin.buttons(m) if (b.data or b"").startswith(b"ms:off:")][1]
        await target.click()
        await asyncio.sleep(STEP)
        m = await client.send("/start")
        await client.tap("book")
        await client.tap(text="Мужская стрижка")
        m = await client.tap(text="Алексей")
        ymd = target.data.decode().split(":")[2]
        blocked = [b for b in client.buttons(m) if b.data == b"noop" and f"{ymd[6:8]}.{ymd[4:6]}" in b.text]
        ok(blocked, f"выходной {ymd[6:8]}.{ymd[4:6]} закрыт для записи")
        m = await admin.send("/master")
        m = await admin.tap("ms:off")
        await admin.click(m, f"ms:off:{ymd}$")  # back to working day

        print("8. Статистика")
        m = await admin.send("/admin")
        m = await admin.tap("ad:stats")
        ok("Создано записей" in m.raw_text and "Отмен" in m.raw_text, "статистика")
        print("\nE2E OK")
    finally:
        await admin_c.disconnect()
        await client_c.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
