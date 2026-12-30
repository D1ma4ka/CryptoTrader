"""Ограниченный транспорт для открытых источников, без ключей и переадресации."""

import json
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import HTTPRedirectHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(url: str) -> bytes:
    limit = 4 * 1024 * 1024
    with build_opener(NoRedirect).open(url, timeout=20) as response:
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
        payload = response.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Слишком большой ответ")
    return payload


def now() -> datetime:
    return datetime.now(UTC)


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def log(path: Path, **fields) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(dict(at=now().isoformat(), **fields), ensure_ascii=False) + "\n")
