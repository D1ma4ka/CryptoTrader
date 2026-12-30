"""Метаданные объявлений Bitcoin Core. Исторический вход стратегии закрыт."""

import argparse
import json
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode

from .events import LOCK_END, check_instant, check_interval
from .public import get, log, now

SOURCE = "bitcoin-core/bitcoincore.org"
API = f"https://api.github.com/repos/{SOURCE}"
POSTS = "_posts/en/posts"
ROOT = Path("data/news")
AUDIT_START = datetime(2025, 1, 1, tzinfo=UTC)
AUDIT_END = datetime(2025, 2, 1, tzinfo=UTC)


def index(start, end, fetch):
    """Фиксируем одну доступную редакцию каталога на момент опроса."""
    check_interval(start, end)
    query = urlencode({
        "path": POSTS, "since": start.isoformat(),
        "until": (end - timedelta(seconds=1)).isoformat(), "per_page": 1,
    })
    commits = json.loads(fetch(f"{API}/commits?{query}"))
    if not isinstance(commits, list):
        raise ValueError("Неверный ответ архива")
    if not commits:
        return
    revision = commits[0]["sha"]
    committed = datetime.fromisoformat(commits[0]["commit"]["committer"]["date"])
    check_instant(committed)
    if not start <= committed < end or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Некорректная ревизия каталога")
    items = json.loads(fetch(f"{API}/contents/{POSTS}?ref={revision}"))
    if not isinstance(items, list) or len(items) >= 1000:
        raise ValueError("Некорректный или неполный каталог")
    for item in items:
        name = item["name"]
        if item["type"] != "file" or not re.fullmatch(r"\d{4}-\d\d-\d\d-[\w.-]+\.md", name):
            continue
        day = date.fromisoformat(name[:10])
        if not start.date() <= day <= (end - timedelta(microseconds=1)).date():
            continue
        url = f"https://raw.githubusercontent.com/{SOURCE}/{revision}/{POSTS}/{name}"
        yield url, day, committed, revision


def metadata(content, day):
    # Берём только простые поля Jekyll. Не исполняем шаблоны, не сохраняем статью.
    parts = content.decode("utf-8-sig").replace("\r\n", "\n").split("---\n", 2)
    if len(parts) != 3 or parts[0]:
        raise ValueError("Нет заголовка Jekyll")
    fields = dict(re.findall(r"^(id|lang|type|published):[ \t]*([^\n]+)$", parts[1], re.M))
    if (fields.get("type") != "posts" or fields.get("lang") != "en"
            or not re.fullmatch(r"en-[\w.-]+", fields.get("id", ""))):
        raise ValueError("Неизвестный формат публикации")
    if fields.get("published", "true").lower() != "true":
        raise ValueError("Публикация не подтверждена источником")
    return dict(article_id=fields["id"], language=fields["lang"],
                publication_date=day.isoformat(), published_at=None, original_zone=None,
                time_origin="Jekyll filename (date only)", digest=sha256(content).hexdigest())


def observe(db, row):
    last = db.execute(
        "SELECT version, digest, first_seen_at, available_at FROM observations WHERE source=? AND article_id=? "
        "ORDER BY version DESC LIMIT 1", (SOURCE, row["article_id"])
    ).fetchone()
    if last and datetime.fromisoformat(row["first_seen_at"]) < datetime.fromisoformat(last[3] or last[2]):
        raise ValueError("Часы наблюдения пошли назад между опросами")
    if last and last[1] == row["digest"]:
        return False
    version = last[0] + 1 if last else 1
    db.execute("""INSERT INTO observations (
        source,article_id,version,supersedes,language,publication_date,published_at,
        original_zone,time_origin,first_seen_at,available_at,index_commit_at,revision,url,digest
        ) VALUES (
        :source,:article_id,:version,:supersedes,:language,:publication_date,:published_at,
        :original_zone,:time_origin,:first_seen_at,:available_at,:index_commit_at,
        :revision,:url,:digest)""",
        dict(row, source=SOURCE, version=version, supersedes=last[0] if last else None))
    return True


def poll(mode, root=ROOT, fetch=get, clock=now):
    if mode not in ("audit", "collect"):
        raise ValueError("Неизвестный режим")
    moment = clock()
    check_instant(moment)
    audit = mode == "audit"
    start, end = (AUDIT_START, AUDIT_END) if audit else (LOCK_END, moment)
    check_interval(start, end)
    if end > moment:
        raise ValueError("Незавершённый интервал")
    root.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(root / f"{mode}.sqlite")
    added = scanned = 0
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS observations (
            source TEXT, article_id TEXT, version INTEGER, supersedes INTEGER, language TEXT,
            publication_date TEXT, published_at TEXT, original_zone TEXT, time_origin TEXT,
            first_seen_at TEXT, available_at TEXT, index_commit_at TEXT, revision TEXT,
            url TEXT, digest TEXT, PRIMARY KEY(source,article_id,version))""")
        # Дату файла нельзя превращать во время события. NULL означает неизвестно.
        if "event_at" not in {r[1] for r in db.execute("PRAGMA table_info(observations)")}:
            db.execute("ALTER TABLE observations ADD COLUMN event_at TEXT")
        with db:
            for url, day, committed, revision in index(start, end, fetch):
                content = fetch(url)
                seen = clock()
                check_instant(seen)
                row = metadata(content, day)
                ready = clock()
                check_instant(ready)
                if not moment <= seen <= ready:
                    raise ValueError("Часы наблюдения пошли назад")
                row.update(url=url, first_seen_at=seen.isoformat(), revision=revision,
                           index_commit_at=committed.isoformat(),
                           available_at=None if audit else ready.isoformat())
                added += observe(db, row)
                scanned += 1
        total, published, known = db.execute(
            "SELECT count(*), count(published_at), count(available_at) FROM observations"
        ).fetchone()
    finally:
        db.close()
    report = dict(source=SOURCE, mode=mode, start=start.isoformat(), end=end.isoformat(),
                  scanned=scanned, added=added, versions=total, historical_enabled=False,
                  exact_publication_fraction=published / total if total else None,
                  confirmed_availability_fraction=known / total if total else None)
    log(root / "attempts.jsonl", **report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("audit", "collect"))
    mode = parser.parse_args().mode
    try:
        print(json.dumps(poll(mode), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        log(ROOT / "attempts.jsonl", mode=mode, error=str(exc))
        raise SystemExit(f"Опрос прерван: {exc}") from exc


if __name__ == "__main__":
    main()
