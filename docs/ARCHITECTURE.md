# 解析架构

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
  Raw --> Hint["plain_call · 上下文待确认"]
  Hint --> Bind["PyO3 · 创建 RF Token"]
  Bind --> Guard{"测试或关键字体内且没有未闭合块"}
  Guard -->|普通调用| Late["记录首词，设置分类完成后应用模板"]
  Guard -->|其他语句| RF["恢复数据类型 → RF FileLexer.input"]
  RF --> Emit["RF Lexer.get_tokens"]
  Late --> Emit
  Late -->|单行且无需 CURDIR| Direct["Statement.from_tokens"]
  Emit --> Convert["按 EOS 聚合，处理行内 IF 和 CURDIR"]
  Direct --> Ast["RF _statements_to_model → 配置和校验 → File"]
  Convert --> Ast
```

扫描切片只在输入有效期间借用，UTF-8 字节索引只用于切片，列号按码点计数。缓存键和跨文件可变状态不进入核心。普通调用要求首个数据单元为空，次单元非空，排除设置、赋值前缀和控制字。遇到模板时在惰性输出前修正关键词。文件间调用通过 ordered_map 并行，Python 转换和后续语义仍串行。
