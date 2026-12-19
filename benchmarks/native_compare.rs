//! Compiled by native_compare.py alongside pinned versions of tokenizer.rs.
#![allow(dead_code)]
#![forbid(unsafe_code)]
mod current;
mod first;
mod second;

use std::hint::black_box;
use std::time::Instant;

macro_rules! run {
    ($module:ident, $s:expr) => {
        drop(black_box($module::tokenize(black_box($s), false)))
    };
}

fn trial(variant: usize, input: &str, loops: usize) -> u128 {
    let start = Instant::now();
    for _ in 0..loops {
        match variant {
            0 => run!(first, input),
            1 => run!(second, input),
            _ => run!(current, input),
        }
    }
    start.elapsed().as_nanos()
}

fn main() {
    println!("case,round,position,version,iterations,elapsed_ns");
    for (case, line) in [
        ("space", "    Log    ${item}    # note\n"),
        ("pipes", "| | Log | café 中文 🦀 |\r\n"),
        ("continued", "    Log    hello\n    ...    world\n"),
        (
            "long_chain",
            "    Log    initial\n    ...    a\n    ...    b\n    ...    c\n    ...    d\n",
        ),
    ] {
        let input = line.repeat(1000);
        let reference = format!("{:?}", first::tokenize(&input, false));
        assert_eq!(reference, format!("{:?}", second::tokenize(&input, false)));
        assert_eq!(reference, format!("{:?}", current::tokenize(&input, false)));
        let loops = if case == "long_chain" { 24 } else { 64 };
        for id in 0..3 {
            trial(id, &input, loops);
        }
        for round in 0..24 {
            for position in 0..3 {
                let place = if round % 2 == 0 {
                    position
                } else {
                    2 - position
                };
                let id = (round / 2 + place) % 3;
                let name = ["v1", "v2", "candidate"][id];
                let ns = trial(id, &input, loops);
                println!("{case},{round},{position},{name},{loops},{ns}");
            }
        }
    }
}
