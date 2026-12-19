"""Validate all recorded trial groups and render tables and vector charts."""
import csv
from pathlib import Path
from statistics import median
import sys
from inspect_results import load, series

base, dest = map(Path, sys.argv[1:])
roots = ["baseline", "python-controls", "rust-v1", "rust-v2"]
meta = {name: load(base / name / "environment.json") for name in roots}
sets = meta["baseline"]["datasets"]
paired_inputs = {ds: load(base / "paired" / f"{ds}.json")
                 for ds in ("helsinki", "spryker", "n10000")}
rows = []
for folder, env in meta.items():
    assert env["datasets"] == sets and env["revisions"] == meta["baseline"]["revisions"]
    assert env["repeat"] >= 10
    assert len(load(base / folder / "startup_ns.json")) == env["repeat"]
    if folder.startswith("rust"):
        assert env["extension"]["release"]
    for dataset, spec in sets.items():
        for mode in env["modes"]:
            if mode.endswith("profile"):
                continue
            for state in (["cold", "hot"] if mode == "cache" else ["off"]):
                result = series(base / folder, dataset, mode, state)
                result.pop("trial")
                result["trials"] = env["repeat"]
                stages = result.pop("stages")
                rows.append(dict(folder=folder, dataset=dataset, mode=mode, cache=state,
                                 files=spec["files"], **result,
                                 **{f"{k}_ms": v for k, v in stages.items()}))


def get(ds, mode, root="rust-v2", state="off"):
    if mode in ("python", "py-core", "stages"):
        root = "baseline"
    if mode in ("cache", "optimized"):
        root = "python-controls"
    return next(r for r in rows if r["dataset"] == ds and r["mode"] == mode
                and r["folder"] == root and r["cache"] == state)


def ms(*args, **kwargs):
    return get(*args, **kwargs)["elapsed_ns"] / 1e6


def mem(*args):
    return get(*args)["peak_rss_bytes"] / 2**20


for r in rows:
    expected = "py-core" if r["mode"] in ("rs-core", "rs-one", "rs-many", "py-core") else "python"
    assert r["checksum"] == get(r["dataset"], expected)["checksum"], r
    assert r["elapsed_ns"] > 0
for version in ("rust-v1", "rust-v2"):
    d = load(base / "validation" / version / "summary.json")
    assert sum(v["comparisons"] for v in d.values()) == 99926
    assert sum(v["mismatches"] for v in d.values()) == 0

dest.mkdir(parents=True, exist_ok=False)
with (dest / "summary.csv").open("x", newline="", encoding="utf8") as f:
    writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)))
    writer.writeheader()
    writer.writerows(rows)


def chart(name, title, subtitle, colors, values, suffix):
    width = 900
    height = 166 + 70 * len(sets)
    data = [values(d) for d in sets]
    scale = 630 / max(v for pair in data for v in pair)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
           f'<title>{title}</title><desc>{subtitle}</desc>',
           f'<rect width="100%" height="100%" rx="12" fill="#f6f8fb"/>',
           '<g font-family="Segoe UI,Arial,sans-serif" fill="#1b2e49">',
           f'<text x="28" y="39" font-size="24" font-weight="700">{title}</text>',
           f'<text x="28" y="68" font-size="14">{subtitle}</text>']
    for j, (label, color) in enumerate(colors):
        x = 28 + j*320
        svg.append(f'<rect x="{x}" y="91" width="13" height="13" fill="{color}" rx="2"/>')
        svg.append(f'<text x="{x+20}" y="103" font-size="14">{label}</text>')
    for i, (ds, pair) in enumerate(zip(sets, data)):
        y = 134 + 70*i
        svg.append(f'<text x="28" y="{y+28}" font-size="16" font-weight="600">{ds}</text>')
        for j, v in enumerate(pair):
            bar = scale*v
            svg.append(f'<rect x="149" y="{y+j*22}" width="{bar:.2f}" height="17" rx="3" fill="{colors[j][1]}"/>')
            svg.append(f'<text x="{158+bar:.2f}" y="{y+14+j*22}" font-size="14">{v:.2f}{suffix}</text>')
    svg.append('</g></svg>')
    (dest / name).write_text("\n".join(svg), encoding="utf8")


chart("speed.svg", "Speedup over unmodified Python", "10 trials per cell   /   median elapsed time ratio   /   higher is faster",
      [("Validated model from a path", "#1964a0"), ("Raw RF tokens from text", "#09816f")],
      lambda d: (ms(d, "python") / ms(d, "rs-model"), ms(d, "py-core") / ms(d, "rs-core")), "×")
chart("memory.svg", "Peak working set, full models", "MiB   /   separate worker per workload   /   includes the CPython interpreter",
      [("Python", "#75879e"), ("Rust + PyO3", "#1964a0")],
      lambda d: (mem(d, "python"), mem(d, "rs-model")), "")

lines = ["# Windows 分组实验", "", "每项 10 轮，耗时取中位数，峰值取最大值。[完整统计表](summary.csv) 含 CPU、吞吐、分阶段与延迟。", "",
         "![Speedup](speed.svg)", "", "## 从文件路径到已校验的完整 AST（毫秒）", "",
         "|集|原版|优化 Python|冷填充|热命中|Rust v1|Rust v2|原版/v2|",
         "|---|---:|---:|---:|---:|---:|---:|---:|"]


def table(ds, values):
    lines.append("|" + ds + "|" + "|".join(f"{v:.3f}" for v in values) + "|")


for d in sets:
    table(d, [ms(d,"python"), ms(d,"optimized"), ms(d,"cache",state="cold"), ms(d,"cache",state="hot"),
              ms(d,"rs-model","rust-v1"), ms(d,"rs-model"), ms(d,"python")/ms(d,"rs-model")])
lines.extend(["", "热命中共享已有对象，包含 stat。缓存对照不提供独立可变模型。", "",
              "## 归一化文本分词（毫秒）", "",
              "|集|Python Token|Rust → RF Token|同输出倍数|原生计数 1 线程|原生计数 8 线程|1 / 8|",
              "|---|---:|---:|---:|---:|---:|---:|"])
for d in sets:
    table(d,[ms(d,"py-core"),ms(d,"rs-core"),ms(d,"py-core")/ms(d,"rs-core"),
             ms(d,"rs-one"),ms(d,"rs-many"),ms(d,"rs-one")/ms(d,"rs-many")])
lines.extend(["", "计数模式只产生整数，不创建 Python Token 和 AST。单输入永远串行。", "",
              "![Memory](memory.svg)", "", "## 完整模型的峰值与延迟", "",
              "|集|原版 MiB|v1 MiB|v2 MiB|v2 节省 %|v2 平均 ms|v2 P95 ms|v2 P99 ms|v2 文件/s|v2 行/s|CPU %|",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
for d in sets:
    r = get(d,"rs-model")
    table(d,[mem(d,"python"),mem(d,"rs-model","rust-v1"),mem(d,"rs-model"),100*(1-mem(d,"rs-model")/mem(d,"python")),
             r["avg_ms"],r["p95_ms"],r["p99_ms"],r["files_s"],r["lines_s"],r["cpu_pct"]])
lines.extend(["", "## 新进程启动、导入、首个合成文件与退出（毫秒）", ""])
for name in ["baseline","rust-v1","rust-v2"]:
    lines.append(f"- {name} {median(load(base / name / 'startup_ns.json'))/1e6:.2f}")
lines.extend(["", "## 交错复核", "",
              "同进程中 5 条完整建模路径轮换顺序，每对轮次逆序，10 轮合计各占每个位置两次。"
              "每次批量调用最多 128 个文件。计时包含读取和消费模型，批量会同时保留多份模型。共享进程的峰值无法归因到单一实现。", "",
              "|集|原版 ms|优化 Python ms|Rust v2 ms|整批 1 线程 ms|整批 8 线程 ms|原版/v2|配对最小倍数|配对最大倍数|",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
paired_stats = {}
for d, paired in paired_inputs.items():
    assert paired["dataset"] == sets[d]
    trial = {}
    for v in paired["rows"]:
        assert v["checksum"] == get(d, "python")["checksum"]
        trial.setdefault(v["mode"], []).append(v["elapsed_ns"]/1e6)
    assert len(trial) == 5 and all(len(t)==10 for t in trial.values())
    stats = [median(trial[k]) for k in ("python","optimized","rust","batch1","batch8")]
    paired_stats[d] = stats
    speed = [a/b for a,b in zip(trial["python"], trial["rust"])]
    table(d,stats + [stats[0]/stats[2], min(speed), max(speed)])
(dest / "README.md").write_text("\n".join(lines)+"\n",encoding="utf8")
print("Validated",len(rows),"groups.")

# Show counterbalanced results with each workload normalized to its own control.
fig = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 610" role="img">',
       '<title>Full-model latency relative to Python</title>',
       '<desc>Median of ten interleaved trials for each corpus. Shorter is faster.</desc>',
       '<rect width="920" height="610" fill="#f6f8fb" rx="12"/>',
       '<g font-family="Segoe UI,Arial,sans-serif" fill="#1b2e49">',
       '<text x="30" y="42" font-size="25" font-weight="700">Full-model latency</text>',
       '<text x="30" y="70" font-size="15">10 interleaved trials per method  /  each Python baseline = 100%  /  shorter is faster</text>']
methods = [("Python","#79899c"), ("Python optimized","#527390"), ("Rust + PyO3","#087864"),
           ("Batch, 1 thread","#407cbb"), ("Batch, 8 threads","#1964a0")]
for i, (ds, values) in enumerate(paired_stats.items()):
    y = 107 + 167*i
    label = {"helsinki":"Helsinki", "spryker":"Spryker", "n10000":"10,000 short files"}[ds]
    fig.append(f'<text x="30" y="{y}" font-size="18" font-weight="600">{label}</text>')
    for n, ((method,color),v) in enumerate(zip(methods,values,strict=True)):
        pos = y+13+n*24
        width = v/values[0]*535
        fig.append(f'<text x="30" y="{pos+14}" font-size="14">{method}</text>')
        fig.append(f'<rect x="189" y="{pos}" width="{width:.2f}" height="17" rx="3" fill="{color}"/>')
        fig.append(f'<text x="{width+198:.2f}" y="{pos+14}" font-size="14">{v:,.1f} ms  ({v/values[0]:.1%})</text>')
fig.append('</g></svg>')
(dest / "paired.svg").write_text("\n".join(fig), encoding="utf8")
