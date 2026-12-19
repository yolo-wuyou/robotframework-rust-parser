# 后续交接

以此目录为独立 Git 根目录。固定版本见 refs.json，检出在 .local/refs，虚拟环境在 .venv，项目工具在 .local/cargo 和 .local/rustup。不得直接改动上游。原型及兼容验证已完成，接下来采集 Release 结果。Windows GNU 工具需优先将 .local/toolchain/mingw64/bin 放入当前进程 PATH。
