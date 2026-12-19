"""Exercise unchanged RF parsing tests in an isolated Python process."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RF = ROOT / ".local/refs/upstream"
TESTS = RF / "utest/parsing"


def main(backend, destination):
    sys.path[:0] = [str(RF / "src"), str(TESTS)]
    os.environ["TEMPDIR"] = tempfile.mkdtemp(prefix="utest-", dir=ROOT / ".local")
    import robot.parsing as parsing
    from robot.parsing.lexer import tokenizer
    if backend == "rust":
        import robotframework_rust_parser as candidate
        # Only test imports in this process see the replacement.
        for suffix in ("tokens", "model"):
            for prefix in ("get_", "get_init_", "get_resource_"):
                setattr(parsing, prefix + suffix, getattr(candidate, prefix + suffix))
        tokenizer.Tokenizer = candidate.Tokenizer
    elif backend != "python":
        raise ValueError(backend)
    suite = unittest.defaultTestLoader.discover(str(TESTS))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    data = dict(backend=backend, total=result.testsRun,
                failures=[test.id() for test, _ in result.failures],
                errors=[test.id() for test, _ in result.errors],
                skipped=[(test.id(), why) for test, why in result.skipped],
                expected_failures=[test.id() for test, _ in result.expectedFailures],
                unexpected_successes=[test.id() for test in result.unexpectedSuccesses])
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2)
    return int(not result.wasSuccessful() or not result.testsRun)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
