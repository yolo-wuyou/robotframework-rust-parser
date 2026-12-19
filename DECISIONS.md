# 技术决策

1. 以 refs.json 的固定版本为判定依据。外部语料只解析，不执行测试内容。检出关闭行尾转换，Python 禁写字节码。
2. 使用项目内的 GNU Rust 工具链。机器未发现 MSVC 编译工具，不改系统 PATH。使用临时本地提交身份 Parser Development（未配置 Git 用户）。
3. 先分离扫描、语义分类、对象分配、模型和验证。保留 RF 的公开类，任何跨模块边界依赖都显式列出。原型不接管全局导入。
4. Spryker 的分段中位数中，分词与分派分别约 741 和 618 ms。Rust 负责分割、清理、分组、普通调用候选及 KEYWORD/ARGUMENT 标注，Python 校验上下文并处理模板。其他语义保持 RF 的真实实现。
5. 项目不引入 unsafe，保留原类构造器。PyO3 仅在原生扫描阶段释放 GIL，避免让 Rayon 接触任何 Python 引用计数操作。独立池按批次创建，以避免改变宿主进程的线程配置。
6. 官方索引可用但 crate 下载 TLS 握手失败。使用 HTTPS 镜像补齐本地缓存，每份包均按官方 Cargo.lock 核对 SHA-256 后才离线构建。Windows GNU 的测试依赖还需 MSYS2 binutils 的配套汇编器。未变更全局工具链。
7. 首轮 Spryker 中 _tokens_to_statements、_get_tokens、_split_to_lines 的 cProfile 自身时间分别约 239、172、140 ms。第二轮只对确认的单一调用直接构建 Statement，多行尾注释、CURDIR、控制流等继续走 RF 的 EOS 路径。公开 Token 接口保持完整。
8. 首轮压力样本峰值 93.44 MiB，原版 91.30 MiB。Spryker 中长度为 4 的空白分隔符出现 288127 次，数量远多于其他长度。第二轮复用四空格字符串和行号对象。单文件超过 128 KiB 时每次最多转换 1024 个逻辑语句，减少原生行描述符和 Python Token 共存；阈值为工程取值，未做穷举。计数直接消费迭代器。
