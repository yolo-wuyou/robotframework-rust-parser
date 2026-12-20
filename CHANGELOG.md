# Changelog

## 0.8.2rc1 · [GitHub pre-release](https://github.com/yolo-wuyou/robotframework-rust-parser/releases/tag/v0.8.2rc1)

- Verified wheels for CPython 3.10 through 3.14 on Windows x64, macOS arm64 and Linux x86-64, plus the source distribution. See the [checksums](release/0.8.2rc1.sha256).
- Added a read-only check and a PyPI-only option for existing GitHub assets. Both validate the reviewed manifest before the upload job can run.

### Packaging preparation

- Prepared a [GitHub pre-release draft](release/0.8.2rc1.md), package description and isolated source build. Kept the 0.8.1 parser, API and Robot Framework dependency range.
- Verified installation of the Windows CPython 3.12 wheel and the source distribution in separate virtual environments. Rechecked both RF versions across 624,145 comparisons.
- Added a manual workflow for 15 wheel targets, strict package validation, OIDC publication and a clean PyPI installation check. The default run builds only.

## 0.8.1 public source

- Opened the [public source repository](https://github.com/yolo-wuyou/robotframework-rust-parser) for the experimental parser. See the [build and usage instructions](README.md).

- Recorded the planned repository under the maintainer’s personal GitHub account.

- Credited yolo-wuyou as maintainer and added a private reporting address to [Security](SECURITY.md).

- Revised both READMEs around a source build, a two-file example and measured workspace refresh times. CI now checks the examples against the installed wheel.
- Added contribution and security guidance, bug and pull request templates, and a checklist for publishing source. Parser code, dependencies and the 0.8.1 benchmark inputs are unchanged.

## 0.8.1 local candidate

- Batched staged parallel reads by actual input length with a bounded prefix per worker. Restored manifest order before handling errors or allocating the staging budget.
- Added 99,924 zero-budget differential comparisons across two RF versions. Tested late read failures and retries over 541 files, and added both staging checks to CI.
- Added paired Release scans and an edit replay using the static public Resource graphs from Helsinki and Spryker. The four-thread full-spill scan of 1,000 files took 16.48 ms, down from 32.59 ms in 0.8.0.

- Retained the initial upstream timer failure on both backends and two subsequent clean full-suite runs. See the [0.8.1 acceptance report](docs/WINDOWS.zh-CN.md).
- Added a matched Release probe for staged and memory-only scans with full and zero quotas.

## 0.8.0 local candidate

- Added opt-in `staging_dir` scratch storage (`src/index/staging.rs`) and bounded scan windows for `ProjectIndex`, cutting 64 MiB manifest first-event RSS growth by 86.3% and peak RSS by 47.0% while preserving single-read frozen payloads, zero-leak handle cleanup and rollback on errors or early close.
- Added opt-in `cache_policy="cost"` with per-file model rebuild timing (`rebuild_ns`) and exact 128-bit `ns/byte` admission ranking, cutting Spryker half-budget clean refresh time by 49.3% and Helsinki by 34.0% while keeping default `"size"` untimed.
- Added `tests/test_staging.py` and `tests/staging_parity.py` (100-cycle oracle replay on both RF versions, 5,322 comparisons, 0 mismatches; 524,222 total comparisons across both RF versions) plus `benchmarks/staging_report.py` and `docs/STAGING.zh-CN.md`.
- Recorded in-flight working sets on a 64 MiB manifest and timed real RF model rebuilds per input before changing cache admission.

## 0.7.1 local candidate

- Dispatch leaf validation using RF node fields. Keep all validate calls and verify the assumed schema on both RF versions.
- Repeat the differential and Release runs independently of 0.7.0, checking visitor counts against the change in abstract base class checks.

## 0.7.0 local candidate

- Added optional ProjectIndex.max_cache_bytes, live resizing, evicted_files and Rust Snapshot.trim. Evicted entries keep their identities and force a safe reparse on the next scan.
- Added direct construction of flat RF containers with upstream nested parsers, statement resolution after template conversion and exception-safe validation traversal.
- Added budget replay on both supported RF test versions, including equal-size edits and dependency propagation.

- Added fresh-statement AST timing and a reproducible, low-compression working-set benchmark with independent worker processes.
- Measured immediate trimming and refilling on both public projects and 10,000 generated suites. Recorded a separate repeat of short workloads and the complete 0.7.0 integration runs.

## 0.6.0 local candidate

- Replaced per-edge path copies with snapshot-local dependency numbers and used compact event codes at the PyO3 boundary.
- Added selective lossless LZ4 storage. ProjectIndex.stored_bytes reports payload size while cached_bytes continues to report original length. Snapshot.content offers a temporary decoded view alongside the existing borrowing API.
- Reduced file handling overhead for concrete pathlib paths and avoided unnecessary lexer probes for settings, names and plain nested calls. Kept RF validation and diagnostics.
- Added boundary, stale size, short read, compressed edit, rollback and dependency reorder tests. Reran 509,224 differential checks and 60 independent index workers.
- Replayed 100 manifest changes with each RF version. All 4,516 additional comparisons against a separate Python dependency closure matched.

## Index memory and small file baseline

- Recorded independent 0.5.0 workers for flat and dependency-heavy manifests and Spryker. Added path read probes and profiled the complete model API on 10,000 suites.

## 0.5.0 local candidate

- Added ProjectIndex and FileChange for explicit workspace refreshes. Rust compares exact source bytes, supports ordered parallel reads, and follows caller-supplied dependencies through cycles.
- Kept the last committed snapshot across read and decode errors or an early close. Changed inputs yield fresh RF models. The index stores source bytes and dependency information in memory.
- Verified 509,224 differential comparisons, 510 outline results and 297 upstream parsing acceptance cases. The upstream unit control failed the Windows timer assertion. The candidate passed 2,463 unit tests and both runs skipped one Python-version-specific case.
- Published measurements in the local archive for three working sets and seven full-parse workloads. Hash checks now cover the additional Python module.

## Workspace refresh baselines

- Recorded ten rounds of full rebuilding, byte-based Python filtering and caller-supplied changes on three datasets. Verified matching outlines across same-size edits with identical modification times.

## 0.4.0 local candidate

- Added iter_models for ordered consumption with single-file reads by default and optional parallel scanning in bounded batches.
- Added a caller-owned Rust BatchPool. The Python iterator releases staging references while yielding validated RF models and reuses one pool across batches.
- Verified 409,300 differential comparisons and 297 upstream parsing acceptance tests. Added regression coverage for early close, generator-owned streams, read failures and language isolation.

## Batch diagnostics

- Measured full list retention, time to first model, manual 32-file batches and repeated pool creation before adding a streaming batch API.

## 0.3.0 local candidate

- Added isolated runs of RF's complete Python unit suite and its 297 parsing acceptance tests. Recorded both setup failures and reference clock failures and a standalone timer probe.
- Verified 320,372 differential checks. Compared path-based and preloaded models, isolated validation, repeated cold starts and new Python memory controls. Added regeneration checks for all new CSV and SVG output.
- Recognized canonical section headers in Rust with a file and language guard. Preserved upstream handling of malformed, remapped and localized sections.
- Specialized traversal of ordinary RF blocks while retaining the validation context and nested branch traversal. Added side-by-side visitor tests and 600 generated multi-section cases per RF reference.

## 0.2.2 experiment

- Reused regular-file metadata at read time and isolated default language maps for each parse. Retained upstream handling of custom paths, user streams and configured languages.

## Small-file investigation

- Added stage timing for actual suite contexts, source metadata, model assembly and validation, plus a paired file metadata experiment.

## 0.2.1 local candidate

- Materialized raw tokens in bounded groups without changing process-wide GC settings. Preserved caller-owned token lists and whole continuation chains. Added resume-position property tests and dedicated regression measurements.

## 0.2.0 local candidate

- Added a six-way, same-interpreter comparison for core and end-to-end parsing. Retained separate process memory measurements.

- Reused short, immutable text within large conversion chunks and retired temporary lists earlier on confirmed model paths. Added mutation isolation checks across rows and files.
- Added native assignment target recognition, VAR option classification and guarded RETURN prediction. Restored original data cells outside supported contexts and resolved late template settings before emission.
- Bound the RF token factory once per adapter, deferred unused indentation objects, and avoided ephemeral EOS objects on single-statement model paths. The public token iterator still produces RF EOS objects.
- Reused a logical statement buffer, removed redundant terminal pipe cells and added an ASCII whitespace path. Added counterbalanced native comparisons and pinned each Release worker to its measured wheel.

## 0.1.0 prototype

- Pinned the reference parser and two public corpora. Documented compatibility and test boundaries.
- Added a deterministic generator, isolated Python benchmarks, profiler, semantic comparison harness and the original Windows measurements.
- Implemented the Rust scanner, ordered batch processing, plain call classification and six compatible PyO3-backed Python entry points.
- Verified the six entry points against the pinned parser tests and recorded per-corpus differential outcomes.
- Reduced intermediate allocations and reused confirmed single-call boundaries when building RF statements. Kept the first experiment for comparison.
- Added final wheel verification, exception-prefix comparisons, batch parity checks, paired measurements, bilingual documentation and a Windows-first CI matrix.
