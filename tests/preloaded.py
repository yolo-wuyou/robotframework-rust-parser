"""Full model comparison for the in-memory 10,000-file experiment."""
import json
from pathlib import Path
import sys

from differential import differences, evaluate, paths, reference, robot
from robot.utils import FileReader
import robotframework_rust_parser as candidate


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    assert candidate._native.release
    files = paths("n10000")
    mismatches = exceptions = 0
    with (out/"differences.jsonl").open("x", encoding="utf8") as stream:
        for index, path in enumerate(files):
            with FileReader(path) as reader:
                text = reader.read()
            left = evaluate(reference, "get_model", text, {})
            right = evaluate(candidate, "get_model", text, {})
            if left != right:
                json.dump(dict(index=index, changes=list(differences(left, right))), stream)
                stream.write("\n")
                mismatches += 1
            elif left[0] == "exception":
                exceptions += 1
    result = dict(robot=robot.__version__, comparisons=len(files), mismatches=mismatches,
                  matching_exceptions=exceptions)
    print(result)
    with (out/"summary.json").open("x") as f:
        json.dump(result, f, indent=2)
    return int(len(files) != 10000 or mismatches != 0 or exceptions != 0)


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
