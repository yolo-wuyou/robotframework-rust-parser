# Reproducing the measurements

Use a fresh output directory per run. In the environment described by the root README, run from the repository root.

```sh
python -B benchmarks/corpus.py
python -B benchmarks/measure.py results/my-baseline
python -B benchmarks/inspect_results.py results/my-baseline
```

The parent verifies Git revisions, generates metadata outside the timer, disables bytecode writes, fixes Python hash seed 0 and starts a new worker for each dataset and mode. Files are ordered by relative POSIX path. Synthetic sets take the first N generated files. Per-file suffix selects the resource, init or suite API. Each mode gets 10 trials, full GC before each trial and no discarded trials. A single cProfile pass per real project is diagnostic only.

- python and optimized read paths and return validated models, consumed one at a time. Directory discovery is outside the timer.
- py-core and rs-core consume the logical token stream from normalized in-memory strings and count every token. Both construct Python Token objects.
- stages materializes each lazy boundary for attribution. It includes extra lists and excludes some setup and teardown. Never sum it as a replacement for the public API time.
- cache is a controlled shared-object experiment using path, nanosecond mtime and size on static input. Populate from empty each trial, then immediately reuse. No persisted data, no invalidation guarantee for equal timestamps, no copying. Shared mutable models are unsafe for callers that mutate them.
- rs-one and rs-many count native tokens in batches of already decoded strings. They include binding and scheduling costs, exclude Python token construction and have no individual file latency measurements. The pool size is specified by --threads for rs-many.
- rs-model returns complete RF models. rs-stages substitutes just the tokenizer for attribution. rs-profile profiles the actual public path.

Each JSON array records ordered trial totals, process CPU time, per-core CPU percentage (can exceed 100), mean latency, throughput, nearest-rank file P95/P99 and the OS process high-water RSS including interpreter and loaded libraries. RSS is cumulative within a worker. Each *.ns.json.gz contains the individual file times in nanoseconds, per trial, in dataset order. Batch rows are empty. startup_ns.json covers interpreter, import, first file and exit, repeated in fresh processes. Filesystem cache is not flushed. CPU time for very short runs is limited by OS granularity. Compare medians of independent trials, report peak as the maximum. Models use a section count guard. This is a timing guard only, detailed semantic equivalence is tested separately.

## All comparison modes

```sh
python -B benchmarks/measure.py .local/repeat/baseline
python -B benchmarks/measure.py .local/repeat/python-controls --modes optimized cache
python -B benchmarks/measure.py .local/repeat/rust-v2 --modes rs-model rs-core rs-one rs-many rs-profile rs-stages
python -B benchmarks/paired.py .local/repeat/paired
python -B benchmarks/inspect_results.py .local/repeat/baseline .local/repeat/python-controls .local/repeat/rust-v2
cargo bench --locked --bench tokenizer
```

Use the v1 wheel built from 991eef5 in a separate checkout and virtual environment to reproduce the earlier rust-v1 measurements. The optimized version was measured at 47d0f75. The original baseline was captured after the research commit, with the harness committed in 288bc0e. Both native experiments refer to release-only extensions. Criterion samples are under results/criterion and results/criterion-v2. The fixed RF reference is unchanged throughout.

For paired.py set PYTHONPATH to the pinned RF src directory and PYTHONHASHSEED to 0 before startup. It alternates the five paths over the three suite-only corpora in one process. Each algorithm takes each position twice. Compare times only within that experiment. Use a quiet machine without competing builds. The operating system cache is uncontrolled.

To audit the archived data and regenerate the figures use `python -B benchmarks/report.py results .local/regenerated` with a fresh destination. It validates all four sets of group trials, the paired checksums, the input fingerprints and both full differential summaries. The CSV uses nanoseconds for totals and milliseconds for latency and stage columns. The Python baseline report contains run-specific commentary for this one Windows host.
