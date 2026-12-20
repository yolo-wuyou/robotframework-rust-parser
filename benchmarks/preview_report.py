"""Verify the local release candidate using the same checks as the Windows baseline."""
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

from compact_report import write
from iterations import NEXT, ROOT, isolated, read
from windows_report import parity


def paired():
    raw = read(ROOT / "results/preview/paired.json")
    originals, current = (read(NEXT / label / "inputs.json") for label in ("windows", "preview"))
    assert all(current[key] == value for key, value in originals.items() if key.startswith(("src/", "python/")))
    assert set(raw["sha256"]) == {"windows", "preview"}
    assert len(set(raw["sha256"].values())) == 2
    assert len(raw["samples"]) == 10 * 2 * 3
    results = []
    for case in ("space", "pipes", "continued"):
        times = {}
        for sample in raw["samples"]:
            if sample["case"] != case:
                continue
            trial, label = sample["trial"], sample["label"]
            assert sample["position"] == ((trial % 2 == 0) ^ (label == "preview"))
            assert len(sample["times"]) == len(sample["iters"]) == 20
            assert min(sample["times"]) > 0 and min(sample["iters"]) > 0
            times[trial, label] = median(ns/count/1000 for ns, count in zip(sample["times"], sample["iters"]))
        before = [times[i, "windows"] for i in range(1, 11)]
        after = [times[i, "preview"] for i in range(1, 11)]
        differences = [(b/a - 1)*100 for a, b in zip(before, after)]
        results.append((case, median(before), median(after), median(differences),
                        min(differences), max(differences), sum(d > 0 for d in differences)))
    return results


def packages():
    inputs = read(ROOT / "results/preview/installation.json")
    wheel = read(NEXT / "preview/wheel.json")
    assert set(inputs) == {"wheel", "sdist"}
    for kind, record in inputs.items():
        assert record["packages"] == {"robotframework": "7.5.1", "robotframework-rust-parser": "0.8.2rc1"}
        assert record["system"] == "Windows" and record["python"] == "3.12.10"
        assert len(bytes.fromhex(record["sha256"])) == 32
        if kind == "wheel":
            assert all(record[k] == wheel[k] for k in ("filename", "sha256"))
        else:
            assert record["filename"] == "robotframework_rust_parser-0.8.2rc1.tar.gz"
        archive = ROOT / "dist/preview" / record["filename"]
        if archive.exists():
            assert sha256(archive.read_bytes()).hexdigest() == record["sha256"]


def main(out):
    packages()
    counts = parity("preview", "0.8.2rc1", 624145)
    out.mkdir(parents=True, exist_ok=False)
    isolated(out, ["preview"])
    write(out, "parity", "suite comparisons mismatches", counts)
    write(out, "paired", "case windows_us preview_us paired_change_pct min_pct max_pct slower_pairs", paired())
    print("Verified 0.8.2rc1 across 18 suites and 624,145 comparisons.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
