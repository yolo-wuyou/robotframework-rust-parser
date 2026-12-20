# 等价性约定

0.6.0 在两套 RF 上各通过 234 项 pytest，重跑上一版 509,224 项差分，差异为零。具体 Path 的新读取路径覆盖 0、1、2,047、2,048、65,535、65,536 和 65,537 字节，另有尺寸失真、UTF-8 短读、关闭描述符、BOM、单独 CR 和 CRLF 验证。字符串、Path 子类和流沿用原入口。[嵌套体与索引回归](../tests/test_compact.py)检查延迟模板、非法重复设置、控制流及压缩后等长变动和回滚。

[变动序列](../tests/manifest_parity.py)另用 Python 按路径重算依赖闭包，逐轮比较事件顺序、完整模型、保存文本、重复刷新与存储统计。该测试使用专用可写副本和固定随机种子。见[本轮验收](COMPACT.zh-CN.md)。

0.5.0 在 RF 7.5.2.dev1 与 7.5.1 上各通过 204 项 pytest。重跑上一版 409,300 项差分后增加 [ProjectIndex 对照](../tests/index_parity.py)。每版包含 12,490 份可解码输入的新增与强制失效两条路径，各自验证两种 data_only 设置，另核对 2 个无效编码异常。合计 509,224 项，差异为零。清单重排、移除和未变动时不应返回模型的检查另计。比较的是覆盖语料与配置，不能据此推断所有 RF 版本都兼容。

索引的角色判断、路径身份与失效规则见 [API](API.md)。[回归测试](../tests/test_project_index.py)覆盖同时间戳等长度替换、资源边变更、循环依赖、回滚、提前关闭与可变模型隔离。原有 get_model 和 get_tokens 不会隐式读取索引。上游集成驱动覆盖公开解析调用，直接的索引对照另见[验收记录](REFRESH.zh-CN.md)。

0.4.0 在两套 RF 上分别执行 193 项 pytest，新增迭代器 88,928 项差分。每种模式按序比较 11,116 份 suite 输入，包括超大文件、两种 data_only、单线程和 8 线程。若迭代器提前结束、异常或额外产出，差分文件会记录对应位置。加上原有检查共 409,300 项，零差异。详见[批量验收](BATCHES.zh-CN.md)及[差分脚本](../tests/iter_parity.py)。

0.3.0 增加上游[完整 Python 单测和解析验收](SMALL_FILES.zh-CN.md)。上游解析验收 297 项两边均通过。候选完整单测三轮均通过 2,463 项，1 项由 RF 限制到 Python 3.13。原版两次复跑遇到 `test_time_left` 的时钟分辨率问题，失败状态和[最小复现](../benchmarks/clock_resolution.py)已保留。[集成驱动](../tests/integration/README.md)比较用例摘要与实际调用计数。全量差分独立于集成驱动，直接调用两个包。

0.3.0 在两个 RF 版本各通过 157 项 pytest。新增自定义 Path、缺失句柄信息、流所有权、语言隔离和并发用例。对六种规范节标题同时核对 Rust 候选和最终分类，另对比 AST 校验访问顺序与祖先块上下文。tests/section_matrix.py 以种子 5616 生成 600 份带多语言、混合标题、非法嵌套、模板与续行的输入。每份使用三种文件角色、两种 data_only、变量分词及两种 curdir 建模，合计每版 10,800 项附加比较，单独记录差异。结果见 [0.3.0 验收](SMALL_FILES.zh-CN.md)。

0.2.1 在原有检查上新增 Rust 属性测试，在每个逻辑语句边界恢复扫描并与一次性结果比较。Python 验证 48 行边界、Unicode 与 CRLF、附带尾注释和空行的续行、500 个参数与 500 行续行，以及保留第一次迭代结果的行为。两套 RF 各通过 121 项 pytest。

各阶段的检查数量、匹配异常和剩余平台限制见 [0.2.0 验收](ITERATIONS.zh-CN.md)。本文下方的首次实测与旧版复核均作为历史记录保留。

0.2 对复杂分类增加 10,012 项直接赋值对照，涉及嵌套、转义、单元格索引、非法输入和 5,000 层括号。额外矩阵将 12 组语句分别置于测试、关键字、设置和注释区，同时检查有无 CURDIR、变量拆分和 data_only。测试既要求进入 Rust 候选路径，也独立比较最终公开结果。原生调用预测不等于可执行性校验。

目标为固定提交的 robot.api.parsing。suite、resource、init 的入口各有独立上下文。保留路径、文本、流、编码处理、data_only、tokenize_variables、lang、curdir 的签名顺序和语义。

- 分词比较逻辑语句的边界、空项、全部 token 类型、值、行、起止列与错误。列按 Unicode 码点计算。原始 tokenizer 与 FileReader 规范化后的文本分别测。
- 对外迭代器保留 EOS、虚拟 END、变量拆分和语义错误。对比异常所属模块、类名与消息。
- 模型比较节点实际类型、字段顺序、属性、tokens、errors、source、languages、分支及位置。完整模型额外核对序列化写回（仅内存），data_only 无保真写回承诺。
- 涵盖空白、管道、注释、续行、嵌套、模板、Unicode、变量、无效语法、空文件和大文件。对公开样本保留逐项差异。两边同样抛错单列统计。
- 上游 utest/parsing 覆盖 tokenizer、tokens、lexer、model、statements、错误位置和 suite 目录。应分别跑原版和注入被测实现的隔离进程，禁止修改只读对照或把仅跑原版当成验证。
- 不对执行器、Python 对象二进制 ABI 或整个生态作推断。通过范围以实际测试记录为准。

## 首次实测

原版与接入版各运行 327 项解析测试，均无失败、错误及跳过。仅 tests/upstream.py 在独立进程替换上游测试实际导入的六个函数及原始 Tokenizer，测试源码不变，临时文件隔离。pytest 48 项覆盖签名、类型、保序、流、错误、模板延迟处理和 5000 个固定种子随机输入。Rust 5 项含两组 proptest。

| 数据集 | 文件 | 比较 | 相同异常 | 差异 |
|---|---:|---:|---:|---:|
| Helsinki | 51 | 408 | 0 | 0 |
| Spryker | 1064 | 8512 | 0 | 0 |
| RF | 1375 | 10998 | 20 | 0 |
| n10000 | 10000 | 80000 | 0 | 0 |
| stress | 1 | 8 | 0 | 0 |
| 合计 | 12491 | 99926 | 20 | 0 |

正常输出 99906 项，另有 14 次 VariableError 和 6 次 DataError 的类型和消息相同。一份非法编码文件没有原始 Unicode 输入，六个公开模式均保留，仅无法做两种原始分词。每份可解码样本比较两种原始分词、四种语义 Token 和两种模型，含 data_only 和变量拆分的组合。结果见 [summary.json](../results/validation/rust-v1/summary.json)。差异按文件、模式、字段位置及两侧值写入 differences.jsonl，零差异时文件为空。比较器遇到结果不一致时完成全量后返回非零状态。

## 优化后复测

v2 以相同清单重新进行全量差分，逐组结果与上表相同，见 [v2 结果](../results/validation/rust-v2/summary.json)。另设单行语句、延迟模板、无 curdir 的 data_only 以及大文件分块边界测试。表中结果限于实际语料和版本，不代表对任意输入的形式化证明。多文件模型批次另做顺序、重复项、异常和等价性测试。

## 最终交付包

最终将异常前已经产出的 Token 序列加入断言。交付 wheel 在[固定源码](../results/validation/final-pinned/summary.json)和 [PyPI 7.5.1](../results/validation/final-released/summary.json) 各通过 52 项 pytest 和 99926 次差分。两次使用同一批文件，不重复计入样本数。20 个一致异常对应 8 个上游样本，详见[逐项清单](../results/validation/expected-exceptions.json)。每次输出目录各有一份空的 differences.jsonl。

tests/batch_parity.py 将两个外部项目与万文件语料按 32 个文件分批，在 data_only 两种模式下对照原版的原始语句、计数及 1 和 8 线程完整模型。对照包含原始路径、顺序和节点位置，共 11115 个文件、[88920 个比较项](../results/validation/batches/summary.json)，差异为零。只比较 suite 语义，不能推断资源或初始化批量接口。
