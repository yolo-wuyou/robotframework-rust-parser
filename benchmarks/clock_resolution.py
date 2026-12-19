"""Reproduce RF TestTimer.test_time_left using the unmodified reference clock."""
import json
from pathlib import Path
import sys
import time

from corpus import RF, REFS, check_ref


def run(out):
    check_ref("upstream")
    sys.path.insert(0, str(RF / "src"))
    from robot.running.timeouts import TestTimeout

    rows = []
    for _ in range(100):
        timer = TestTimeout("1s", start=True)
        before = timer.time_left()
        start = time.perf_counter_ns()
        time.sleep(0.01)
        waited = time.perf_counter_ns() - start
        after = timer.time_left()
        rows.append(dict(before=before, after=after, slept_ns=waited, timed_out=timer.timed_out()))
    report = dict(revision=REFS["upstream"][1], python=sys.version.split()[0],
                  monotonic=vars(time.get_clock_info("monotonic")),
                  perf_counter=vars(time.get_clock_info("perf_counter")),
                  rows=rows)
    with out.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    print(report["monotonic"])
    print("After sleep, time_left() >= 1 in", sum(r["after"] >= 1 for r in rows), "of", len(rows))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
