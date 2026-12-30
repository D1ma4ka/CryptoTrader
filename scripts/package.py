"""Собирает проверяемый исходный архив с готовым локальным интерфейсом."""

import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

target = Path(sys.argv[1]).resolve()
if subprocess.check_output(["git", "status", "--porcelain"]):
    raise SystemExit("Сначала зафиксируйте изменения")
head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
files = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
with ZipFile(target, "x", compression=ZIP_DEFLATED) as out:
    for name in files:
        if name:
            out.write(name, "SignalLab/" + name)
    out.write("web/dist/index.html", "SignalLab/web/dist/index.html")
    for file in sorted(Path("web/dist/assets").iterdir()):
        if file.suffix in (".woff2", ".js", ".css"):
            out.write(file, "SignalLab/" + str(file))
    for module in ("react", "react-dom", "scheduler", "@fontsource-variable/manrope", "lucide-react"):
        out.write(Path("web/node_modules") / module / "LICENSE",
                  "SignalLab/licenses/" + module.replace("/", "-") + ".txt")
    out.writestr("SignalLab/REVISION", head + "\n")
print(head, target)
