<p align="center">
  <a id="top"></a>
  <picture>
    <source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/readme/compact-light.svg">
    <source media="(max-width: 576px)" srcset="docs/readme/compact.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/cover-light.svg">
    <img src="docs/readme/cover.svg" alt="Barber Book — Запись в барбершоп" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://t.me/BarberBookDemo7807bot"><img src="docs/readme/demo-rose.svg" alt="Демо" width="105"></a> &nbsp;
  <a href="#start"><img src="docs/readme/start.svg" alt="Запуск" width="112"></a> &nbsp;
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/"><img src="docs/showcase/site.svg" alt="Обзор" width="115"></a>
</p>

<p align="center"><strong>Онлайн-запись в барбершоп или салон: услуги, мастера, свободные слоты, напоминания.</strong></p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/actions/workflows/tests.yml"><img src="https://github.com/rnsnwk-afk/barber-booking-bot/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram&logoColor=white" alt="aiogram 3">
  <img src="https://img.shields.io/badge/Telegram_Stars-F5B700?logo=telegram&logoColor=white" alt="Telegram Stars">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-View_and_Reference-lightgrey" alt="View and Reference License"></a>
</p>

<p align="center">
  <a href="#stats">Статистика</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/discussions">Обсуждения</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/releases">Релизы</a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/#flow"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/demo-light.svg"><img src="docs/showcase/demo.svg" alt="Выбрать мастера → Найти время → Записаться" width="100%"></picture></a>
</p>

<p align="center"><b>Попробовать:</b> <a href="https://t.me/BarberBookDemo7807bot">@BarberBookDemo7807bot</a>. Нажми «Записаться» и пройди запись к мастеру: салон тестовый.</p>

## <a><img src="docs/readme/pole.svg" width="35" alt="" align="absmiddle"></a>Как выглядит

<p align="center"><img src="docs/chat.png" width="380" alt="чат с ботом"></p>

## <a><img src="docs/readme/pole.svg" width="35" alt="" align="absmiddle"></a>Описание

Бот записи для барбершопа или салона на **aiogram 3**. Клиент выбирает услугу, мастера, день и время в четыре шага. Мастера получают записи себе в личку, администратор управляет услугами, графиками и расписанием. Бот сам напоминает о визите и собирает оценки.

## <a><img src="docs/readme/star.svg" width="35" alt="" align="absmiddle"></a>Возможности

**Клиенту**
- Запись в 4 шага: услуга → мастер (или «любой свободный») → день → время. В календаре видно, сколько свободных окон осталось на каждый день
- Подтверждение записи, затем запрос номера кнопкой «Отправить мой номер». Бот принимает только собственный контакт клиента
- «Мои записи»: перенос и отмена не позже чем за `CANCEL_UNTIL_H` часов до визита
- Напоминания за 24 ч и за 2 ч (настраивается) с кнопками «Приду!» и «Перенести / отменить»
- Через час после визита бот просит поставить оценку от 1 до 5 звёзд
- Если запись отменил салон, клиенту приходит уведомление с кнопкой «Записаться снова»

**Мастеру** (`/master`)
- Подключение по одноразовой ссылке от администратора
- Уведомления о новых записях, переносах и отменах с контактом клиента
- Расписание на сегодня, завтра и неделю, выручка за день
- Отметки «Состоялась» и «Не пришёл», отмена записи с уведомлением клиента
- Выходные отмечаются в календаре

**Администратору** (`/admin`)
- Записи по дням всех мастеров, с листанием по датам
- Услуги: создание, цена, длительность, скрытие
- Мастера: график человеческим текстом (`пн-пт 10:00-14:00 15:00-20:00; сб 11-18`, перерыв задаётся двумя интервалами), набор услуг мастера, выходные, увольнение
- Статистика за 30 дней: записи, состоялось, отмены, неявки, выручка и ожидаемая выручка, рейтинг мастеров

## <a><img src="docs/readme/shield.svg" width="35" alt="" align="absmiddle"></a>Надёжность

| Ситуация | Что делает бот |
|---|---|
| Два клиента нажали одно время одновременно | Запись создаётся в транзакции `BEGIN IMMEDIATE` с проверкой пересечений. Тест на 10 параллельных клиентов: запись получает ровно один |
| «Любой мастер» и первый оказался занят | Бот пробует следующего свободного мастера на это же время |
| Время заняли, пока клиент думал | Слот перепроверяется при выборе и при подтверждении, клиент видит понятное сообщение |
| Перенос | Старая запись отменяется, новая создаётся атомарно. Сдвиг на 30 минут, пересекающийся с собственной старой записью, разрешён |
| Услуга не влезает до перерыва или конца смены | Такое время не предлагается: слот должен целиком помещаться в рабочий интервал |
| Бот был выключен, когда наступило время напоминаний | Отправится только ближайшее напоминание, без пачки устаревших |
| Записались за 5 часов до визита | Напоминание «за 24 часа» не придёт, только «за 2 часа» |
| Спам записями | Не больше `MAX_ACTIVE` активных записей на клиента |
| Чужая запись | Клиент видит и меняет только свои записи, мастер только свои, админ все |
| Ссылка мастера утекла | Ссылка одноразовая: после подключения токен меняется |

<a id="start"></a>

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Запуск

```bash
pip install -r requirements.txt
cp .env.example .env    # BOT_TOKEN, ADMIN_IDS, данные салона
python -m bot.seed      # демо: 5 услуг, 2 мастера с графиками
python -m bot.main
```

## <a><img src="docs/readme/check.svg" width="35" alt="" align="absmiddle"></a>Тесты

```bash
python -m unittest -v tests.test_booking   # 17 офлайн-тестов: слоты, графики, гонки, напоминания, оценки
./run_e2e.sh                               # живой сценарий: клиент + мастер/админ, два аккаунта Telegram
```

E2E проходит весь путь: подключение мастера по ссылке (и что повторно она не сработает), запись в 4 шага, номер телефона кнопкой, уведомление мастеру, исчезновение занятого времени, расписание у админа, перенос, отмена клиентом, запись к «любому мастеру» и отмена её салоном с уведомлением клиента, выходной мастера, статистика.

## <a><img src="docs/readme/folder.svg" width="35" alt="" align="absmiddle"></a>Структура

```
bot/
  slots.py             чистая логика: свободные окна, разбор и вывод графика, даты по-русски
  services/booking.py  запись, перенос, отмена, уведомления, напоминания и отзывы
  db.py                SQLite: услуги, мастера, графики, выходные, клиенты, записи
  handlers/client.py   клиент: запись, мои записи, оценки
  handlers/staff.py    панели мастера и администратора
  texts.py, keyboards.py, ui.py  HTML-тексты, кнопки, премиум-эмодзи
  seed.py              демо-салон
```

---

<p align="center">
  <a href="https://t.me/cunemu"><img src="docs/readme/dm-rose.svg" alt="Написать в Telegram" width="222"></a>
</p>

<p align="center">
  <img src="docs/showcase/line.svg" alt="" width="100%">
</p>

<a id="stats"></a>

<details>
<summary><strong>Статистика проекта · языки, коммиты и календарь</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/barber-booking-bot?style=flat&amp;label=%D0%B7%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&amp;labelColor=202E3D&amp;color=ff93af" alt="Звёзды GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/barber-booking-bot?style=flat&amp;label=%D1%84%D0%BE%D1%80%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=ff93af" alt="Форки GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/commits/main/"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/barber-booking-bot/main?style=flat&amp;label=%D0%BA%D0%BE%D0%BC%D0%BC%D0%B8%D1%82&amp;labelColor=202E3D&amp;color=ff93af" alt="Последнее изменение в main"></a>
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/tree/main"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/barber-booking-bot?style=flat&amp;label=%D1%80%D0%B0%D0%B7%D0%BC%D0%B5%D1%80&amp;labelColor=202E3D&amp;color=ff93af" alt="Размер репозитория"></a>
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/releases"><img src="https://img.shields.io/github/downloads/rnsnwk-afk/barber-booking-bot/total?style=flat&amp;label=%D0%B7%D0%B0%D0%B3%D1%80%D1%83%D0%B7%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=ff93af" alt="Загрузки вложений релизов"></a>
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/actions"><img src="https://github.com/rnsnwk-afk/barber-booking-bot/actions/workflows/pages/pages-build-deployment/badge.svg" alt="Публикация сайта"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="9 коммитов в main. Языки проекта — Python, Shell" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь активности. Активных дней — 2, рекорд подряд — 1" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за последние 30 дней — 9" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/tree/main"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/terminal-light.svg"><img src="docs/showcase/terminal.svg" alt="Клонировать barber-booking-bot через Git" width="100%"></picture></a>
</p>

Данные на 19 декабря 2026 г. Учтены коммиты в [основной ветке](https://github.com/rnsnwk-afk/barber-booking-bot/commits/main/). Доли языков рассчитаны по объёму кода в GitHub Linguist.

<p align="center">
  <a href="https://rnsnwk-afk.github.io/barber-booking-bot/#stats">Статистика на сайте</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/activity">Активность</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/actions">Сборки</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/releases">Релизы</a>
</p>

</details>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chase-light.svg"><img src="docs/showcase/chase.svg" alt="Все проекты severom" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/barber-booking-bot/discussions"><img src="docs/showcase/discuss.svg" alt="Обсудить" width="133"></a> &nbsp; <a href="https://github.com/rnsnwk-afk/barber-booking-bot/releases/tag/showcase-2026.12"><img src="docs/showcase/assets.svg" alt="Оформление" width="161"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/">Портфолио</a> · <a href="https://github.com/rnsnwk-afk/barber-booking-bot/releases">Релизы</a> · <a href="LICENSE">Лицензия</a> · <a href="docs/showcase/README.md">Об оформлении</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/footer-light.svg"><img src="docs/showcase/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
