# robotframework-rust-parser

[简体中文](README.zh-CN.md) · [Benchmarks](benchmarks/README.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

An experimental Rust parser for Python tools that read Robot Framework suites, resources and initialization files. It returns Robot Framework's mutable `Token` and `File` objects. Import it where you parse files. Existing `robot` commands and imports keep their normal behavior.

**0.8.2rc1 · Experimental release candidate**

Maintained by **yolo-wuyou**. See [Security](SECURITY.md) to report a vulnerability privately.

[All 15 binary wheels](https://github.com/yolo-wuyou/robotframework-rust-parser/actions/runs/50599423216) were built and installed on GitHub runners covering standard CPython 3.10–3.14 on Windows x64, Linux x86-64 and Apple silicon. The local Windows x64 tests used CPython 3.12.10 with Robot Framework 7.5.1 and a pinned 7.5.2.dev1 checkout. The adapter relies on private RF APIs and targets RF 7.5.x.

## Install

Choose a wheel from [v0.8.2rc1](https://github.com/yolo-wuyou/robotframework-rust-parser/releases/tag/v0.8.2rc1) matching your Python version and operating system. Pass the downloaded file to `python -m pip install`. No Rust compiler is needed. See the [SHA-256 manifest](release/0.8.2rc1.sha256).

On **Windows x64 with standard CPython 3.12** you can install directly from GitHub.

```sh
python -m pip install "https://github.com/yolo-wuyou/robotframework-rust-parser/releases/download/v0.8.2rc1/robotframework_rust_parser-0.8.2rc1-cp312-cp312-win_amd64.whl#sha256=7cb3d2aa5105d54261d4953d8fa639a973c376c45c5dbe98b00116ad2d3d652c"
```

Once the candidate is available on PyPI, install it with an explicit version pin.

```sh
python -m pip install "robotframework-rust-parser==0.8.2rc1"
```

## Build and try it

Start in the source directory with Rust stable, Cargo, CPython 3.12 and a native linker. Windows GNU builds need MinGW tools including `as` and `dlltool`. Create a virtual environment with `python -m venv .venv`, then activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell.

```sh
python -m pip install "maturin==1.16.0" "robotframework==7.5.1"
python scripts/build_wheel.py --out dist/local
python -m pip install --no-index --find-links dist/local robotframework-rust-parser==0.8.2rc1
```

This builds an optimized wheel locally. Use a fresh output directory on each build. The two [example files](examples) are included in the source tree. Run the following from its root.

```python
from pathlib import Path
from robotframework_rust_parser import get_model, get_tokens

suite = Path("examples/greeting.robot")
model = get_model(suite)
test = model.sections[1].body[0]
assert test.name == "Greet the team"
print(test.name, test.lineno)
print([(t.value, t.lineno, t.col_offset) for t in get_tokens(suite) if t.value == "世界"])
```

The example prints `Greet the team 5` and `[('世界', 6, 13)]`. Columns count Unicode code points from zero. Lines start at one.

| Task | Python entry points |
|---|---|
| Parse a suite | `get_tokens`, `get_model` |
| Parse a resource | `get_resource_tokens`, `get_resource_model` |
| Parse an initialization file | `get_init_tokens`, `get_init_model` |
| Iterate over suites in order | `iter_models(sources, threads=4, batch_size=32)` |
| Build a list of suite models | `get_models` |
| Split text into raw statements or count tokens | `Tokenizer`, `tokenize_many`, `count_many` |
| Update a workspace | `ProjectIndex` |

Rust scans and groups input and recognizes common statement patterns. RF handles language context, templates, nested blocks and validation. Use `iter_models` for a single pass over a large suite collection. Parallel scanning preserves result order. See the [API reference in Chinese](docs/API.md) and [implementation notes](docs/ARCHITECTURE.md).

## Refresh only affected models

Supply the **complete file list** and any resolved dependency edges on each update. The index reads every listed source once on a successful scan, compares retained bytes, and rebuilds affected models. A change to the shared resource also invalidates its consumers.

```python
from contextlib import closing
from pathlib import Path
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(threads=4)
suite = Path("examples/greeting.robot")
resource = Path("examples/shared.resource")

def refresh(previous):
    pending = previous.copy()
    with closing(index.update([suite, resource], dependencies={suite: [resource]})) as changes:
        for change in changes:
            if change.kind == "removed":
                pending.pop(change.path, None)
            else:
                pending[change.path] = len(change.model.sections)
    return pending

outline = refresh({})
assert len(outline) == 2
assert refresh(outline) == outline
```

A missing manifest entry yields a removal event. The index commits when the iterator is exhausted. A failed or closed update preserves the previous snapshot. Publish your own derived results only after the loop completes.

Start with the default unlimited cache. The index retains source bytes, optionally compressed, and releases its models to the caller. `max_cache_bytes` limits committed encoded payloads only. Evictions may force reparsing unchanged files. Under memory pressure, `staging_dir` allows temporary files during a bounded update. With `cache_policy="cost"`, entries with equal direct reference counts compete on measured model rebuild time per encoded byte.

## What changes in a real project?

In a scripted edit to Spryker's 1,064-file project, a shared resource affected 967 files. Rebuilding their models and updating the outline took **732 ms** with the four-reader Rust index and **1,934 ms** with a single-threaded Python byte cache.

| Project and change | Models rebuilt | Python cache | Rust index | Speedup |
|---|---:|---:|---:|---:|
| Helsinki · one suite | 1 | 14.44 ms | 12.06 ms | 1.20× |
| Helsinki · shared resource | 40 | 97.55 ms | 48.09 ms | 2.03× |
| Spryker · one suite | 1 | 57.95 ms | 19.47 ms | 2.98× |
| Spryker · shared resource | 967 | 1,933.92 ms | 732.05 ms | 2.64× |

Medians of 12 interleaved Release trials on Windows x64. Both implementations retained all inputs and used the same public import graphs. Timings include reads, invalidation, model building and outline updates. The edits were scripted. These measurements do not predict test execution speed.

**Memory trade-off.** With an 8 MiB budget on a separate 64 MiB workload, scratch staging cut peak process memory from 116.92 to 61.50 MiB. An unchanged refresh took 143.16 ms with staging and 124.42 ms in memory. Full-model peak memory did not improve consistently across projects.

[Timing chart](docs/performance/windows/windows.svg) · [Edit samples](docs/performance/windows/edits.csv) · [Memory data](docs/performance/windows/heavy.csv) · [Full report in Chinese](docs/WINDOWS.zh-CN.md)

## Compatibility and development

For 0.8.2rc1, both tested RF versions matched across [624,145 comparisons](docs/performance/preview/parity.csv). See the [candidate measurements](docs/performance/preview/iterations.csv).

For 0.8.1, the two tested RF versions matched on all [624,155 comparisons](docs/performance/windows/parity.csv). Both backends passed 297 upstream parsing acceptance tests. An upstream clock assertion failed on both during the first full unit run. Two complete repeats passed with one Python-version skip per backend. See [known issues](KNOWN_ISSUES.md) and [integration checks](tests/integration/README.md).

Run `python -B scripts/check_results.py` from the source root for an offline audit of the archived measurements and charts. See [Contributing](CONTRIBUTING.md) to run the parser tests or submit a change.

## License

[Apache-2.0](LICENSE) · [Notices](NOTICE) · [Third-party components](THIRD_PARTY.md)

Robot Framework is a trademark of the Robot Framework Foundation. This independent project has no official affiliation or endorsement.
