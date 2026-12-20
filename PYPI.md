# Robot Framework Rust Parser

An experimental Python extension for tools that read Robot Framework suites, resources and initialization files. It uses Rust for scanning and indexing and returns standard Robot Framework tokens and models. Importing the extension leaves Robot Framework's global entry points and CLI unchanged.

## Install the release candidate

```shell
python -m pip install "robotframework-rust-parser==0.8.2rc1"
```

Requires Python 3.10 or later and Robot Framework 7.5.x. A compatible binary wheel installs without a Rust compiler. For a source build, install a recent stable Rust toolchain with Cargo and a native linker. Use `--only-binary=:all:` with pip to require a wheel.

## Parse a suite

```python
from robotframework_rust_parser import get_model, get_tokens

source = "*** Test Cases ***\nGreeting\n    Log    Hello\n"
model = get_model(source)
assert model.sections[0].body[0].name == "Greeting"
assert any(token.value == "Hello" for token in get_tokens(source))
```

Use `get_resource_model` or `get_init_model` for other file types. Use `iter_models` to stream suites in order. For repeated updates, `ProjectIndex` accepts a complete manifest and an optional caller-resolved dependency graph. Consume its iterator to exhaustion to commit a snapshot.

This independent project uses private Robot Framework APIs. Check the [source and examples](https://github.com/yolo-wuyou/robotframework-rust-parser), [compatibility notes](https://github.com/yolo-wuyou/robotframework-rust-parser/blob/main/docs/COMPATIBILITY.md) and [issue tracker](https://github.com/yolo-wuyou/robotframework-rust-parser/issues) before adopting it. Robot Framework is a trademark of the Robot Framework Foundation.

Apache-2.0. See the [notices](https://github.com/yolo-wuyou/robotframework-rust-parser/blob/main/NOTICE) for attribution.
