"""Предварительная сверка офлайн. Здесь нет загрузчиков рыночной истории."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from signallab.__main__ import code_digest
from signallab.ablation import demo
from signallab.baselines import digest, compare
from signallab.model import experiment
from signallab.protocol import load_protocol

MANIFEST = Path("docs/audit/T12.json")


def files_hash(paths):
    return digest({str(p): sha256(p.read_bytes()).hexdigest() for p in sorted(paths)})


def build():
    config, checksum = load_protocol()
    baselines = compare()
    price = experiment()
    text = demo()
    if price["run"]["trace"] != text["scenarios"]["price"]["run"]["trace"]:
        raise ValueError("Ценовая ветка T08 отличается от T07")
    if len(price["folds"]) != 6 or config.historical_news or text["historical_enabled"]:
        raise ValueError("Неожиданный режим")
    return dict(
        scope="synthetic-only", independent_review=False, holdout_authorized=False,
        python_code=code_digest(), config=checksum, data=price["data_sha256"],
        ui=files_hash([*Path("web/src").glob("*"), Path("web/package-lock.json"),
                       Path("web/package.json"), Path("web/tsconfig.json"), Path("web/index.html")]),
        protocol=files_hash([Path(f) for f in ("AGENTS.md", "ROADMAP.md", "docs/EXPERIMENT.md",
                            "docs/BROKER.md", "docs/MARKET.md", "docs/NEWS.md")]),
        dependencies=files_hash([Path("pyproject.toml"), Path("requirements-test.txt")]),
        tests=files_hash([*Path("tests").glob("test_*.py"), Path("scripts/browser_check.py"),
                          Path("scripts/audit.py")]),
        synthetic_models=digest([f["weights"] for f in price["folds"]]),
        synthetic_text_models=digest([s["fits"] for s in text["scenarios"].values()]),
        price_predictions=digest(price["folds"]), baselines=digest(baselines),
        price_run=digest(price), text_runs=digest(text),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--record", action="store_true", help="только первичная запись")
    args = cli.parse_args()
    result = build()
    if args.record:
        MANIFEST.parent.mkdir(exist_ok=True, parents=True)
        with MANIFEST.open("x", encoding="utf-8") as file:
            file.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    else:
        expected = json.loads(MANIFEST.read_text())
        if diff := [k for k in result.keys() | expected.keys() if result.get(k) != expected.get(k)]:
            raise SystemExit("Расхождение: " + ", ".join(sorted(diff)))
    print("Синтетика · проверено", result["python_code"])
