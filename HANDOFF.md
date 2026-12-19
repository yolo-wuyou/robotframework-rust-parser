# 后续交接

优先阅读 [0.2.0 验收](docs/ITERATIONS.zh-CN.md)和[后续建议](docs/OPEN_SOURCE.zh-CN.md)。结果目录 results/next/paired、paired-core、focused 分别对应完整模型、公开原始分词和定向测试。scripts/check_results.py 会重建旧图与新图，检查本地链接。所有试验保持独立输出名称。

阶段 10 代码与 Release 数据在 results/next/reuse。scripts/dev.ps1 在当前工作区优先选择 .local/install-reuse 中已归档的构建。改源码后须在新目录构建并选择对应 wheel，避免测试旧扩展。scripts/round.py 会自动隔离新构建。已有两套 RF 对照分别是 .local/refs/upstream/src 和 .local/released。

阶段 9 的首个 0.2.0 构建安装在 .local/install-semantics。新分类源码位于 src/semantic.rs，契约见 docs/ARCHITECTURE.md 及 tests/test_semantics.py。阶段 8 不含这些分类测试。

阶段 8 的隔离安装为 .local/install-tokens。benchmarks/steps.py 通过不同包名加载 wheel，核对扩展路径与哈希后在相同解释器内交错记录。scripts/check_next.py 按运行名核对归档、wheel 和完整输出计数。

阶段 7 已完成。scripts/round.py 需要新的运行名，构建、双 RF 全量差分、批量测试、Criterion 与七组 Release 测试顺序执行。scan 安装在 .local/install-scan。只使用新目录，不覆盖旧结果。原生交错实验需要含 8b89139 和 a34732b 的 Git 历史。

以此目录为独立 Git 根目录。固定版本见 refs.json，检出在 .local/refs，虚拟环境在 .venv，项目工具在 .local/cargo 和 .local/rustup。不得直接改动上游。Windows GNU 使用 .local/toolchain/mingw64/bin 中配套的 as 和 dlltool。已有工作区执行 `. .\scripts\dev.ps1` 即可选择本地环境。

## 当前状态

已完成六阶段原型和四次后续优化。0.2.0 的目标安装为 .local/install-reuse，交付 wheel 在 dist/reuse。早期构建仅供对照，dist/semantics 中同版本名的 wheel 为中间实验。源码版和 wheel 的使用方式见 README.zh-CN.md。Git 未配置远端，本地提交使用 Parser Development 的占位身份。

原始数据和上游验证记录均纳入版本库。results/baseline 对应首次基线，results/python-controls 对应 Python 优化及缓存，results/rust-v1 和 results/rust-v2 为两次实现，results/paired 为交错复核。请始终向新目录写入复测。图表脚本只从归档读取，命令见 benchmarks/README.md。

## 复核入口

```powershell
. .\scripts\dev.ps1
git status --short
python -B scripts/check_results.py
cargo test --release --offline --locked
python -B -m pytest -q
python -B tests/upstream.py rust .local/recheck-upstream.json
python -B tests/differential.py .local/recheck-files
python -B tests/batch_parity.py .local/recheck-batches
python -B benchmarks/report.py results .local/recheck-report
```

不要将原生计数指标和完整建模混用。完整上游测试和跨平台验证待补。提交 Issue、PR、推送和发布均未授权。
