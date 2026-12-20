# 0.8.2rc1 预发行流程

[v0.8.2rc1](https://github.com/yolo-wuyou/robotframework-rust-parser/releases/tag/v0.8.2rc1) 使用提交 `edcd904`。用户可直接下载匹配的 wheel 并使用 pip 安装。[16 个分发包的 SHA-256](../release/0.8.2rc1.sha256) 来自通过验证的 [GitHub 构建](https://github.com/yolo-wuyou/robotframework-rust-parser/actions/runs/50599423216)。[PyPI 版本说明模板](../release/0.8.2rc1.md) 中的包名安装命令需要等 PyPI 上传成功后使用。

## 旧版源码安装

在 PyPI 发布之前，有 Rust、Cargo 和本机链接器的用户可从固定的 [GitHub 提交](https://github.com/yolo-wuyou/robotframework-rust-parser/commit/b20d668a413b04dd4df81494caea72e94fbeb6f8)安装 0.8.1。请与 0.8.2rc1 分开使用虚拟环境。

```sh
python -m pip install "robotframework-rust-parser @ https://github.com/yolo-wuyou/robotframework-rust-parser/archive/b20d668a413b04dd4df81494caea72e94fbeb6f8.zip"
python -m pip check
```

本机测试使用 Windows x64 标准 CPython 3.12，从 GitHub 匿名下载 ZIP，构建依赖、RF 和 Cargo 依赖使用已有缓存。安装版本为 0.8.1，双语 README 示例通过。下载内容的 SHA-256 为 `252c7f74b9e74811b0db587cb91eac6402e77da4dd11aa10ef5a3125bf9f76f5`。

## 本机 GNU 工具链验证包

| 文件 | 字节 | 用途 |
| --- | ---: | --- |
| `robotframework_rust_parser-0.8.2rc1-cp312-cp312-win_amd64.whl` | 741,758 | Windows x64 标准 CPython 3.12 |
| `robotframework_rust_parser-0.8.2rc1.tar.gz` | 55,706 | 需要 Rust Stable、Cargo、链接器与构建依赖 |

在构建者电脑的仓库根目录运行。使用干净环境，避免开发用的 `PYTHONPATH` 指向旧版或 RF 源码。

```powershell
py -3.12 -m venv .local/try-rc1
.local/try-rc1/Scripts/python.exe -m pip install dist/preview/robotframework_rust_parser-0.8.2rc1-cp312-cp312-win_amd64.whl
.local/try-rc1/Scripts/python.exe -m pip check
.local/try-rc1/Scripts/python.exe -B tests/readme_examples.py
```

本地校验和见 [pip 安装记录](../results/preview/installation.json) 和本机的 `dist/SHA256SUMS-preview`。分发文件和本机虚拟环境不纳入 Git。在 CI 中重新构建会改变压缩包时间戳和工具链，下载时以对应运行的 `SHA256SUMS` 为准。

## 可复现的本地准备

在新检出目录安装 [构建工具](BUILD.md)，使用标准 CPython。以下脚本拒绝覆盖已有制品。重复操作须换新的输出目录和校验文件名。

```sh
python -m pip install maturin==1.16.0 packaging==26.4 twine==7.0.0
python scripts/release.py version
python scripts/build_wheel.py --out dist/check
python scripts/release.py sdist --dist dist/check
python -m twine check --strict "dist/check/*"
python scripts/test_release.py dist/check
python scripts/release.py bundle --dist dist/check --local --manifest dist/SHA256SUMS-check
python scripts/smoke_release.py wheel --dist dist/check
python scripts/smoke_release.py sdist --dist dist/check
```

- 本地 `--local` 允许验证单个目标，正式工作流禁止缺少任何目标。测试从分发包所在目录选取一个文件，在新虚拟环境中安装。安装报告必须指向指定路径。随后执行依赖检查、双语 README 和 PyPI 示例。wheel 还验证 RECORD、SBOM、6 个解析入口和本机扩展字节。
- 离线复现时预先缓存 Cargo 依赖，并将与平台匹配的 maturin 1.16.0、Robot Framework 7.5.1 两个 wheel 放入单独目录。给两次安装测试都追加 `--deps 目录`，脚本会禁用索引和 pip 缓存，按精确版本选择本地 wheel 或强制从源码包构建。
- 曾在带虚拟环境的检出树直接执行 `maturin sdist`，试包混入了其他软件的许可文件。现在先把 18 个构建文件复制到独立目录，再逐字节核对源码并检查 PKG-INFO。拒绝额外成员、重复路径、链接和版本错配。只使用脚本校验后的制品。
- 本地 Windows GNU 结果见 [差分](performance/preview/parity.csv)、[构建输入](../results/next/preview/inputs.json)、[运行环境](../results/next/preview/release/environment.json) 和 [性能](performance/preview/iterations.csv)。候选版 [5 项 CI](https://github.com/yolo-wuyou/robotframework-rust-parser/actions/runs/50599391491) 通过。MSVC 和其他平台的 CI 结果覆盖构建与正确性，不代表这些平台实测了相同的性能。

## 回归结果

- Rust 25 项、两版 RF 各 269 项 pytest、上游解析单测 327 项全部通过。18 组差分合计 624,145 项，零差异。暂存策略依据实测重建耗时选择保留项，不同轮次的事件比较数量会变化。
- 上游解析验收两端各 297 项通过。完整单测在两端的首轮和第一次重跑均有相同计时断言失败，最后一轮各通过 2,463 项，跳过 1 项 Python 版本用例。详见[完整记录](../results/preview)和[已知问题](../KNOWN_ISSUES.md)。
- 真实项目完整建模相对存档 Python 基线加速 2.02× 与 2.20×，峰值内存分别上升 2.70% 与 0.69%。交错复测中管道分词的配对耗时变化中位数为 +9.04%。见[对照方法与结果](../BENCHMARKS.md)。

## GitHub 上先只构建

[工作流](../.github/workflows/release.yml) 只支持手动触发。进入 Actions，选择 Pre-release，使用默认的 `build` 模式即可运行全部构建与独立安装检查。这个模式没有发布步骤的写权限，不生成标签。

| 构建机 | 预期 wheel 平台 | Python |
| --- | --- | --- |
| windows-latest | win_amd64 | CPython 3.10–3.14 |
| ubuntu-24.04 | manylinux_2_17_x86_64 | CPython 3.10–3.14 |
| macos-15 | macosx_arm64 | CPython 3.10–3.14 |

目标环境依据 [GitHub 运行器规格](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)。Linux 通过 Zig 构建并由 [maturin 检查 manylinux 兼容性](https://www.maturin.rs/distribution.html)。每个 wheel 都要实际安装。另在 Ubuntu 3.12 单独验证源码包的隔离构建。聚合任务核对 15 个 wheel 和 1 个源码包、版本、许可、目标标签、源码及元数据，生成含校验和与说明的 `candidate-0.8.2rc1`。不提供 Intel Mac、Linux ARM、musl、PyPy 或自由线程 Python 的预编译包。

## 首次发布所需配置

维护者需有 PyPI 账号和项目管理权限。GitHub 已配置名为 `pypi` 的 environment，仅允许 main 分支，审核人为 `yolo-wuyou`。PyPI 新项目在[发布者管理页](https://pypi.org/manage/account/publishing/)添加待用发布者。若项目已经由本维护者注册，在项目设置中配置已有项目发布者。核对以下字段。

| 配置 | 值 |
| --- | --- |
| PyPI 项目 | robotframework-rust-parser |
| GitHub 所有者 | yolo-wuyou |
| GitHub 仓库 | robotframework-rust-parser |
| 工作流文件名 | release.yml |
| 环境 | pypi |

公开包索引查询曾返回 404。[待用发布者不会预留包名](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)。若同名项目已被他人占用，停止发布，先确认归属。按 [Trusted Publishing 文档](https://docs.pypi.org/trusted-publishers/using-a-publisher/)配置 OIDC，仓库和聊天中都无需存放 PyPI 令牌。

## 已有 GitHub 预发行的 PyPI 上传步骤

1. 确认当前 main 的 push CI 已通过，版本对应的 GitHub Pre-release 仍公开，审查 `release/0.8.2rc1.sha256` 中全部 16 项。此文件取自首次成功的构建，不要从待上传的附件临时生成。
2. 在 Pre-release 工作流中选择 main，模式填 `verify-release`，确认版本填 `0.8.2rc1`。工作流跳过构建，直接从 GitHub 下载现有文件，先用清单检查哈希，再执行 Twine、分发防错测试、目标矩阵和源码核对，最后比较整份清单。此模式不上传到包索引，也不创建标签。
3. 办妥 PyPI 注册、双重验证和待用发布者绑定后，选择 `pypi` 模式和同一版本。复核通过后在 GitHub 审核部署。上传任务仅使用已校验的汇总制品和短期 OIDC 身份。安装复核任务从 PyPI 下载，并验证 CPython 3.12 Linux wheel 的 SHA-256、依赖及模型解析。
4. 如模块版本、源码、wheel、归属或清单不符，停止并排查，禁止覆盖标签或已发布的文件。

## 新版本同时发布两处与失败恢复

1. 仅在还没有对应 GitHub 标签的新候选版使用 `publish`，并在 `confirm` 填写与项目匹配的新版本。脚本检查仓库、分支、main 当前提交、同一提交的 push CI 状态、候选版本和标签冲突。版本号按 [Python 版本规范](https://packaging.python.org/en/latest/specifications/version-specifiers/)填写，示例 Python `0.8.2rc1` 对应 Cargo `0.8.2-rc.1`。
2. 发布运行重新构建全部包。审批前检查本次运行的汇总制品与校验和。只有 PyPI 任务拥有 OIDC 权限，它不检出源码。PyPI 成功后由另一个任务创建指向本次提交的新 GitHub Pre-release，附相同的文件和校验清单。独立任务从官方 PyPI 以精确版本安装，验证 wheel 哈希、依赖和解析示例。
3. 公开后，用户可运行 `python -m pip install "robotframework-rust-parser==0.8.2rc1"`。限定二进制时追加 `--only-binary=:all:`。标准版发布前，不建议用未指定版本的命令判断安装结果。
4. 任一发布环节失败时，保留运行编号、提交、制品和清单。先对照 [PyPI 文件列表](https://pypi.org/project/robotframework-rust-parser/#files) 与 [GitHub Releases](https://github.com/yolo-wuyou/robotframework-rust-parser/releases)。仅 GitHub 或安装复核失败时，在同一次运行中只重跑失败任务。若 PyPI 仅上传了部分文件，核对已上传文件的哈希，暂停并由维护者决定是否换新候选号。禁止覆盖已有版本、移动标签或跳过冲突。
