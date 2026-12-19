"""Separate small-file costs and compare file metadata probes on identical paths."""
import argparse
import gc
import json
import os
from pathlib import Path
from stat import S_ISREG
from statistics import median
from time import perf_counter_ns as now

from corpus import ROOT, REFS, check_ref, paths
from measure import extension_hashes, getters, metadata, profile
from steps import load, reference
from robot.parsing.parser.fileparser import FileParser
from robot.utils import FileReader

FIELDS = ["context", "read", "scan", "consume", "statements", "source_path", "blocks", "config", "validate"]


def write(path, payload):
    with path.open("x", encoding="utf8") as stream:
        json.dump(payload, stream, indent=1)


def stages(package, source, totals):
    t0 = now()
    languages = package._language_config(None) if hasattr(package, "_language_config") else None
    lexer = package._Lexer(package.SuiteFileContext(lang=languages), False)
    t1 = now()
    if hasattr(package, "_read_model_source"):
        text, path = package._read_model_source(lexer, source)
    else:
        text, path = lexer._read(source), None
    t2 = now()
    batch = package._scan(text, False, True)
    t3 = now()
    stream = lexer.consume(*batch, model=True)
    t4 = now()
    statements = list(stream)
    t5 = now()
    if path is None:
        # FileParser._get_path only inspects its source, no parser state.
        path = FileParser._get_path(None, source)
    t6 = now()
    # Supply the already resolved path before configuration and validation.
    model = package._statements_to_model(iter(statements), None)
    model.source = path
    t7 = now()
    package.ConfigParser.parse(model)
    t8 = now()
    if hasattr(package, "_ModelValidator"):
        package._ModelValidator().visit(model)
    else:
        model.validate_model()
    marks = [t0, t1, t2, t3, t4, t5, t6, t7, t8, now()]
    assert model.source == source
    for i in range(len(totals)):
        totals[i] += marks[i+1] - marks[i]
    return len(model.sections)


def probes(files):
    samples = []
    for trial in range(10):
        for mode in (["path", "handle"] if trial % 2 == 0 else ["handle", "path"]):
            start = now()
            count = 0
            for path in files:
                with FileReader(path, accept_text=True) as reader:
                    text = reader.read()
                    if mode == "handle":
                        regular = S_ISREG(os.fstat(reader.file.fileno()).st_mode)
                if mode == "path":
                    regular = path.is_file()
                assert regular
                count += len(text)
            samples.append(dict(trial=trial+1, mode=mode, elapsed_ns=now()-start, checksum=count))
    assert len({r["checksum"] for r in samples}) == 1
    for mode in ("path", "handle"):
        print(mode, median(r["elapsed_ns"] for r in samples if r["mode"] == mode) / 1e6, flush=True)
    return samples


def main(args):
    for ref in REFS:
        check_ref(ref)
    package = load(args.wheel)
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    files = paths("n10000")
    data = metadata("n10000")
    assert data == json.loads((ROOT/"results/baseline/environment.json").read_bytes())["datasets"]["n10000"]
    write(out/"metadata.json", dict(dataset=data, wheel=args.wheel, extension=extension_hashes(package),
                                    trials=10, probe_files=1000))
    if args.probes:
        write(out/"metadata-probe.json", probes(files[:1000]))
    if args.profile:
        for name, module in [(args.wheel, package), ("python", reference)]:
            profile(out / (name+"-profile.json"), [(p, "suite") for p in files], getters(module))
    data = []
    for trial in range(10):
        gc.collect()
        total = [0] * len(FIELDS)
        start = now()
        check = sum(stages(package, p, total) for p in files)
        elapsed = now()-start
        assert check == len(files)*2
        data.append(dict(trial=trial+1, checksum=check, elapsed_ns=elapsed, **dict(zip(FIELDS, total))))
    write(out/"stages.json", data)
    print({name: round(median(r[name] for r in data)/1e6, 2) for name in FIELDS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("wheel")
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--probes", action="store_true")
    main(parser.parse_args())
