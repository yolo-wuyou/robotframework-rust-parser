"""Build the same-process Rust comparison without touching any Git checkout."""
from collections import defaultdict
import csv
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def compare(dest):
    dest.mkdir(parents=True, exist_ok=False)
    work = Path(tempfile.mkdtemp(dir=ROOT / ".local", prefix="native-"))
    repo = ["git", "-C", ROOT]
    records = []
    for name, rev in [("first", "8b89139"), ("second", "a34732b"), ("current", None)]:
        data = (subprocess.check_output([*repo, "show", rev+":src/tokenizer.rs"])
                if rev else (ROOT/"src/tokenizer.rs").read_bytes())
        (work / f"{name}.rs").write_bytes(data)
        records.append(f"{name} {rev or 'working-tree'} {hashlib.sha256(data).hexdigest()}")
    (work / "main.rs").write_bytes(Path(__file__).with_suffix(".rs").read_bytes())
    exe = work / ("run.exe" if sys.platform == "win32" else "run")
    subprocess.run(["rustc", "--edition=2024", "-C", "opt-level=3", work / "main.rs",
                    "-o", exe], check=True)
    with (dest/"native.csv").open("xb") as f:
        subprocess.run([exe], stdout=f, check=True)
    info = subprocess.check_output(["rustc", "-Vv"], text=True)
    (dest / "sources.txt").write_text(info+"\n".join(records)+"\n", encoding="utf8")
    values = defaultdict(list)
    for row in csv.DictReader((dest/"native.csv").read_text().splitlines()):
        values[row["case"], row["version"]].append(int(row["elapsed_ns"]) / int(row["iterations"]) / 1000)
    for key, measurements in values.items():
        assert len(measurements) == 24
        print(*key, round(median(measurements), 2), "us")


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
