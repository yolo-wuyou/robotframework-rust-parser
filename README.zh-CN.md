# robotframework-rust-parser

[English](README.md) · [0.8.1 验收报告](docs/WINDOWS.zh-CN.md) · [0.8.0 验收报告](docs/STAGING.zh-CN.md) · [0.7.1 验收报告](docs/BUDGET.zh-CN.md) · [性能数据](BENCHMARKS.md) · [API](docs/API.md) · [开源和 PR 路线](docs/OPEN_SOURCE.zh-CN.md)

这是一个独立、可选用的 Robot Framework Rust 解析前端。返回上游的 Token 和 File 对象，不覆盖已安装的 robot 包，也不自动修改 robot 命令行。完整实现范围见[架构图](docs/ARCHITECTURE.md)。

## 在 Windows 使用

本机验证环境为 CPython 3.12 x64。0.8.1 的交付 wheel 位于 dist/windows。Rust 负责分词、标准节标题、赋值目标识别、VAR 选项、RETURN 候选、文件内容比较与压缩、有界临时文件暂存、按重建成本或体积的预算淘汰与依赖失效传播。RF 确认上下文、处理模板、复杂控制流、建模与校验。可用独立虚拟环境安装本地文件，由 pip 安装 Robot Framework 7.5.x 依赖。

```powershell
python -m venv .local\demo
.\.local\demo\Scripts\python.exe -m pip install .\dist\windows\robotframework_rust_parser-0.8.1-cp312-cp312-win_amd64.whl
.\.local\demo\Scripts\python.exe -c "from robotframework_rust_parser import get_model; print(get_model('*** Test Cases ***\nDemo\n    No Operation\n').sections[0].body[0].name)"
```

在当前开发工作区已有 .venv 和 .local 时，可直接执行 `. .\scripts\dev.ps1` 在当前 PowerShell 中选择虚拟环境、私有 Rust 工具链和固定的 RF 源码。该脚本不改系统设置。全新源码检出不含二进制产物，可按下节重建。

```python
from robotframework_rust_parser import get_tokens, get_model, get_models

source = "*** Test Cases ***\n示例\n    Log    你好 🦀\n"
print([(t.type, t.value, t.lineno, t.col_offset) for t in get_tokens(source)])
assert get_model(source).sections[0].body[0].name == "示例"
assert len(get_models([source, source], threads=2)) == 2
```

可按顺序消费大量测试套件。默认单线程每次读取一个输入。多线程模式按批读取并复用 Rayon 线程池，读入错误会中止当前批次。内存收益取决于调用方是否及时释放已返回的模型。详见[接口说明](docs/API.md)。

```python
from pathlib import Path
from robotframework_rust_parser import iter_models

for suite in iter_models(Path("suites").glob("*.robot"), threads=4, batch_size=32):
    print(suite.source, len(suite.sections))
```

## 刷新工作区

需要反复刷新同一批文件时，可在进程内保存一个 ProjectIndex。每次传入**当前完整路径集合**，缺席的路径会产生删除事件。首次运行会解析全部输入，之后仍读取所有文件并按字节比较，仅重建变动或失效的文件。

```python
from contextlib import closing
from pathlib import Path
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(threads=4, max_cache_bytes=64 * 1024**2)

def refresh(paths, previous):
    pending = previous.copy()
    with closing(index.update(paths)) as changes:
        for change in changes:
            if change.kind == "removed":
                pending.pop(change.path, None)
            else:
                pending[change.path] = len(change.model.sections)
    return pending

paths = sorted(Path("suites").glob("*.robot"))
outline = refresh(paths, {})
outline = refresh(paths, outline)
print(len(index), index.cached_bytes, index.stored_bytes, index.evicted_files)
```

将生成器读到结束才会提交快照。已知资源依赖时，每次提供 `dependencies={suite: [resource]}`，清单中同时包含两者。依赖解析和目录枚举由调用方完成。索引选择性地无损压缩原文，不共享可变模型。

默认保留全部载荷。示例把提交后的载荷限制为 64 MiB。两轮更新之间可修改 `index.max_cache_bytes`，降低上限会立即释放超额载荷，恢复 None 可在下次更新时重新填充。优先保留直接使用者多的文件，其次是小文件。已淘汰的文件仍在清单中，等长时即使未变也会触发 invalidated 事件并沿依赖传播，长度变化时报告 modified。

`cached_bytes` 是全清单原文长度，`stored_bytes` 是仍保留的编码载荷，`evicted_files` 是已淘汰载荷的文件数。预算不包含路径、依赖图、待提交输入或模型。峰值和刷新成本见[本轮验收](docs/BUDGET.zh-CN.md)。

## 从源码重建并验证

需要 Git、CPython 和 Rust Stable。本机 Rust 1.100.1 的 GNU 目标配合完整 MinGW binutils，确保 as 和 dlltool 在同一工具目录。其他平台和 MSVC 构建未在本机验证。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -B benchmarks/corpus.py
python -B scripts/check_results.py
maturin build --release --locked -i python
python -m pip install --no-index --no-deps --find-links target/wheels robotframework-rust-parser
. .\scripts\dev.ps1
cargo test --locked --release
cargo fmt --check
cargo clippy --locked --release --all-targets --all-features -- -D warnings
python -B -m pytest -q
python -B tests/upstream.py python .local/original.json
python -B tests/upstream.py rust .local/rust.json
python -B tests/differential.py .local/compare
python -B tests/batch_parity.py .local/batches
python -B tests/iter_parity.py .local/iter-check
python -B tests/index_parity.py .local/index-check
python -B tests/manifest_parity.py .local/manifest-check
python -B tests/budget_parity.py .local/budget-check --threads 4
```

测试读取 refs.json 固定的源码。目录和结果文件须使用新名字，避免覆盖历史结果。详见[基准复现](benchmarks/README.md)。Linux 和 macOS 可参照英文 README，CI 配置尚未通过远端执行。

## 选择使用方式

0.8.1 双版本 624,155 项比较零差异。1,000 个小文件全部暂存时，四线程扫描耗时从 32.59 降到 16.48 ms。此项不含建模。[验收报告](docs/WINDOWS.zh-CN.md)另列完整建模和导入编辑实验。

0.7.0 和 0.7.1 两轮 Release 各完成 518,900 项差分，涵盖两版 RF、默认增量清单和预算淘汰，差异为零。见[实测报告](docs/BUDGET.zh-CN.md)及[集成测试方法](tests/integration/README.md)。

在 12 轮交错对照中，万文件完整解析和校验从原版 2,210 毫秒降到 0.7.1 的 1,123 毫秒。0.6.0 为 1,222 毫秒。0.7.1 与原版各通过 297 项解析验收和 2,463 项上游单测，各跳过 1 项需要 Python 3.13 的测试。详见[速度对照](docs/performance/leaves/paired.csv)。

16 MiB 低压缩率数据使用 4 MiB 上限后，索引新增工作集从 17.94 降至 4.40 MiB，进程峰值基本不变。Spryker 的预算减半后，每次无编辑刷新仍重建 227 份文件，耗时由 16.18 增至 492.88 毫秒。高频工具建议先保留默认不限额设置。详见[调额对照](docs/performance/leaves/resize.csv)。

- 已有 Python 工具需要读写 RF 模型时，显式替换导入。资源与初始化文件请选各自入口。
- 扫描海量文本时，先评估是否需要生成完整 AST。原生批量计数只返回数字，不能用于要求语义模型的工作。
- 需要修改返回对象时，不应共享同一缓存对象。项目没有默认开启缓存或持久化。
- [兼容性](docs/COMPATIBILITY.md)、[已知限制](KNOWN_ISSUES.md)、[技术决策](DECISIONS.md) 和 [PR 草稿](docs/UPSTREAM_PR.md) 均随仓库维护。

适用 [Apache-2.0](LICENSE)。[第三方声明](THIRD_PARTY.md) 和 [NOTICE](NOTICE) 保留权利人信息。项目未经官方背书。
