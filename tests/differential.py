"""Compare complete outputs. Every differing case is kept, even after the first."""
import argparse
import ast
from collections import Counter
from io import StringIO
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from corpus import RF, kind, paths, check_ref

installed = os.environ.get("RF_TEST_INSTALLED_VERSION")
if not installed:
    sys.path.insert(0, str(RF / "src"))
import robot
if installed:
    if installed != robot.__version__ or Path(robot.__file__).is_relative_to(RF):
        raise RuntimeError(f"Expected installed RF {installed}, got {robot.__version__}")
elif not Path(robot.__file__).is_relative_to(RF):
    raise RuntimeError("Expected the pinned upstream checkout")
from robot.api import parsing as reference
from robot.parsing.lexer.tokenizer import Tokenizer as ReferenceTokenizer
from robot.utils import FileReader


def token(t):
    return (type(t).__module__, type(t).__qualname__, t.type, t.value, t.lineno, t.col_offset,
            t.end_col_offset, t.error, t._add_eos_before, t._add_eos_after)


def freeze(value):
    if isinstance(value, reference.Token):
        return token(value)
    if isinstance(value, ast.AST):
        return (type(value).__module__, type(value).__qualname__,
                [(name, freeze(getattr(value, name))) for name in (*value._fields, *value._attributes)])
    if isinstance(value, (list, tuple)):
        return (type(value).__name__, [freeze(v) for v in value])
    if isinstance(value, Path):
        return ("Path", str(value))
    return value


def outcome(function):
    try:
        value = function()
    except Exception as exc:
        return ("exception", type(exc).__module__, type(exc).__qualname__, str(exc))
    return ("ok", value)


def evaluate(module, name, source, kwargs):
    getter = getattr(module, name)
    if name.endswith("tokens"):
        # Invalid variables can raise after some tokens have already been yielded.
        # Preserve both the exception and the exact prefix seen by the caller.
        emitted = []
        result = outcome(lambda: emitted.extend(token(t) for t in getter(source, **kwargs)))
        if result[0] == "exception":
            return (*result, emitted)
        return ("ok", emitted)
    result = outcome(lambda: getter(source, **kwargs))
    if result[0] != "ok":
        return result
    model = result[1]
    schema = freeze(model)
    if kwargs.get("data_only"):
        return ("ok", schema)
    buffer = StringIO()
    save = outcome(lambda: model.save(buffer))
    return ("ok", schema, save, buffer.getvalue())


def raw(cls, text, data_only):
    return outcome(lambda: [[token(t) for t in row] for row in cls().tokenize(text, data_only)])


def differences(left, right, path=()):
    if type(left) is type(right) and isinstance(left, (tuple, list)):
        if len(left) != len(right):
            yield [path + ("length",), len(left), len(right)]
        for i, (a, b) in enumerate(zip(left, right)):
            if a != b:
                yield from differences(a, b, path + (i,))
        if len(left) != len(right):
            n = min(len(left), len(right))
            yield [path + ("extra",), left[n:], right[n:]]
    elif type(left) is not type(right) or left != right:
        yield [path, left, right]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("destination", type=Path)
    a.add_argument("--sets", nargs="+", default=["helsinki", "spryker", "upstream", "n10000", "stress"])
    a.add_argument("--optimized", action="store_true")
    args = a.parse_args()
    if args.optimized:
        import optimized as candidate
    else:
        import robotframework_rust_parser as candidate
    check_ref("upstream")
    out = args.destination
    out.mkdir(parents=True, exist_ok=False)
    context = dict(robot=robot.__version__, installed=bool(installed),
                   candidate=candidate.__name__, python=sys.version, datasets=args.sets)
    with (out / "environment.json").open("x", encoding="utf8") as f:
        json.dump(context, f, indent=2)
    totals = {}
    with (out / "differences.jsonl").open("x", encoding="utf8") as log:
        for ds in args.sets:
            if ds in ("helsinki", "spryker"):
                check_ref(ds)
            files = paths(ds)
            if not files:
                raise RuntimeError(f"Empty dataset {ds}")
            counts = Counter(files=len(files), mismatches=0, exceptions=0)
            def compare(case, left, right):
                counts["comparisons"] += 1
                counts[case] += 1
                if left != right:
                    counts["mismatches"] += 1
                    record = dict(file=p.relative_to(ROOT).as_posix(), case=case,
                                  changes=list(differences(left, right)))
                    log.write(json.dumps(record, ensure_ascii=True) + "\n")
                    log.flush()
                elif left[0] == "exception":
                    counts["exceptions"] += 1
                    counts[left[1] + "." + left[2]] += 1

            for p in files:
                prefix = {"suite": "get_", "resource": "get_resource_", "init": "get_init_"}[kind(p)]
                if not args.optimized:
                    # Raw tokenizer takes Unicode. Ill-encoded files still exercise all public APIs.
                    try:
                        with FileReader(p) as reader:
                            text = reader.read()
                    except UnicodeDecodeError:
                        counts["undecodable_files"] += 1
                    else:
                        for simple in (False, True):
                            compare(f"raw-{simple}", raw(ReferenceTokenizer, text, simple),
                                    raw(candidate.Tokenizer, text, simple))
                for simple in (False, True):
                    tests = [("model", dict(data_only=simple, curdir="/tmp/source" if simple else None))]
                    if not args.optimized:
                        tests += [("tokens", dict(data_only=simple, tokenize_variables=v)) for v in (False, True)]
                    for suffix, config in tests:
                        name = prefix + suffix
                        compare(f"{name}-{list(config.values())}", evaluate(reference, name, p, config),
                                evaluate(candidate, name, p, config))
            print(ds, dict(counts), flush=True)
            totals[ds] = counts
    with (out / "summary.json").open("x", encoding="utf8") as f:
        json.dump(totals, f, indent=2)
    return int(any(c["mismatches"] for c in totals.values()))


if __name__ == "__main__":
    sys.exit(main())
