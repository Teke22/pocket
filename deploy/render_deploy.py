"""Создание сервиса на Render через HTTP API (без дашборда).

Нужен API-ключ: Render Dashboard → Account Settings → API Keys → Create API Key.

Запуск (Windows cmd):

    set RENDER_API_KEY=rnd_xxxxxxxxxxxxxxxx
    .venv\\Scripts\\python deploy\\render_deploy.py            :: web service (free)
    .venv\\Scripts\\python deploy\\render_deploy.py --worker   :: background worker (starter)

Скрипт:
  1. находит ваш ownerId;
  2. берёт BOT_TOKEN из .env (или из переменной окружения);
  3. создаёт сервис из https://github.com/Teke22/pocket (или переиспользует
     существующий с тем же именем, обновив переменные окружения);
  4. ждёт завершения деплоя и печатает URL + ссылку на health-check.

Ключ никуда не сохраняется — только читается из окружения.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.render.com/v1"
DEFAULT_REPO = "https://github.com/Teke22/pocket"
DEFAULT_BRANCH = "main"
DEFAULT_NAME = "pocket-wallet-bot"
DEFAULT_REGION = "frankfurt"


def read_env_file(path: Path = Path(".env")) -> dict[str, str]:
    """Простейший парсер .env (без зависимостей)."""
    values: dict[str, str] = {}
    if not path.exists():
        return values

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class RenderAPI:
    def __init__(self, key: str) -> None:
        self.key = key

    def call(self, method: str, path: str, body: dict | None = None) -> object:
        url = f"{API}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.key}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                payload = response.read().decode("utf-8")
                return json.loads(payload) if payload else None
        except urllib.error.HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{method} {path} → HTTP {error.code}\n{details}") from None
        except urllib.error.URLError as error:
            raise RuntimeError(f"Нет связи с api.render.com: {error.reason}") from None


def find_owner(api: RenderAPI) -> str:
    owners = api.call("GET", "/owners?limit=20") or []
    if not owners:
        raise RuntimeError("У аккаунта не найден ownerId — проверьте API-ключ.")
    return owners[0]["owner"]["id"]


def find_service(api: RenderAPI, name: str) -> dict | None:
    items = api.call("GET", f"/services?name={urllib.parse.quote(name)}&limit=50") or []
    for item in items:
        service = item.get("service", item)
        if service.get("name") == name:
            return service
    return None


def build_env_vars(
    bot_token: str,
    db_path: str,
    database_url: str | None = None,
    allowed_ids: str | None = None,
    allowed_usernames: str | None = None,
    webhook_base: str | None = None,
) -> list[dict[str, str]]:
    env_vars = [
        {"key": "BOT_TOKEN", "value": bot_token},
        {"key": "PYTHON_VERSION", "value": "3.12.8"},
        {"key": "PYTHONUNBUFFERED", "value": "1"},
        {"key": "TIMEZONE", "value": "Europe/Moscow"},
        {"key": "CURRENCY_SYMBOL", "value": "₽"},
        {"key": "DB_PATH", "value": db_path},
        # Пустые значения означают «доступ открыт всем».
        {"key": "ALLOWED_USER_IDS", "value": allowed_ids or ""},
        {"key": "ALLOWED_USERNAMES", "value": allowed_usernames or ""},
        # Webhook: Telegram сам стучится, поэтому сообщение будит free-инстанс.
        {"key": "WEBHOOK_BASE_URL", "value": webhook_base or ""},
    ]
    if database_url:
        env_vars.append({"key": "DATABASE_URL", "value": database_url})
    return env_vars


def create_service(
    api: RenderAPI,
    *,
    owner_id: str,
    name: str,
    repo: str,
    branch: str,
    region: str,
    worker: bool,
    plan: str,
    env_vars: list[dict[str, str]],
) -> dict:
    service_details: dict[str, object] = {
        "plan": plan,
        "region": region,
        "env": "python",
    }

    if worker:
        service_details["envSpecificDetails"] = {"startCommand": "python run.py"}
    else:
        service_details["healthCheckPath"] = "/health"
        service_details["envSpecificDetails"] = {
            "buildCommand": "pip install --upgrade pip && pip install -r requirements.txt",
            "startCommand": "python run.py",
        }

    body = {
        "type": "background_worker" if worker else "web_service",
        "name": name,
        "ownerId": owner_id,
        "repo": repo,
        "branch": branch,
        "autoDeploy": "yes",
        "envVars": env_vars,
        "serviceDetails": service_details,
    }
    return api.call("POST", "/services", body)  # type: ignore[return-value]


def wait_for_deploy(api: RenderAPI, service_id: str, deploy_id: str | None) -> str:
    """Ждёт финального статуса деплоя и возвращает его."""
    final = {"live", "build_failed", "update_failed", "canceled", "deactivated"}
    deadline = time.time() + 15 * 60

    while time.time() < deadline:
        if deploy_id:
            deploy = api.call("GET", f"/services/{service_id}/deploys/{deploy_id}") or {}
        else:
            deploys = api.call("GET", f"/services/{service_id}/deploys?limit=1") or []
            deploy = deploys[0]["deploy"] if deploys else {}

        status = str(deploy.get("status", "unknown"))
        print(f"  статус деплоя: {status}")
        if status in final:
            return status

        time.sleep(15)

    return "timeout"


def main() -> int:
    parser = argparse.ArgumentParser(description="Деплой бота на Render через API")
    parser.add_argument("--worker", action="store_true", help="background worker (нужен платный план)")
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--plan", default=None, help="free / starter / standard ...")
    args = parser.parse_args()

    key = (os.getenv("RENDER_API_KEY") or "").strip()
    if not key:
        print("Не задан RENDER_API_KEY. Получите его в Render → Account Settings → API Keys.")
        return 1

    env_file = read_env_file()
    bot_token = (os.getenv("BOT_TOKEN") or env_file.get("BOT_TOKEN") or "").strip()
    if not bot_token:
        print("Не найден BOT_TOKEN (ни в окружении, ни в .env).")
        return 1

    # Если задан DATABASE_URL — данные будут в Postgres, а не в эфемерном SQLite.
    database_url = (os.getenv("DATABASE_URL") or env_file.get("DATABASE_URL") or "").strip() or None
    if database_url:
        print(f"      хранилище: postgres ({database_url.split('@')[-1].split('?')[0]})")
    else:
        print("      хранилище: sqlite (файл в контейнере — на free не сохраняется)")

    # Кому разрешён доступ: пусто — бот открыт для всех.
    allowed_ids = (os.getenv("ALLOWED_USER_IDS") or env_file.get("ALLOWED_USER_IDS") or "").strip()
    allowed_usernames = (
        os.getenv("ALLOWED_USERNAMES") or env_file.get("ALLOWED_USERNAMES") or ""
    ).strip()
    if allowed_ids or allowed_usernames:
        print(f"      доступ: ids='{allowed_ids}' usernames='{allowed_usernames}'")
    else:
        print("      доступ: ОТКРЫТ для всех (ALLOWED_USER_IDS/ALLOWED_USERNAMES пусты)")

    # Webhook: по умолчанию — стандартный адрес сервиса Render.
    webhook_base = (
        (os.getenv("WEBHOOK_BASE_URL") or env_file.get("WEBHOOK_BASE_URL") or "").strip()
        or f"https://{args.name}.onrender.com"
    ).rstrip("/")
    print(f"      webhook: {webhook_base}/tg/<secret>")

    plan = args.plan or ("starter" if args.worker else "free")
    db_path = "/var/data/wallet.db" if args.worker else "wallet.db"

    api = RenderAPI(key)

    print("[1/4] Ищу ownerId...")
    owner_id = find_owner(api)
    print(f"      ownerId: {owner_id}")

    print("[2/4] Проверяю существующий сервис...")
    existing = find_service(api, args.name)
    deploy_id = None

    if existing:
        service_id = existing["id"]
        print(f"      сервис '{args.name}' уже есть ({service_id}) — обновляю переменные и деплою")
        api.call(
            "PUT",
            f"/services/{service_id}/env-vars",
            build_env_vars(
                bot_token,
                db_path,
                database_url,
                allowed_ids,
                allowed_usernames,
                webhook_base,
            ),
        )
        deploy = api.call("POST", f"/services/{service_id}/deploys", {"clearCache": "do_not_clear"}) or {}
        deploy_id = deploy.get("id")
    else:
        print(f"[3/4] Создаю {'worker' if args.worker else 'web service'} '{args.name}' (plan={plan})...")
        created = create_service(
            api,
            owner_id=owner_id,
            name=args.name,
            repo=args.repo,
            branch=args.branch,
            region=args.region,
            worker=args.worker,
            plan=plan,
            env_vars=build_env_vars(
                bot_token,
                db_path,
                database_url,
                allowed_ids,
                allowed_usernames,
                webhook_base,
            ),
        )
        service_id = created["service"]["id"]
        deploy_id = created.get("deployId")
        print(f"      serviceId: {service_id}")

    print("[4/4] Жду деплой (до 15 минут)...")
    status = wait_for_deploy(api, service_id, deploy_id)
    print(f"      итог: {status}")

    service = api.call("GET", f"/services/{service_id}") or {}
    url = service.get("serviceDetails", {}).get("url") or service.get("url") or ""
    dashboard_kind = "worker" if args.worker else "web"
    print("\nСервис:", args.name)
    print(f"Dashboard: https://dashboard.render.com/{dashboard_kind}/{service_id}")
    if url:
        print("URL:", url)
        print("Health:", url.rstrip("/") + "/health")

    if status != "live":
        print("\nДеплой не завершился успехом — откройте Logs сервиса в дашборде.")
        return 1

    print("\nГотово. Напишите боту /start в Telegram.")
    if args.worker:
        print(
            "Не забудьте подключить диск: Settings → Disks → Add Disk, "
            "mount path /var/data, 1 ГБ (DB_PATH уже указывает туда)."
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        print(f"\nОшибка Render API:\n{error}")
        sys.exit(1)
