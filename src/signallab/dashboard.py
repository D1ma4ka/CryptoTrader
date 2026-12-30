"""Данные офлайн-прототипа из расчётов брокера T06."""

from pathlib import Path

from .baselines import compare
from .split_demo import encode


def section(report, name, month):
    run = report["runs"][name]
    stats = run["monthly"][month]
    passive = report["runs"]["passive"]
    benchmark = {x["at"]: x["equity"] for x in passive["trace"]}
    return dict(dataset=report["dataset"], name=name, month=month, start=stats["start"],
                benchmark_start=passive["monthly"][month]["start"],
                config_sha256=report["config_sha256"], data_sha256=report["data_sha256"],
                code_sha256=report["code_sha256"],
                rows=[x | {"benchmark": benchmark[x["at"]]} for x in run["trace"]
                      if x["at"].strftime("%Y-%m") == month])


if __name__ == "__main__":
    report = compare()
    path = Path("web/public/preview.json")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(encode({m: section(report, "trend", m) for m in report["runs"]["trend"]["monthly"]}))
