"""Measure models in counterbalanced order within one interpreter.

Load different private extension binaries under distinct parent packages.
Inputs are fully validated separately by scripts/round.py.
"""
import argparse
import gc
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as clock, process_time_ns

from corpus import DATASETS, ROOT, RF, paths, kind, check_ref
from measure import metadata, extension_hashes

sys.path.insert(0, str(RF / "src"))
from robot.api import parsing as reference
from robot.parsing.lexer.tokenizer import Tokenizer
from robot.utils import FileReader

NEXT = ROOT / "results/next"


def load(candidate):
    if candidate == "v2":
        base = ROOT / ".local/portable-check"
    else:
        base = ROOT / ".local" / ("install-" + candidate)
    folder = base / "robotframework_rust_parser"
    label = "candidate_" + candidate.replace("-", "_").replace(".", "_")
    spec = spec_from_file_location(label, folder / "__init__.py")
    module = module_from_spec(spec)
    sys.modules[label] = module
    spec.loader.exec_module(module)
    if not module._native.release or Path(module._native.__file__).resolve().parent != folder.resolve():
        raise RuntimeError(candidate)
    if candidate != "v2":
        candidate_dir = NEXT / candidate
        env = json.loads((candidate_dir / "release/environment.json").read_text())
        for key, value in extension_hashes(module).items():
            if env["extension"][key] != value:
                raise RuntimeError((candidate, key))
    return module


def measure(out, case, funcs, files, dataset, rounds):
    cases = list(funcs)
    if rounds % (2 * len(cases)):
        raise ValueError("Require fully balanced positions")
    rows, expected = [], None
    for trial in range(rounds):
        offset = trial // 2 % len(cases)
        order = cases[offset:] + cases[:offset]
        if trial % 2:
            order.reverse()
        for pos, name in enumerate(order):
            parse = funcs[name]
            gc.collect()
            start_cpu = process_time_ns()
            start = clock()
            check = sum(parse(p) for p in files)
            elapsed = clock() - start
            cpu = process_time_ns() - start_cpu
            if expected is None:
                expected = check
            if check != expected:
                raise AssertionError((case, name, check, expected))
            rows.append(dict(mode=name, trial=trial + 1, position=pos, checksum=check,
                             elapsed_ns=elapsed, cpu_ns=cpu))
    with (out / (case + ".json")).open("x") as stream:
        json.dump(dict(dataset=dataset, rows=rows), stream, indent=1)
    print(case, {k: round(median(r["elapsed_ns"] for r in rows if r["mode"] == k)/1e6, 3)
                 for k in cases}, flush=True)


def run(out, names, focused, core=False, memory=False, all_sizes=False, repeat_cases=None):
    check_ref("upstream")
    packages = {"python": reference, **{name: load(name) for name in names}}
    out.mkdir(parents=True, exist_ok=False)
    with (out / "extensions.json").open("x") as stream:
        json.dump({k: extension_hashes(m) for k, m in packages.items() if k != "python"}, stream, indent=2)
    models = {k: (lambda p, parse=m.get_model: len(parse(p).sections)) for k, m in packages.items()}
    count = len(models)
    rounds = 2 * count * ((5 + count - 1) // count)
    if repeat_cases:
        rounds *= 2
    raw = {"python": Tokenizer(), **{name: packages[name].Tokenizer() for name in names}}
    split = {k: (lambda text, t=t: sum(map(len, t.tokenize(text)))) for k, t in raw.items()}
    if not focused:
        datasets = repeat_cases or (DATASETS if all_sizes else ("helsinki", "spryker", "n10000", "stress"))
        for ds in (("n10000",) if memory else datasets):
            if ds in ("helsinki", "spryker"):
                check_ref(ds)
            files = paths(ds)
            assert files and all(kind(p) == "suite" for p in files)
            if core or memory:
                texts = []
                for path in files:
                    with FileReader(path) as reader:
                        texts.append(reader.read())
                measure(out, ds, split if core else models, texts, metadata(ds), rounds)
            else:
                measure(out, ds, models, files, metadata(ds), rounds)
        return
    header = "*** Keywords ***\nExample\n"
    for label, line in [
        ("plain", "    Log    hello    world\n"),
        ("pipe", "| | Log | café 中文 🦀 |\n"),
        ("continued", "    Log    first\n    ...    more\n"),
        ("assign", "    ${a}[0]    @{b}=    Get Values    ${source}\n"),
        ("var", "    VAR    ${name}    a    b    separator=x    scope=LOCAL\n"),
    ]:
        text = header + line * 1000
        dataset = dict(line=line, copies=1000, header=header)
        measure(out, label + "-model", models, [text], dataset, rounds)
        measure(out, label + "-raw", split, [text], dataset, rounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("wheels", nargs="+", help="v2 or a scripts/round.py run name")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--focused", action="store_true")
    group.add_argument("--core", action="store_true")
    group.add_argument("--memory", action="store_true", help="Build 10,000 models from preloaded Unicode")
    parser.add_argument("--all-sizes", action="store_true", help="Include 10, 100 and 1000 small files")
    parser.add_argument("--repeat-cases", nargs="+", choices=DATASETS,
                        help="Double the balanced rounds on named datasets for a separate repeat")
    args = parser.parse_args()
    if (args.all_sizes or args.repeat_cases) and (args.focused or args.memory):
        parser.error("Dataset selection requires path-to-model or --core measurements")
    if args.repeat_cases and (args.all_sizes or len(set(args.repeat_cases)) != len(args.repeat_cases)):
        parser.error("Choose a single set of distinct datasets")
    run(args.out, args.wheels, args.focused, args.core, args.memory, args.all_sizes, args.repeat_cases)
