# RF integration checks

Use `--label windows` for the local [0.8.1 installation](../../docs/WINDOWS.zh-CN.md), `--label staging` for 0.8.0, `--label leaves` for 0.7.1 and `--label budget` for 0.7.0. See the [0.8.0 report](../../docs/STAGING.zh-CN.md) and [0.7.1 report](../../docs/BUDGET.zh-CN.md) for the recorded outcomes. Project index event tests run separately in tests/manifest_parity.py, tests/budget_parity.py and tests/staging_parity.py. They create temporary inputs in the local workspace without executing fixture suites.

These commands execute the pinned upstream Python unit suite and the parsing directory of its acceptance suite. They run code from that checkout in separate working directories. Use a trusted revision and a dedicated development environment. The test-only packages below are pinned to the versions measured on Windows x64 with CPython 3.12.10.

Start with the [project build instructions](../../docs/BUILD.md), including the reference checkout prepared by benchmarks/corpus.py. Use **new directories and output names** when repeating this setup. The acceptance runner and the child interpreter require different dependencies. Both are in the acceptance lock file.

```powershell
python -m pip install --only-binary=:all: --target .local/utest-deps -r tests/integration/requirements-utest.txt
python -m pip install --only-binary=:all: --target .local/atest-deps -r tests/integration/requirements-atest.txt
python -m pip install --no-index --no-deps --find-links dist/local --target .local/suites-install robotframework-rust-parser
python -B tests/upstream_suites.py .local/units-new.json utest --installation .local/suites-install
python -B tests/upstream_suites.py .local/parsing-new.json parsing --installation .local/suites-install
python -B benchmarks/clock_resolution.py .local/clock-new.json
```

With the original local experiment available, replace `--installation .local/suites-install` with `--label refresh` for 0.5.0, `--label bounded` for 0.4.0 or `--label sections` for 0.3.0 to enforce the recorded native and Python hashes. A fresh build may differ at the binary level. Each run records the actual extension and module hashes, the runner hash, RF revision, dependency versions, sorted test ID digest, exceptions to successful execution, child process counts and parser call counts. The driver fails on any failed test, nonzero status, missing parser activity or difference between both records.

- The parent archives the pinned Git revision to separate new directories for Python and the wheel. It redirects temporary files, copies the runner once, and checks the reference tree before and after the experiment. Raw logs and XML stay in the ignored .local directory because they contain machine paths.
- The unit driver uses RF's own utest/run.py discovery. Both sides count the six public entry points in the RF namespaces used by the tests and suite builder. Only the candidate process changes the backend and raw Tokenizer class.
- For acceptance, RF's original atest/run.py controls the suite. Its interpreter option points at a test module that checks the executable and RF path, binds the backend in the test subprocess and dispatches RF's run_cli or rebot_cli. The outer assertions and test data are unchanged. This covers atest/robot/parsing with upstream platform exclusions. It does not cover the other acceptance directories or ship a CLI hook.
- On Windows, RF's timer test may observe an unchanged monotonic clock after a 10 ms wait. The final command measures this using upstream TestTimeout and an independent performance counter. It changes neither the test nor the clock. See the [results and incident log](../../docs/SMALL_FILES.zh-CN.md).

The Windows CI jobs run the unit suite on Python 3.13 to include the type parameter defaults test and the parsing acceptance tests on 3.12. The latter is the only Python version tested locally.
