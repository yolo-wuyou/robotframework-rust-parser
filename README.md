# robotframework-rust-parser

[中文说明](README.zh-CN.md) · [API](docs/API.md) · [Measurements](BENCHMARKS.md) · [Compatibility](docs/COMPATIBILITY.md)

[0.8.1 evaluation in Chinese](docs/WINDOWS.zh-CN.md) · [Scan timings](docs/performance/windows/scan.csv) · [Import edit replay](docs/performance/windows/edits.csv)

[0.8.0 report in Chinese](docs/STAGING.zh-CN.md) · [Staging memory](docs/performance/staging/heavy.csv) · [Cost admission](docs/performance/staging/projects.csv) · [0.7.1 report](docs/BUDGET.zh-CN.md)

An independent experimental Rust front end for Robot Framework. It returns the original mutable RF Token and File classes. Importing it leaves existing RF entry points untouched.

Rust handles Unicode positions, space and pipe syntax, comments, continuations, logical grouping, canonical section headers, assignment targets, candidate keyword calls, VAR options and RETURN prediction. The adapter builds flat RF containers. RF checks context, handles templates, parses nested blocks and provides validation rules. Batch iterators can parallelize scanning. The optional project index can parallelize file reads and exact comparisons.

## Install from source

Use CPython 3.12 and Rust stable with a working native linker. Tests here used Windows x64, GNU Rust 1.100.1 and MinGW binutils 2.47. Linux, macOS, other interpreters and Windows MSVC have not been tested locally.

```sh
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` on POSIX. From this directory run

```sh
python -m pip install -r requirements-dev.txt
python scripts/build_wheel.py --out dist/local
python -m pip install --no-index --no-deps --find-links dist/local robotframework-rust-parser==0.8.1
python -m pip install "robotframework>=7.5,<7.6"
```

The wheel depends on Robot Framework 7.5.x. Use a new output directory for each build. The local CPython 3.12 x64 Windows wheel is in dist/windows in the development workspace. It has not been published. [Build details](docs/BUILD.md) cover the path remapping and package integrity checks.

```python
from robotframework_rust_parser import get_model, get_tokens

text = "*** Test Cases ***\nExample\n    Log    hello\n"
model = get_model(text)
assert model.sections[0].body[0].name == "Example"
print([(t.type, t.value, t.lineno, t.col_offset) for t in get_tokens(text)])
```

Use get_resource_model / get_resource_tokens for resources and get_init_model / get_init_tokens for initialization files. Use get_models when you need a list of suites. Use tokenize_many for raw statements. count_many returns only counts.

To consume a directory without retaining every model, pass an iterable of suite sources to iter_models. With the default one thread it reads exactly one input per result. Parallel scanning reads up to batch_size files before building the next model. A read error stops the iterator and discards the pending batch. See the [API contract](docs/API.md) for ownership and error handling.

```python
from pathlib import Path
from robotframework_rust_parser import iter_models

for suite in iter_models(Path("suites").glob("*.robot"), threads=4, batch_size=32):
    print(suite.source, len(suite.sections))
```

## Refresh a workspace

Pass the **complete** set of local file paths each time. Missing entries produce removal events. The index compares exact bytes, retains source contents in memory and builds fresh models for changed inputs. Each update commits only on exhaustion. Keep derived results separate and stage their changes before replacing the last successful view.

```python
from contextlib import closing
from pathlib import Path
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(threads=4, max_cache_bytes=64 * 1024**2)

def refresh(directory, previous):
    paths = sorted(p for p in Path(directory).rglob("*")
                   if p.is_file() and p.suffix.lower() in {".robot", ".resource"})
    pending = previous.copy()
    with closing(index.update(paths)) as changes:
        for change in changes:
            if change.kind == "removed":
                pending.pop(change.path, None)
            else:
                pending[change.path] = len(change.model.sections)
    return pending

outline = refresh("suites", {})
outline = refresh("suites", outline)
print(len(index), index.cached_bytes, index.stored_bytes, index.evicted_files)
```

Pass resolved dependencies as `dependencies={suite: [resource]}` on every update if your derived data depends on other files. The index follows those edges transitively. Import resolution, directory discovery and notifications belong to the caller. The index reads every listed file on every refresh. It does not retain mutable models or provide an on-disk cache. Use iter_models for one-time streaming.

By default the index retains every source payload and compares exact bytes. The example limits committed encoded payloads to 64 MiB. Change `index.max_cache_bytes` between updates to trim immediately or set it to None to allow refilling on the next scan. The index favors shared dependencies and then smaller payloads. Evicted files keep their identity. An evicted file of the same length produces an `invalidated` event even if unchanged. Consumers are invalidated transitively. A different length confirms a modification.

`cached_bytes` counts original bytes across the entire manifest. `stored_bytes` counts retained payloads after optional LZ4 compression. `evicted_files` counts files missing from the payload cache. Paths, dependencies, pending reads, ASTs and allocator overhead are outside the budget. A large scan can still create a high memory peak.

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
python -B tests/iter_parity.py .local/iter-check
python -B tests/index_parity.py .local/index-check
python -B tests/manifest_parity.py .local/manifest-check
python -B tests/budget_parity.py .local/budget-check --threads 4
cargo bench --locked --bench tokenizer
```

The corpus command downloads the exact public revisions in refs.json, without running their Robot suites. Validation uses the RF checkout by default. For a separate installation test, set RF_TEST_INSTALLED_VERSION to the installed RF version and run tests/differential.py without the checkout on PYTHONPATH. The original parser is the oracle. Output directories must be new. [Benchmark instructions](benchmarks/README.md) explain the cache and output boundaries. See [known issues](KNOWN_ISSUES.md) before adoption. These are opt-in parser functions, with no CLI interception.

## Project status

0.8.1 passed 624,155 comparisons including zero-budget staging on both RF versions. In 12 paired trials the four-worker native scan of 1,000 small suites with all payloads staged fell from 32.59 ms to 16.48 ms. These timings exclude model construction. [Results and limits](docs/WINDOWS.zh-CN.md) include the model and edit measurements.

The 0.7.0 and 0.7.1 Release wheels each matched 518,900 differential checks across RF 7.5.1 and the pinned development version. The runs cover default and budgeted indexes. See the [integration procedure](tests/integration/README.md) and [recorded outcomes](docs/BUDGET.zh-CN.md).

In 12 interleaved trials, parsing and validating 10,000 files took 2,210 ms with RF, 1,222 ms with 0.6.0 and 1,123 ms with 0.7.1. The 0.7.1 wheel passed 297 upstream parsing acceptance tests and 2,463 upstream Python unit tests with one version-specific skip. The original implementation had the same results. [Model measurements](docs/performance/leaves/paired.csv) include both public projects and the stress case.

Use a cache limit when keeping source payloads between updates is costly. With a 4 MiB cap on a low-compression 16 MiB workload, additional resident memory fell from 17.94 to 4.40 MiB. Peak process memory was almost unchanged. On Spryker, halving the encoded payload limit forced 227 reparses per unchanged scan. The median refresh rose from 16.18 to 492.88 ms. [Resize trials](docs/performance/leaves/resize.csv) include recovery after raising the limit.

The prototype uses RF private APIs. The first release candidate needs cross-platform and broader integration testing. See [architecture](docs/ARCHITECTURE.md), [research](docs/RESEARCH.md) and the [local upstream proposal](docs/UPSTREAM_PR.md).

[Apache-2.0](LICENSE) · [Notices](NOTICE) · [Third parties](THIRD_PARTY.md). This project is independent of the Robot Framework Foundation.
