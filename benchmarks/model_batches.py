"""Peak RSS, time to first validated File, and full consumption across batch APIs."""
import argparse
import gc
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns as now, process_time_ns

import psutil
from corpus import ROOT, check_ref, kind, paths
from measure import metadata, extension_hashes, peak
from steps import load, reference

WINDOW = 32
DATASETS = ("spryker", "n10000")
MODES = ("python", "eager", "manual", "single", "parallel")


def consume(module, files, mode):
    if mode == "python":
        yield from map(reference.get_model, files)
    elif mode == "eager":
        yield from module.get_models(files, threads=8)
    elif mode == "manual":
        for pos in range(0, len(files), WINDOW):
            yield from module.get_models(files[pos:pos+WINDOW], threads=8)
    elif mode in ("single", "parallel"):
        yield from module.iter_models(files, threads=1 if mode == "single" else 8,
                                      batch_size=WINDOW)
    else:
        raise ValueError(mode)


def trial(module, files, mode):
    gc.collect()
    baseline = psutil.Process().memory_info().rss
    first = None
    checksum = 0
    cpu_start = process_time_ns()
    start = now()
    for path, model in zip(files, consume(module, files, mode), strict=True):
        if first is None:
            first = now() - start
        if model.source != path:
            raise AssertionError("Model order or path changed")
        checksum += len(model.sections)
        del model
    elapsed = now() - start
    return dict(elapsed_ns=elapsed, cpu_ns=process_time_ns()-cpu_start, first_ns=first,
                checksum=checksum, rss_start_bytes=baseline, peak_rss_bytes=peak())


def probe(module, files):
    # These readings are snapshots, not isolated per-stage allocations.
    process = psutil.Process()
    samples = {}
    def snapshot(name):
        samples[name] = dict(rss=process.memory_info().rss, peak=peak())
    reader = module.Lexer(module.SuiteFileContext())
    snapshot("paths")
    sources = [module._read_model_source(reader, path) for path in files]
    texts = [pair[0] for pair in sources]
    snapshot("read")
    batches = module._factory.scan_many(texts, False, True, 8)
    snapshot("scan_and_tokens")
    models = []
    for source, batch, (_, path) in zip(files, batches, sources, strict=True):
        lexer = module._Lexer(module.SuiteFileContext(lang=module._language_config(None)), False)
        models.append(lexer.build(source, None, batch, path))
    snapshot("validated_with_staging")
    del sources, texts, batches, reader, lexer, batch
    gc.collect()
    snapshot("models_only")
    checksum = sum(len(m.sections) for m in models)
    del models
    gc.collect()
    snapshot("consumed")
    return dict(samples=samples, checksum=checksum)


def worker(directory, label, ds, mode, repeats):
    module = load(label) if mode != "python" else None
    files = paths(ds)
    assert files and all(kind(p) == "suite" for p in files)
    expected = json.loads((ROOT / "results/baseline" / f"{ds}-python.json").read_bytes())[0]["checksum"]
    record = dict(dataset=ds, mode=mode, window=WINDOW, label=label if module else None,
                  extension=extension_hashes(module) if module else None)
    if mode == "probe":
        record.update(probe(module, files))
        assert record["checksum"] == expected
        print(ds, mode, {k: round(v["rss"]/2**20, 2) for k, v in record["samples"].items()}, flush=True)
    else:
        rows = [dict(trial=i+1, **trial(module, files, mode)) for i in range(repeats)]
        assert {r["checksum"] for r in rows} == {expected}
        record["rows"] = rows
        print(ds, mode, "total ms, first ms, peak MiB",
              round(median(r["elapsed_ns"] for r in rows)/1e6, 2),
              round(median(r["first_ns"] for r in rows)/1e6, 2),
              round(max(r["peak_rss_bytes"] for r in rows)/2**20, 2), flush=True)
    with (directory / f"{ds}-{mode}.json").open("x", encoding="utf8") as f:
        json.dump(record, f, indent=2)
        f.write("\n")


def main(args):
    if args.worker:
        worker(args.out, args.label, *args.worker, args.repeat)
        return
    check_ref("upstream")
    check_ref("spryker")
    args.out.mkdir(parents=True, exist_ok=False)
    module = load(args.label)
    datasets = {name: metadata(name) for name in DATASETS}
    with (args.out / "metadata.json").open("x", encoding="utf8") as f:
        json.dump(dict(datasets=datasets, extension=extension_hashes(module),
                       repeat=args.repeat, label=args.label, modes=args.modes, window=WINDOW), f, indent=2)
        f.write("\n")
    for name in DATASETS:
        for mode in args.modes:
            subprocess.run([sys.executable, "-B", __file__, args.out, args.label,
                            "--repeat", str(args.repeat), "--worker", name, mode], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("label")
    parser.add_argument("--worker", nargs=2)
    parser.add_argument("--repeat", type=int, default=10)
    parser.add_argument("--modes", nargs="+", choices=(*MODES, "probe"), default=MODES)
    main(parser.parse_args())
