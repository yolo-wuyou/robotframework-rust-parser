"""Counterbalanced new-process imports, first validated model and interpreter exit."""
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns as clock

from corpus import RF, paths, check_ref
from measure import extension_hashes, metadata
from steps import load


def main(dest, wheel):
    check_ref("upstream")
    package = load(wheel)
    source = paths("n10")[0]
    count = len(package.get_model(source).sections)
    assert count > 0
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(RF/"src"),
               str(Path(package.__file__).resolve().parents[1])]), PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0")
    programs = {"python": "from robot.api.parsing import get_model",
                wheel: "from robotframework_rust_parser import get_model"}
    trials = []
    for i in range(12):
        for order, name in enumerate(list(programs)[::(-1 if i % 2 else 1)]):
            code = programs[name] + "; import sys, pathlib; model=get_model(pathlib.Path(sys.argv[1])); print(len(model.sections))"
            start = clock()
            result = subprocess.check_output([sys.executable, "-B", "-c", code, str(source)], env=env)
            elapsed = clock() - start
            assert int(result) == count
            trials.append(dict(trial=i+1, position=order, mode=name, elapsed_ns=elapsed, checksum=count))
    with dest.open("x", encoding="utf8") as f:
        json.dump(dict(dataset=metadata("n10"), index=0, rows=trials,
                       extension=extension_hashes(package)), f, indent=1)
    for name in programs:
        print(name, median(r["elapsed_ns"] for r in trials if r["mode"] == name)/1e6)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
