use criterion::{Criterion, Throughput, criterion_group, criterion_main};
use rf_parser::tokenize;
use std::{hint::black_box, time::Duration};

fn measure(c: &mut Criterion) {
    let mut group = c.benchmark_group("tokenizer");
    group.sample_size(20);
    group.measurement_time(Duration::from_secs(2));
    group.warm_up_time(Duration::from_secs(1));
    for (kind, line) in [
        ("space", "    Log    ${item}    # note\n"),
        ("pipes", "| | Log | café 中文 🦀 |\r\n"),
        ("continued", "    Log    hello\n    ...    world\n"),
    ] {
        let source = line.repeat(1000);
        group.throughput(Throughput::Bytes(source.len() as u64));
        group.bench_function(kind, |b| b.iter(|| tokenize(black_box(&source), false)));
    }
    group.finish();
}
criterion_group!(benches, measure);
criterion_main!(benches);
