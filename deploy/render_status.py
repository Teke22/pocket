"""Статус сервиса на Render: конфиг, деплои, health-check и /diag.

    set RENDER_API_KEY=rnd_xxxxxxxx
    .venv\\Scripts\\python deploy\\render_status.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from render_deploy import RenderAPI, find_service  # noqa: E402

SERVICE_NAME = os.getenv("SERVICE_NAME", "pocket-wallet-bot")


def fetch_json(url: str, attempts: int = 4, delay: int = 8) -> object | None:
    """GET с повторами: Render отдаёт 502, пока инстанс поднимается."""
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as error:  # noqa: BLE001
            last_error = error
            if attempt < attempts:
                print(f"  попытка {attempt}/{attempts}: {error} — жду {delay} с")
                time.sleep(delay)

    print(f"  не удалось получить {url}: {last_error}")
    return None


def main() -> int:
    key = (os.getenv("RENDER_API_KEY") or "").strip()
    if not key:
        print("Не задан RENDER_API_KEY.")
        return 1

    api = RenderAPI(key)
    service = find_service(api, SERVICE_NAME)
    if not service:
        print(f"Сервис '{SERVICE_NAME}' не найден.")
        return 1

    service_id = service["id"]
    details = service.get("serviceDetails", {})
    specific = details.get("envSpecificDetails", {})

    print(f"Сервис    : {service['name']} ({service_id})")
    print(f"Тип/план  : {service.get('type')} / {details.get('plan')} / {details.get('region')}")
    print(f"Repo      : {service.get('repo')} @ {service.get('branch')}")
    print(f"Build     : {specific.get('buildCommand')}")
    print(f"Start     : {specific.get('startCommand')}")
    print(f"Health    : {details.get('healthCheckPath')}   AutoDeploy: {service.get('autoDeploy')}")

    env_vars = api.call("GET", f"/services/{service_id}/env-vars") or []
    keys = sorted(item["envVar"]["key"] for item in env_vars if item.get("envVar"))
    print(f"ENV keys  : {keys}")

    for item in api.call("GET", f"/services/{service_id}/deploys?limit=3") or []:
        deploy = item["deploy"]
        stamp = deploy.get("finishedAt") or deploy.get("createdAt")
        print(f"Deploy    : {deploy.get('status'):<20} {stamp}")

    url = (details.get("url") or f"https://{SERVICE_NAME}.onrender.com").rstrip("/")
    print(f"\nURL       : {url}")
    print("Health    :", fetch_json(url + "/health"))
    print("Diag      :", fetch_json(url + "/diag", attempts=2))
    print("DB        :", fetch_json(url + "/dbcheck?write=1", attempts=2))

    print(f"\nLogs      : https://dashboard.render.com/web/{service_id}?tab=logs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
