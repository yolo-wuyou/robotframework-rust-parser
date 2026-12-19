# 已知问题

- 本项目依赖 RF 的私有 lexer、上下文和建模 API。目前实测 refs.json 中的 7.5.2.dev1 和 PyPI 7.5.1。其他微版本和 7.6 以上需单独适配。导入只在调用者主动改用本包的函数时加速。没有集成 Robot 命令行或运行器。
- Linux、macOS、Windows MSVC 及除 CPython 3.12 x64 之外的解释器均未实机验证。GitHub Actions 已配置，未远程运行。没有执行整个 RF utest 或全套 atest。
- Rust 实现了逻辑语句、赋值目标、VAR 选项、普通调用和 RETURN 候选。设置、语言、变量拆分、模板、复杂控制流、语法栈、校验及模型对象仍由 Python 执行。孤立代理码点无法转换为 Rust str，适配器对这种输入使用 RF 原版 tokenizer。count_many 只接收可编码成 UTF-8 的文本。
- 批量 get_models 只使用 suite 上下文。读取和模型构建串行，原生扫描并行。批内物化全部数据及模型，过大批次会抬升峰值。每批建池对短输入不划算。建议先试 1 线程和 32 到 128 个文件的小批次。
- 单文件仍需保留完整 Python Token，当前峰值无法普遍减少 20%。旧版纯 Rust 管道及续行的回退已通过同进程复测解决，文件读取、Python 对象与模型验证仍影响端到端收益。真实语料与微基准应分开解读，详见 BENCHMARKS.md。
- Python 缓存仅为静态语料实验，可能因相同时间戳及尺寸漏判更改，还会共享可变 AST。未提供持久化、增量解析或生产缓存。
- 原生 wheel 是本地未签名实验产物。dist/stream 下的 0.2.1 已检查源码路径和 RECORD。dist/semantics 和 dist/reuse 是 0.2.0 实验，dist/portable 是原版 0.1.0。请按 docs/BUILD.md 的哈希识别本次构建。dist 根目录及 target 下早期开发构建保留本地路径，不建议分发。
- Tokenizer.tokenize 按批次构造对象，但源字符串仍完整驻留。一个极长的逻辑语句可能超过批次阈值。若调用者把迭代器全部收集成列表，仍须持有全部 Token。语义 Token 和模型入口没有改为流式解析。
