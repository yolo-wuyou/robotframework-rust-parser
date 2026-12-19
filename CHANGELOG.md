# Changelog

## Unreleased

- Pinned the reference parser and two public corpora. Documented compatibility and test boundaries.
- Added a deterministic generator, isolated Python benchmarks, profiler, semantic comparison harness and the original Windows measurements.
- Implemented the Rust scanner, ordered batch processing, plain call classification and six compatible PyO3-backed Python entry points.
- Verified the six entry points against the pinned parser tests and recorded per-corpus differential outcomes.
- Reduced intermediate allocations and reused confirmed single-call boundaries when building RF statements. Kept the first experiment for comparison.
- Added final wheel verification, exception-prefix comparisons, batch parity checks, paired measurements, bilingual documentation and a Windows-first CI matrix.
