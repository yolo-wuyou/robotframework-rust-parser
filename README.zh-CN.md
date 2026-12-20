# robotframework-rust-parser

[English](README.md) · [API](docs/API.md) · [性能报告](docs/WINDOWS.zh-CN.md) · [参与贡献](CONTRIBUTING.md) · [安全报告](SECURITY.md) · [更新记录](CHANGELOG.md)

面向 Python 工具的 Robot Framework 解析器。适合在编辑器、静态检查工具和批量分析脚本中读取套件、资源与初始化文件。返回可修改的原生 RF `Token` 和 `File` 对象。只在需要的地方显式导入，现有 `robot` 命令和其他模块保持原有行为。

**0.8.2rc1 · 实验性候选版**

维护者为 **yolo-wuyou**。如需私下报告漏洞，请参阅[安全政策](SECURITY.md)。

[15 个 wheel](https://github.com/yolo-wuyou/robotframework-rust-parser/actions/runs/50599423216) 均已在 GitHub 运行器上构建并安装验证，覆盖标准 CPython 3.10–3.14、Windows x64、Linux x86-64 和 Apple 芯片 Mac。本地验证使用 Windows x64、CPython 3.12.10、Robot Framework 7.5.1 和固定的 7.5.2.dev1 源码。适配层依赖 RF 私有接口，目前面向 7.5.x。

## 安装

从 [v0.8.2rc1 发布页](https://github.com/yolo-wuyou/robotframework-rust-parser/releases/tag/v0.8.2rc1) 下载匹配操作系统和 Python 版本的 wheel，运行 `python -m pip install` 并传入文件路径，无需 Rust 编译器。可核对 [SHA-256 清单](release/0.8.2rc1.sha256)。

**Windows x64 标准 CPython 3.12** 可直接从 GitHub 安装。

```sh
python -m pip install "https://github.com/yolo-wuyou/robotframework-rust-parser/releases/download/v0.8.2rc1/robotframework_rust_parser-0.8.2rc1-cp312-cp312-win_amd64.whl#sha256=7cb3d2aa5105d54261d4953d8fa639a973c376c45c5dbe98b00116ad2d3d652c"
```

候选版上传 PyPI 后，可以直接指定版本安装。发布前请使用本地 wheel 或按下文从源码构建。

```sh
python -m pip install "robotframework-rust-parser==0.8.2rc1"
```

## 从源码安装并试用

需要 Rust Stable、Cargo、CPython 3.12 和可用的本机链接器。Windows GNU 环境需要同一套 MinGW 提供 `as` 与 `dlltool`。在仓库根目录执行 `python -m venv .venv`。PowerShell 使用 `.\.venv\Scripts\Activate.ps1` 激活环境，POSIX 终端使用 `. .venv/bin/activate`。

```sh
python -m pip install "maturin==1.16.0" "robotframework==7.5.1"
python scripts/build_wheel.py --out dist/local
python -m pip install --no-index --find-links dist/local robotframework-rust-parser==0.8.2rc1
```

上述命令在本地构建 Release wheel。每次重建请更换输出目录。[构建说明](docs/BUILD.md)列出了工具版本和包校验方法。[示例文件](examples)已随源码提供，在仓库根目录运行以下代码即可。

```python
from pathlib import Path
from robotframework_rust_parser import get_model, get_tokens

suite = Path("examples/greeting.robot")
model = get_model(suite)
test = model.sections[1].body[0]
assert test.name == "Greet the team"
print(test.name, test.lineno)
print([(t.value, t.lineno, t.col_offset) for t in get_tokens(suite) if t.value == "世界"])
```

预期输出为 `Greet the team 5` 和 `[('世界', 6, 13)]`。行号从 1 开始，列号按 Unicode 码点从 0 开始。

| 任务 | Python 入口 |
|---|---|
| 解析套件 | `get_tokens`、`get_model` |
| 解析资源文件 | `get_resource_tokens`、`get_resource_model` |
| 解析初始化文件 | `get_init_tokens`、`get_init_model` |
| 按顺序逐个读取套件 | `iter_models(sources, threads=4, batch_size=32)` |
| 一次取得全部套件模型 | `get_models` |
| 原始分词、批量切分或计数 | `Tokenizer`、`tokenize_many`、`count_many` |
| 增量刷新工作区 | `ProjectIndex` |

Rust 负责扫描、分组和常见语句的候选分类。RF 负责语言上下文、模板、嵌套控制流和校验。只遍历一次大量套件时，推荐 `iter_models`，开启并行扫描仍按输入顺序返回。详见[解析架构](docs/ARCHITECTURE.md)和[兼容边界](docs/COMPATIBILITY.md)。

## 只重建受影响的模型

每次更新传入**完整文件清单**，并提供已解析的依赖关系。成功扫描时，每个源文件只读取一次。索引按字节比较内容，并沿依赖关系传播失效。修改这个例子里的共享资源时，引用它的套件也会重建。

```python
from contextlib import closing
from pathlib import Path
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(threads=4)
suite = Path("examples/greeting.robot")
resource = Path("examples/shared.resource")

def refresh(previous):
    pending = previous.copy()
    with closing(index.update([suite, resource], dependencies={suite: [resource]})) as changes:
        for change in changes:
            if change.kind == "removed":
                pending.pop(change.path, None)
            else:
                pending[change.path] = len(change.model.sections)
    return pending

outline = refresh({})
assert len(outline) == 2
assert refresh(outline) == outline
```

清单中缺失的旧路径会触发移除事件。迭代器耗尽后才会提交索引。中途关闭或发生错误，原快照保持不变。示例先在副本中更新大纲，全部完成后再返回。

建议先保留默认的无限额缓存。索引保存可选压缩的输入，模型交由调用者持有。`max_cache_bytes` 只限制提交后的编码载荷。淘汰可能导致未修改文件也需要重建。有内存压力时，在设置预算后可指定 `staging_dir` 进行临时文件暂存。选择 `cache_policy="cost"` 后，直接引用次数相同的文件会按实测建模耗时与编码字节数之比排序。

## 真实项目中的刷新耗时

在 Spryker 的 1,064 个文件中，修改一个共享资源会影响 967 个文件。重建模型并更新大纲，四线程 Rust 索引用时 **732 毫秒**，单线程 Python 字节缓存用时 **1,934 毫秒**。

| 项目与修改 | 重建模型数 | Python 缓存 | Rust 索引 | 加速 |
|---|---:|---:|---:|---:|
| Helsinki · 单个套件 | 1 | 14.44 ms | 12.06 ms | 1.20 倍 |
| Helsinki · 共享资源 | 40 | 97.55 ms | 48.09 ms | 2.03 倍 |
| Spryker · 单个套件 | 1 | 57.95 ms | 19.47 ms | 2.98 倍 |
| Spryker · 共享资源 | 967 | 1,933.92 ms | 732.05 ms | 2.64 倍 |

以上为 Windows x64 上 12 轮交错 Release 实验的中位数。两端都保留所有输入，用公开项目的相同导入图和脚本生成的编辑动作。计时包含读取、依赖失效、建模与更新大纲，不能据此推算测试用例执行速度。

**内存取舍**　在独立的 64 MiB 压测中，缓存预算为 8 MiB，开启暂存后进程峰值从 116.92 降至 61.50 MiB，无编辑刷新耗时则从 124.42 增至 143.16 ms。完整建模的峰值内存未在各项目普遍降低。

[对比图](docs/performance/windows/windows.svg) · [编辑回放](docs/performance/windows/edits.csv) · [峰值内存](docs/performance/windows/heavy.csv) · [复现实验](benchmarks/README.md)

## 验证与贡献

0.8.2rc1 在两套 RF 上完成 [624,145 项差分](docs/performance/preview/parity.csv)，差异为零。参阅[本轮性能数据](docs/performance/preview/iterations.csv)和[预发行说明](docs/RELEASE.zh-CN.md)。

0.8.1 在两套 RF 上合计 [624,155 项差分](docs/performance/windows/parity.csv)，差异为零。上游解析验收两端各通过 297 项。完整单测首轮两端各有一项时钟断言失败，随后两次完整复测均通过，两端各跳过一项需要 Python 3.13 的测试。详见[已知问题](KNOWN_ISSUES.md)与[上游集成记录](tests/integration/README.md)。

在仓库根目录执行 `python -B scripts/check_results.py` 可以离线复算归档数据与图表。运行解析测试和提交改动请参阅[贡献指南](CONTRIBUTING.md)。

## 许可

[Apache-2.0](LICENSE) · [权利声明](NOTICE) · [第三方组件](THIRD_PARTY.md)

Robot Framework 是 Robot Framework Foundation 的商标。本项目独立开发，未经官方背书。
