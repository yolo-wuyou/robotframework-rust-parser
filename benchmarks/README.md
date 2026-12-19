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
