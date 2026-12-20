# Security policy

This independent project is experimental. Reports about the current development tree and the latest candidate are welcome. Older experiments are retained for comparison. No backport schedule or response deadline is promised.

## Report privately

Use the repository's private vulnerability reporting channel if one is available. If there is no private channel, request one from the repository owner using only a neutral message such as “Please provide a private contact for a security report.” Wait for a private route before sharing details. No public security email is designated in this source snapshot.

**Keep sensitive details out of public issues, pull requests, discussions and CI logs.** Do not send real credentials, private suites or customer data. Use a synthetic example and redact usernames and local paths.

In a private report, include the affected version or commit, operating system, Python and RF versions, installation method, affected entry point, expected behavior, observed impact and a minimal safe reproduction. Indicate whether the problem also occurs with the original RF parser.

## Scope and operating assumptions

- This project includes the Rust scanner, Python extension, workspace index, temporary storage and build scripts. The Robot Framework Foundation does not operate this project.
- Treat source text, model output and temporary payloads as potentially sensitive. Use a private directory you control when enabling `staging_dir`. The default configuration keeps index payloads in process.
- `max_cache_bytes` bounds committed source payloads only. A single large input, models, dependency graphs and in-flight reads can consume additional memory.
- Parsing a file and executing a test suite are separate operations. Review the code and dependencies before running contributed examples, build scripts or upstream test suites. The index accepts paths supplied by its caller and provides no filesystem sandbox.

## 中文报告方式

如仓库提供私密漏洞报告入口，请通过该入口联系维护者。若入口尚未开通，先向仓库所有者请求私密联系方式，公开消息只需说明“希望获取安全问题的私密报告渠道”。确认私密渠道后再提交详情。当前源码未指定公开安全邮箱。

请勿在公开 Issue、PR、讨论或 CI 日志中放入漏洞细节、真实凭证、内部路径或客户套件。私下提供版本、环境、受影响接口、影响范围和脱敏的最小复现即可。启用暂存时，请选择由自己控制的私有目录。缓存预算只限制已提交的输入载荷，不是进程内存上限。
