# Security policy

This independent project is experimental. Reports about the current development tree and the latest candidate are welcome. Older experiments are retained for comparison. No backport schedule or response deadline is promised.

## Report privately

Email **yolo-wuyou** at <0725yolo@gmail.com> with the subject `[Security] robotframework-rust-parser`. Keep sensitive details out of the subject line.

**Keep sensitive details out of public issues, pull requests, discussions and CI logs.** Do not send real credentials, private suites or customer data. Use a synthetic example and redact usernames and local paths.

In a private report, include the affected version or commit, operating system, Python and RF versions, installation method, affected entry point, expected behavior, observed impact and a minimal safe reproduction. Indicate whether the problem also occurs with the original RF parser.

## Scope and operating assumptions

- This project includes the Rust scanner, Python extension, workspace index, temporary storage and build scripts. The Robot Framework Foundation does not operate this project.
- Treat source text, model output and temporary payloads as potentially sensitive. Use a private directory you control when enabling `staging_dir`. The default configuration keeps index payloads in process.
- `max_cache_bytes` bounds committed source payloads only. A single large input, models, dependency graphs and in-flight reads can consume additional memory.
- Parsing a file and executing a test suite are separate operations. Review the code and dependencies before running contributed examples, build scripts or upstream test suites. The index accepts paths supplied by its caller and provides no filesystem sandbox.

## 中文报告方式

请将安全问题通过邮件私下报告给维护者 **yolo-wuyou**，地址为 <0725yolo@gmail.com>。建议使用邮件主题 `[Security] robotframework-rust-parser`，敏感细节请勿写入主题。

请勿在公开 Issue、PR、讨论或 CI 日志中放入漏洞细节、真实凭证、内部路径或客户套件。私下提供版本、环境、受影响接口、影响范围和脱敏的最小复现即可。启用暂存时，请选择由自己控制的私有目录。缓存预算只限制已提交的输入载荷，不是进程内存上限。
