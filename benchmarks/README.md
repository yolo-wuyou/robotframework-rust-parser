# Reproducing the measurements

## 0.8.2rc1 packaging candidate

Run `python -B benchmarks/preview_report.py .local/preview-tables` to validate the archives and regenerate [the tables](../docs/performance/preview) offline. The [package checks](../docs/RELEASE.zh-CN.md) are independent from parser timing.

Use a fresh label with `python -B scripts/round.py LABEL` for the complete suite and isolated Release timing. The archived label is `preview`. The source manifest records the working tree over the base Git revision. For the extra same-session control, build each version using `cargo bench --locked --bench tokenizer --no-run` and supply the two optimized Criterion executables to `python -B benchmarks/compare_criterion.py PREVIOUS CANDIDATE FRESH.json`. Use an idle machine. Each of ten pairs alternates the order, runs the same three cases and records 20 samples per case in a fresh Criterion directory. The final comparison uses the median of the ten paired percentage changes in per-process median time per iteration. Positive changes mean more time.


## 0.8.1 staged scans and public import graphs

Run `python -B scripts/check_results.py` for an offline audit, including the original 0.8.0 tables. To regenerate only this round, use `python -B benchmarks/windows_report.py .local/windows-tables` with a fresh output directory. This archive targets CPython 3.12.10, Windows x64 GNU and the three revisions in refs.json.

For new measurements, use a new build name and fresh paths. The commands below assume the 0.8.0 installation named `staging` and both RF versions are present. The collector loads only Release binaries matching the archived extension hashes. Run timing commands sequentially.

```powershell
python -B benchmarks/windows.py .local/probes/precheck staging
python -B scripts/round.py newscan
python -B scripts/check_next.py newscan
python -B benchmarks/windows.py .local/probes/paired-newscan staging newscan
python -B benchmarks/working_set.py .local/probes/after-newscan newscan
python -B tests/upstream_suites.py .local/probes/parsing-newscan.json parsing --label newscan
python -B tests/upstream_suites.py .local/probes/units-newscan.json utest --label newscan
python -B benchmarks/clock_resolution.py .local/probes/clock-newscan.json
python -B tests/upstream_suites.py .local/probes/units-newscan-repeat1.json utest --label newscan
python -B tests/upstream_suites.py .local/probes/units-newscan-repeat2.json utest --label newscan
python -B benchmarks/edit_replay.py .local/probes/edit-newscan newscan
```

`windows.py` separates native file scanning, materializing Python bytes, and finishing admission on 1,000 generated files. Reads come from a warm filesystem with a fresh empty index in each trial. Each forward and reverse pair balances early and late positions. An all-resident scan isolates the scheduling decision. A zero limit forces every nonempty payload through scratch. This probe never constructs ASTs.

`working_set.py` uses 12 independent processes per configuration. It measures memory at the first and middle events and after commit, plus process high-water marks. It also records ten timings per input on the two public projects and generated suites. Historical runs are kept separate from the paired scan comparison.

`edit_replay.py` resolves static Resource statements against the pinned manifests once, including literal `${CURDIR}`. Any unresolved target fails the benchmark. The original paths determine graph edges. Private copies replace a highly referenced resource and a leaf for equal-length edits at a fixed timestamp. The experiment uses suite models according to file suffix, with a fixed dependency map and no runtime import execution. It compares a pure Python exact-byte cache, an unlimited four-thread index and two half-budget indexes with staging, rotating their order for 12 trials. The initial build is unlimited in all configurations. Timings include scanning, propagation, model construction and outline updates. Reference outline hashes, dirty-set checks and scratch checks are outside the timer. This is a scripted trace over public files. No editor telemetry is used.

## 0.7.1 validation follow-up

Use `python -B benchmarks/leaves_report.py .local/new-validation-tables` to rebuild the comparison from captured results. The second candidate label is leaves. It changes the statement dispatch in the validator and the package version. The Rust and project index sources are identical to 0.7.0. Use a fresh label for a new build and new output paths. The commands below assume the earlier two verified installations are present.

```powershell
python -B scripts/round.py newvalidation
python -B scripts/check_next.py newvalidation
python -B benchmarks/ast_cost.py .local/validation-cost budget newvalidation
python -B benchmarks/small_files.py .local/validation-small newvalidation --profile
python -B benchmarks/steps.py .local/validation-model compact newvalidation --all-sizes
python -B benchmarks/steps.py .local/validation-dispatch budget newvalidation --all-sizes
python -B benchmarks/steps.py .local/validation-repeat budget newvalidation --repeat-cases spryker n1000
python -B benchmarks/steps.py .local/validation-core compact newvalidation --core --all-sizes
python -B benchmarks/steps.py .local/validation-focus compact newvalidation --focused
python -B benchmarks/steps.py .local/validation-text budget newvalidation --memory
python -B benchmarks/cache_budget.py .local/validation-cache newvalidation --bounded
python -B benchmarks/budget_real.py .local/validation-resize newvalidation
python -B tests/upstream_suites.py .local/validation-parsing.json parsing --label newvalidation
python -B tests/upstream_suites.py .local/validation-units.json utest --label newvalidation
```

The AST comparison uses 0.7.0 and 0.7.1. Two interleaved experiments compare RF and 0.7.1 with 0.6.0 and 0.7.0 respectively. Profile counts compare visits with abstract base class checks in the same workload. Timing values come from separate trials without profiling. A separate 24-round run repeats Spryker and 1,000 paths after mixed adjacent-version results. All 12 initial rounds stay in their own files.

## 0.7.0 committed payload budgets and model assembly

Run `python -B benchmarks/budget_report.py .local/new-budget-tables` for offline verification from tracked records. Run `python -B scripts/check_results.py` for the whole archive. Use fresh paths for new measurements. Install the two matching Release wheels under .local/install-compact and .local/install-budget for the paired commands. The source archive includes the evidence and code. Live historical builds require the corresponding Git history and development inputs described below.

```powershell
python -B benchmarks/small_files.py .local/prior-small compact --profile
python -B benchmarks/ast_cost.py .local/prior-ast compact
python -B benchmarks/cache_budget.py .local/prior-cache compact
python -B scripts/round.py newrun
python -B scripts/check_next.py newrun
python -B benchmarks/ast_cost.py .local/paired-ast compact newrun
python -B benchmarks/cache_budget.py .local/new-cache newrun --bounded
python -B benchmarks/budget_real.py .local/real-resize newrun
python -B benchmarks/index_memory.py .local/default-index newrun
python -B benchmarks/refresh.py .local/new-refresh newrun --modes one four filter
python -B benchmarks/small_files.py .local/current-small newrun --profile
python -B benchmarks/steps.py .local/models compact newrun --all-sizes
python -B benchmarks/steps.py .local/core compact newrun --core --all-sizes
python -B benchmarks/steps.py .local/focused compact newrun --focused
python -B benchmarks/steps.py .local/short-repeat compact newrun --repeat-cases n10 n100 n1000 helsinki
python -B benchmarks/steps.py .local/preloaded compact newrun --memory
python -B benchmarks/steps.py .local/core-repeat compact newrun --core --repeat-cases n10 n100 n1000 n10000
```

Here newrun is an unused label for the candidate. The archived run used budget. Both RF versions run through the existing differential suites plus 100 bounded updates per version. For upstream acceptance and unit runs see [integration](../tests/integration/README.md).

The AST experiment loads source text once and alternates the two adapters over twelve trials. Every call creates new tokens, statements and containers. The timed intervals cover statement materialization, block assembly including source assignment, and validation. Configuration runs separately. The total is the median of per-trial sums. No validated object is reused. The process-level checks for complete models and tokens use the same protocol as the prior release.

The cache experiment uses 64 equal-size 256 KiB suites with long deterministic hexadecimal comments, a total of 16 MiB. Every suite except the last depends directly on the last. The script checks the exact event list and names. Twelve processes each run the original default and the three candidate limits. The candidate order rotates. Each worker starts once, scans twice, then clears the index. The first and clean scan both include model construction for every delivered event. Measure peak separately from post-refresh working set. This is a synthetic low-compression stress case. The default memory measurement still uses the unlimited setting. For the resize experiment, ten new workers per project build an index on unchanged Helsinki, Spryker and generated files. Each trims to half its actual encoded size after an unbounded refresh. The next update operates within the limit. The last two updates refill and then verify a clean cache. All outline digests must match the full Python parse. RSS includes those caller-owned outlines.

The before data is under results/budget/before. The default index control comes from results/compact/after/memory. Paired data and integration runs are under results/budget. The extension, differential, Criterion and standalone measurements are under results/next/budget.

## 0.6.0 memory and complete models

To verify the recorded trials and reconstruct the tables, run `python -B benchmarks/compact_report.py .local/new-compact-tables`. The original data lives under results/compact and results/next/compact. The report also checks the 0.5.0 inputs, hashes, paired positions, output counts and outline digests. For a full archive check use scripts/check_results.py. The report requires only the tracked records and Python standard library.

The following commands use the development installations for 0.5.0 (refresh) and 0.6.0 (compact), with matching archived hashes. A fresh reproduction needs separate Release installations and matching labels. The build driver scripts/round.py requires a full Git clone for the original Rust tokenizer revisions, pinned input checkouts, generated suites and the separate RF 7.5.1 installation. Use new run paths and labels.

```powershell
python -B benchmarks/small_files.py .local/old-stages refresh --profile --probes
python -B benchmarks/read_paths.py .local/new-paths.json refresh
python -B benchmarks/index_memory.py .local/old-memory refresh
python -B benchmarks/index_memory.py .local/new-memory compact
python -B benchmarks/refresh.py .local/new-compact-refresh compact --modes one four filter
python -B benchmarks/small_files.py .local/new-stages compact --profile
python -B benchmarks/steps.py .local/new-compact-model refresh compact --all-sizes
python -B benchmarks/steps.py .local/new-compact-core refresh compact --core --all-sizes
python -B benchmarks/steps.py .local/new-compact-focused refresh compact --focused
python -B benchmarks/steps.py .local/new-compact-repeat refresh compact --repeat-cases helsinki n1000 stress
```

Each memory case uses ten independent processes per wheel. Each worker preloads the caller's paths and dependency mapping, builds the index, scans once with no changes, then clears it. At each checkpoint it collects Python garbage, records working set, private memory where available and process peak. RSS growth is the median of within-process differences between the unchanged scan and the initial sample. Peak is the maximum process high-water mark through the unchanged scan. Neither number directly measures live Rust allocations. Encoded payload sizes exclude paths, graphs, spare capacity and temporary decode buffers.

The flat case uses 10,000 generated suites. The dependency case links each of the last 9,992 suites to all of the first eight. The large case uses 1,064 Spryker files. The change experiment follows the 0.5.0 protocol below. Three-way complete model and tokenizer runs compare the unmodified RF parser, 0.5.0 and 0.6.0 in one process. Each backend occupies each position four times in twelve trials. The isolated measurements retain the original Python reference for historical comparison.

The small-file probe operates on 1,000 known regular paths and checks all normalized text. It is diagnostic only. The public entry point also handles short or stale reads, custom paths and streams. The instrumented stage measurements materialize intermediate lists and are reported separately from complete parser times.

The final command runs a separate 24-round comparison of three cases with conflicting results or a potential regression. Each implementation takes each position eight times. The 12-round experiment remains intact. Performance tables report the two experiments separately.

## 0.5.0 project refresh

Regenerate the committed tables from archived JSON using `python -B benchmarks/refresh_report.py .local/new-refresh-tables`. To check the entire archive, use `python -B scripts/check_results.py`. These checks are independent of live timing and the three source checkouts.

For fresh measurements, prepare the pinned corpora and the two Release installations. In the original development workspace the labels bounded and refresh select 0.4.0 and 0.5.0. Each resolves to .local/install-LABEL with matching extension hashes in results/next/LABEL/release/environment.json. On a new checkout build the corresponding revisions with distinct labels and prepared data. Use unique output basenames for each run. The original installations and local writable fixture copies are excluded from Git.

```powershell
python -B benchmarks/refresh.py .local/new-control bounded --modes python bounded filter notified
python -B benchmarks/refresh.py .local/new-current refresh --modes one four filter
python -B benchmarks/steps.py .local/new-core refresh --core --all-sizes
python -B benchmarks/steps.py .local/new-focused refresh --focused
python -B benchmarks/steps.py .local/new-model refresh --all-sizes
```

Each dataset and mode runs in its own process. We take ten samples of each state. The input is a complete ordered path list. Every hundredth file starting at zero is replaced by a private fixture with a fixed-width A or B test appended. Both variants have identical sizes and modification times. No upstream files are edited. Converting the model to an outline and copying the previous outline dictionary are timed. File enumeration, fixture mutation, explicit GC and final digest checks are outside the timer.

- python and bounded rebuild the full outline with RF and 0.4.0 respectively. The notified control uses 0.4.0 and an externally supplied complete change set. Discovery costs are excluded for this control.
- filter reads every file in Python, compares exact bytes and uses the selected wheel to rebuild only changed suites. one and four use ProjectIndex with that many readers. All return the same outline for a given variant.
- cold starts with an empty application index. clean reads an unchanged project. edited processes the opposite variant. OS filesystem caches are uncontrolled. Each worker peak covers all its states and trials. Mode timings are independent and sensitive to scheduling. The driver does not simulate an actual IDE or resource graph.

The committed report verifies all 510 digests and the parsed counts against the RF reference before comparing elapsed times. Preserve a fresh run separately and adjust the report inputs in a separate working copy if comparing new labels. Never overwrite reference archives.

The three steps.py runs provide independent checks of full work without the index. Both implementations execute in the same process, each taking the first position six times in twelve rounds. The core comparison consumes Python Token objects from normalized strings. The model comparison reads files and counts validated sections. The focused tests repeat a single keyword-body pattern 1,000 times in a string. Per-run checksums supplement the full differential tests. Memory peaks come from separate processes in the original measurement driver.

## Original baseline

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

## 0.2 optimization rounds

The archive under results/next contains four independent runs. The order is scan, tokens, semantics, reuse. Each directory records the hashes of the tested sources in inputs.json. The revision field of the benchmark environment is the Git HEAD **before** committing the working tree and its results. The wheel record and extension and adapter hashes identify what actually ran. The original baseline and the 0.1.0 wheel remain unchanged.

For an offline rerun use the pinned corpora, Cargo cache, full Git history with 8b89139 and a34732b, and an installed RF 7.5.1 under .local/released. From Windows with the development environment prepared, use a new run name for every build.

```powershell
. .\scripts\dev.ps1
python -m pip install --no-deps --target .local/released robotframework==7.5.1
python -B scripts/round.py repeat01
python -B scripts/check_next.py repeat01
```

Skip installation if that local reference exists. The runner creates dist/repeat01, .local/install-repeat01 and results/next/repeat01. It runs Rust checks and builds a locked Release wheel, verifies archive members, then checks both RF references and the batch API. Benchmarks start after the correctness checks finish. The driver fails if the comparison count changes, a mismatch occurs or the source changes mid-run. The earliest three runs used pytest on the pinned checkout, the final run also records pytest with the release installation. Both exhaustive differential suites run on every build.

native_compare.py compiles three tokenizer versions with rustc -C opt-level=3. It checks the full debug representation before 24 rounds in a balanced order. The pre run included a second copy of the old implementation, and scan-check is the preflight after changing the scanner. Each full run also preserves 20 samples per Criterion workload. The constructor and string repetition probes are in results/next/probe. text_reuse.py estimates object sizes without predicting process RSS.

For the following six-way comparison install the previous portable wheel into .local/portable-check and keep every round under .local/install-NAME. The steps script verifies each build's binary path and, for named rounds, both hashes. Python is included automatically. The focused experiment uses 1,000 repeated statements with no file I/O. The full model experiment reads actual paths. The core experiment preloads the inputs and materializes all raw RF tokens, counting them only after construction. Samples are balanced across positions in the same interpreter. Each implementation processes each workload 12 times.

```powershell
python -B benchmarks/steps.py .local/new-focused v2 scan tokens semantics reuse --focused
python -B benchmarks/steps.py .local/new-paired v2 scan tokens semantics reuse
python -B benchmarks/steps.py .local/new-core v2 scan tokens semantics reuse --core
python -B benchmarks/iterations.py .local/new-charts scan tokens semantics reuse
```

The last command reads the **archived** paired, paired-core and focused records in results/next. It validates trial counts, positions, checksums and dataset identities before exporting CSV files and SVG. Isolated RSS uses the maximum process high-water mark. The paired experiment shares a process and is used for timing only. Running these checks from the source ZIP works with the archived data. Rebuilding the historical native controls needs Git history.

## 0.2.1 stream follow-up

The original six-way experiment and a separate three-way repeat both showed a Spryker regression for raw Token iteration. In a dedicated diagnostic process, gc_probe.py alternates normal and disabled cyclic GC over ten trials. Its output is a diagnostic with a checksum. Production code keeps the caller's GC state intact. stream applies bounded object conversion to the raw iterator only, preserving entire logical statements. The same full Release gate applies.

```powershell
python -B benchmarks/steps.py .local/repeat-core v2 reuse --core
python -B benchmarks/gc_probe.py .local/before-gc.csv reuse
python -B benchmarks/gc_probe.py .local/after-gc.csv stream
python -B benchmarks/steps.py .local/check-stream-core v2 reuse stream --core
python -B benchmarks/steps.py .local/check-stream-focused v2 reuse stream --focused
python -B benchmarks/steps.py .local/check-stream-model v2 stream
python -B benchmarks/iterations.py .local/stream-charts stream
```

The three-way full model run has 12 rounds per implementation. Core and focused runs add the previous implementation for 16 rounds and include the cost of constructing every Python Token. The final command rebuilds the report from results/next/stream, core-repeat, stream-model, stream-core and stream-focused. See scripts/check_results.py for a non-destructive archive audit.

## 0.3.0 small suites

The wheel labels stream, handle and sections refer to 0.2.1, 0.2.2 and 0.3.0 respectively. The two new wheels passed the same full scripts/round.py gate. Use the same reference checkouts, generated suites and matching installed packages as in previous experiments. Run from the repository root with a fresh output name each time.

```powershell
. .\scripts\dev.ps1
python -B benchmarks/small_files.py .local/diag-stream stream --profile --probes
python -B benchmarks/small_files.py .local/diag-handle handle
python -B benchmarks/small_files.py .local/diag-sections sections
python -B benchmarks/steps.py .local/diag-memory stream handle sections --memory
python -B benchmarks/steps.py .local/diag-core stream sections --core
python -B benchmarks/steps.py .local/diag-models stream handle sections
python -B tests/section_matrix.py .local/section-check
python -B tests/preloaded.py .local/preloaded-check
python -B benchmarks/validate_models.py .local/validation.json sections
python -B benchmarks/small_report.py .local/small-charts
python -B benchmarks/first_file.py .local/startup-paired.json sections
python -B benchmarks/measure.py .local/fresh-python --modes python
python -B benchmarks/worker_report.py .local/worker-tables
```

The first run creates fresh profiles. The original profiles are stored separately under results/small/before. The probe compares 1,000 FileReader reads and a path check with 1,000 reads and a regular-file check on an open descriptor. It rotates order across ten rounds. All stage runs use the complete 10,000-file dataset. Instrumentation explicitly consumes the statement iterator, resolves the source path outside block assembly, and executes RF validation. For handle and sections the descriptor check is included in the read stage. Compare the per-trial sum of read and source_path across builds. The stage table uses nanoseconds. Stage medians do not add up to the median total. Use the paired timings for end-to-end conclusions.

The memory experiment constructs fresh validated models from preloaded Unicode strings without reading paths in the timed loop. It has no AST cache. The models experiment parses source paths and includes the source attribute. Python and all three wheels run 16 times each in both comparisons. The raw tokenizer experiment compares Python and two wheels in 12 rounds. The paired table reports median, median of the lower and upper halves, CPU time and round wins against Python. RSS is measured in separate workers. The small_report.py script audits the archived datasets, trial order and counts, binary hashes, checksums and section matrix, then rebuilds the CSV and SVG files. No historical measurements are rewritten.

tests/preloaded.py performs a separate full model and round-trip comparison for all 10,000 in-memory inputs. validate_models.py isolates visitor overhead using the same 1,000 valid RF models for both validators. It compares the complete frozen structure after each trial outside the timed region. Malformed inputs and error-producing nodes are checked separately by the differential and section matrix suites.

An additional current-session Python worker control is archived under results/small/python. Compare its maximum per-process working set with results/next/sections/release while retaining the original results/baseline figures. The independent first_file.py experiment runs Python and the 0.3.0 wheel in new interpreter processes in alternating order, using the same PYTHONPATH. Startup includes imports, the first validated model, checksum output and process exit. The filesystem cache is uncontrolled. worker_report.py reads the archived controls and regenerates both tables.

To audit the archived data and regenerate the figures use `python -B benchmarks/report.py results .local/regenerated` with a fresh destination. It validates all four sets of group trials, the paired checksums, the input fingerprints and both full differential summaries. The CSV uses nanoseconds for totals and milliseconds for latency and stage columns. The Python baseline report contains run-specific commentary for this one Windows host.

## Comparing model consumption with and without a list

Use separate output names and the matching local Release installations. The archived `sections` and `bounded` labels identify 0.3.0 and 0.4.0 respectively. The build gate requires the Git history of both original Rust tokenizers. The report only needs committed records.

```powershell
. .\scripts\dev.ps1
python -B benchmarks/model_batches.py .local/previous-batch sections --modes probe manual eager
python -B benchmarks/pool_cost.py .local/previous-pool.json sections
python -B tests/iter_parity.py .local/new-iterator
python -B benchmarks/window_pool.py .local/scan-pool.json bounded
python -B benchmarks/model_batches.py .local/current-batch bounded
python -B benchmarks/batch_report.py .local/batch-tables
```

Each dataset and mode runs in a fresh process for 10 consecutive trials. Time from the start of consumption through the first validated File and the complete loop. Start after imports and path enumeration, using ordinary file reads, no AST cache and uncontrolled OS file caching. All consumers check the source of every model and sum the section counts. The consumer releases its own reference after each check. The full-list producer necessarily retains all models. The manual control passes 32 paths to get_models per call. The parallel iterator uses the same window size and 8 scanning threads. The serial iterator and original RF loop request one result at a time. Windows peak working set includes interpreter and allocator state and is cumulative across trials in that worker. Report the maximum per worker. Comparisons between separate workers may include changes in disk and CPU conditions.

The one-off probe takes working-set snapshots during an instrumented equivalent of get_models. The snapshots include prior allocations. The pool_cost.py diagnostic times native counts. The window_pool.py diagnostic runs the same 0.4.0 scan and Python token conversion with a fresh pool per window, one reused pool per trial, and no pool. Both use the same 1,000 preloaded texts in 12 interleaved rounds. Neither diagnostic is used as a model speedup. The batch report rebuilds the archived CSV and SVG files, verifies labels and binary hashes, checks ordered stream parity, and includes the standard seven-dataset Release measurements.
