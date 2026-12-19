# robotframework-rust-parser

[中文说明](README.zh-CN.md) · [API](docs/API.md) · [Measurements](BENCHMARKS.md) · [Compatibility](docs/COMPATIBILITY.md)

[0.3.0 report in Chinese](docs/SMALL_FILES.zh-CN.md) · [Small-file models](docs/performance/small/small.svg) · [Same-process comparisons](docs/performance/small/paired.csv)

An independent experimental Rust front end for Robot Framework. It returns the original mutable RF Token and File classes. Importing it leaves existing RF entry points untouched.

Rust handles Unicode positions, space and pipe syntax, comments, continuations, logical grouping, canonical section headers, assignment targets, candidate keyword calls, VAR options and RETURN prediction. RF checks context, handles templates and nested control flow, parses blocks and provides validation rules. The optional batch API parallelizes scanning only.

## Install from source

Use CPython 3.12 and Rust stable with a working native linker. Tests here used Windows x64, GNU Rust 1.100.1 and MinGW binutils 2.47. Linux, macOS, other interpreters and Windows MSVC have not been tested locally.

```sh
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` on POSIX. From this directory run

```sh
python -m pip install -r requirements-dev.txt
python scripts/build_wheel.py --out dist/local
python -m pip install --no-index --no-deps --find-links dist/local robotframework-rust-parser==0.3.0
python -m pip install "robotframework>=7.5,<7.6"
```

The wheel depends on Robot Framework 7.5.x. Use a new output directory for each build. The local CPython 3.12 x64 Windows wheel is in dist/sections in the development workspace. It has not been published. [Build details](docs/BUILD.md) cover the path remapping and package integrity checks.

```python
from robotframework_rust_parser import get_model, get_tokens

text = "*** Test Cases ***\nExample\n    Log    hello\n"
model = get_model(text)
assert model.sections[0].body[0].name == "Example"
print([(t.type, t.value, t.lineno, t.col_offset) for t in get_tokens(text)])
```

Use get_resource_model / get_resource_tokens for resources and get_init_model / get_init_tokens for initialization files. Use get_models on a bounded batch of suites. Use tokenize_many for raw statements. count_many returns only counts.

## Reproduce the verification

```sh
python -B benchmarks/corpus.py
python -B scripts/check_results.py
cargo fmt --check
cargo test --release --locked
cargo clippy --locked --release --all-targets --all-features -- -D warnings
python -B -m pytest -q
python -B tests/upstream.py python .local/reference.json
python -B tests/upstream.py rust .local/candidate.json
python -B tests/differential.py .local/comparison
python -B tests/batch_parity.py .local/batches
cargo bench --locked --bench tokenizer
```

The corpus command downloads the exact public revisions in refs.json, without running their Robot suites. Validation uses the RF checkout by default. For a separate installation test, set RF_TEST_INSTALLED_VERSION to the installed RF version and run tests/differential.py without the checkout on PYTHONPATH. The original parser is the oracle. Output directories must be new. [Benchmark instructions](benchmarks/README.md) explain the cache and output boundaries. See [known issues](KNOWN_ISSUES.md) before adoption. These are opt-in parser functions, with no CLI interception.

## Project status

The 0.3.0 wheel matched 320,372 differential checks and passed all 297 upstream parsing acceptance tests on Windows x64. Full upstream Python unit runs passed 2,463 tests with one version-dependent skip on the candidate. Two Python control runs failed the same clock assertion. See the [integration procedure](tests/integration/README.md) and [recorded outcomes](docs/SMALL_FILES.zh-CN.md).

The prototype uses RF private APIs. The first release candidate needs cross-platform and broader integration testing. See [architecture](docs/ARCHITECTURE.md), [research](docs/RESEARCH.md) and the [local upstream proposal](docs/UPSTREAM_PR.md).

[Apache-2.0](LICENSE) · [Notices](NOTICE) · [Third parties](THIRD_PARTY.md). This project is independent of the Robot Framework Foundation.
