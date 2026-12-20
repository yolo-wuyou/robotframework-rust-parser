# robotframework-rust-parser

[English](README.md) · [0.6.0 验收报告](docs/COMPACT.zh-CN.md) · [性能数据](BENCHMARKS.md) · [API](docs/API.md) · [开源和 PR 路线](docs/OPEN_SOURCE.zh-CN.md)

这是一个独立、可选用的 Robot Framework Rust 解析前端。返回上游的 Token 和 File 对象，不覆盖已安装的 robot 包，也不自动修改 robot 命令行。完整实现范围见[架构图](docs/ARCHITECTURE.md)。

## 在 Windows 使用

本机验证环境为 CPython 3.12 x64。0.6.0 的交付 wheel 位于 dist/compact。Rust 负责分词、标准节标题、赋值目标识别、VAR 选项、RETURN 候选、文件内容比较与压缩、依赖失效传播。RF 确认上下文、处理模板、复杂控制流、建模与校验。可用独立虚拟环境安装本地文件，由 pip 安装 Robot Framework 7.5.x 依赖。

```powershell
python -m venv .local\demo
.\.local\demo\Scripts\python.exe -m pip install .\dist\compact\robotframework_rust_parser-0.6.0-cp312-cp312-win_amd64.whl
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

index = ProjectIndex(threads=4)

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
print(len(index), index.cached_bytes, index.stored_bytes)
```

将生成器读到结束才会提交快照。已知资源依赖时，每次提供 `dependencies={suite: [resource]}`，清单中同时包含两者。依赖解析和目录枚举由调用方完成。索引选择性地无损压缩原文，不共享可变模型。cached_bytes 表示原文长度，stored_bytes 表示编码后的内容长度，均不含路径和依赖图。进程内存及完整解析结果见[本轮验收](docs/COMPACT.zh-CN.md)。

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
```

测试读取 refs.json 固定的源码。目录和结果文件须使用新名字，避免覆盖历史结果。详见[基准复现](benchmarks/README.md)。Linux 和 macOS 可参照英文 README，CI 配置尚未通过远端执行。

## 选择使用方式

0.6.0 的 509,224 项常规差分与 4,516 项变更序列检查全部一致，上游 297 项解析验收全部通过。完整上游 Python 单测候选通过 2,463 项，1 项受 Python 版本限制跳过。原版对照的时钟断言失败，驱动返回了非零退出码。见[实测报告](docs/COMPACT.zh-CN.md)及[集成测试方法](tests/integration/README.md)。

万文件全量建模在 12 轮交错对照中从原版 2,554 毫秒降到 1,379 毫秒。若改动 100 份，四线程索引更新大纲用时 162 毫秒，同版 Python 字节筛选为 674 毫秒。另一个含 79,936 条依赖边的索引实验中，进程峰值从 0.5.0 的 86.91 MiB 降至 59.28 MiB。见[刷新对照](docs/performance/compact/refresh.csv)及[索引内存](docs/performance/compact/memory.csv)。

- 已有 Python 工具需要读写 RF 模型时，显式替换导入。资源与初始化文件请选各自入口。
- 扫描海量文本时，先评估是否需要生成完整 AST。原生批量计数只返回数字，不能用于要求语义模型的工作。
- 需要修改返回对象时，不应共享同一缓存对象。项目没有默认开启缓存或持久化。
- [兼容性](docs/COMPATIBILITY.md)、[已知限制](KNOWN_ISSUES.md)、[技术决策](DECISIONS.md) 和 [PR 草稿](docs/UPSTREAM_PR.md) 均随仓库维护。

适用 [Apache-2.0](LICENSE)。[第三方声明](THIRD_PARTY.md) 和 [NOTICE](NOTICE) 保留权利人信息。项目未经官方背书。
