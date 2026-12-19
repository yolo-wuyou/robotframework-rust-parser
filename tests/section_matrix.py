"""Check localized headers and cross-section boundaries against the loaded RF."""
from pathlib import Path
import json
import random
import sys

from differential import differences, evaluate, reference, robot
import robotframework_rust_parser as candidate

HEADERS = ("*** Settings ***", "*** Variables ***", "*** Test Cases ***", "*** Tasks ***",
           "*** Keywords ***", "*** Comments ***", "*** Testit ***", "*** Test Case ***",
           "*** SETTING ***", "*** Unknown ***", "*** Test Cases ***    more")
BODY = ("", "    Log    x", "    ...", "    ...    x", "# comment", "Name",
        "A    IF    $x    A    ELSE    B", "    [Template]    K", "    [Setup]    K",
        "    ${x}    K    1", "    END", "    TRY", "    ELSE", "    IF    x",
        "    FOR    ${a}    IN    list", "    VAR    ${x}    1", "Documentation    D",
        "Test Template    K", "    RETURN    ${x}", "| | Log | 中文 |", "    GROUP    G")


def inputs():
    rng = random.Random(5616)
    for i in range(600):
        lines = ["Language: fi"] if i % 4 == 0 else []
        for _ in range(rng.randrange(1, 7)):
            name = rng.choice(HEADERS)
            if rng.randrange(2):
                name = "| " + name + " |"
            lines.append(name)
            lines.extend(rng.choices(BODY, k=rng.randrange(8)))
        yield rng.choice(("\n", "\r\n", "\u2028")).join(lines) + "\n"


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    count = mismatches = errors = 0
    assert candidate._native.release
    with (out/"differences.jsonl").open("x", encoding="utf8") as log:
        for i, text in enumerate(inputs()):
            for prefix in ("get_", "get_resource_", "get_init_"):
                for simple in (False, True):
                    for suffix, kwargs in [("tokens", {"tokenize_variables": True}),
                                           ("model", {"curdir": None}),
                                           ("model", {"curdir": "D:/work"})]:
                        name = prefix + suffix
                        kwargs["data_only"] = simple
                        left = evaluate(reference, name, text, kwargs)
                        right = evaluate(candidate, name, text, kwargs)
                        count += 1
                        if left != right:
                            mismatches += 1
                            json.dump(dict(i=i, text=text, name=name, kwargs=kwargs,
                                           changes=list(differences(left, right))), log)
                            log.write("\n")
                        elif left[0] == "exception":
                            errors += 1
    result = dict(robot=robot.__version__, seed=5616, cases=i+1, comparisons=count,
                  matching_exceptions=errors, mismatches=mismatches)
    print(result)
    with (out/"summary.json").open("x") as f:
        json.dump(result, f, indent=2)
    return int(bool(mismatches))


if __name__ == "__main__":
    sys.exit(run(Path(sys.argv[1])))
