# 上游调查

2026-12-19（本机日期）。[官方仓库](https://github.com/robotframework/robotframework) 默认分支 HEAD 和本地浅克隆的提交均为 [29ebd9a](https://github.com/robotframework/robotframework/tree/29ebd9accbaa8cf637c7dd250eb0c1f11b61270d)，版本 7.5.2.dev1。完整 ID 在 [refs.json](../refs.json)。

| 数据源 | Git 前缀 | .robot 和 .resource 文件 | 字节 |
|---|---|---:|---:|
| [Helsinki](https://github.com/City-of-Helsinki/tilavarauspalvelu-robot/tree/b00dec83db75521b447eca8e30e3afac8e67f5e5) | b00dec83 | 51 | 407435 |
| [Spryker](https://github.com/spryker/robotframework-suite-tests/tree/55de5c73a4d83cd5b7aeb192c8cc4aec2149480b) | 55de5c73 | 1064 | 11332897 |
| RF 全仓（含非法输入） | 29ebd9ac | 1375 | 3414545 |

## 需求和已有工作

[Issue #5616](https://github.com/robotframework/robotframework/issues/5616) 正文讨论 robotunused、RobotCode、RoboCop 重复处理文本的代价，提议用两份真实项目区分 Python 改良、结果缓存与 Rust 移植。当前检出的文件数有别于当时估计。GitHub REST 详情请求限流，改用同一 Issue 页面内嵌数据，读取正文与全部两条评论。

- Lakitna 补充了序列化与压缩实验。压缩大幅缩小持久化文件，分目录 I/O 方差突出。命中内存缓存与首次创建模型是不同任务。
- HackXIt 提供初步探索并提醒数字尚未独立验证。以上均不计入本仓测量。

检索公开远端的 12 个分支名和 GitHub PR 搜索 [rust](https://github.com/robotframework/robotframework/pulls?q=is%3Apr+rust)、[5616](https://github.com/robotframework/robotframework/pulls?q=is%3Apr+5616)、[parser performance](https://github.com/robotframework/robotframework/pulls?q=is%3Apr+parser+performance)，分别返回 2、0、6 条 PR。#5241 涉及诊断，#5477 为依赖更新，#5686 涉及 docstring，#4614 为自定义解析器接口。均未发现等价的 Rust 核心。另检索 [robotframework language:Rust](https://github.com/search?q=robotframework+language%3ARust&type=repositories)，结果包括 [botwork](https://github.com/dhilipsiva/botwork) 独立框架及 [robotrun](https://github.com/LucianCrainic/robotrun) 运行器。范围仅限公开索引与可见分支名，未审计所有 fork。

## 维护约束

按 [许可证](https://github.com/robotframework/robotframework/blob/29ebd9accbaa8cf637c7dd250eb0c1f11b61270d/LICENSE.txt) 和 COPYRIGHT.txt 保留 Apache-2.0、权利人及修改声明。名称只说明互操作性。语料不随包分发。

[贡献规范](https://github.com/robotframework/robotframework/blob/29ebd9accbaa8cf637c7dd250eb0c1f11b61270d/CONTRIBUTING.rst) 建议主题分支、PEP 8、公共类型标注、文档字符串和 invoke format，新增行为补用户文档和测试。utest/README.rst 规定 unittest 与 test_ 前缀，utest/run.py 可跑全套。atest/README.rst 说明 atest/run.py 驱动自验，默认排除 no-ci。向上游提案前需要在可写副本跑完整测试，确认多解释器和二进制分发政策。本仓仅本地开发，未对外提交。
