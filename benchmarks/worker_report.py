"""Compare the original archived model workers with a fresh Python control."""
import csv
from pathlib import Path
from statistics import median
import sys

from small_report import SMALL, NEXT, BASE, read, verify_extension


def report(out):
    original = read(BASE/"environment.json")
    fresh = SMALL/"python"
    release = NEXT/"sections/release"
    config = read(fresh/"environment.json")
    for key in ("datasets", "revisions", "robot", "python", "repeat", "threads"):
        assert config[key] == original[key] == read(release/"environment.json")[key]
    assert config["modes"] == ["python"] and config["repeat"] == 10
    assert len(read(fresh/"startup_ns.json")) == 10
    paired = read(SMALL/"first-file.json")
    verify_extension("sections", paired["extension"])
    assert paired["dataset"] == config["datasets"]["n10"] and paired["index"] == 0
    assert len(paired["rows"]) == 24
    assert len({r["checksum"] for r in paired["rows"]}) == 1
    out.mkdir(exist_ok=False, parents=True)
    with (out/"first-file.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["mode", "rounds", "median_ms", "minimum_ms", "maximum_ms"])
        for name in ("python", "sections"):
            times = [r for r in paired["rows"] if r["mode"] == name]
            assert sorted(r["trial"] for r in times) == list(range(1, 13))
            assert sorted(r["position"] for r in times) == [0]*6 + [1]*6
            ms = [r["elapsed_ns"]/1e6 for r in times]
            assert min(ms) > 0
            writer.writerow([name, len(ms), round(median(ms), 4), min(ms), max(ms)])
    with (out/"workers.csv").open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["dataset", "archived_python_mib", "current_python_mib", "candidate_mib",
                         "change_pct_current", "change_pct_archived", "python_ms", "candidate_ms"])
        for ds in config["datasets"]:
            ms = []
            peaks = []
            reference = read(BASE/f"{ds}-python.json")[0]["checksum"]
            for base, mode in [(BASE, "python"), (fresh, "python"), (release, "rs-model")]:
                rows = read(base / f"{ds}-{mode}.json")
                assert {r["checksum"] for r in rows} == {reference}
                assert sorted(r["trial"] for r in rows) == list(range(1, 11))
                ms.append(median(r["elapsed_ns"] for r in rows)/1e6)
                peaks.append(max(r["peak_rss_bytes"] for r in rows)/2**20)
            assert min(peaks) > 0
            writer.writerow([ds, *(round(p, 3) for p in peaks),
                             round(100*(peaks[-1]/peaks[1]-1), 3),
                             round(100*(peaks[-1]/peaks[0]-1), 3),
                             round(ms[1], 3), round(ms[2], 3)])


if __name__ == "__main__":
    report(Path(sys.argv[1]))
