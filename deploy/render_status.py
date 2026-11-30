"""Статус сервиса на Render: конфиг, состояние деплоя, логи, health-check.

    set RENDER_API_KEY=rnd_xxxxxxxx
    .venv\\Scripts\\python deploy\\render_status.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from render_deploy import RenderAPI, find_owner, find_service  # noqa: E402

SERVICE_NAME = os.getenv("SERVICE_NAME", "pocket-wallet-bot")


def fetch_json(url: str, attempts: int = 4, delay: int = 8) -> object | None:
    """GET с повторами: Render может отдавать 502, пока инстанс поднимается."""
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
    owner_id = find_owner(api)
    service = find_service(api, SERVICE_NAME)
    if not service:
        print(f"Сервис '{SERVICE_NAME}' не найден.")
        return 1

    service_id = service["id"]
    details = service.get("serviceDetails", {})
    print(f"Сервис   : {service['name']} ({service_id})")
    print(f"Тип      : {service.get('type')}")
    print(f"План     : {details.get('plan')} / регион {details.get('region')}")
    print(f"Repo     : {service.get('repo')} @ {service.get('branch')}")
    print(f"AutoDeploy: {service.get('autoDeploy')}")

    specific = details.get("envSpecificDetails", {})
    print(f"Build    : {specific.get('buildCommand')}")
    print(f"Start    : {specific.get('startCommand')}")
    print(f"Health   : {details.get('healthCheckPath')}")

    env_vars = api.call("GET", f"/services/{service_id}/env-vars") or []
    keys = [item.get("envVar", {}).get("key") for item in env_vars]
    print(f"ENV keys : {sorted(k for k in keys if k)}")

    deploys = api.call("GET", f"/services/{service_id}/deploys?limit=3") or []
    for item in deploys:
        deploy = item["deploy"]
        print(f"Deploy   : {deploy.get('status')} — {deploy.get('finishedAt') or deploy.get('createdAt')}")

    url = details.get("url") or f"https://{SERVICE_NAME}.onrender.com"
    print(f"\nURL      : {url}")
    print("Health   :", fetch_json(url.rstrip('/') + "/health") or "нет ответа")

    print("\nЛоги (последние строки):")
    now = datetime.now(timezone.utc)
    logs_url = "https://api.render.com/v1/logs?" + urllib.parse.urlencode(
        {
            "ownerId": owner_id,
            "resourceId": service_id,
            "startTime": (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "endTime": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "direction": "backward",
            "limit": 100,
        }
    )
    request = urllib.request.Request(
        logs_url,
        headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")[:400]
        print(f"  (логи через API недоступны: HTTP {error.code} {body})")
        print(f"  Смотрите в дашборде: https://dashboard.render.com/web/{service_id}?tab=logs")
    except Exception as error:  # noqa: BLE001
        print(f"  (логи недоступны: {error})")
    else:
        for line in payload.splitlines()[-80:]:
            print("  " + line[:400])

    return 0


if __name__ == "__main__":
    sys.exit(main())
