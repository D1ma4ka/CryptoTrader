"""Локальная диагностика, перенос рабочих файлов и экспорт синтетического отчёта."""

import argparse
import json
import platform
import shutil
import sqlite3
import sys
import tempfile
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile

from signallab.__main__ import code_digest
from signallab.baselines import compare
from signallab.protocol import load_protocol
from signallab.split_demo import encode

FOLDERS = ("data/paper", "data/news", "data/market/spot-1h", "runs")
EXTENSIONS = {".json", ".jsonl", ".sqlite", ".parquet"}


def allowed(name):
    path = PurePosixPath(name)
    return (any(name.startswith(d + "/") for d in FOLDERS)
            and ".." not in path.parts and "\\" not in name
            and str(path) == name and path.suffix in EXTENSIONS)


def file_digest(path):
    with path.open("rb") as file:
        h = sha256()
        for block in iter(lambda: file.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def doctor():
    expected = json.loads(Path("docs/audit/T12-revision-01.json").read_text())
    checks = dict(python=sys.version_info[:2] == (3, 12), duckdb=version("duckdb") == "1.4.4",
                  web=Path("web/dist/index.html").is_file(), code=code_digest() == expected["python_code"],
                  config=load_protocol()[1] == expected["config"])
    if Path("REVISION").exists():
        hashes = json.loads(Path("UI-SHA256.json").read_text())
        files = {str(p): file_digest(p) for p in Path("web/dist").rglob("*")
                 if p.is_file() and not p.name.startswith(".")}
        checks["assets"] = files == hashes
    print(platform.system(), platform.python_version(), checks)
    if not all(checks.values()):
        raise SystemExit("Проверка установки не пройдена. Сверьте версию с отчётом T12.")


def backup(root, target):
    manifest = {}
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp, ZipFile(
        target, "x", compression=ZIP_DEFLATED
    ) as archive:
        for folder in FOLDERS:
            for file in sorted((root / folder).rglob("*")):
                name = file.relative_to(root).as_posix()
                if not allowed(name) or not file.is_file():
                    continue
                if file.resolve() != root.resolve() / name:
                    raise ValueError("Ссылка внутри рабочей папки")
                source = file
                if file.suffix == ".sqlite":
                    source = Path(tmp) / str(len(manifest))
                    db = sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True)
                    copy = sqlite3.connect(source)
                    try:
                        db.backup(copy)
                    finally:
                        copy.close()
                        db.close()
                manifest[name] = file_digest(source)
                archive.write(source, name)
        archive.writestr("manifest.json", encode(manifest))
    return len(manifest)


def restore(archive_path, destination):
    if destination.exists():
        raise FileExistsError("Нужен новый каталог, существующие файлы не перезаписываются")
    with ZipFile(archive_path) as archive, tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        manifest = json.loads(archive.read("manifest.json"))
        if sorted(archive.namelist()) != sorted([*manifest, "manifest.json"]):
            raise ValueError("Состав архива изменён")
        for name, checksum in manifest.items():
            if not allowed(name):
                raise ValueError("Недопустимый путь")
            output = Path(tmp) / name
            output.parent.mkdir(exist_ok=True, parents=True)
            with archive.open(name) as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if file_digest(output) != checksum:
                raise ValueError("Контрольная сумма не совпадает")
        destination.mkdir()
        for folder in Path(tmp).iterdir():
            folder.rename(destination / folder.name)
    return len(manifest)


def export(path):
    report = compare()
    for run in report["runs"].values():
        run.pop("trace")
    with path.open("x", encoding="utf-8") as file:
        file.write(encode(report) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("doctor")
    for action in ("backup", "restore", "export"):
        sub = commands.add_parser(action)
        sub.add_argument("file", type=Path)
        if action == "restore":
            sub.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.action == "doctor":
        doctor()
    elif args.action == "backup":
        print("Сохранено файлов", backup(Path.cwd(), args.file))
    elif args.action == "restore":
        print("Восстановлено файлов", restore(args.file, args.destination))
    else:
        export(args.file)
        print("Синтетический отчёт", args.file)
