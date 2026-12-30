import json
import sqlite3
from datetime import timedelta

import pytest

from signallab.events import LOCK_END, LOCK_START
from signallab.news import AUDIT_START, index, poll

NOW = LOCK_END + timedelta(days=8)
POST = b"---\nid: en-example\nlang: en\ntype: posts\n---\nprivate sample"


def source(at, body=POST):
    def fetch(url):
        if "/commits?" in url:
            return json.dumps([{"sha": "a" * 40, "commit": {
                "committer": {"date": at.isoformat()}}}]).encode()
        if "/contents/" in url:
            return json.dumps([{"name": f"{day.date()}-test.md", "type": "file"}
                               for day in (at, LOCK_START, at + timedelta(days=100))]).encode()
        assert f"/{at.date()}-test.md" in url
        return body
    return fetch


def test_new_version_only_on_change_and_no_text(tmp_path):
    for seconds, body, expected in [(0, POST, 1), (10, POST, 0), (20, POST + b" edit", 1),
                                     (30, POST, 1)]:
        now = NOW + timedelta(seconds=seconds)
        times = iter([now, now + timedelta(seconds=1), now + timedelta(seconds=2)])
        report = poll("collect", tmp_path, source(LOCK_END, body), lambda: next(times))
        assert report["added"] == expected
        assert report["confirmed_availability_fraction"] == 1
        assert report["exact_publication_fraction"] == 0
    file = tmp_path / "collect.sqlite"
    with sqlite3.connect(file) as db:
        records = db.execute("""SELECT version, supersedes, language, published_at,
                             first_seen_at, available_at FROM observations ORDER BY version""").fetchall()
    assert [row[:4] for row in records] == [
        (1, None, "en", None), (2, 1, "en", None), (3, 2, "en", None)]
    assert records[0][4:] == ((NOW + timedelta(seconds=1)).isoformat(),
                              (NOW + timedelta(seconds=2)).isoformat())
    assert b"private sample" not in file.read_bytes()


def test_audit_isolated(tmp_path):
    result = poll("audit", tmp_path, source(AUDIT_START), lambda: NOW)
    assert result["confirmed_availability_fraction"] == 0
    assert result["historical_enabled"] is False
    assert not (tmp_path / "collect.sqlite").exists()
    empty = poll("collect", tmp_path, lambda _: b"[]", lambda: NOW)
    assert empty["confirmed_availability_fraction"] is None
    assert empty["versions"] == 0


def test_news_guard(tmp_path):
    with pytest.raises(PermissionError):
        poll("collect", tmp_path, lambda _: pytest.fail(), lambda: LOCK_START)
    with pytest.raises(PermissionError):
        list(index(AUDIT_START, LOCK_END, lambda _: pytest.fail()))
    with pytest.raises(PermissionError):
        poll("collect", tmp_path, source(LOCK_START), lambda: NOW)
    with pytest.raises(ValueError):
        poll("collect", tmp_path, source(LOCK_END, POST.replace(b"lang: en", b"lang: fr")),
             lambda: NOW)


def test_clock_reversal_between_polls(tmp_path):
    poll("collect", tmp_path, source(LOCK_END), lambda: NOW)
    with pytest.raises(ValueError, match="между опросами"):
        poll("collect", tmp_path, source(LOCK_END, POST + b" edit"),
             lambda: NOW - timedelta(seconds=1))
    with sqlite3.connect(tmp_path / "collect.sqlite") as db:
        assert db.execute("SELECT version,event_at FROM observations").fetchall() == [(1, None)]
