# Draft for upstream discussion

**Proposed title**  Add reproducible parser performance coverage for #5616 and evaluate an opt-in tokenizer

**Status**  Local proposal only. No upstream branch, PR or issue comment has been created.

## Motivation

[Issue #5616](https://github.com/robotframework/robotframework/issues/5616) asks how to reduce repeated parsing costs for tooling. The first upstream change I would propose is a small benchmark and a set of differential fixtures. This makes it possible to evaluate several implementations against the same parser contract without making compilation a requirement.

## Proposed scope

- Add a developer benchmark of validated suite, resource and initialization models, including process startup and repeated runs. Fetch public projects at explicit revisions only on request.
- Add regression coverage around empty pipe cells, continuation-only statements, Unicode offsets, late templates, inline IF, invalid UTF-8 and model round trips.
- Consider a follow-up Python optimization for dispatch of ordinary calls. Keep the Rust wheel in an independent repository during evaluation. No change to default installation, import behavior or CLI parser selection.

## Evidence from the external prototype

The [0.8.1 report](WINDOWS.zh-CN.md) records [624,155 comparisons](performance/windows/parity.csv) across RF 7.5.1 and the pinned development tree, with no observed differences. This total includes repeated inputs, multiple entry points and cache behavior. The latest [integration checks](../tests/integration/README.md) passed all 297 parsing acceptance cases on each backend. A timer assertion failed on both in the initial full unit run. Two complete repeats passed with one version-specific skip on each backend.

The [public project replay](performance/windows/edits.csv) compares a Python byte cache with a four-reader native index on identical static dependency graphs. It measures the combined tool workflow. The proposed upstream benchmark should separate this workload from single-model parsing and avoid requiring the external index.

### Earlier experiments

The 0.7.1 [validation comparison](performance/leaves/ast.csv) uses the same RF validation rules and all original object types. On Spryker, 128,342 visitor calls were preserved and the measured validation median went from 157.60 ms to 124.75 ms. Full path-to-model timings on this project changed direction across two runs. The measured saving applies to the validation stage. This change relies on the RF 7.5 schema. Consider measuring it separately in the upstream Python visitor with a schema regression test before proposing a public interface change.

The [0.7.0 experiment](BUDGET.zh-CN.md) isolates statement construction, flat block assembly and validation with new objects on every iteration. Its regression tests compare visitor order and ancestor context and exercise validation failures inside nested branches. The bounded workspace cache belongs to the external tool. It can produce additional invalidations when prior source bytes have been evicted.

The [0.6.0 measurements](COMPACT.zh-CN.md) include a 12-round comparison of the original implementation and both recent wheels. Reading and building 10,000 complete models took 2,554 ms with RF, 1,844 ms with 0.5.0 and 1,379 ms with 0.6.0. This test disabled the workspace index. The prototype uses an open file descriptor for concrete pathlib paths, preserves the input object's identity and tests short reads and incorrect size reports. This approach needs independent evaluation on network volumes and non-Windows hosts. The external memory measurements use separate workers and a caller-supplied dependency graph. Graph storage and compression are outside the proposed upstream change.

The separate 0.5.0 [workspace experiment](REFRESH.zh-CN.md) measured the cost of rebuilding an outline after fixed-size edits. For 100 edits among 10,000 generated suites, Python byte filtering with the same parser took 717 ms and a four-reader index took 161 ms. A control with externally known edits using 0.4.0 took 93 ms, excluding detection. These figures apply to repeated work with a prior outline. Keep file selection and caller-owned dependency tracking outside the proposed upstream patch. The external package matched 509,224 differential checks across two RF versions.

On Windows 11 x64, CPython 3.12.10, RF 29ebd9a and the pinned public projects, the original 0.1.0 ten-trial counterbalanced experiment measured these median path-to-model times. This run also measured the lower-cost Python alternative.

|Corpus|Python|Python dispatch control|Optional native front end|
|---|---:|---:|---:|
|Helsinki, 51 files|122 ms|112 ms|87 ms|
|Spryker, 1064 files|2391 ms|2021 ms|1249 ms|

Version 0.2.0 additionally recognizes assignment targets and selected VAR and RETURN statements. The Python package creates the original RF objects and reuses RF grammar and validation. Pure native token counts are excluded from these numbers. Performance varies by file size and trial order. Memory savings have not reached 20% across the workloads.

## Historical verification and remaining risks

The external 0.4.0 experiment adds an opt-in iterator over complete models. It reuses one local Rayon pool across bounded windows when requested. This is useful for tools that release each model after inspection. The [batch report](BATCHES.zh-CN.md) includes the cost of a plain Python loop and hand-written chunking. Savings compared with retaining a full list do not establish a general memory advantage over the upstream API. The iterator and its Rust dependency are outside the proposed benchmark patch.

In a [16-round interleaved comparison](performance/small/paired.csv), version 0.3.0 reduced the median time for 10,000 small suite paths from 3,685 ms in Python to 2,253 ms. In that same experiment version 0.2.1 took 3,282 ms. Most of the reduction came from reusing metadata on open files and preparing independent default language tables in the Python adapter. The optional Rust code now recognizes six canonical section headers under guarded conditions. The [memory and startup data](SMALL_FILES.zh-CN.md) still indicate limits on common workloads. Any upstream file handling change needs explicit tests for paths replaced during parsing and for custom path types.

The earlier 0.2.1 run used bounded conversion in the public raw tokenizer. In a [12-round model comparison](performance/stream/models.csv), Python and the prototype took 129.53 and 77.59 ms for Helsinki, 2,165.52 and 1,061.90 ms for Spryker. The prototype's Spryker model time was very close to that of 0.1.0 in this run. Its [raw-token throughput](performance/stream/tokens.csv) improved across both projects. The stresses of per-file I/O remain visible for the 10,000-file case (1.23×). No interpreter-wide GC settings change in the package.

The [0.2.0 external measurements](performance/iterations/paired-iterations.csv) include 12 interleaved trials per implementation. Median path-to-model time changed from 121 to 65 ms on Helsinki and from 2,349 to 977 ms on Spryker, comparing unmodified Python with the prototype. The generated 10,000-file input improved by only 1.21×. The six-way trials report only equal-output token or model workloads. Native count-only figures remain in the independent benchmark archive.

The earlier prototype passed 327 parsing tests. It matched 99,926 comparisons on 12,491 source files for each of two RF versions, including 20 matching exceptions per version. Batch, multi-section and preloaded-model checks bring the total to 320,372 comparisons. The upstream unit tests use a separate process to redirect imports only in the test runner. The differential runner imports both implementations together. Independent experiments and detailed data are available in this working tree. No claim is made about the full upstream acceptance suite.

The [integration runner](../tests/integration/README.md) exercised the full Python unit suite and the parsing acceptance directory in isolated archives. Both backends passed all 297 parsing acceptance tests. The wheel passed 2,463 unit tests with one Python-version skip in each of three runs. The Python control passed initially, then failed TestTimer.test_time_left twice. A separate 100-trial probe reproduced the reference timeout discrepancy after 10 ms sleeps on Windows. These results cover the test adapter. There is no package-level CLI interception.

Before opening a PR, obtain maintainer feedback on the benchmark location and whether a native dependency is desirable. Prepare a small topic branch in a writable fork, run invoke format, the full upstream unit and acceptance suites, and test across supported Python versions, operating systems and alternative interpreters. Avoid distributing third-party fixtures or untrusted serialized caches. Decide whether maintaining a second lexer is warranted given the lower-cost Python improvement.
