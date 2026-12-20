# 构建和复核

## 固定环境

- CPython 3.12.10 x64、maturin 1.16.0、Rust 1.100.1 stable x86_64-pc-windows-gnu、MinGW binutils 2.47、Git for Windows 2.56.0。
- requirements-dev.txt 固定 pip 工具版本。Cargo.lock 固定 Rust 直接和传递依赖。refs.json 固定 RF 和语料检出。环境记录含每个语料按路径排序后、逐文件长度加内容的 SHA-256。
- 先在源代码根目录按 README 创建环境。本机已有的 .local、.venv、target、dist 均在 Git 忽略列表。PowerShell 可在项目根目录点入 scripts/dev.ps1。其他机器使用自己的 Git、Rust 和 Python。
- Windows GNU 需要完整可用的汇编器和导入库工具，单独的 rustup minimal 在本机无法完成 windows-sys 的链接。让同一套 MinGW 的 bin 目录位于 PATH 前面。MSVC 可以使用匹配的 Visual Studio C++ 构建工具，但此配置未在这里验证。

## 复核与打包

首次安装按[中文首页](../README.zh-CN.md)从源码构建，并在仓库根目录运行 `python -B tests/readme_examples.py`。下列命令用于开发复核，假定已激活项目虚拟环境。全新检出没有本机专用的私有安装目录。若刚按首页构建过，请使用不同的输出目录。

```powershell
python -m pip install -r requirements-dev.txt
python -m pip install robotframework==7.5.1
python -B benchmarks/corpus.py
rustc -Vv
cargo fetch --locked
cargo fmt --check
cargo clippy --locked --release --all-targets --all-features -- -D warnings
cargo test --release --locked
python scripts/build_wheel.py --out dist/review
python -m pip install --force-reinstall --no-index --no-deps --find-links dist/review robotframework-rust-parser==0.8.2rc1
python -B tests/readme_examples.py
python -B -m pytest -q
```

scripts/notices.py 读取 Cargo 元数据生成依赖声明，更新依赖后需检查授权文本。验证发行物时应在新环境安装具体 wheel 及兼容的已发布 RF，确保没有 checkout 的 PYTHONPATH，再运行下列命令并使用未占用的结果名。

```powershell
python scripts/verify_wheel.py .\dist\review\robotframework_rust_parser-0.8.2rc1-cp312-cp312-win_amd64.whl .local/package-check.json
```

离线构建须事先取得缓存。此机 Cargo 的官方静态下载地址 TLS 握手失败，已按官方索引锁文件逐包校验镜像下载。未在版本库中设置镜像或关闭 TLS。开发时仅本地 Git 提交，未发布制品。

## 本地候选包与历史校验

以下 dist 路径均指构建者本地的交付物。源码检出和公开源码包不包含这些二进制文件。

原始 maturin 开发构建会在二进制及 CycloneDX 的本地组件标识中记录本机路径。scripts/build_wheel.py 在编译时映射源码路径，并为本项目未签名 wheel 的本地组件更换可移植标识，再生成 RECORD。保留第三方组件、许可证和 SBOM。脚本拒绝覆盖同名 wheel。重复打包时用新的 --out。用于归档的压缩包时间戳并未固定，重建不保证逐字节相同。

0.8.1 的 CPython 3.12 Windows x64 wheel 位于 dist/windows，大小为 740639 字节，SHA-256 为 `85a49c05a376d9a273d8922ba1cfc3d8587b7bbf4842ce34827957949f4ec226`。见[包校验](../results/next/windows/wheel.json)和[运行时源码清单](../results/next/windows/inputs.json)。预发行版构建和离线安装见[发布流程](RELEASE.zh-CN.md)。开发环境脚本优先选择 .local/install-preview。

0.7.1 的 CPython 3.12 Windows x64 wheel 位于 dist/leaves，大小为 704696 字节，SHA-256 为 `65dfe03b44800466e00b1213d70a15ebd0ce48d3fd65a37051e3243670d260ea`。验证脚本核对每个归档成员、哈希、文件大小、构建路径、SBOM、六个兼容接口及空索引，记录在 [wheel.json](../results/next/leaves/wheel.json)。自行重建时请在独立环境使用 scripts/verify_wheel.py 验证。

第一轮 0.7.0 在 dist/budget，大小为 704618 字节，SHA-256 为 `d4293ed82cfa10179a6bba71addaf8404a808f2977c2203f27c20582c950c6c7`。见[校验记录](../results/next/budget/wheel.json)。

历史版本 0.6.0 在 dist/compact，大小为 698922 字节，SHA-256 为 `a5f59e181b9626882085979f57f4f3040fd45bbe4d1d544e42378d4317e9d727`。见[校验记录](../results/next/compact/wheel.json)。

历史版本 0.5.0 在 dist/refresh，大小为 686854 字节，SHA-256 为 `5cdd78110e02581050d0895cfb5ee3a076631b65554e3b58a0058abb35b142a6`。见[校验记录](../results/next/refresh/wheel.json)。

历史版本 0.4.0 在 dist/bounded，大小为 642186 字节，SHA-256 为 `5ecaca093ce80bafd986cce0dc1ea23ee0854815faae96ced3c55b4c4647e186`，见[原始记录](../results/next/bounded/wheel.json)。

历史 0.3.0 的 wheel 位于 dist/sections，大小为 639040 字节，SHA-256 为 `98e3e867889ee1fe9840eeba4c473fbc5575f149fa2a77916b7033939b5fbfcb`，见[校验记录](../results/next/sections/wheel.json)。dist/handle 为 0.2.2 实验，dist/stream 为 0.2.1，dist/portable 对应 0.1.0。

以已安装的 RF 为对照时，在独立虚拟环境中安装指定版本和 wheel，清除指向源码检出的 PYTHONPATH。设置 `$env:RF_TEST_INSTALLED_VERSION = "7.5.1"` 后运行 `python -B tests/differential.py .local/released-check`。默认模式强制加载固定上游源码。
