"""Render baseline from immutable trials. Redirect stdout to a new file."""
from pathlib import Path
from statistics import median
import sys
from inspect_results import load, series

root = Path(sys.argv[1])
meta = load(root / "environment.json")
print("# Python 原版性能基线\n")
print(f"{meta['timestamp']}，Windows 11 26300，AMD Ryzen 9 8940HX，16 核 32 线程，"
      f"{meta['ram']/2**30:.2f} GiB，CPython 3.12.10，RF {meta['robot']}，psutil {meta['psutil']}。")
print("固定语料和 Git 版本见 [清单](../results/baseline/environment.json)。每组 10 轮，"
      "无应用缓存。表中为中位数，进程峰值取最大。P95/P99 是每轮按文件计算的最近秩分位数再取中位。")
print(f"新进程导入、首个合成文件解析及退出的中位数为 {median(load(root/'startup_ns.json'))/1e6:.2f} ms。"
      "未清空 OS 文件缓存。CPU 以一个逻辑核为 100%，短任务受系统计时粒度限制。\n")
print("|集|文件|总 ms|平均 ms|文件/s|行/s|峰值 MiB|CPU %|P95 ms|P99 ms|")
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for ds, spec in meta["datasets"].items():
    r = series(root, ds, "python")
    assert r["checksum"] == series(root, ds, "stages")["checksum"]
    print(f"|{ds}|{spec['files']}|{r['elapsed_ns']/1e6:.2f}|{r['avg_ms']:.3f}|{r['files_s']:.0f}|"
          f"{r['lines_s']:.0f}|{r['peak_rss_bytes']/2**20:.2f}|{r['cpu_pct']:.1f}|"
          f"{r['p95_ms']:.3f}|{r['p99_ms']:.3f}|")
print("\n## 分段归因（毫秒）\n")
print("|集|读取解码|切分及 Token|分派|分类及输出|Statement 构建|语法栈与块对象|配置和校验|独立分词|")
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for ds in meta["datasets"]:
    s = series(root, ds, "stages")["stages"]
    print("|" + ds + "|" + "|".join(f"{x:.2f}" for x in s.values())
          + f"|{series(root, ds, 'py-core')['elapsed_ns']/1e6:.2f}|")
print("""
分段在生成器边界落地列表，不能直接相加预测公开 API。独立分词使用预加载的规范化文本并消费每个逻辑语句。词法与语法中交织的对象创建无法由墙钟完全拆开，额外用 cProfile 查看各构造函数自身耗时。详见[计时约定](../benchmarks/README.md)。

## 热点及决策

两份真实项目上，按自身时间排序前两项均为 tokenizer._tokenize_line 和 BlockLexer.lexer_for。Spryker 分别调用 136411、107851 次，分析器下自身时间约 657、461 ms。StatementLexer 初始化 797768 次约 276 ms，Token 初始化 1028195 次约 210 ms。完整调用的投影在 [Spryker profile](../results/baseline/spryker-profile.json) 和 [Helsinki profile](../results/baseline/helsinki-profile.json)，每行记录文件、行号、函数、原始调用数、总调用数、自身秒、累计秒。分析器会放大 Python 成本，不能把这些秒数与未插桩总时间比较。

先实现切分和逻辑语句，再对常见关键词减少子分类器实例化。保留模板、嵌套块、变量与错误规则的 Python 处理。n10000 的读取阶段单独就超过切分两倍，需关注文件系统与固定调用开销。原版没有结果缓存，应用冷填充及热命中另列对照。""")
