# Third-party components

The Python package depends on [Robot Framework](https://github.com/robotframework/robotframework)
under Apache-2.0. See NOTICE for adaptation details. External benchmark projects
are retrieved separately and are not distributed.

Build and test tools include maturin (MIT or Apache-2.0), pytest (MIT),
psutil (BSD-3-Clause), CPython and Rust. See requirements-dev.txt for pinned
Python tools. The Windows build used GNU binutils and the libraries supplied
by Rust. Review platform and binary licensing before distribution.

## Cargo.lock inventory

License expressions come from crate metadata. The build column includes all
target-specific build and normal dependencies of the Python feature.
See THIRD_PARTY_LICENSES.txt for their texts. Regenerate after cargo fetch
with python scripts/notices.py.

|Crate|Version|License|Build|
|---|---|---|---|
|[aho-corasick](https://crates.io/crates/aho-corasick/1.1.5)|1.1.5|Unlicense OR MIT|dev|
|[anes](https://crates.io/crates/anes/0.1.6)|0.1.6|MIT OR Apache-2.0|dev|
|[anstyle](https://crates.io/crates/anstyle/1.0.15)|1.0.15|MIT OR Apache-2.0|dev|
|[autocfg](https://crates.io/crates/autocfg/1.5.2)|1.5.2|Apache-2.0 OR MIT|yes|
|[bit-set](https://crates.io/crates/bit-set/0.11.1)|0.11.1|Apache-2.0 OR MIT|dev|
|[bit-vec](https://crates.io/crates/bit-vec/0.10.2)|0.10.2|Apache-2.0 OR MIT|dev|
|[bitflags](https://crates.io/crates/bitflags/2.13.2)|2.13.2|MIT OR Apache-2.0|yes|
|[borsh](https://crates.io/crates/borsh/1.9.0)|1.9.0|MIT OR Apache-2.0|dev|
|[borsh-derive](https://crates.io/crates/borsh-derive/1.9.0)|1.9.0|Apache-2.0|dev|
|[bytes](https://crates.io/crates/bytes/1.12.2)|1.12.2|MIT|dev|
|[cast](https://crates.io/crates/cast/0.3.0)|0.3.0|MIT OR Apache-2.0|dev|
|[cc](https://crates.io/crates/cc/1.15.0)|1.15.0|MIT OR Apache-2.0|yes|
|[cfg-if](https://crates.io/crates/cfg-if/1.0.5)|1.0.5|MIT OR Apache-2.0|yes|
|[cfg_aliases](https://crates.io/crates/cfg_aliases/0.2.2)|0.2.2|MIT|dev|
|[chacha20](https://crates.io/crates/chacha20/0.10.2)|0.10.2|MIT OR Apache-2.0|dev|
|[ciborium](https://crates.io/crates/ciborium/0.2.2)|0.2.2|Apache-2.0|dev|
|[ciborium-io](https://crates.io/crates/ciborium-io/0.2.2)|0.2.2|Apache-2.0|dev|
|[ciborium-ll](https://crates.io/crates/ciborium-ll/0.2.2)|0.2.2|Apache-2.0|dev|
|[clap](https://crates.io/crates/clap/4.6.10)|4.6.10|MIT OR Apache-2.0|dev|
|[clap_builder](https://crates.io/crates/clap_builder/4.6.10)|4.6.10|MIT OR Apache-2.0|dev|
|[clap_lex](https://crates.io/crates/clap_lex/1.1.2)|1.1.2|MIT OR Apache-2.0|dev|
|[core_detect](https://crates.io/crates/core_detect/1.0.0)|1.0.0|MIT/Apache-2.0|dev|
|[cpufeatures](https://crates.io/crates/cpufeatures/0.3.2)|0.3.2|MIT OR Apache-2.0|dev|
|[criterion](https://crates.io/crates/criterion/0.7.0)|0.7.0|Apache-2.0 OR MIT|dev|
|[criterion-plot](https://crates.io/crates/criterion-plot/0.6.0)|0.6.0|MIT OR Apache-2.0|dev|
|[crossbeam-deque](https://crates.io/crates/crossbeam-deque/0.8.8)|0.8.8|MIT OR Apache-2.0|yes|
|[crossbeam-epoch](https://crates.io/crates/crossbeam-epoch/0.9.21)|0.9.21|MIT OR Apache-2.0|yes|
|[crossbeam-utils](https://crates.io/crates/crossbeam-utils/0.8.23)|0.8.23|MIT OR Apache-2.0|yes|
|[crunchy](https://crates.io/crates/crunchy/0.2.4)|0.2.4|MIT|dev|
|[either](https://crates.io/crates/either/1.19.0)|1.19.0|MIT OR Apache-2.0|yes|
|[equivalent](https://crates.io/crates/equivalent/1.0.3)|1.0.3|Apache-2.0 OR MIT|dev|
|[errno](https://crates.io/crates/errno/0.3.15)|0.3.15|MIT OR Apache-2.0|yes|
|[fastrand](https://crates.io/crates/fastrand/2.5.0)|2.5.0|Apache-2.0 OR MIT|yes|
|[find-msvc-tools](https://crates.io/crates/find-msvc-tools/0.1.18)|0.1.18|MIT OR Apache-2.0|yes|
|[fnv](https://crates.io/crates/fnv/1.0.7)|1.0.7|Apache-2.0 / MIT|dev|
|[getrandom](https://crates.io/crates/getrandom/0.4.4)|0.4.4|MIT OR Apache-2.0|yes|
|[half](https://crates.io/crates/half/2.7.1)|2.7.1|MIT OR Apache-2.0|dev|
|[hashbrown](https://crates.io/crates/hashbrown/0.17.2)|0.17.2|MIT OR Apache-2.0|dev|
|[heck](https://crates.io/crates/heck/0.5.0)|0.5.0|MIT OR Apache-2.0|yes|
|[indexmap](https://crates.io/crates/indexmap/2.15.0)|2.15.0|Apache-2.0 OR MIT|dev|
|[indoc](https://crates.io/crates/indoc/2.0.9)|2.0.9|MIT OR Apache-2.0|yes|
|[itertools](https://crates.io/crates/itertools/0.13.0)|0.13.0|MIT OR Apache-2.0|dev|
|[itoa](https://crates.io/crates/itoa/1.0.19)|1.0.19|MIT OR Apache-2.0|dev|
|[libc](https://crates.io/crates/libc/0.2.191)|0.2.191|MIT OR Apache-2.0|yes|
|[linux-raw-sys](https://crates.io/crates/linux-raw-sys/0.12.1)|0.12.1|Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT|yes|
|[lz4_flex](https://crates.io/crates/lz4_flex/0.14.2)|0.14.2|MIT|yes|
|[memchr](https://crates.io/crates/memchr/2.8.4)|2.8.4|Unlicense OR MIT|dev|
|[memoffset](https://crates.io/crates/memoffset/0.9.1)|0.9.1|MIT|yes|
|[num-traits](https://crates.io/crates/num-traits/0.2.19)|0.2.19|MIT OR Apache-2.0|dev|
|[once_cell](https://crates.io/crates/once_cell/1.21.4)|1.21.4|MIT OR Apache-2.0|yes|
|[oorandom](https://crates.io/crates/oorandom/11.1.5)|11.1.5|MIT|dev|
|[portable-atomic](https://crates.io/crates/portable-atomic/1.15.0)|1.15.0|Apache-2.0 OR MIT|yes|
|[proc-macro-crate](https://crates.io/crates/proc-macro-crate/3.5.0)|3.5.0|MIT OR Apache-2.0|dev|
|[proc-macro2](https://crates.io/crates/proc-macro2/1.0.107)|1.0.107|MIT OR Apache-2.0|yes|
|[proptest](https://crates.io/crates/proptest/1.12.0)|1.12.0|MIT OR Apache-2.0|dev|
|[pyo3](https://crates.io/crates/pyo3/0.27.2)|0.27.2|MIT OR Apache-2.0|yes|
|[pyo3-build-config](https://crates.io/crates/pyo3-build-config/0.27.2)|0.27.2|MIT OR Apache-2.0|yes|
|[pyo3-ffi](https://crates.io/crates/pyo3-ffi/0.27.2)|0.27.2|MIT OR Apache-2.0|yes|
|[pyo3-macros](https://crates.io/crates/pyo3-macros/0.27.2)|0.27.2|MIT OR Apache-2.0|yes|
|[pyo3-macros-backend](https://crates.io/crates/pyo3-macros-backend/0.27.2)|0.27.2|MIT OR Apache-2.0|yes|
|[python3-dll-a](https://crates.io/crates/python3-dll-a/0.2.15)|0.2.15|MIT|yes|
|[quick-error](https://crates.io/crates/quick-error/1.2.3)|1.2.3|MIT/Apache-2.0|dev|
|[quote](https://crates.io/crates/quote/1.0.47)|1.0.47|MIT OR Apache-2.0|yes|
|[r-efi](https://crates.io/crates/r-efi/7.2.0)|7.2.0|MIT OR Apache-2.0 OR LGPL-2.1-or-later|yes|
|[rand](https://crates.io/crates/rand/0.10.5)|0.10.5|MIT OR Apache-2.0|dev|
|[rand_core](https://crates.io/crates/rand_core/0.10.1)|0.10.1|MIT OR Apache-2.0|dev|
|[rand_xorshift](https://crates.io/crates/rand_xorshift/0.5.0)|0.5.0|MIT OR Apache-2.0|dev|
|[rayon](https://crates.io/crates/rayon/1.12.0)|1.12.0|MIT OR Apache-2.0|yes|
|[rayon-core](https://crates.io/crates/rayon-core/1.13.0)|1.13.0|MIT OR Apache-2.0|yes|
|[regex](https://crates.io/crates/regex/1.13.2)|1.13.2|MIT OR Apache-2.0|dev|
|[regex-automata](https://crates.io/crates/regex-automata/0.4.19)|0.4.19|MIT OR Apache-2.0|dev|
|[regex-syntax](https://crates.io/crates/regex-syntax/0.8.12)|0.8.12|MIT OR Apache-2.0|dev|
|[rustix](https://crates.io/crates/rustix/1.1.6)|1.1.6|Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT|yes|
|[rustversion](https://crates.io/crates/rustversion/1.0.23)|1.0.23|MIT OR Apache-2.0|yes|
|[rusty-fork](https://crates.io/crates/rusty-fork/0.3.1)|0.3.1|MIT/Apache-2.0|dev|
|[same-file](https://crates.io/crates/same-file/1.0.6)|1.0.6|Unlicense/MIT|dev|
|[serde](https://crates.io/crates/serde/1.0.230)|1.0.230|MIT OR Apache-2.0|dev|
|[serde_core](https://crates.io/crates/serde_core/1.0.230)|1.0.230|MIT OR Apache-2.0|dev|
|[serde_derive](https://crates.io/crates/serde_derive/1.0.230)|1.0.230|MIT OR Apache-2.0|dev|
|[serde_json](https://crates.io/crates/serde_json/1.0.157)|1.0.157|MIT OR Apache-2.0|dev|
|[shlex](https://crates.io/crates/shlex/2.0.1)|2.0.1|MIT OR Apache-2.0|yes|
|[syn](https://crates.io/crates/syn/2.0.119)|2.0.119|MIT OR Apache-2.0|yes|
|[syn](https://crates.io/crates/syn/3.0.10)|3.0.10|MIT OR Apache-2.0|dev|
|[target-lexicon](https://crates.io/crates/target-lexicon/0.13.6)|0.13.6|Apache-2.0 WITH LLVM-exception|yes|
|[tempfile](https://crates.io/crates/tempfile/3.27.0)|3.27.0|MIT OR Apache-2.0|yes|
|[tinytemplate](https://crates.io/crates/tinytemplate/1.2.1)|1.2.1|Apache-2.0 OR MIT|dev|
|[toml_datetime](https://crates.io/crates/toml_datetime/1.1.3+spec-1.1.0)|1.1.3+spec-1.1.0|MIT OR Apache-2.0|dev|
|[toml_edit](https://crates.io/crates/toml_edit/0.25.22+spec-1.1.0)|0.25.22+spec-1.1.0|MIT OR Apache-2.0|dev|
|[toml_parser](https://crates.io/crates/toml_parser/1.1.7+spec-1.1.0)|1.1.7+spec-1.1.0|MIT OR Apache-2.0|dev|
|[unarray](https://crates.io/crates/unarray/0.1.4)|0.1.4|MIT OR Apache-2.0|dev|
|[unicode-ident](https://crates.io/crates/unicode-ident/1.0.27)|1.0.27|(MIT OR Apache-2.0) AND Unicode-3.0|yes|
|[unindent](https://crates.io/crates/unindent/0.2.5)|0.2.5|MIT OR Apache-2.0|yes|
|[wait-timeout](https://crates.io/crates/wait-timeout/0.2.1)|0.2.1|MIT/Apache-2.0|dev|
|[walkdir](https://crates.io/crates/walkdir/2.5.1)|2.5.1|Unlicense/MIT|dev|
|[winapi-util](https://crates.io/crates/winapi-util/0.1.11)|0.1.11|Unlicense OR MIT|dev|
|[windows-link](https://crates.io/crates/windows-link/0.2.1)|0.2.1|MIT OR Apache-2.0|yes|
|[windows-sys](https://crates.io/crates/windows-sys/0.61.2)|0.61.2|MIT OR Apache-2.0|yes|
|[winnow](https://crates.io/crates/winnow/1.0.5)|1.0.5|MIT|dev|
|[zerocopy](https://crates.io/crates/zerocopy/0.8.66)|0.8.66|BSD-2-Clause OR Apache-2.0 OR MIT|dev|
|[zerocopy-derive](https://crates.io/crates/zerocopy-derive/0.8.66)|0.8.66|BSD-2-Clause OR Apache-2.0 OR MIT|dev|
|[zmij](https://crates.io/crates/zmij/1.0.23)|1.0.23|MIT|dev|
