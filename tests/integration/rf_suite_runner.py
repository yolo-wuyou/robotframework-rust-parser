"""Process-local backend selection for RF's unit tests and atest --interpreter."""
from collections import Counter
from functools import wraps
import json
import os
from pathlib import Path
import runpy
import sys
import unittest
import uuid


def bind(root, counts):
    import robot
    import robot.api
    import robot.api.parsing
    import robot.parsing
    from robot.parsing.lexer import tokenizer
    from robot.running.builder import parsers

    assert Path(robot.__file__).resolve() == root / "src/robot/__init__.py"
    backend = os.environ["RF_TEST_BACKEND"]
    if backend == "rust":
        import robotframework_rust_parser as package
        assert package._native.release
        assert Path(package.__file__).resolve().parent == Path(os.environ["RF_TEST_PACKAGE"])
        tokenizer.Tokenizer = package.Tokenizer
    elif backend == "python":
        package = robot.parsing
    else:
        raise ValueError(backend)

    def track(fn, name):
        @wraps(fn)
        def counted(*args, **kwargs):
            counts[name] += 1
            return fn(*args, **kwargs)
        return counted

    for prefix in ("get_", "get_init_", "get_resource_"):
        for suffix in ("model", "tokens"):
            name = prefix + suffix
            call = track(getattr(package, name), name)
            for module in (robot.parsing, robot.api, robot.api.parsing, parsers):
                if hasattr(module, name):
                    setattr(module, name, call)


def test_ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


def units(root, out):
    # Use the pinned runner's own discovery, resource paths and warning filters.
    runner = runpy.run_path(str(root / "utest/run.py"))
    suite = unittest.TestSuite(runner["get_tests"]())
    ids = list(test_ids(suite))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    assert result.testsRun == len(ids) > 0
    report = dict(ids=ids, failures=[t.id() for t, _ in result.failures],
                  errors=[t.id() for t, _ in result.errors],
                  skipped=[t.id() for t, _ in result.skipped],
                  expected_failures=[t.id() for t, _ in result.expectedFailures],
                  unexpected_successes=[t.id() for t in result.unexpectedSuccesses])
    with (out / "units.json").open("x", encoding="utf8") as f:
        json.dump(report, f)
    return int(not result.wasSuccessful())


def main():
    if sys.argv[1:] == ["-V"]:  # RF detects the interpreter this way.
        print("Python", sys.version.split()[0])
        return 0
    root = Path(os.environ["RF_TEST_ROOT"])
    out = Path(os.environ["RF_TEST_OUTPUT"])
    assert Path(sys.executable).samefile(os.environ["RF_TEST_EXECUTABLE"])
    counts = Counter()
    bind(root, counts)
    try:
        if sys.argv[1:] == ["--units"]:
            return units(root, out)
        # The metadata cases also process an existing output file with Rebot.
        entry = Path(sys.argv[1]).resolve()
        sys.argv = sys.argv[1:]
        from robot import rebot_cli, run_cli
        if entry == root / "src/robot/rebot.py":
            return rebot_cli(sys.argv[1:])
        assert entry == root / "src/robot/run.py"
        return run_cli(sys.argv[1:])
    finally:
        with (out / "calls" / (uuid.uuid4().hex + ".json")).open("x", encoding="utf8") as f:
            json.dump(counts, f)


if __name__ == "__main__":
    sys.exit(main())
