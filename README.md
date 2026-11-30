# 💰 Карманный бухгалтер — телеграм-бот для учёта доходов и расходов

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Teke22/pocket)

Бот считает все ваши денежные операции: доходы, расходы, баланс и разбивку по
категориям за день, неделю, месяц, год и за всё время. Данные хранятся локально
в SQLite, наружу ничего не уходит.

- Репозиторий: `https://github.com/Teke22/pocket`
- Деплой на Render: кнопка выше или [`DEPLOY_RENDER.md`](DEPLOY_RENDER.md:1)

## Что умеет

- ➕ **Доход** и ➖ **Расход** — пошаговый ввод: сумма → категория → комментарий.
- ⚡️ **Быстрый ввод одной строкой**: `-350 обед`, `+50000 зарплата`,
  `расход 1200 такси`, `доход 3000 подработка`.
- 📊 **Статистика** за сегодня / неделю / месяц / год / всё время, с разбивкой
  по категориям и процентами.
- 📜 **История** последних 10 операций с удалением одним нажатием.
- 🗂 **Категории** — стандартный набор плюс собственные категории для доходов
  и расходов.
- 📤 **Экспорт** всех операций в CSV (`/export`) — открывается в Excel
  (разделитель `;`, кодировка UTF-8 с BOM).
- 💾 **SQLite** — один файл `wallet.db` рядом с проектом.

## Установка

1. Установите Python 3.10+ (проверено на 3.14).
2. Создайте виртуальное окружение и поставьте зависимости:

```bat
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

3. Получите токен у [@BotFather](https://t.me/BotFather):
   `/newbot` → имя бота → username → скопируйте токен вида
   `123456789:AA...`.

4. Скопируйте `.env.example` в `.env` и вставьте токен:

```bat
copy .env.example .env
```

```ini
BOT_TOKEN=123456789:AAExampleTokenFromBotFather
TIMEZONE=Europe/Moscow
CURRENCY_SYMBOL=₽
DB_PATH=wallet.db
```

## Запуск

**Вариант 1 — одной командой (или двойным кликом по файлу):**

```bat
.\run_bot.bat
```

Скрипт сам создаст `.venv`, поставит зависимости, проверит `.env`, проверит
токен и запустит бота. Остановка — `Ctrl+C`.

**Вариант 2 — вручную:**

```bat
.venv\Scripts\activate
py -3 run.py
```

В консоли появится `Бот запущен: @your_bot` — можно писать боту в Telegram.

Проверить только токен (без запуска бота):

```bat
.venv\Scripts\python check_token.py
```

## Как проверить работоспособность

**1. Локальная логика (интернет и токен не нужны):**

```bat
.venv\Scripts\python selftest.py    && rem 44 проверки: суммы, БД, отчёты
.venv\Scripts\python smoke_flow.py  && rem 25 проверок: все хендлеры на фейковой сессии
```

Ожидаемо: `Все проверки пройдены ✅` и `Смоук-тест пройден ✅`.

**2. Связь с Telegram и токен:** `.\run_bot.bat` (или `check_token.py`) должен
вывести `Токен рабочий: @ваш_бот — ...`, затем `Бот запущен: @ваш_бот`.

**3. Живая проверка в Telegram** — отправьте боту по очереди:

| Что отправить | Что должно прийти |
|---|---|
| `/start` | приветствие + меню кнопок |
| `-350 обед` | «➖ Расход записан: 350,00 ₽ · 🍔 Еда» и баланс за сегодня |
| `+50000 зарплата` | «➕ Доход записан: 50 000,00 ₽ · 💼 Зарплата» |
| `📊 Статистика` | итоги за сегодня + кнопки периодов |
| `📜 История` | список операций и кнопки ❌ для удаления |
| `🗂 Категории` → «➖ Расходы» | список категорий, можно добавить/удалить |
| `/export` | CSV-файл со всеми операциями |

**4. Данные на диске:** после первой операции рядом появится `wallet.db`.
Проверить содержимое можно любой SQLite-читалкой или из консоли:

```bat
.venv\Scripts\python -c "import sqlite3; print(sqlite3.connect('wallet.db').execute('select id, type, amount, category, local_date from operations').fetchall())"
```

**Частые проблемы**

| Симптом | Причина и что делать |
|---|---|
| `BOT_TOKEN не задан` | нет файла `.env` — скопируйте `.env.example` в `.env` |
| `Токен не принят Telegram` | опечатка в токене или он отозван — перевыпустите в @BotFather |
| `Нет связи с api.telegram.org` | Telegram блокируется — VPN или `PROXY_URL` в `.env` |
| Бот молчит | процесс не запущен / упал; смотрите консоль с логом |
| `Не понял 🤔` | текст не распознан: нужен знак (`-350 обед`) или команда `/help` |

### Если Telegram недоступен

`Не удалось запустить бота: Нет связи с api.telegram.org` означает, что сеть
блокирует Telegram. Включите VPN **или** укажите прокси в `.env`:

```ini
PROXY_URL=socks5://user:pass@host:1080
# или
PROXY_URL=http://user:pass@host:8080
```

Без логина/пароля — просто `socks5://host:1080`. Прокси подхватывают и
`run.py`, и `check_token.py` (поддержка SOCKS5 — пакет `aiohttp-socks`).

## Проверка без Telegram

Тесты работают на временной базе и фейковой сетевой сессии — реальный токен
и интернет не нужны:

```bat
rem юнит-проверки: суммы, БД, отчёты
.venv\Scripts\python selftest.py

rem сквозной прогон всех хендлеров (FSM, статистика, история, экспорт)
.venv\Scripts\python smoke_flow.py
```

## Где хранятся данные

Бэкенд выбирается переменной `DATABASE_URL`:

| `DATABASE_URL` | Хранилище | Когда |
|---|---|---|
| не задан | SQLite, файл `DB_PATH` (`wallet.db`) | локальная разработка, сервер с диском |
| задан | Postgres (Neon, Supabase, …) | хостинг без постоянного диска (Render free) |

Логика общая: две реализации в [`app/storage/`](app/storage/__init__.py:1)
([`sqlite.py`](app/storage/sqlite.py:1) и [`postgres.py`](app/storage/postgres.py:1)),
хендлеры ходят через фасад [`app/db.py`](app/db.py:1).

Проверка хранилища настоящим round-trip (insert → select → delete):

```bat
rem активный бэкенд: SQLite, если DATABASE_URL не задан, иначе Postgres из .env
.venv\Scripts\python tools\db_smoke.py

rem синтаксис всех SQL-запросов Postgres-бэкенда без подключения к базе
.venv\Scripts\python -m pip install sqlglot
.venv\Scripts\python tools\check_sql.py
```

На задеплоенном сервисе то же самое доступно по HTTP:
`/dbcheck` (чтение) и `/dbcheck?write=1` (запись-чтение-удаление).

## Деплой на Render.com

**Бот уже работает:** [@my_pocket22_bot](https://t.me/my_pocket22_bot) ·
health https://pocket-wallet-bot.onrender.com/health ·
диагностика https://pocket-wallet-bot.onrender.com/diag

Проект готов к Render: есть Blueprint [`render.yaml`](render.yaml:1), `run.py`
поднимает HTTP-порт из `$PORT` с `/health`, а базу можно положить на
постоянный диск. Полная инструкция и текущий статус — в
[`DEPLOY_RENDER.md`](DEPLOY_RENDER.md:1). Кратко:

1. Запушить репозиторий на GitHub (`.env` не коммитится).
2. Render → **New → Blueprint** → выбрать репозиторий.
3. Задать переменную `BOT_TOKEN` в Environment.
4. Открыть `https://<сервис>.onrender.com/health` — должно быть
   `{"status": "ok"}`.

Важно: на бесплатном плане сервис засыпает через ~15 минут и `wallet.db`
живёт до следующего деплоя. Для постоянного хранения — вариант
`worker + диск` из [`deploy/render-worker-disk.yaml`](deploy/render-worker-disk.yaml:1)
(Starter, ~$7/мес).

## Команды бота

| Команда      | Что делает                                  |
|--------------|---------------------------------------------|
| `/start`     | приветствие, меню, создание категорий        |
| `/help`      | справка                                      |
| `/income`    | добавить доход                               |
| `/expense`   | добавить расход                              |
| `/stats`     | статистика за сегодня                        |
| `/balance`   | баланс за всё время                          |
| `/history`   | последние 10 операций                        |
| `/categories`| управление категориями                       |
| `/export`    | выгрузка всех операций в CSV                 |
| `/cancel`    | отменить текущий ввод                        |

## Структура проекта

```
pocket/
├── run_bot.bat             # запуск в один клик (venv + проверка + polling)
├── run.py                  # точка входа (Dispatcher + polling, HTTP /health)
├── render.yaml             # Blueprint для Render (web service)
├── deploy/
│   └── render-worker-disk.yaml  # вариант: worker + постоянный диск
├── DEPLOY_RENDER.md        # пошаговый деплой на Render
├── check_token.py          # проверка токена из .env
├── selftest.py             # юнит-проверки (суммы, БД, отчёты)
├── smoke_flow.py           # сквозной прогон хендлеров без сети
├── requirements.txt
├── .env.example            # шаблон настроек (рабочий файл — .env)
├── app/
│   ├── config.py           # чтение .env (токен, часовой пояс, прокси)
│   ├── bot.py              # фабрика Bot (HTML + прокси)
│   ├── state.py            # состояние процесса для /diag
│   ├── webserver.py        # /health, /diag, /dbcheck для хостинга
│   ├── db.py               # фасад слоя хранения (SQLite или Postgres)
│   ├── storage/
│   │   ├── base.py         # выбор бэкенда, константы, describe()
│   │   ├── sqlite.py       # реализация на aiosqlite
│   │   └── postgres.py     # реализация на asyncpg (Neon/Supabase)
│   ├── keyboards.py        # reply/inline клавиатуры
│   ├── handlers/
│   │   ├── start.py        # /start, /help
│   │   ├── add.py          # добавление операций + быстрый ввод
│   │   ├── stats.py        # статистика и баланс
│   │   ├── history.py      # история, удаление, /export
│   │   └── categories.py   # управление категориями
│   └── utils/
│       ├── money.py        # парсинг и форматирование сумм (копейки)
│       └── timeutil.py     # даты, периоды, часовой пояс
└── wallet.db               # создаётся автоматически при первом запуске
```

## Как считаются суммы

Все суммы хранятся **в копейках целым числом** — никаких ошибок округления
float. Ввод `1500,50` превращается в `150050`. Валюту можно поменять через
`CURRENCY_SYMBOL` в `.env`.

## Технические заметки

- Форматтер HTML (`ParseMode.HTML`), все пользовательские строки экранируются.
- FSM на `MemoryStorage`: незавершённые диалоги сбрасываются при перезапуске
  бота (сами операции и категории сохраняются в базе).
- У каждого пользователя свой набор операций и категорий (`user_id`).
- База открывается в режиме WAL — можно параллельно смотреть данные через
  любой SQLite-клиент.
