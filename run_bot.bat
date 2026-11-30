@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"

echo ==== Карманный бухгалтер: запуск ====
echo.

rem 1. Проверяем виртуальное окружение
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Создаю .venv и устанавливаю зависимости...
    py -3 -m venv .venv || goto :fail
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto :fail
) else (
    echo [1/4] Окружение .venv на месте.
)

rem 2. Проверяем файл настроек
if not exist ".env" (
    echo [2/4] Файла .env нет — создаю из шаблона...
    copy ".env.example" ".env" >nul
    echo.
    echo Вставьте токен от @BotFather в строку BOT_TOKEN= ... и сохраните файл.
    start notepad ".env"
    echo После сохранения запустите run_bot.bat снова.
    pause
    exit /b 1
) else (
    echo [2/4] Файл .env найден.
)

rem 3. Проверяем токен и связь с Telegram
echo [3/4] Проверяю токен...
".venv\Scripts\python.exe" check_token.py
if errorlevel 1 (
    echo.
    echo Токен или связь с Telegram не в порядке — бот не запускаю.
    echo Если Telegram заблокирован, включите VPN или задайте PROXY_URL в .env.
    pause
    exit /b 1
)

rem 4. Запускаем бота
echo [4/4] Запускаю бота. Остановить: Ctrl+C
echo.
".venv\Scripts\python.exe" run.py
pause
exit /b 0

:fail
echo.
echo Не удалось подготовить окружение. Проверьте, что установлен Python 3.10+ (команда: py -3 --version).
pause
exit /b 1
