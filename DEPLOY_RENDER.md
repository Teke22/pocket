# 🚀 Деплой бота на Render.com

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Teke22/pocket)

## Текущий статус (задеплоено)

| Что | Значение |
|---|---|
| Бот | **@my_pocket22_bot** |
| Сервис | `pocket-wallet-bot` (`srv-dc6o4idg1s2s73d7mhv0`), web_service, план free, frankfurt |
| URL | https://pocket-wallet-bot.onrender.com |
| Health | https://pocket-wallet-bot.onrender.com/health → `{"status":"ok"}` |
| Диагностика | https://pocket-wallet-bot.onrender.com/diag → `bot_username`, `polling`, `last_error` |
| База | **Postgres в Neon** (переменная `DATABASE_URL`): https://pocket-wallet-bot.onrender.com/dbcheck?write=1 → `{"ok":true,"backend":"postgres","operations":N,"write":true}` |
| Логи | https://dashboard.render.com/web/srv-dc6o4idg1s2s73d7mhv0?tab=logs |

Благодаря внешней базе история операций **не теряется** ни при сне, ни при
передеплое — эфемерный диск Render больше не используется.

Полезные команды (нужен `RENDER_API_KEY` из Dashboard → Account Settings → API Keys):

```bat
set RENDER_API_KEY=rnd_xxxxxxxx
.venv\Scripts\python deploy\render_deploy.py    :: обновить переменные и передеплоить
.venv\Scripts\python deploy\render_status.py    :: конфиг, деплои, /health, /diag, /dbcheck
```

`render_deploy.py` берёт `BOT_TOKEN` и `DATABASE_URL` из `.env` (или окружения),
поэтому смена токена/базы — это правка `.env` + запуск скрипта (без дашборда).

Ниже — исходная пошаговая инструкция (актуальна при пересоздании сервиса).
Проект подготовлен: [`render.yaml`](render.yaml:1) (Blueprint),
[`run.py`](run.py:1) слушает `$PORT`, [`app/webserver.py`](app/webserver.py:1)
отдаёт `/health`, `/diag` и `/dbcheck`.

---

## 0. Что важно знать заранее

| План | Что получаем | Ограничения |
|---|---|---|
| **Free** | web service, 750 ч/мес | «засыпает» после ~15 мин без HTTP-запросов; диск эфемерный |
| **Starter (~$7/мес)** | background worker + диск 1 ГБ | ничего критичного: бот работает 24/7 |

Засыпание лечится внешним пингом `/health`, а сохранность данных — базой вне
Render (Neon/Supabase) **или** платным диском. У нас сделано и то, и то:
Postgres в Neon + пинг, поэтому sleep безопасен.

---

## 1. Закоммитить проект в Git и запушить на GitHub

`.env` в [`.gitignore`](.gitignore:1) — токен в репозиторий не попадёт, это
правильно. Проверьте, что `.env` действительно не в индексе:

```bat
git status --short
git init
git add .
git status --short
```

Если в списке есть `.env` — остановитесь и удалите его из индекса:

```bat
git rm --cached .env
```

Дальше создайте **приватный** репозиторий на GitHub (`pocket-wallet-bot`) и:

```bat
git commit -m "Pocket wallet bot"
git branch -M main
git remote add origin https://github.com/<ваш-логин>/pocket-wallet-bot.git
git push -u origin main
```

---

## 2. Создать сервис на Render

1. Зарегистрируйтесь на [render.com](https://render.com) через GitHub.
2. **New → Blueprint**.
3. Выберите репозиторий `pocket-wallet-bot` → Render найдёт [`render.yaml`](render.yaml:1).
4. Нажмите **Apply** / **Create**.
5. Render попросит заполнить переменные с `sync: false` — это `BOT_TOKEN`.
   Вставьте токен из @BotFather.
6. Дождитесь статуса **Live** (2–4 минуты: установка зависимостей + старт).

Если Blueprint не подхватился — создайте сервис вручную:

- **New → Web Service** → репозиторий;
- Runtime: **Python 3**; Build Command: `pip install -r requirements.txt`;
- Start Command: `python run.py`;
- Health Check Path: `/health`;
- Environment → добавьте `BOT_TOKEN`, `TIMEZONE=Europe/Moscow`,
  `CURRENCY_SYMBOL=₽`, `PYTHON_VERSION=3.12.8`.

---

## 3. Проверить, что всё живо

**Health-check в браузере** — откройте `https://<имя-сервиса>.onrender.com/health`:

```json
{"status": "ok", "service": "pocket-wallet-bot"}
```

**Логи** (Dashboard → ваш сервис → **Logs**) должны содержать:

```
База данных: wallet.db
Health-check сервер слушает 0.0.0.0:10000
Бот запущен: @ваш_бот
```

**Telegram**: напишите боту `/start`, затем `-350 обед` — должно прийти
«➖ Расход записан: 350,00 ₽ · 🍔 Еда».

### Частые ошибки в логах

| Строка в логах | Что делать |
|---|---|
| `BOT_TOKEN не задан` | не создана переменная окружения `BOT_TOKEN` |
| `TelegramUnauthorizedError` / `Unauthorized` | токен неверный или отозван — перевыпустите в @BotFather |
| `Conflict: terminated by other getUpdates request` | бот запущен дважды (локально + Render или web + worker). Остановите один экземпляр |
| `Port scan timeout` | процесс не слушает `$PORT` — проверьте, что запускается именно `run.py` |
| Деплой падает на `pip install` | задайте `PYTHON_VERSION=3.12.8` и посмотрите полный лог сборки |

---

## 4. Сон free-инстанса: webhook + keep-alive

Free-инстанс спит через ~15 минут без входящих HTTP-запросов. При **polling**
сообщение в Telegram не будит сервис — бот «молчит» (именно так и было).

Сейчас работают три механизма:

1. **Webhook** (`WEBHOOK_BASE_URL`) — Telegram сам делает `POST /tg/<secret>`,
   и этот запрос поднимает спящий инстанс. Секрет считается из токена и виден
   в логах как `/tg/<secret>`.
2. **Порт открывается сразу** — HTTP-сервер стартует до подключения к базе и
   Telegram, поэтому платформа видит живой сервис за секунды, а не минуты.
   Пока инициализация не закончена: `/diag` → `ready: false`, а webhook отвечает
   `503` — Telegram повторит доставку.
3. **Keep-alive** — приложение само пингует свой `/health` каждые 10 минут
   (`KEEPALIVE_INTERVAL`, по умолчанию 600 с), поэтому инстанс не успевает
   заснуть. Число пингов видно в `/diag` → `health_requests`.

Проверка живой доставки:

```bat
.venv\Scripts\python tools\webhook_probe.py
```

Скрипт отправляет синтетический апдейт на боевой `/tg/<secret>` и печатает
`/diag`: `seconds_since_update: 0` — webhook принял апдейт.

Проверить «живость» без ожидания можно и вручную:

```bat
curl https://<имя-сервиса>.onrender.com/health
```

---

## 5. Данные на бесплатном плане

Файловая система эфемерная: `wallet.db` сбрасывается при каждом деплое и
рестарте. Два правила, чтобы не потерять историю:

1. Периодически выгружайте CSV командой `/export` в Telegram.
2. Перед деплоем новой версии сделайте `/export` — это ваша резервная копия.

---

## 6. Правильный вариант: worker + диск (Starter)

Background worker не требует HTTP-порта и не засыпает, а диск сохраняет базу.

1. Возьмите содержимое [`deploy/render-worker-disk.yaml`](deploy/render-worker-disk.yaml:1).
2. Замените им сервис в корневом [`render.yaml`](render.yaml:1)
   (важно: **один** сервис с ботом — иначе Telegram вернёт `409 Conflict`).
3. Задеплойте Blueprint заново: Dashboard → **Blueprints** → **Sync**.
4. В переменных окружения остаётся тот же `BOT_TOKEN`; `DB_PATH`
   автоматически станет `/var/data/wallet.db`, а каталог создастся сам
   ([`init_db()`](app/db.py:88)).

Проверка: после записи операции база переживает **Manual Deploy → Restart**.

---

## 7. Обновление бота

```bat
git add .
git commit -m "fix: ..."
git push
```

Render пересоберёт сервис сам (`autoDeploy: true`). Пока идёт деплой, старый
инстанс выключается, поэтому возможен короткий простой 1–2 минуты.

## 8. Локальная разработка после деплоя

Не запускайте бота одновременно локально и на Render — Telegram разрешает
только один `getUpdates`. Перед локальным запуском остановите сервис на Render
(Suspend) либо тестируйте логику без Telegram:

```bat
.venv\Scripts\python selftest.py
.venv\Scripts\python smoke_flow.py
```

Токен локально и на Render можно использовать один и тот же — ограничение
касается только одновременного запуска.
