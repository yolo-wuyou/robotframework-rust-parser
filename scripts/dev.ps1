# Dot-source this file for the current shell only.
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHASHSEED = '0'
$env:VIRTUAL_ENV = Join-Path $projectRoot ".venv"
$env:PYO3_PYTHON = Join-Path $env:VIRTUAL_ENV "Scripts/python.exe"
$env:PATH = "$env:VIRTUAL_ENV\Scripts;$env:PATH"
$env:PYTHONPATH = Join-Path $projectRoot ".local/refs/upstream/src"
$localCandidate = Join-Path $projectRoot ".local/install-sections"
if (Test-Path -LiteralPath (Join-Path $localCandidate "robotframework_rust_parser/__init__.py")) {
    $env:PYTHONPATH = "$localCandidate;$env:PYTHONPATH"
}
if (Test-Path -LiteralPath (Join-Path $projectRoot ".local/cargo/bin/rustc.exe")) {
    $env:RUSTUP_HOME = Join-Path $projectRoot ".local/rustup"
    $env:CARGO_HOME = Join-Path $projectRoot ".local/cargo"
    $env:PATH = "$projectRoot\.local\toolchain\mingw64\bin;$env:CARGO_HOME\bin;$env:PATH"
}
