# 后续交接

以此目录为独立 Git 根目录。固定版本见 refs.json，检出在 .local/refs，虚拟环境在 .venv，项目工具在 .local/cargo 和 .local/rustup。不得直接改动上游。Python 基线完整，接下来迁移 tokenizer 和普通语句的分派。
