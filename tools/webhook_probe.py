"""Проверка боевого webhook: отправляет синтетический апдейт на /tg/<secret>.

    .venv\\Scripts\\python tools\\webhook_probe.py

Берёт BOT_TOKEN и WEBHOOK_BASE_URL из .env. Апдейт приходит от чужого user_id,
поэтому бот ответит «Бот приватный» (и это подтверждает, что цепочка жива).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

from dotenv import load_dotenv

load_dotenv()


def main() -> int:
    token = (os.getenv("BOT_TOKEN") or "").strip()
    base = (os.getenv("WEBHOOK_BASE_URL") or "").strip().rstrip("/")
    if not token or not base:
        print("Нужны BOT_TOKEN и WEBHOOK_BASE_URL в .env")
        return 1

    secret = hashlib.sha256(token.encode("utf-8")).hexdigest()[:32]
    payload = {
        "update_id": int(time.time()),
        "message": {
            "message_id": 1,
            "date": int(time.time()),
            "chat": {"id": 1, "type": "private"},
            "from": {"id": 1, "is_bot": False, "first_name": "Probe"},
            "text": "/id",
        },
    }

    request = urllib.request.Request(
        f"{base}/tg/{secret}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            print(f"POST /tg/<secret> → {response.status} {response.read().decode()}")
    except urllib.error.HTTPError as error:
        print(f"POST /tg/<secret> → HTTP {error.code}: {error.read().decode()[:200]}")
        return 1

    with urllib.request.urlopen(f"{base}/diag", timeout=120) as response:
        diag = json.load(response)
    print("diag:", json.dumps(diag, ensure_ascii=False))
    print(
        "секунд с последнего апдейта:",
        diag.get("seconds_since_update", "нет данных"),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
