# 解析架构

## 0.8.1 增量刷新

```mermaid
flowchart TD
    A[旧快照和完整清单] --> B{启用暂存且预算有限}
    B -->|是| C[线程按实际读取长度分批]
    B -->|否| D[纯内存扫描]
    C --> E[恢复清单顺序]
    E --> F[共享未变载荷，超量新载荷写入临时文件]
    F --> G[传播依赖失效]
    D --> G
    G --> H[按顺序用冻结输入构建 RF 模型]
    H -->|迭代耗尽| I[根据引用数、可选的单位重建成本及大小选择载荷]
    I --> J[先释放未选内容，再回填选中内容并提交]
    H -->|异常或提前关闭| K[放弃待提交快照并关闭临时文件]
    F -->|读写失败| K
    I -->|回填失败| K
```

[扫描器](../src/index.rs)用同一个迭代器分配路径，锁仅覆盖取出下一个路径的操作。每轮 Rayon 广播中，每线程在 128 个输入、累计原文达到 8 KiB、遇到读取错误三者之一发生时结束本批。排序恢复清单顺序后进行暂存，下一轮才领取新输入。每个线程最多有一个不受大小限制的尾文件。该上限不包含分配器、路径、压缩缓冲和已提交的索引。单线程仍逐项处理。

[暂存器](../src/index/staging.rs)按需打开单独的临时文件。Python 只在启用成本策略时对模型构造计时，Rust 在直接引用次数相同的候选之间以整数交叉相乘比较 ns/编码字节。旧快照直至成功提交才被替换。默认保留纯内存与大小策略。[API](API.md)说明保存内容、内存边界和错误处理。

## 0.7 载荷预算与模型构造

```mermaid
flowchart TD
    A[上次提交的清单和依赖] --> B[并行读入本轮清单]
    B --> C{可逐字节比较}
    C -->|是| D[复用相同内容 或 标记修改]
    C -->|已淘汰| E[等长标记失效 变长或变短标记修改]
    C -->|新路径| F[标记新增]
    D --> G[合并图变化和主动失效 沿依赖传播]
    E --> G
    F --> G
    G --> H[按顺序交付移除事件和新模型]
    H -->|异常或关闭| A
    H -->|完全耗尽| I[按预算释放载荷后提交]
    I --> A
```

Rust Entry 保留路径、原文长度和可选的共享载荷。未设置预算时不进入筛选。超过预算时，先统计去重后的直接引用次数，再以引用次数降序、编码字节数升序、清单位置升序扫描。只在剩余额度足够时保留载荷。若有 n 个文件和 e 条边，超额筛选的时间为 O(e + n log n)，临时空间 O(n)。这是确定性的选择规则，不能保证依赖闭包的总重建成本最小。

共享的 Arc 只释放当前快照的引用。生成器耗尽前，旧快照仍完整可用，待提交数据用来构造新模型，不重复读文件。成功后再释放未选中的内容，因此上限只适用于已提交编码载荷。显式调整预算和清空索引共用更新锁。[接口约定](API.md) 给出了淘汰、统计和回滚语义。

Python 层从上游 FileParser 取得节对应的模型类型，直接构造平铺区段、测试和关键字。识别到 FOR、WHILE、IF、行内 IF、TRY 或 GROUP 时，创建上游块解析器，交给 RF 处理嵌套、分支和 END。遇到名称或新节时重置栈。Rust 标注的单行输入在模板转换后读取首个数据单元的最终类型。多个赋值等不能直接确定类型的语句使用原始 Statement.from_tokens。

0.7.1 在校验分派时利用 RF 7.5 的节点结构。语句的字段元组为空，File 包含 sections，块至少包含 header 和 body。两套 RF 上的测试会检查这些假设。校验仍使用上游 ValidationContext 和每个节点的 validate。进入块后先压栈，再校验块和访问子节点，最后在 finally 弹栈。普通块和含 end 的块按字段顺序遍历，IF 与 TRY 通过通用访问器遍历分支。测试对照每个节点及其祖先，另验证校验抛出异常时所有块均已出栈。

## 0.6 内存与小文件路径

索引用当前清单的路径表建立“新编号到旧编号”映射，记录已移除的文件，再释放路径表。每个依赖列表只存排序去重后的目标编号。比较时先核对数量，再对每个目标执行旧编号查询，因而能识别重排、同一位置更换文件、增删依赖等情况。部分节点需要失效时才构建反向图。Python 边列表改按使用者分组，Rust 通过按输入位置排列的字节给出事件类型。无变化时不返回事件缓冲。

2 KiB 到 64 MiB 的输入尝试在 Rust 中使用安全 LZ4 块编码，节省至少 12.5% 才保留。长度相同也必须比对完整原文。没有外部压缩输入，大小和编码内容由进程内不可变快照维护。未变化的内容继续共享 Arc。更新时同时存在旧状态、待提交状态及每个活跃读取线程的暂存数据。超大文件、不可压缩数据和高变更比例仍可能提高峰值。

公开模型函数接收具体的 pathlib.Path 时，通过一次打开及 fstat 获取常规文件尺寸。非空且不超过 64 KiB 时额外请求一个字节，尺寸不符会在原描述符上读完剩余内容。没有元数据时保留原来的模型来源判断。字符串、Path 子类和流继续按 RF 规则分派。解码保留单独 CR，只移除最前面一个 BOM，规范化 CRLF。文件读取与解码异常仍交给 RF 的 DataError 表达。

已确认节类型和首个数据单元后，设置行及独立测试或关键字名称可直接创建相应的 RF 子词法器。实际设置解析、角色上下文和延迟处理顺序不变。嵌套体中只允许 Rust 已判定为普通调用且关键字为纯字母的语句跳过分派，控制标记和可能包含归一化空白的 ELSE IF 留在 RF 规则中。模板设置仍可追溯处理之前的调用。

## 0.5 文件级增量更新

```mermaid
flowchart TD
    Manifest["完整路径清单、当前依赖边、强制失效项"] --> Normalize["Python 转换绝对路径与边编号"]
    Normalize --> Scan["Rust Snapshot::scan 校验清单并读取每份文件"]
    Old["上一次提交的不可变原文"] --> Scan
    Scan --> Compare["逐字节比较，复用相同内容的 Arc"]
    Compare --> Invalidate["反向依赖队列传播失效"]
    Invalidate --> Pending["待提交快照与有序事件编号"]
    Pending --> Remove["按旧顺序交付移除事件"]
    Remove --> Build["按新顺序解码变更文件，扫描、建模与校验"]
    Build --> Events["FileChange 逐个交付调用方"]
    Events -->|完整耗尽| Commit["提交本轮快照"]
    Events -->|提前关闭| Abort["保留旧快照"]
    Scan -->|读取失败| Abort
    Build -->|解码或解析异常| Abort
```

实现位于 [Rust 索引](../src/index.rs)、[PyO3](../src/python.rs)和 [Python 适配器](../python/robotframework_rust_parser/project.py)。文件读取和比较释放 GIL，可选本次刷新独占的 Rayon 线程池，按输入编号收集。清单中的首个错误按输入顺序报告。路径映射使用哈希表，文件内容按完整字节切片比较。未改变的原文共享只读 Arc。依赖排序、去重后按路径判断集合变化，反向队列只把每个受影响文件加入一次。除读取和内容比较，成本还包括路径映射、边列表排序和遍历，以及对受影响文件的完整重新建模。

原文只在发生事件时按文件复制到 Python bytes，交由 RF FileReader 经内存流复用解码与 BOM、CRLF 规则。建模采用已比较的同一份原文，成功路径不会重新打开源文件。Rust 打开失败时再用 Python open 获取上游风格的系统错误文本，若期间文件修复仍报告本轮读取失败。目录更新没有文件系统级原子性，各输入可能来自不同时刻。事务限制在索引提交，调用方应另行暂存派生结果。

原文驻留与路径数、文件总大小和依赖图规模相关。变更期间旧快照和新快照同时存在，共享不变文件。长时间持有未结束的迭代器会阻止同一索引更新。完整语法树不进入缓存。未实现行级语法树增量编辑、文件监听、持久化、自动导入解析或运行时依赖推断。

## 0.4 顺序迭代与并行分词

`iter_models` 采用拉取式迭代。单线程直接调用 get_model。多线程将输入源和读取结果分开，只在当前批次内借用 Python 字符串。PyO3 在释放 GIL 的区间调用 BatchPool::map。Rayon 按编号收集各个输入的扫描结果，借用的字符串始终有 Python 持有者。回到 Python 后由 Factory 构造 RF Token。返回每个 File 时从暂存列表移除其分词结果，下一批读取前释放已消费的暂存对象。线程池归此生成器所有，不使用全局池。未消费批次在发生异常或关闭生成器时释放。保留已返回模型的生命周期由调用方决定。

`get_models` 和 `tokenize_many` 继续一次处理整批输入。单文件入口的解析路径保持不变。只有独立输入的扫描步骤可以并行，RF 的语言配置、可变模型和错误处理保持顺序。

## 0.3 处理小文件

1. Python 继续通过 RF FileReader 判断输入是文本、路径还是流，并复用它的 UTF-8 解码、BOM 和 CRLF 规则。读取普通文件时从已打开句柄取得文件类型。构造模型时把原路径写入 File.source，省去 FileParser 为此目的进行的第二次路径查询。无法取得元数据、调用方提供流或自定义 Path 时仍沿用 RF 判定。上游在稍后查询路径，外部并发修改文件名时两者存在时间差。
2. 仅在 lang=None 时复制当前解释器导入时构建的 RF 英语配置。语言实例、翻译表、布尔值集合与正则状态隔离到每次调用。调用方显式提供的语言设置交由 RF 处理。
3. Rust 的 section_header 只匹配单数据单元的六种标准英文标题。内部负整数提示以按位取反编码下标，0 代表 RF 处理，正数代表缩进体内候选。Python 使用当前语言映射和文件类型复核。仅在 suite 且映射保持标准含义时直接创建对应 RF 节分析器，省去对候选节逐个重试。原始 Token 分词不启用预测。
4. 在 0.3 版本，模型由 RF 语法栈构造。校验器继承 ModelValidator，只针对 File 的 sections 和只含 header、body 字段的普通块按原字段顺序遍历。保留 ctx.block、node.validate 和每个子节点的访问。含 end、orelse 或 next 的块继续由 RF 遍历。附加测试逐节点核对原版与新遍历的类型顺序和祖先块栈。

[固定源码](https://github.com/robotframework/robotframework/tree/29ebd9accbaa8cf637c7dd250eb0c1f11b61270d/src/robot/parsing)。下图分开目录发现与文件内解析。连线表示数据或服务依赖，省略标准库。

```mermaid
flowchart TD
  S["suitestructure.py · 文件发现与筛选"] --> B["running.builder / 调用者"]
  B --> A["robot.api.parsing → parsing/__init__.py"]
  A --> P["parser/parser.py · get_*_model"]
  A --> L["lexer/lexer.py · get_*_tokens"]
  P --> L
  R["robot.utils.FileReader"] --> L
  L --> T["lexer/tokenizer.py · 行、列、逻辑语句"]
  T --> K["lexer/tokens.py · Token"]
  K --> X["lexer/blocklexers.py · FileLexer"]
  X --> Y["lexer/statementlexers.py · 语句分类"]
  C["lexer/context.py · 文件及局部状态"] --> X
  C --> Y
  G["robot.conf.Languages"] --> C
  G --> H["lexer/settings.py · 选项校验"]
  H --> C
  V["robot.variables"] --> K
  V --> Y
  Y --> E["lexer/lexer.py · 补 EOS、虚拟 END、可选变量分词"]
  E --> O["公开 Token 迭代器"]
  E --> D["parser/parser.py · CURDIR 替换、按 EOS 聚合"]
  D --> M["model/statements.py · Statement.from_tokens"]
  V --> M
  U["running.TypeInfo / UserKeywordArgumentParser"] --> M
  M --> F["parser/fileparser.py · 文件和分节"]
  F --> N["parser/blockparsers.py · 嵌套栈及分支"]
  N --> W["model/blocks.py · File、Section、Block"]
  I["model/visitor.py · visitor、transformer"] --> Z["ConfigParser / ModelValidator"]
  W --> Z
  Z --> Q["File AST → 访问、改写、保存、执行模型构建"]
```

## 职责与迁移风险

| 模块 | 具体工作及可能产生开销的操作 | 难度 |
|---|---|---|
| 三层包入口、suitestructure | 导出类、扩展名筛选和目录遍历，目录 I/O 不计入单文件解析 | 低，保留 |
| lexer.lexer | FileReader 解码、保留完整列表同时送数据副本分类、尾注释拆分、EOS 迭代 | 中，异常时点敏感 |
| tokenizer | splitlines、正则分隔、去空、续行合并，含 Token 分配 | 低，边界可独测 |
| tokens | 可变槽、错误、列号、VariableMatches、特殊 END/EOS 类 | 中，类身份必须保持 |
| blocklexers | 构造子 lexer，先应用设置、处理嵌套与模板 | 高，存在非局部依赖 |
| statementlexers | 分派调用、控制流、赋值、选项和错误 token | 高，依赖变量规则 |
| context / settings | 语言、关键字与用例设置、去重、推荐和错误文本 | 高，随 RF 版本变化 |
| parser.parser | 消费 EOS、分派 Statement、管理解析栈、配置和校验 | 中，生成器与对象交错 |
| fileparser / blockparsers | section 和块节点分配、IF.orelse、TRY.next、END 收束 | 中，错误恢复须精确 |
| model.statements | 具体语句类型、属性和语法检查 | 高，依赖运行时 |
| model.blocks / visitor | 位置计算、访问、校验、写回和变换 | 高，Python 可变对象契约 |

表中为代码路径分析，定量归因见性能基准。py 文件名相对 src/robot/parsing；各子包 __init__.py 重导出相关入口。

## 原型接入点

```mermaid
flowchart LR
  Read["RF Lexer._read"] --> Scan["Rust lines / spaces / pipes"]
  Scan --> Clean["Row.finish / tokenize"]
  Clean --> Raw["原始逻辑语句"]
  Raw --> Hint["predict · 赋值、调用、VAR、RETURN 候选"]
  Hint --> Bind["PyO3 · 创建 RF Token，暂存缩进列号"]
  Bind --> Guard{"测试或关键字体内且没有未闭合块"}
  Guard -->|调用| Late["记录候选调用，设置分类完成后按模板改写"]
  Guard -->|VAR 或关键字内 RETURN| Late
  Guard -->|其他语句| RF["恢复数据类型 → RF FileLexer.input"]
  RF --> Emit["RF Lexer.get_tokens"]
  Late --> Emit
  Late -->|单行且无需 CURDIR| Direct["Statement.from_tokens"]
  Emit --> Convert["按 EOS 聚合，处理行内 IF 和 CURDIR"]
  Direct --> Ast["RF _statements_to_model → 配置和校验 → File"]
  Convert --> Ast
```

扫描切片只在输入有效期间借用，UTF-8 字节索引只用于切片和识别 ASCII 分隔符，列号按码点计数。逻辑语句共用暂存区，每次只处理新增行。跨文件可变状态不进入核心。文件间调用通过 ordered_map 并行，Python 转换和后续语义仍串行。

## 0.2 分类边界

1. 原始分词接口完全绕过预测。模型和语义 Token 接口只在行首存在一个可恢复的空缩进单元时预测，空单元记录原列号，行号来自同一物理行。这里的列号只存在于内部缓冲区。
2. Rust 逐字节平衡花括号和方括号，反斜杠按奇偶数处理。不递归、不解析变量的运行时值。连续赋值可带末尾等号，支持无关键字的赋值行。赋值后遇到 IF 整行保留给 RF。VAR 从右往左识别连续且不重复的合法选项，separator 只对标量开放。RETURN 仍须经过关键字上下文检查。
3. Python 检查当前测试、关键字和未关闭的嵌套块。拒绝候选时补回原始空 Token，清除预测类型，由 RF 完整处理。模板延后到设置处理完成，再把调用中的 ASSIGN 和 KEYWORD 标为 ARGUMENT。VAR 保留声明语义。
4. 模型入口可直接复用已确认的边界。普通组过滤上游忽略的标记后构造 Statement。遇到内部 EOS 标记、内联 IF、CURDIR 替换时调用 RF 原流程。公开 Token 流保留 EOS、虚拟 END、变量拆分和全部错误位置。

## 临时内存

PyO3 每次转换至少 16 个语句时，为前 16 个 Token 位置各保留最近一个长度为 2 至 128 UTF-8 字节的不可变字符串。四空格分隔符使用已有常量。只在内容完全相等时复用字符串。每次转换结束即释放暂存引用，不在不同文件间共享。每个 Token 独立创建，修改仍由原始 RF 类负责。大于 128 KiB 的单文件分块转换，每次至多 1,024 个逻辑语句。批量接口仍先收集整批。

在模型路径中，已确认可直接建模的行改用 tuple，RF Statement 构造器可直接持有这一元组。模板解析修改其中的 Token 类型。原始行列表、公开 Token 迭代器与批量结果的类型不变。

## 0.2.1 原始 Token 迭代

仅 Tokenizer.tokenize 的原始单文件迭代采用有限预取。Rust 的 positioned 记录预读物理行在源串中的 UTF-8 字节位置及一基行号。达到 384 个 Token 或 48 条完整逻辑语句后，下一批从该行重新开始，首个预读行最多额外扫描一次。行结束符、注释和空白可能在 data_only 模式被过滤，恢复位置直接取自原始输入。PyO3 校验偏移合法性和行号溢出。无需长期持有跨调用的借用，也不需要裸指针或更改垃圾回收设置。

调用方可以提前停止，保留行的用户仍能独立修改其 Token。一次转换不会切开一个续行链，因此单个逻辑语句的对象数允许超过阈值。批量列表、语义 Token 与 File 入口仍然需要完整结果，不能将该迭代器的峰值内存推广给这些 API。
