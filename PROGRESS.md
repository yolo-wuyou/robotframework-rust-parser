# 开发进度

## 1 调研

2026-12-19 在 Windows 11 独立建仓。固定三个只读检出，阅读上游解析链、贡献要求、Issue 正文和两条评论。安装项目私有 Rust GNU Stable 和 Python 虚拟环境。

## 2 基线

7 组语料分别完成 10 轮原版端到端、独立分词和分段测量，另有 10 次冷启动、两次真实语料 profile。原版上游解析单测 327/327。原始记录见 results/baseline。

## 3 原生前端

完成借用切片的 Rust 分词器、保序 Rayon 批量接口、普通关键词预测及 Python 上下文校验。CPython 3.12 Windows Release wheel 已构建并导入。Python 对照组已完成。下一步运行完整差分测试。
