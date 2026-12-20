# 性能实验

## 0.8.2rc1 分发复测

Windows x64 GNU、CPython 3.12.10、RF 7.5.2.dev1、Release。7 组语料各 10 轮。以下为完整模型计时中位数，内存为 10 轮进程峰值的最大值。对照来自既有相同语料的原版 Python 归档，跨时间测量会受机器负载影响。该版本的解析器代码与 0.8.1 相同。

| 语料 | Python 毫秒 | 候选版毫秒 | 完整模型加速 | 峰值内存变化 |
| --- | ---: | ---: | ---: | ---: |
| Helsinki | 140.75 | 69.66 | 2.02× | +2.70% |
| Spryker | 2267.06 | 1028.51 | 2.20× | +0.69% |
| 10,000 个小文件 | 2478.06 | 1446.43 | 1.71× | +2.80% |

[完整数据](docs/performance/preview/iterations.csv)中核心计数加速为 2.27–3.88×，完整模型为 1.71–4.35×。本轮没有普遍达到峰值内存降低 20% 的目标。[原始数据](results/next/preview)中的环境字段记录计时时的基础提交，改动文件以 inputs.json 为准。

首次 [Criterion 记录](results/next/preview/criterion.log)中三个项目均比本机历史基准慢。用两个版本当时生成的 Release 可执行文件进行了 [10 组交错复测](results/preview/paired.json)，每组对调先后顺序，每个测试进程每种输入采 20 个样本。与 0.8.1 比较，[配对耗时变化中位数](docs/performance/preview/paired.csv)为空格 −0.31%、管道 +9.04%、续行 −4.77%。管道 10 对中有 7 对较慢，范围 −21.00% 到 +38.23%。源码哈希一致，波动较大，尚不能确认稳定回退或推断原因。不宣称此次分发改动提高了解析性能。

## 0.8.1 暂存扫描和导入编辑

[中文验收报告](docs/WINDOWS.zh-CN.md)及[图表](docs/performance/windows/windows.svg)使用 Windows x64、CPython 3.12.10，Rust GNU Release。1,000 个小文件、四线程、零预算暂存，[扫描中位数](docs/performance/windows/scan.csv)从 32.59 降到 16.48 ms。12 轮同进程配对均变快。这个计时不包含完整建模。

[公开导入图脚本回放](docs/performance/windows/edits.csv)比较完整字节缓存。Spryker 修改一个普通文件时 Python 57.95 ms、Rust 19.47 ms。修改被广泛引用的资源时，两端重建 967 份模型，分别为 1,933.92 和 732.05 ms。Helsinki 同类编辑为 97.55 和 48.09 ms。半额成本策略的收益随图和编辑类型变化。

[峰值](docs/performance/windows/heavy.csv)、[真实调额](docs/performance/windows/projects.csv)、[单文件成本](docs/performance/windows/costs.csv)、[历史基线与本轮独立进程](docs/performance/windows/iterations.csv)、[原始记录](results/windows)、[实验方法](benchmarks/README.md)。默认完整解析的峰值并未普遍降低 20%。

## 0.7.1 模型校验与预算复核

[完整建模](docs/performance/leaves/paired.csv) 使用同进程 12 轮均衡轮换。Helsinki、Spryker 和万文件相对原版分别加速 2.13、2.51 和 1.97 倍，万文件耗时从 2,210.06 降至 1,123.35 ms。万文件预读文本在[相邻版本对照](docs/performance/leaves/preloaded.csv)中从 447.63 降至 430.15 ms。单独的[校验分段](docs/performance/leaves/ast.csv)中，Spryker 从 157.60 降至 124.75 ms，12 轮均快于 0.7.0。[访问计数](docs/performance/leaves/profiles.csv)显示访问次数不变。

[独立进程](docs/performance/leaves/iterations.csv)中，压力文件建模峰值降低 22.15%，其他六组均未达到 20% 目标。16 MiB 低压缩率数据在 4 MiB 上限下，索引新增工作集减少 75.47%，峰值基本不变。[预算对照](docs/performance/leaves/cache.csv)和[调额复测](docs/performance/leaves/resize.csv)同时记录额外的重建代价。完整边界和未达标项见[验收报告](docs/BUDGET.zh-CN.md)。

[相邻版本完整建模](docs/performance/leaves/dispatch.csv)中，Spryker 首测 0.7.1 为 1,190.00 ms，0.7.0 为 1,003.95 ms。24 轮复测分别为 1,129.83 和 1,172.96 ms。方向不稳定，不能承诺该项目相对 0.7.0 的端到端收益。

![完整解析和校验](docs/performance/leaves/leaves.svg)

## 0.7.0 载荷预算、回放与模型构造

[交错对照](docs/performance/budget/paired.csv) 中的万文件完整解析耗时从原版 2,472.62 ms 降至 1,395.37 ms。上版 0.6.0 为 1,485.60 ms。[独立进程](docs/performance/budget/iterations.csv) 的 0.7.0 为 1,579.35 ms，上版为 1,510.09 ms。独立进程对比使用不同时间的历史实测，12 轮交错对比采用相同进程中的均衡轮换，二者均保留。预读文本的万文件完整建模仍比 0.6.0 多用 48.40 ms。10、100、1,000 个文件和 Helsinki 的路径建模另测 24 轮，相对上版加速 1.04、1.08、1.05 和 1.07 倍。

[缓存压力测试](docs/performance/budget/cache.csv) 使用 64 个低压缩率文件，载荷从 16 MiB 减到 4 MiB，索引工作集增量从 18.16 降至 4.24 MiB。进程峰值仅从 58.57 降到 58.30 MiB。清单仍完整，无变化时重建 48 项，刷新从 2.85 增至 28.38 ms。另有[公开项目调额](docs/performance/budget/resize.csv)、[默认索引工作集](docs/performance/budget/memory.csv)、[变更对照](docs/performance/budget/refresh.csv)和[独立 AST 分段](docs/performance/budget/ast.csv)。

![载荷和语法树分段](docs/performance/budget/budget.svg)

## 0.6.0 索引内存与小文件

两版共 60 个独立进程。万文件平铺、万文件 79,936 条依赖边与 Spryker 三组，0.6 相对 0.5 的进程峰值降幅分别为 5.03%、31.79% 和 13.15%。以调用方准备好路径与依赖图为起点，无变化刷新后的新增工作集分别下降 31.34%、65.63% 和 47.24%。Spryker 原文的编码长度下降 79.65%。这三种口径不能相互替代。

![索引内存和不使用索引的小文件性能](docs/performance/compact/compact.svg)

关闭索引后用原版 Python、0.5.0 和 0.6.0 交错 12 轮。10、100、1,000 与 10,000 小文件相对原版的完整建模加速分别为 1.79、1.83、1.82 和 1.85 倍。独立进程相对最初基线分别为 1.70、1.78、1.46 和 1.64 倍。分词和完整建模两项在 12 轮交错中均为 7/7 达标，在独立测量中各 6/7 达标。

[验收报告](docs/COMPACT.zh-CN.md) · [内存](docs/performance/compact/memory.csv) · [交错与复测](docs/performance/compact/paired.csv) · [独立进程](docs/performance/compact/iterations.csv) · [阶段探针](docs/performance/compact/stages.csv) · [刷新](docs/performance/compact/refresh.csv) · [复现](benchmarks/README.md)

## 0.5.0 文件级增量解析

在三个工作区每 100 个路径中编辑首个文件。四线程索引与同版 Python 内容筛选均读取所有文件，仅重建变动的模型。Helsinki、Spryker 和合成万文件更新大纲的中位耗时分别由 4.42、135.62、716.63 ms 降至 2.16、53.70、161.27 ms。万文件的进程峰值由 57.86 升至 65.89 MiB。若调用方能可靠提供变化清单，0.4.0 只处理指定的 100 份输入耗时 93.25 ms，未计入变更发现成本。

![三种工作区少量修改后的大纲刷新](docs/performance/refresh/refresh.svg)

关闭索引执行完整建模，同进程交错 12 轮，Helsinki 与 Spryker 加速 1.88 倍与 2.29 倍，万文件为 1.46 倍。交错组分词 7/7、建模 4/7 达到基础目标。按原始 Python 基线另做十轮隔离测量，分词 4/7、建模 3/7 达标，峰值仅单个压力文件降幅超过 20%。两种测试的结果均保留。

[中文验收](docs/REFRESH.zh-CN.md) · [十轮刷新](docs/performance/refresh/refresh.csv) · [交错复核](docs/performance/refresh/paired.csv) · [独立进程](docs/performance/refresh/iterations.csv) · [原生分词](docs/performance/refresh/native.csv) · [复现命令](benchmarks/README.md)

## 0.4.0 逐个消费模型

[验收报告](docs/BATCHES.zh-CN.md)和[十轮实测 CSV](docs/performance/batches/batches.csv)对比逐文件 Python、完整列表、手动分批和两种迭代模式。Spryker 在单线程迭代时为 1,028.95 ms，相对原版 2.93 倍。万文件在 8 线程、每批 32 个输入时为 1,800.05 ms，相对原版 2.01 倍。峰值与完整列表相比下降 79.79% 和 62.54%，与原版逐文件相比分别变化 −1.01% 和 +4.16%。

同一版本另做[七组独立进程测试](docs/performance/batches/iterations.csv)。按初始 Python 基线，分词 6 组达到 2 倍，完整模型 3 组达到 1.5 倍。小文件测试受时段和 I/O 影响，100 到 10,000 个小文件在这组对照中出现回退。仅压力文件峰值降幅超过 20%。详细报告同时列出原版复跑对照。

![0.4.0 批量读取的峰值工作集](docs/performance/batches/memory.svg)

## 0.3.0 万文件与公开项目

详见[中文验收报告](docs/SMALL_FILES.zh-CN.md)。[同进程交错实验](docs/performance/small/paired.csv)中，Helsinki、Spryker、万文件和压力文件的完整模型分别加速 2.07、2.32、1.64 和 2.94 倍，原始分词分别加速 3.60、3.17、2.45 和 2.83 倍。万文件从路径到校验完成耗时 2.25 秒，较同场 0.2.1 降低 31.35%。

[独立进程复跑](docs/performance/workers/workers.csv)中万文件仅加速 1.30 倍，小文件仍有波动。压力文件峰值降低 22.42%，其他六组为 −0.49% 至 +1.78%。[交替冷启动](docs/performance/workers/first-file.csv)中位为原版 572.55 ms、新版 579.28 ms。所有结果限定于 Windows GNU x64、CPython 3.12.10、RF 7.5.2.dev1 和 Release 构建。

![0.3.0 万文件模型耗时](docs/performance/small/small.svg)

## 0.2.1 历史对照

见 [0.2.1 验收及数据边界](docs/STREAM.zh-CN.md)。对 Python 原版，Helsinki、Spryker、万文件和压力文件的 [12 轮完整模型](docs/performance/stream/models.csv)分别加速 1.67、2.04、1.23、2.81 倍。[16 轮同输出原始分词](docs/performance/stream/tokens.csv)分别加速 3.33、2.95、2.84、2.55 倍。内存、分位数、CPU 和吞吐在[独立进程表格](docs/performance/stream/iterations.csv)。0.2.0 的对照分开保留。

![0.2.1 核心和模型速度](docs/performance/stream/stream.svg)

## 0.2.0 历史结果

详见[四轮验收](docs/ITERATIONS.zh-CN.md)。[六种实现交错比较](docs/performance/iterations/paired-iterations.csv)每种 12 次。完整路径到模型相较同场 Python 在 Helsinki、Spryker、10,000 小文件和 30,002 行压力文件上依次加速 1.86、2.40、1.21、3.18 倍。同输出分词分别加速 2.79、2.03、2.93、1.15 倍。模型峰值取自[独立进程](docs/performance/iterations/iterations.csv)。所有速度均基于相同输出边界，未用原生计数推算完整性能。

![完整模型 12 轮交错中位数](docs/performance/iterations/iterations.svg)

阶段 10 见 [Release 归档](results/next/reuse/release/environment.json)。按每组 10 次试验的进程最大峰值，30,002 行压力文件从 Python 的 91.30 MiB 降到 71.38 MiB，降幅 21.82%。同一文件在阶段 9 为 80.16 MiB。Helsinki、Spryker 和 10,000 小文件的峰值分别较 Python 增加 0.74%、0.49%、1.49%。10 次新进程冷启动中位为 Python 442.33 ms、0.2.0 为 451.08 ms，均包括解释器启动、导入、首文件与退出。

阶段 8 的 [构造器探针](results/next/probe/constructor.csv) 和 [语料计数](results/next/probe/populations.csv) 单独存档。模型 profile 中 RF Token.__init__ 的总调用数（含子类）从 46,457 降至 37,371（Helsinki），从 934,093 降至 811,069（Spryker）。相同扫描器哈希下，单独测量的 Spryker 模型中位耗时从 976.10 升到 1,119.80 ms。调用数下降不足以证明端到端加速，需参看后续交错实验。

阶段 7 见 [同进程原始数据](results/next/scan/native/native.csv)。编译 8b89139、a34732b 和工作树三份扫描器到同一个优化二进制，先逐项比对输出，再轮换次序运行 24 轮。相对 a34732b，每 1,000 个语句的中位时间（µs）从 140.74 到 121.12（空格）、190.47 到 146.71（管道）、223.15 到 141.45（续行）、519.75 到 332.84（4 行续行链）。独立 Criterion 中心估计分别为 117.80、147.00、138.64 µs。完整 RF 模型另测，不按此推算。

以保留语义的完整模型为用户侧指标。分段测量用于归因。Issue 的历史数据不作为本机基线。

见 [Python 基线](docs/PERFORMANCE_BASELINE.md)。Helsinki 140.745 ms，Spryker 2267.062 ms，万文件 2478.055 ms。

## 0.1.0 历史端到端结果

Windows 11，Ryzen 9 8940HX，CPython 3.12.10，RF 7.5.2.dev1，Rust 1.100.1 GNU Release。每个工作负载将五种方法交错执行 10 轮，轮换首位并反向执行，降低运行顺序偏差。表中是包含文件读取和模型校验的中位毫秒数。原版与优化版均逐个释放模型，批次大小上限为 128。加速比是时间中位数之比。

| 语料 | 原版 | Python 优化 | Rust + PyO3 | 批量 1 线程 | 批量 8 线程 | 逐文件加速 |
|---|---:|---:|---:|---:|---:|---:|
| Helsinki | 122.05 | 112.25 | 87.40 | 94.84 | 90.28 | 1.40× |
| Spryker | 2390.82 | 2021.01 | 1248.72 | 1520.03 | 1543.00 | 1.91× |
| 10000 个短文件 | 2759.71 | 2549.73 | 2443.71 | 1828.62 | 1952.69 | 1.13× |

![交错复核时延](docs/performance/paired.svg)

独立进程分组实验得到 1.95×、2.30×、1.26×。两次实验的负载时段和进程状态不同。交错实验波动也很明显，Helsinki 逐轮比值范围为 1.13 到 1.67，Spryker 为 1.48 到 2.27。不要将任何一组当成固定保证。

![分组实验速度](docs/performance/speed.svg)

## 解释与边界

- 等输出的核心指标指预读文本到原始 RF Token。Helsinki 和 Spryker 分别 3.06× 和 2.42×，压力样本只有 1.38×。暂未独立移植完整语法解析器。
- Spryker 原生计数单线程 38.13 ms、8 线程 6.56 ms。相同文本转成 Python Token 用 259.01 ms，跨语言物化差距明显。第二轮 profile 的 Token.__init__ 自身约 200 ms。对象创建、语义和校验仍在 Python 执行，不能把计数吞吐当作 AST 吞吐。
- 原生多线程有建池和调度成本，短语料甚至更慢。批量 8 线程在 Spryker 和万文件完整模型上均落后于批量 1 线程。默认保留单线程。无跨进程序列化，持久缓存未引入。
- 原版万文件分段中读取约 753 ms，切分约 346 ms。优化扫描的收益受文件操作、语言上下文和 Python 对象固定成本限制。1.05 MB 的单文件与万文件有完全不同的成本结构。
- Spryker 内存缓存首次填充 3506.31 ms，热命中仅 8.75 ms，进程峰值约 202.32 MiB。它按路径、大小和 mtime 匹配，返回同一可变对象。只适合静态输入的只读实验。
- 独立进程实测完整模型峰值，Helsinki 41.30 → 41.39 MiB，Spryker 46.11 → 45.94 MiB，万文件 50.86 → 51.02 MiB，压力样本 91.30 → 80.40 MiB。没有达到统一降低 20% 的目标。未扣除解释器基线。

![进程峰值](docs/performance/memory.svg)

## 原生微基准的回退

Criterion 计时对象为构建完整 Rust 借用切片向量，输入各 1000 次重复，1 秒预热、2 秒采集、20 个样本。以下为斜率估计的微秒数，完整原始样本和估计分别存放在 [v1](results/criterion/)、[v2](results/criterion-v2/) 和 [v2 复测](results/criterion-repeat/)。

| 输入 | v1 | v2 | v2 复测 |
|---|---:|---:|---:|
| 空格 | 172.74 | 202.54 | 155.27 |
| 管道 | 178.30 | 237.11 | 205.76 |
| 续行 | 232.73 | 304.66 | 329.76 |

空格结果波动，管道和续行在两次 v2 实验中均慢于 v1。v2 新增流式迭代器和分批物化。微基准只测收集向量的路径，无法单独证明回退来自迭代器。保留 v2 的依据是大文件进程峰值下降和真实语料完整解析改善。下一步应交错比较等价的原生收集方式，检查分配次数和续行拼接成本。

[分组详细表](docs/performance/README.md) · [统计 CSV](docs/performance/summary.csv) · [复现](benchmarks/README.md) · [原始数据](results/) · [对照后热点](results/rust-v2/spryker-rs-profile.json)
