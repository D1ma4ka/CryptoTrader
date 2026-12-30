"""Дымовой тест на временной фикстуре. Не использует данные владельца."""

import json
import sqlite3
import tempfile
from pathlib import Path
from zipfile import ZipFile

from maintenance import backup, restore, export

with tempfile.TemporaryDirectory(dir=".") as scratch:
    root = Path(scratch)
    file = root / "data/paper/stream.sqlite"
    file.parent.mkdir(parents=True)
    (root / "runs").mkdir()
    (root / "runs/sample.jsonl").write_text("{}\n")
    (root / "runs/.env").write_text("EXCLUDED")
    db = sqlite3.connect(file)
    db.execute("CREATE TABLE sample (n INTEGER)")
    db.execute("INSERT INTO sample VALUES (42)")
    db.commit()
    db.close()
    assert backup(root, root / "backup.zip") == 2
    new = root / "copy"
    assert restore(root / "backup.zip", new) == 2
    with sqlite3.connect(new / "data/paper/stream.sqlite") as db:
        assert db.execute("SELECT n FROM sample").fetchone()[0] == 42
    assert (new / "runs/sample.jsonl").read_text() == "{}\n"
    try:
        restore(root / "backup.zip", new)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Существующая папка не защищена")
    with ZipFile(root / "bad.zip", "x") as archive:
        archive.writestr("manifest.json", json.dumps({"runs/test.json": "incorrect"}))
        archive.writestr("runs/test.json", "{}")
    try:
        restore(root / "bad.zip", root / "bad")
    except ValueError:
        assert not (root / "bad").exists()
    else:
        raise AssertionError("Не обнаружена подмена")
    export(root / "report.json")
    assert len(json.loads((root / "report.json").read_text())["runs"]) == 4
    print("Копия SQLite, восстановление, защита от перезаписи, контрольная сумма, экспорт — OK")
