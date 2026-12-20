# Python 与 Rust 接口

0.3 提供 Rust 函数 `section_header(&[Token]) -> Option<(usize, Section)>`，返回标题的原始 Token 下标和节类别。仅接受唯一数据单元为标准英文复数标题的行。枚举包含 Settings、Variables、Tests、Tasks、Keywords、Comments。翻译、重映射、资源与初始化文件的节是否合法由上层 RF 上下文决定。

与 RF 对应的六个 Python 函数保留公共参数及返回类型。普通文件的模型 source 使用读取时确认的路径。自定义 Path 与调用方的流沿用 RF 处理。语言表与用例设置仍按文件隔离，显式传入共享的 Languages 对象时遵循 RF 原行为。

0.2 新增 Rust 的 `is_assignment(&str)` 和 `predict(&[Token])`。前者只判断完整赋值目标，后者返回可选的 `Prediction`。其中 `first` 是原始行第一个有效数据单元的下标，`role(i)` 只适用于自此开始的数据单元。角色分为 Assign、Keyword、Argument、Var、Variable、Option、Return。预测仍须根据所属块与模板确认，使用方需要最终结果时请使用下列 Python 入口。原有 `plain_call` 的保守行为不变。

包名为 robotframework_rust_parser。导入不会修改 robot 包的全局属性。六个兼容函数保留 RF 参数顺序和默认值。

| 文件类型 | Token 接口 | AST 接口 |
|---|---|---|
| suite | get_tokens | get_model |
| resource | get_resource_tokens | get_resource_model |
| 初始化文件 | get_init_tokens | get_init_model |

```python
get_tokens(source, data_only=False, tokenize_variables=False, lang=None)
get_model(source, data_only=False, curdir=None, lang=None)
```

source 为文本、字符串路径、Path 或已打开的文本或二进制流。字符串路径检测遵守 RF FileReader，指定不存在的路径时建议用 Path 消除纯文本歧义。UTF-8 解码、去 BOM、CRLF 规范化、用户流所有权和 DataError 交给 RF。lang 接受 RF 支持的语言配置。tokenize_variables 拆出允许位置的变量。curdir 由 RF 替换，准备保真写回时应保持默认。

Token 入口返回 RF Token 迭代器。模型入口返回已校验的 robot.parsing.model.File，支持访问和变换。调用 File.save 时请显式给出目标，避免覆盖原文件。data_only 会跳过非数据标记，不支持保真保存。

## 扩展接口

```python
from robotframework_rust_parser import Tokenizer, tokenize_many, count_many, get_models, iter_models

texts = ["*** Test Cases ***\nExample\n    Log    hello\n", ""]
raw = list(Tokenizer().tokenize(texts[0], data_only=False))
groups = tokenize_many(texts, threads=2)
counts = count_many(texts, threads=2)
models = get_models(texts, threads=2)
assert groups[0] == raw
assert counts == [sum(map(len, rows)) for rows in groups]
assert len(models) == len(texts)
for model in iter_models(texts, threads=2, batch_size=32):
    print(model.source, len(model.sections))
```

- Tokenizer.tokenize 将原始 Unicode 字符串分成逻辑语句，每条是列表。未分类数据的 type 为 None。空输入产生一条空语句。该接口不做 FileReader 的换行规范化。0.2.1 支持逐批生成 Python 对象，输入本身仍为完整字符串。一次转换达到 48 条语句或 384 个 Token 后在下一个逻辑边界暂停。单条超长语句不拆开，已交给调用者的行不会复用或修改。
- tokenize_many(texts, *, data_only=False, threads=1) 返回三层列表。count_many(texts, threads=1, data_only=False) 接受字符串序列，返回每个文件的原始 token 数，避免 Python 对象物化。count_many 要求输入可编码成 UTF-8。其他接口遇到孤立代理码点时显式使用原版分词。
- get_models(sources, *, data_only=False, curdir=None, lang=None, threads=1) 按 suite 语义处理所有输入。批量先读完再分词，出错会抛出异常，不返回部分结果。原生扫描可并行，读盘、Token 转换、语义、AST 保持顺序。大任务建议分批传入。resource 和 init 请使用相应单文件入口。
- 线程数须为正。单线程或单输入时不创建池。列表接口每批创建独立 Rayon 池，线程不超过文件数。在调用者已有并行时优先使用单线程。输入可含重复项，结果对象互相独立。

### 逐个消费完整模型

`iter_models(sources, *, data_only=False, curdir=None, lang=None, threads=1, batch_size=32)` 从 0.4.0 起返回生成器。它按输入顺序生成校验完成的 RF File。仅处理 suite，参数与 get_models 对应。首次请求结果时才检查两个正整数参数。传入可迭代的路径、源码文本或流，每个输入都独立构造模型。

- 默认单线程或 batch_size=1 时，每次只拉取并解析一个输入。适合取前几个结果、按需停止和大文件。
- 多线程时按输入顺序逐个读取，最多读入 batch_size 个输入，接着并行扫描该批次，再按需逐个建模。两个批次间复用此迭代器的 Rayon 池。文件数上限无法约束任一文件的长度。
- 读取出错会终止当前批次，之前批次交付的模型仍然有效。建模出错也会终止生成器，可能已经返回了同批次中更早的结果。需要全部成功才处理时请调用 get_models。调用方传入的流由调用方管理，读取会推进流的位置。
- 如需提前停止，使用 `contextlib.closing(iter_models(...))` 或在 finally 中调用生成器的 close。持有全部返回值会保留对应 AST。显式传入可变 Languages 时保留 RF 跨文件语言状态，外部并发修改由调用者协调。

## 文件级增量解析

`ProjectIndex(*, threads=1, data_only=False, curdir=None, lang=None, max_cache_bytes=None, cache_policy="size", staging_dir=None)` 创建一个进程内索引。threads 为正整数，控制读取与字节比较的并行度。data_only 为布尔值，lang 为单个语言标识字符串或 None，curdir 为字符串或 None。`cache_policy` 接受 `"size"`（默认，不计时）或 `"cost"`（按实测重建耗时/编码字节择优）。`staging_dir` 接受显式目录路径或 `None`（默认纯内存）。预算可以随时在两次更新之间修改。更改其他配置时请创建新索引。原有单文件 API 仍允许传入 RF Languages 等对象。

`index.update(paths, *, dependencies=None, invalidated=())` 返回一次性生成器。每次传入当前**完整清单**，包括仍未改动的文件。元素为本地普通文件的 Path 或字符串路径。迭代开始时按当前工作目录转为绝对路径，保持路径拼写，不做符号链接解析或大小写折叠。不要把同一个文件通过不同别名重复登记。约定 `__init__.robot` 走 init，扩展名 `.resource` 走 resource，其余走 suite，类型判断忽略大小写。

| FileChange.kind | 触发条件 | FileChange.model |
|---|---|---|
| removed | 上次清单有，此次缺席 | None |
| added | 首次出现，包括同内容的新路径 | 新建的 RF File |
| modified | 保留的原文逐字节比较有差异，或原文长度变化 | 新建的 RF File |
| invalidated | 旧载荷已淘汰且等长、依赖集合改变、被显式标记或受依赖变化影响 | 新建的 RF File |

FileChange.path 总是绝对 Path。先按上次成功清单的顺序返回移除项，再按新清单顺序返回其余项。路径改名产生 removed 与 added。重排本身不触发失效，完整消费后会保存新顺序。新增、已确认的内容变化优先于失效标记。文件中只有 BOM 或换行改变也会引起重建。删除通知只反映传入清单，不执行磁盘操作。

`dependencies` 是当前完整的“使用者路径到其直接依赖路径序列”映射。例如 A 使用 B，B 使用 C 时传入 `{a: [b], b: [c]}`。三者都要出现在 paths 中。C 改变会使 B 和 A 失效。删除 C 时同时移除 B 到 C 的边，B 的依赖集合变化会使 B 和 A 失效。循环和重复边合法。同一条边的顺序变化不产生事件。每次省略映射表示本次图为空。调用方负责解析导入、目录枚举、外部变量和其他跨文件依赖。对库、配置或不在清单中的依赖变化，可通过 `invalidated=[affected_suite]` 主动重建相关输入。

```python
from contextlib import closing
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(threads=4, max_cache_bytes=64 * 1024**2)

def refresh(paths, graph, previous, invalidated=()):
    pending = previous.copy()
    with closing(index.update(paths, dependencies=graph, invalidated=invalidated)) as events:
        for event in events:
            if event.kind == "removed":
                pending.pop(event.path, None)
            else:
                pending[event.path] = tuple(type(s).__name__ for s in event.model.sections)
    return pending
```

只有消费至 StopIteration 才会提交。提前终止请显式 close 或使用上面的 closing。读取和解码失败、解析异常或提前关闭均保留上一次快照。之前交付的对象和外部副作用无法自动撤销，请暂存派生数据，成功后再替换。RF 模型中的普通语法诊断按原规则保留，不会自动中止。清单内缺失的文件会引发 DataError。重复路径、越界依赖或越界失效项会引发 ValueError。迭代进行期间同一个索引拒绝再次更新和 clear，抛出 RuntimeError。

### 缓存预算

默认 `max_cache_bytes=None` 保留所有载荷。0.7.0 起，传入从 0 到 `sys.maxsize` 的整数即可限制**提交后编码载荷总字节数**。布尔和非整数抛出 TypeError，范围错误抛出 ValueError。预算为零时，仍保留零字节输入和所有清单元数据。默认不写临时文件，显式开启暂存后会将非空新载荷写入临时文件。

| 属性 | 统计范围 |
|---|---|
| `len(index)` | 全部已提交路径，包含被淘汰输入 |
| `index.cached_bytes` | 整份清单的原文总长度，包含被淘汰输入 |
| `index.stored_bytes` | 实际保留的编码载荷长度，有预算时不超过上限 |
| `index.evicted_files` | 当前没有可比原文的文件数，每次提交重算 |
| `index.cache_policy` | 当前淘汰策略：`"size"` 或 `"cost"` |
| `index.staging_dir` | 显式暂存目录的绝对 `Path`，或 `None` |
| `index.staged_bytes` | 上一次已提交更新写入临时文件的编码字节数 |
| `index.rebuild_ns` | 已提交清单顺序下的最近建模耗时（纳秒元组）；`"size"` 模式下为空元组 |

只有 max_cache_bytes 可写。例如 `index.max_cache_bytes = 4 * 1024**2` 会立即缩减现有快照。调高上限或恢复 None 后，下次完整扫描可重新填充缓存。更新未结束时属性仍指向上一次提交，修改预算会抛出 RuntimeError。

默认 `"size"` 策略优先保留直接使用者多的文件，然后优先较短的编码载荷，再按清单顺序。0.8.0 起显式设置 `cache_policy="cost"` 时，在直接使用者数量之后按实测建模耗时与编码字节之比（精确 128 位整数交叉乘积）降序排列，再按编码字节和清单顺序决胜；计时仅覆盖单文件建模，不含临时文件 I/O 和调用方消费耗时。跳过放不下的文件，继续尝试后面的输入。保留路径和依赖图。下次扫描时，已淘汰输入即使没有改动，也需要重建并使其使用者传递失效。请处理所有非 removed 事件。相同时间戳或相同长度均不足以判断命中。

未设置 `staging_dir` 或预算为 `None` 时，更新会暂存本轮完整输入，从而避免为生成事件再次打开文件。同时设置 `staging_dir` 与有限 `max_cache_bytes` 时，超出本轮预算的新读编码载荷写入该目录下的临时文件。0.8.1 起，每个并行读取线程在一批中处理至多 128 个输入，累计原文达到 8 KiB 或出现读取错误即停止领取。单个输入可超过阈值，之前的原文总计小于 8 KiB。四线程时这部分前缀合计小于 32 KiB。单线程仍逐文件处理。事件交付仍基于本轮冻结载荷，不重开源文件，提交、提前关闭或异常时均立即关闭并回收临时文件。未提交的输入、路径、依赖边、解压缓冲、分配器和调用方持有的模型均不计入预算。实际峰值仍需测量。

`index.clear()` 丢弃快照，保留预算设置，下次清单全部视为新增。索引不存储 RF File 或 Token，调用方对这些可变对象拥有独立所有权。只需一次性解析时可使用 iter_models。

## Rust 库

消费完 Refresh 的事件后，对 `refresh.next` 调用 `trim(limit)` 释放超出预算的载荷。用 `evicted_files()` 查询淘汰数。被淘汰位置的 content 和 bytes 都返回 None。scan 生成新的完整快照，Rust 调用方在每轮提交前自行设置上限。

`rf_parser::index::Snapshot` 通过 scan 生成待提交的 Refresh。byte_count 统计原文长度，stored_bytes 统计编码长度。0.6.0 增加 content，返回 `Option<Cow<'_, [u8]>>`，可在消费结束后释放解压缓冲。为保持原有借用契约，首次调用 bytes 读取压缩文件时会额外保留解压结果，直到共享该内容的快照全部释放。Python 索引只使用 content。

默认 cargo build --release 只构建原生库。rf_parser::statements(&str, bool) 迭代借用切片的逻辑语句，tokenize 收集为 Vec。Kind 包括 Data、Separator、Comment、Continuation、Eol。line 从 1 开始，column 从 0 开始，以 Unicode 码点计数。plain_call 是待上下文确认的候选索引，不能独立用作语义分类结果。ordered_map 保证输入顺序。BatchPool::new(threads) 创建私有 Rayon 池，可反复调用 map 处理独立输入切片。PyO3 通过 python feature 开启。
