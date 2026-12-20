# 0.8.0 中文验收报告

本轮在 0.7.1（`leaves`）基础上实现 **有界分批暂存（`staging_dir`）** 与 **按实际重建耗时/字节排序的可选缓存策略（`cache_policy="cost"`）**，标签为 `staging`。**默认行为保持不变（仅内存、`size` 策略、不调用计时器），新能力均需显式启用。** 两套 RF 全量差分扩展至 **524,222 项，零差异**；上游解析验收与完整 Python 单元测试两端全部通过。

## 交付内容

| 模块 | 变化 | 证据 |
|---|---|---|
| 0.7.1 对照基线 | 在 `leaves` 上采集 64 MiB 清单更新期工作集峰值与真实语料单文件重建耗时分布 | [调整前原始记录](../results/staging/before-leaves) |
| 0.8.0 `staging` 暂存 | `src/index/staging.rs` 新增每轮独立临时文件与按线程数收紧的并发读取窗口，保留单次读盘、冻结输入、零残留关闭与异常回滚 | [64 MiB 内存与峰值](performance/staging/heavy.csv) · [单元测试](../tests/test_staging.py) |
| 0.8.0 `cost` 策略 | 仅在 `cache_policy="cost"` 时计量每次真实建模耗时（排除 I/O 与调用方消费），以精确 128 位整数交叉乘积按 `ns/byte` 排序 | [真实项目减半刷新](performance/staging/projects.csv) · [单文件成本分布](performance/staging/costs.csv) |
| 双版本差分与集成 | 新增 `tests/staging_parity.py` 接入 `scripts/round.py`，两套 RF 各跑 100 轮随机预算与依赖回放 | [原始归档](../results/next/staging) · [独立进程汇总](performance/staging/iterations.csv) |

Rust 继续负责 Unicode 码点列号、分词、续行、语义候选、压缩、逐字节比较、依赖失效传播、临时文件暂存与精确比率选择。Python 层不修改 `robot` 全局状态，不偷偷回退，所有公开模型仍是独立可变的 RF `File`。

## 接口与事务语义

```python
from pathlib import Path
from robotframework_rust_parser import ProjectIndex

index = ProjectIndex(
    threads=4,
    max_cache_bytes=8 * 1024**2,
    cache_policy="cost",
    staging_dir=Path(".local/scratch"),
)
```

- `staging_dir` 默认 `None`（纯内存路径）。同时指定 `staging_dir` 与非 `None` 的 `max_cache_bytes` 时，超出当轮预算的新读载荷写入显式目录下的匿名临时文件（`tempfile_in`），并发扫描窗口收缩为 `threads`，扫描结束后再按最终排名回填胜出载荷并关闭句柄。
- 无论提前 `close()`、读取失败、建模抛错还是 `GeneratorExit`，`pending.discard()` 立即释放临时文件句柄与缓冲，不留残留文件，也不覆盖上次已提交快照。事件交付阶段始终使用当轮冻结的载荷（内存或暂存回放），绝不重开磁盘上的源文件。
- `cache_policy` 默认 `"size"`（与 0.7.x 完全一致，且不调用性能时钟）。显式设为 `"cost"` 后，按“直接使用者数降序 → 实测重建耗时/编码字节降序（精确 `u128` 交叉乘积）→ 编码字节升序 → 清单位置升序”决定留存。新增只读属性 `staged_bytes` 与 `rebuild_ns`。详见 [API 文档](API.md#文件级增量解析)。

## 内存峰值与重建耗时实测

![0.8.0 暂存内存与按重建成本选择](performance/staging/staging.svg)

### 1. 64 MiB 低压缩率清单（128 × 512 KiB，8 MiB 预算，4 线程，12 个独立进程）

| 版本与模式 | 阶段 | 重建文件 | 暂存 MiB | 首事件增长 MiB | 中途增长 MiB | 进程峰值 MiB | 刷新耗时 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| 0.7.1 `memory` | `edited` | 127 | 0.00 | 66.44 | 66.81 | 117.24 | 301.81 |
| 0.8.0 `memory` | `cold` | 128 | 0.00 | 66.80 | 66.43 | 109.19 | 264.99 |
| 0.8.0 `memory` | `edited` | 127 | 0.00 | 66.34 | 66.52 | 116.30 | 248.64 |
| 0.8.0 `memory` | `clean` | 112 | 0.00 | 59.29 | 58.92 | 116.30 | 157.19 |
| 0.8.0 `scratch` | `cold` | 128 | 56.00 | **9.10** | **8.16** | **53.02** | 301.37 |
| 0.8.0 `scratch` | `edited` | 127 | 55.50 | **9.12** | **9.54** | **61.41** | **245.45** |
| 0.8.0 `scratch` | `clean` | 112 | 48.00 | **9.36** | **9.64** | **61.64** | 167.83 |

启用 `staging_dir` 后，编辑刷新首事件工作集增量由 66.34 MiB 降至 **9.12 MiB**（降幅 **86.3%**），进程峰值由 116.30 MiB 降至 **61.64 MiB**（降幅 **47.0%**）。冷启动与无编辑刷新耗时增加 6.8%–13.7%，编辑刷新中位数略降 1.3%。[明细表](performance/staging/heavy.csv)

### 2. 真实项目减半预算无编辑刷新（4 线程，12 个独立进程）

| 项目 | 0.8.0 模式 | 减半后重建文件 | 暂存字节 | `limited` ms | `again` ms | `refill` ms | 峰值 MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Spryker | `memory` (`size`) | 227 | 0 | 583.86 | 617.98 | 696.91 | 53.06 |
| Spryker | `cost` | 671 | 0 | **296.13** | **300.62** | **293.87** | 51.27 |
| Spryker | `both` (`cost`+暂存) | 667.5 | 2,636 | **287.59** | **291.20** | **272.86** | 51.41 |
| Helsinki | `memory` (`size`) | 10 | 0 | 40.06 | 40.53 | 41.29 | 42.59 |
| Helsinki | `cost` | 30 | 0 | **26.44** | **29.14** | **27.06** | 42.39 |
| Helsinki | `both` (`cost`+暂存) | 29.5 | 2,536 | **27.72** | **28.81** | **26.80** | 42.63 |
| 1,000 小文件 | `memory` (`size`) | 466 | 0 | 75.88 | 75.07 | 80.78 | 42.36 |
| 1,000 小文件 | `cost` | 517 | 0 | 71.07 | 73.82 | 70.47 | 42.34 |
| 1,000 小文件 | `both` (`cost`+暂存) | 519 | 101 | 97.38 | 95.18 | 71.54 | 42.25 |

- **Spryker**（单文件重建中位数 0.30 ms、P90 1.67 ms、最大 38.88 ms）：`cost` 策略优先保住昂贵文件，尽管重建的小文件数从 227 升至 671，减半预算刷新耗时仍下降 **49.3%**（`both` 下降 **50.7%**）。
- **Helsinki**（单文件最大 7.94 ms）：`cost` 策略令减半刷新耗时下降 **34.0%**。
- **1,000 均匀小文件**（单文件最大仅 0.09 ms）：`cost` 略有收益（−6.3%），但开启 `staging_dir` 的 `both` 模式反而慢 **28.3%**——说明均匀小文件清单不应开启磁盘暂存，默认纯内存路径更合适。[项目明细](performance/staging/projects.csv) · [成本分布](performance/staging/costs.csv)

## 正确性与集成

| 检查 | 0.8.0 (`staging`) |
|---|---:|
| Rust Release 单元和属性测试 | 23/23 |
| `pytest`（RF 7.5.2.dev1 与 7.5.1 分别执行） | 每套 267/267 |
| 上游解析单测 | 327/327 |
| 常规差分 + `manifest` + `budget`（双版本合计） | 518,900 项，0 差异 |
| 新增 `staging`（暂存 + `cost` 策略）100 轮回放（双版本合计） | 5,322 项，0 差异 |
| 上游解析验收（原版与候选分别运行） | 每端 297/297，退出码 0 |
| 上游完整 Python 单测（原版与候选分别运行） | 每端 2,463 通过，1 跳过，退出码 0 |

全部 16 份差异日志均为空。上游完整单测仍跳过一项需要 Python 3.13 的 `_test_typealiasresolver.TestTypeAliasResolver.test_param_defaults`。单文件全量常规 Release 基准与原生微基准见 [iterations.csv](performance/staging/iterations.csv) 与 [native.csv](performance/staging/native.csv)，所有原始归档保存在 [results/next/staging](../results/next/staging) 与 [results/staging](../results/staging)。

## 使用建议与局限

- **何时开启 `staging_dir`**：当工作区包含大量大体积或低压缩率文件、且设置了远小于总载荷的 `max_cache_bytes` 时，开启 `staging_dir` 可将更新期内存增量压缩约 85%、进程峰值接近减半。对均匀小文件集合保持默认 `staging_dir=None`。
- **何时开启 `cache_policy="cost"`**：当设置了 `max_cache_bytes` 且各文件解析耗时差异明显（如大型项目含少数复杂套件）时推荐开启；默认不设预算（`max_cache_bytes=None`）时无需开启。
- **未验证边界**：仍仅在 Windows 11 x64 / CPython 3.12.10 / Rust GNU 上实测；Linux、macOS、Windows MSVC、其他 Python 版本与其余上游 `atest` 目录尚未实机验证。未授权发布或推送。
