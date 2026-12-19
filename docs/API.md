# Python 与 Rust 接口

0.3 提供 Rust 函数 `section_header(&[Token]) -> Option<(usize, Section)>`，返回标题的原始 Token 下标和节类别。仅接受唯一数据单元为标准英文复数标题的行。枚举包含 Settings、Variables、Tests、Tasks、Keywords、Comments。翻译、重映射、资源与初始化文件的节是否合法由上层 RF 上下文决定。

Python 的所有公共参数及返回类型保持不变。普通文件的模型 source 使用读取时确认的路径。自定义 Path 与调用方的流沿用 RF 处理。语言表与用例设置仍按文件隔离，显式传入共享的 Languages 对象时遵循 RF 原行为。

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

## Rust 库

默认 cargo build --release 只构建原生库。rf_parser::statements(&str, bool) 迭代借用切片的逻辑语句，tokenize 收集为 Vec。Kind 包括 Data、Separator、Comment、Continuation、Eol。line 从 1 开始，column 从 0 开始，以 Unicode 码点计数。plain_call 是待上下文确认的候选索引，不能独立用作语义分类结果。ordered_map 保证输入顺序。BatchPool::new(threads) 创建私有 Rayon 池，可反复调用 map 处理独立输入切片。PyO3 通过 python feature 开启。
