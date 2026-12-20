# 后续交接

阶段 30 已封存 `python -B benchmarks/windows.py results/windows/before-staging staging`，后续使用不同输出目录与 `staging`、新版本两个参数交错对照。

当前本地候选为 **0.8.0**，标签 `staging`。执行 `. .\scripts\dev.ps1` 选择 `.local/install-staging` 及固定 RF 源码。wheel 在 `dist/staging`。先读[0.8.0 中文验收](docs/STAGING.zh-CN.md)、[API](docs/API.md)和[基准复现](benchmarks/README.md)，再执行 `python -B scripts/check_results.py` 复核完整归档。

0.8.0 构建与全量差分在 `results/next/staging`，工作集与成本策略实测在 `results/staging/after-staging`（对照基线 `results/staging/before-leaves` 保留未改）。两套 RF 合计 524,222 项差分（含新增 `tests/staging_parity.py` 的 5,322 项），零差异；Rust 23 项、两套 pytest 各 267 项、327 项上游解析单测、上游解析验收两端 297 项和完整单测两端 2,463 项（各 1 项 Python 3.13 跳过）均退出 0。发布或推送均未授权。

复测须使用全新的标签与目录。`scripts/round.py` 会依次构建 Release、运行双版本完整差分（含 `manifest`/`budget`/`staging`）、验证上游解析单测并采集独立进程和原生数据。`working_set.py` 复测请使用新输出目录。

后续优先事项：在真实编辑器会话回放热点导入和编辑轨迹，评估多平台（Linux/macOS/Windows MSVC 与 Python 3.13+）与其余上游 `atest` 目录；若获授权再推进开源发布或上游最小 PR。

## 0.7.1 历史记录

阶段 28 以 leaves 为基线完成 benchmarks/working_set.py 的 --control 运行。请勿覆盖 results/staging/before-leaves。

该阶段本地候选为 **0.7.1**，标签 leaves。wheel 在 dist/leaves。见[0.7.1 中文验收](docs/BUDGET.zh-CN.md)。

0.7.0 的实现为 88d2907，对照归档为 b819ffb，第一轮基线为 7f3e794。0.7.0、0.7.1 的构建与差分分别在 results/next/budget、results/next/leaves。附加实验在 results/budget、results/leaves。均保留原记录。两个版本各完成 518,900 项比较，未发现差异。上游解析验收和完整单测两端均返回 0，每端有一项单测需要 Python 3.13。保留历史时钟失败。CI 仅本地检查配置。

复测须使用全新的标签与目录。scripts/round.py 会依次构建 Release、运行双版本完整差分、验证上游解析单测并采集独立进程和原生数据。上游集成另见 tests/integration/README.md。发布或推送均未授权。

后续优先回放实际使用者工作区，再决定是否引入按重建开销保留文件或调整暂存方式。上限只限制提交后的编码载荷。不要依赖时间戳或仅凭长度跳过重建，也不要为了减小峰值在交付事件时重读已扫描的输入。

## 0.6.0 历史记录

该阶段候选为 **0.6.0**，本地标签 compact。见[验收](docs/COMPACT.zh-CN.md)、[使用说明](README.zh-CN.md)、[内存与延迟复测](benchmarks/README.md)。旧版安装在 .local/install-compact。wheel 在 dist/compact。用 `python -B scripts/check_results.py` 复核归档。重新构建和实测使用 scripts/round.py 的全新英文标签，不能覆盖 compact 和历史实验。

原始数据分别在 results/next/compact 和 results/compact。常规差分为 509,224 项，补充的连续变更对照为 4,516 项。本轮补充测试另存 results/compact/manifest-pinned 与 manifest-released，后续构建驱动已将它们纳入标准流程。完整单测原版仍因 test_time_left 失败而返回 1，切勿用归档复核代替实时测试。CI 仅本地检查配置。

后续优先评估实际工具的内存预算和变更回放。压缩后的 stored_bytes 只统计载荷。cached_bytes 的旧含义和快照提交时机不变。不要在未设计被淘汰输入事件的前提下加入不透明的内存上限。若继续缩短小文件用时，优先复测读取、词法消费、验证和分配成本，再判断哪部分值得迁移。未授权发布或推送。

## 0.5.0 历史记录

阶段 22 的只读对照在 results/compact/before。复测使用 `python -B benchmarks/index_memory.py .local/new-index-memory refresh`、`python -B benchmarks/read_paths.py .local/new-read.json refresh`、`python -B benchmarks/small_files.py .local/new-stages refresh --profile --probes`。避免混淆逻辑原文字节、存储编码字节与进程峰值。

0.5.0 详见[中文验收](docs/REFRESH.zh-CN.md)、[接口语义](docs/API.md)与[基准复现](benchmarks/README.md)。历史安装位于 .local/install-refresh，wheel 在 dist/refresh。完整构建驱动需要开发依赖和完整 Git 历史，标签应以小写英文字母开始。

本轮原始记录在 results/next/refresh 与 results/refresh。新增 99,924 项索引差分，两套 RF 合计 509,224 项。执行上游集成时使用 `--label refresh` 和新输出名。原版 test_time_left 失败导致完整单测对照进程非零，归档验证明确检查这项失败。首次常规测量的中断记录位于 results/next/refresh/release-attempt。

下次优先用真实工具回放变动与依赖失效，评估记录源码字节的内存预算。每次 update 都须传完整清单与依赖图，完整迭代才提交。不能将刷新加速解释为所有路径逐个重建的加速。未验证平台见 KNOWN_ISSUES.md。暂无外发授权。

## 0.4.0 与刷新基线

阶段 20 刷新基线在 results/refresh/reference。复现命令为 `python -B benchmarks/refresh.py .local/refresh-control-new bounded --modes python bounded filter notified`。选择全新、唯一的目录名，私有测试副本放在 .local/refresh 下。前一尝试只留下 metadata。变体生成器不会改动任何上游路径。

0.4.0 实测报告见 [批量验收](docs/BATCHES.zh-CN.md)。dist/bounded 是当时的本地未签名 wheel，.local/install-bounded 是本机隔离安装。接口见 [API](docs/API.md)。上游集成复跑该版本请改用 `--label bounded`。完整单测的原版计时失败仍会让对照命令非零退出，必须核查失败列表。切勿以归档重建通过替代运行实际测试。

0.4.0 的 409,300 项差分可由常规轮次、两套跨节、预加载与两套迭代对照复现。新批量测量命令为 `python -B benchmarks/model_batches.py .local/after-new bounded`，复算归档用 `python -B benchmarks/batch_report.py .local/batch-summary-new`。不会覆盖既有目录。建议优先评估调用方增量筛选的正确性与真实收益，特别注意变动的依赖资源和可变模型的归属。

## 0.3.0 历史记录

批量对照 0.3.0 完成。复跑用 `python -B benchmarks/model_batches.py .local/batch-new sections --modes probe manual eager` 和 `python -B benchmarks/pool_cost.py .local/pool-new.json sections`。两项均读取原来的 sections 安装，写入全新位置。

历史结果见[0.3.0 万文件验收](docs/SMALL_FILES.zh-CN.md)。四组主负载交错实验达到了基础速度目标，独立进程的小文件结果未稳定达到 1.5 倍，仅压力文件峰值下降 20% 以上。复核全部历史图表及当前结果用 `python -B scripts/check_results.py`。

[上游集成](tests/integration/README.md)已覆盖完整 Python 单元测试和解析验收。使用 `--label sections` 或全新安装的 `--installation .local/suites-install`。结果使用新文件名。原版两次复测出现 `test_timeouts.TestTimer.test_time_left` 失败，保留非零状态。复现用 `python -B benchmarks/clock_resolution.py .local/new-clock.json`。本机集成驱动与锁定依赖位于 tests/integration，解压的工作副本及包含机器路径的日志仅在 .local 下。

0.3.0 本地 wheel 位于 dist/sections，安装在 .local/install-sections。上一版保留在 .local/install-stream。请使用全新输出目录复测。新增跨节测试为 tests/section_matrix.py，分段数据和补充检查位于 results/small。

万文件第一轮为 .local/install-handle，Release 与差分位于 results/next/handle，单独插桩在 results/small/handle。基线 stream 与 handle 的读盘和路径判断须相加后比较，句柄检查已包含在 handle 的读取时间中。

万文件基线可通过 `python -B benchmarks/small_files.py .local/new-small stream --profile --probes` 复测。首次采集将两个 profile 放在 results/small/before，10 轮耗时放在 results/small/stream。

0.2.1 的历史结果和图表用 `python -B benchmarks/iterations.py .local/fresh-stream-report stream` 复算，输出路径应为空闲目录。

历史候选 0.2.1 的 wheel 在 dist/stream。0.2.0 数据继续保留。原始迭代器的按需转换见 src/tokenizer.rs 的 positioned、src/python.rs 的 raw_chunk 和 tests/test_reuse.py。脚本按运行名构建独立 wheel，修改源码后不要直接用旧安装验收。

历史资料有 [0.2.1 验收](docs/STREAM.zh-CN.md)、[0.2.0 验收](docs/ITERATIONS.zh-CN.md)和[开源建议](docs/OPEN_SOURCE.zh-CN.md)。0.2.1 交错试验在 results/next 的 stream-model、stream-core、stream-focused。先前的 paired、paired-core、focused 分别对应第一组完整模型、公开原始分词和定向测试。所有试验保持独立输出名称。

阶段 10 代码与 Release 数据在 results/next/reuse。scripts/round.py 会自动隔离新构建。已有两套 RF 对照分别是 .local/refs/upstream/src 和 .local/released。

阶段 9 的首个 0.2.0 构建安装在 .local/install-semantics。新分类源码位于 src/semantic.rs，契约见 docs/ARCHITECTURE.md 及 tests/test_semantics.py。阶段 8 不含这些分类测试。

阶段 8 的隔离安装为 .local/install-tokens。benchmarks/steps.py 通过不同包名加载 wheel，核对扩展路径与哈希后在相同解释器内交错记录。scripts/check_next.py 按运行名核对归档、wheel 和完整输出计数。

阶段 7 已完成。scripts/round.py 需要新的运行名，构建、双 RF 全量差分、批量测试、Criterion 与七组 Release 测试顺序执行。scan 安装在 .local/install-scan。只使用新目录，不覆盖旧结果。原生交错实验需要含 8b89139 和 a34732b 的 Git 历史。

以此目录为独立 Git 根目录。固定版本见 refs.json，检出在 .local/refs，虚拟环境在 .venv，项目工具在 .local/cargo 和 .local/rustup。不得直接改动上游。Windows GNU 使用 .local/toolchain/mingw64/bin 中配套的 as 和 dlltool。已有工作区执行 `. .\scripts\dev.ps1` 即可选择本地环境。

## 当前状态

已完成六阶段原型和截至 0.4.0 的后续优化。早期构建仅供对照，dist/semantics 与 dist/reuse 都含有 0.2.0 实验包。源码版和 wheel 的使用方式见 README.zh-CN.md。Git 未配置远端，本地提交使用 Parser Development 的占位身份。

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
python -B tests/iter_parity.py .local/recheck-iterator
python -B tests/section_matrix.py .local/recheck-sections
python -B tests/preloaded.py .local/recheck-texts
python -B benchmarks/report.py results .local/recheck-report
```

不要将原生计数指标和完整建模混用。其他上游验收目录、浏览器端测试和跨平台验证待补。提交 Issue、PR、推送和发布均未授权。
