# Contributing

Thanks for helping test the parser. A small input that demonstrates a difference from Robot Framework is especially useful. English and Chinese reports are welcome.

欢迎使用中文或英文反馈问题。请提供脱敏后的最小输入、使用的接口、RF 与本项目的版本，以及预期和实际结果。涉及漏洞时请按[安全政策](SECURITY.md)私下报告。以下命令从[中文首页](README.zh-CN.md)所建的虚拟环境开始执行。

## Report a problem

Start with a synthetic suite, resource or initialization file. Include the exact command or Python call, operating system, Python version, Robot Framework version and parser commit. Show the result from `robot.api.parsing` alongside the candidate result. For workspace problems, include the file list, dependency edges and update order. Do not post customer files, credentials, private paths or security findings. See [Security](SECURITY.md).

## Work locally

Start with the [source build](README.md) in a clean virtual environment. Install the development tools and run these checks from the repository root. Cargo may need to fetch dependencies on first use.

```sh
python -m pip install -r requirements-dev.txt
python -B scripts/check_results.py
python -B tests/readme_examples.py
cargo fmt --check
cargo test --release --locked
cargo clippy --release --locked --all-targets --all-features -- -D warnings
```

The archive check rebuilds the tables and charts using the standard library. It does not measure the code in your working tree.

After editing the native module or the Python adapter, rebuild and reinstall the wheel before testing. Use a different build directory for each iteration. The example assumes Robot Framework 7.5.1 is already installed.

```sh
python scripts/build_wheel.py --out dist/change-01
python -m pip install --force-reinstall --no-index --no-deps --find-links dist/change-01 robotframework-rust-parser
```

## Check compatibility

`benchmarks/corpus.py` uses Git to fetch the three public revisions in [refs.json](refs.json) into `.local/refs`. It also creates generated inputs in `.local/generated`. Leave the reference trees unchanged. Use a new output name on each run. The default differential oracle is the pinned RF source checkout.

```sh
python -B benchmarks/corpus.py
python -B -m pytest -q
python -B tests/upstream.py python .local/reference-01.json
python -B tests/upstream.py rust .local/candidate-01.json
python -B tests/differential.py .local/diff-01
```

For changes to batch, iterator or index behavior, also run the corresponding checks. The last two commands cover cost-based retention, rollback and scratch replay.

```sh
python -B tests/batch_parity.py .local/batch-01
python -B tests/iter_parity.py .local/iter-01
python -B tests/index_parity.py .local/index-01
python -B tests/manifest_parity.py .local/manifest-01 --threads 1
python -B tests/budget_parity.py .local/budget-01 --threads 4
python -B tests/staging_parity.py .local/staging-01 --threads 4
python -B tests/index_parity.py .local/spill-01 --staging
```

For a second pass using the installed RF release, start a shell with the same virtual environment and no checkout on `PYTHONPATH`. Set `RF_TEST_INSTALLED_VERSION` to `7.5.1` and use fresh output paths. See the [CI matrix](.github/workflows/ci.yml) and [upstream test procedure](tests/integration/README.md). Remote CI results are separate from the local Windows measurements.

## Submit a focused change

- For a compatibility fix, add the smallest failing regression first. Preserve token types, values, Unicode positions, model fields, round trips and exception behavior. Keep failing evidence and existing assertions.
- Prefer safe Rust. Keep global Robot Framework imports unchanged. For index changes, preserve stable order, frozen source bytes and rollback when an iterator is closed.
- For performance work, use a Release build. Record the baseline, input revision, worker count, cache state, number of runs and measured output. Separate token counts, token objects, full models and workspace updates. Keep new results in a fresh directory. See [measurement procedures](benchmarks/README.md).
- Keep private fixtures, local binaries and build directories out of the patch. If dependencies change, update lock files and review [third-party notices](THIRD_PARTY.md).
- In the pull request, explain the user-visible change, list the checks you actually ran, and disclose failures, untested platforms and trade-offs. Update the relevant examples in both READMEs if the public API changes.
