"""Isolated workload workers. The parent handles metadata, cold starts and I/O."""
import argparse
import cProfile
import gc
import gzip
import hashlib
import json
import math
import os
import platform
import pstats
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns as now, process_time_ns

import psutil
from corpus import DATASETS, RF, REFS, check_ref, kind, paths

sys.path.insert(0, str(RF / "src"))
import robot
from robot.api import parsing as api
from robot.parsing.lexer.lexer import Lexer, SuiteFileContext, ResourceFileContext, InitFileContext
from robot.parsing.lexer.tokenizer import Tokenizer
from robot.parsing.parser import parser

CONTEXT = {"suite": SuiteFileContext, "resource": ResourceFileContext, "init": InitFileContext}
STAGES = ["read", "split_and_tokens", "dispatch", "lex_and_emit", "statements", "blocks", "validate"]


def getters(module):
    return dict(suite=module.get_model, resource=module.get_resource_model, init=module.get_init_model)


def stages(path, ctx, tokenizer, tally):
    # Materialization prevents the generators from charging all work to the last stage.
    lex = Lexer(ctx())
    start = now()
    data = lex._read(path)
    t1 = now()
    lex.statements = list(tokenizer.tokenize(data))
    t2 = now()
    for row in lex.statements:
        values = [t for t in row if t.type is None]
        if values:
            lex.lexer.input(values)
    t3 = now()
    tokens = list(lex.get_tokens())
    t4 = now()
    statements = list(parser._tokens_to_statements(iter(tokens), None))
    t5 = now()
    model = parser._statements_to_model(iter(statements), path)
    t6 = now()
    parser.ConfigParser.parse(model)
    model.validate_model()
    marks = [start, t1, t2, t3, t4, t5, t6, now()]
    for i in range(len(tally)):
        tally[i] += marks[i+1] - marks[i]
    return len(model.sections)


def peak():
    if os.name == "nt":
        return psutil.Process().memory_info().peak_wset
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def profile(out, files, funcs):
    pr = cProfile.Profile()
    pr.enable()
    for p, k in files:
        funcs[k](p)
    pr.disable()
    stats = pstats.Stats(pr)
    rows = []
    for (filename, line, func), (primitive, total, own, cumulative, _) in stats.stats.items():
        name = filename.replace(chr(92), "/")
        name = name.split("/robot/")[-1] if "/robot/" in name else name.split("/")[-1]
        rows.append([name, line, func, primitive, total, own, cumulative])
    with out.open("x", encoding="utf8") as f:
        json.dump(sorted(rows, key=lambda r: -r[5]), f, indent=1)


def run(args, ds, mode):
    out = args.out / f"{ds}-{mode}"
    items = [(p, kind(p)) for p in paths(ds)]
    if not items:
        raise ValueError(ds)
    funcs = getters(api)
    tokenizer = Tokenizer()
    if mode.startswith("rs"):
        import robotframework_rust_parser as rust
        if not rust._native.release:
            raise RuntimeError("A Release wheel is required")
        expected = json.loads((args.out / "environment.json").read_text())["extension"]
        expected_hashes = {k: v for k, v in expected.items() if k == "sha256" or k.endswith("_sha256")}
        if extension_hashes(rust) != expected_hashes:
            raise RuntimeError("Worker loaded a different extension or adapter")
        funcs = getters(rust)
        tokenizer = rust.Tokenizer()
    if mode == "optimized":
        import optimized
        funcs = getters(optimized)
    if mode.endswith("profile"):
        profile(out.with_suffix(".json"), items, funcs)
        return
    if mode in ("py-core", "rs-core", "rs-one", "rs-many"):
        texts = [Lexer(CONTEXT[k]())._read(p) for p, k in items]
    cache = {}
    raw = []
    timings = []
    for i in range(args.repeat):
        if mode == "cache":
            cache.clear()
        for state in (["cold", "hot"] if mode == "cache" else ["off"]):
            gc.collect()
            latencies = []
            tally = [0] * len(STAGES)
            check = 0
            cpu = process_time_ns()
            start = now()
            if mode in ("rs-one", "rs-many"):
                check = sum(rust.count_many(texts, threads=1 if mode == "rs-one" else args.threads))
            else:
                for j, (p, k) in enumerate(items):
                    t = now()
                    if mode.endswith("stages"):
                        check += stages(p, CONTEXT[k], tokenizer, tally)
                    elif mode == "cache":
                        stat = p.stat()
                        key = (p, stat.st_mtime_ns, stat.st_size)
                        if key not in cache:
                            cache[key] = funcs[k](p)
                        check += len(cache[key].sections)
                    elif mode.endswith("core"):
                        check += sum(map(len, tokenizer.tokenize(texts[j])))
                    else:
                        check += len(funcs[k](p).sections)
                    latencies.append(now() - t)
            elapsed = now() - start
            used = process_time_ns() - cpu
            peak_bytes = peak()
            timings.append(latencies)
            latency = sorted(latencies)
            def quantile(q):
                return latency[math.ceil(q * len(items))-1] / 1e6 if latency else None
            raw.append(dict(trial=i+1, cache=state, elapsed_ns=elapsed, cpu_ns=used,
                            cpu_pct=used*100/elapsed, peak_rss_bytes=peak_bytes,
                            avg_ms=elapsed/len(items)/1e6, files_s=len(items)*1e9/elapsed,
                            lines_s=args.lines*1e9/elapsed, p95_ms=quantile(.95), p99_ms=quantile(.99),
                            checksum=check, stages_ns=dict(zip(STAGES, tally)) if mode.endswith("stages") else {}))
    with out.with_suffix(".json").open("x", encoding="utf8") as f:
        json.dump(raw, f, indent=1)
    with gzip.open(str(out) + ".ns.json.gz", "xt", encoding="ascii") as f:
        json.dump(timings, f, separators=(",", ":"))


def metadata(ds):
    digest = hashlib.sha256()
    size = lines = 0
    files = paths(ds)
    for p in files:
        data = p.read_bytes()
        digest.update(len(data).to_bytes(8, "little"))
        digest.update(data)
        size += len(data)
        lines += len(data.decode("utf-8-sig").splitlines())
    return dict(files=len(files), bytes=size, lines=lines, sha256=digest.hexdigest())


def cold(out, package, repeat):
    path = paths("n10")[0]
    code = f"from {package} import get_model; from pathlib import Path; get_model(Path({str(path)!r}))"
    values = []
    for _ in range(repeat):
        start = now()
        subprocess.run([sys.executable, "-B", "-c", code], check=True)
        values.append(now() - start)
    with (out / "startup_ns.json").open("x") as f:
        json.dump(values, f)


def extension_hashes(rust):
    hashes = dict(sha256=hashlib.sha256(Path(rust._native.__file__).read_bytes()).hexdigest(),
                  adapter_sha256=hashlib.sha256(Path(rust.__file__).read_bytes()).hexdigest())
    project = Path(rust.__file__).with_name("project.py")
    if project.exists():
        hashes["project_sha256"] = hashlib.sha256(project.read_bytes()).hexdigest()
    return hashes


def main():
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--modes", nargs="+", choices=["python", "py-core", "stages", "profile",
        "optimized", "cache", "rs-core", "rs-one", "rs-many", "rs-model", "rs-stages", "rs-profile"],
        default=["python", "py-core", "stages", "profile"])
    a.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS)
    a.add_argument("--repeat", type=int, default=10)
    a.add_argument("--threads", type=int, default=8)
    a.add_argument("--worker", action="store_true")
    a.add_argument("--lines", type=int)
    args = a.parse_args()
    if args.worker:
        return run(args, args.datasets[0], args.modes[0])
    if args.repeat < 10:
        a.error("At least 10 trials required")
    if not Path(robot.__file__).is_relative_to(RF):
        raise RuntimeError("Wrong robot source")
    for ref in REFS:
        check_ref(ref)
    args.out.mkdir(parents=True, exist_ok=False)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0", PYTHONPATH=str(RF / "src"))
    data = {d: metadata(d) for d in args.datasets}
    meta = dict(datasets=data, revisions=REFS, system=platform.platform(), cpu=platform.processor(),
                physical=psutil.cpu_count(False), logical=psutil.cpu_count(), ram=psutil.virtual_memory().total,
                python=sys.version, robot=robot.__version__, psutil=psutil.__version__,
                repeat=args.repeat, threads=args.threads, modes=args.modes,
                timestamp=__import__("datetime").datetime.now().astimezone().isoformat(),
                revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
    if any(m.startswith("rs") for m in args.modes):
        import robotframework_rust_parser as rust
        # Propagate the selected wheel to all workers, including cold starts.
        os.environ["PYTHONPATH"] += os.pathsep + str(Path(rust.__file__).resolve().parents[1])
        meta["extension"] = dict(release=rust._native.release,
            **extension_hashes(rust),
            rustc=subprocess.check_output(["rustc", "-Vv"], text=True).strip())
    with (args.out / "environment.json").open("x", encoding="utf8") as f:
        json.dump(meta, f, indent=2)
    cold(args.out, "robotframework_rust_parser" if "rs-model" in args.modes else "robot.api.parsing", args.repeat)
    for ds, params in data.items():
        for mode in args.modes:
            if mode.endswith("profile") and ds not in ("helsinki", "spryker"):
                continue
            print(ds, mode, flush=True)
            subprocess.run([sys.executable, "-B", __file__, str(args.out), "--worker", "--datasets", ds,
                            "--modes", mode, "--lines", str(params["lines"]), "--repeat", str(args.repeat),
                            "--threads", str(args.threads)], check=True)


if __name__ == "__main__":
    main()
