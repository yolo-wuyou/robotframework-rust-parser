"""Alternate Release adapters on fresh statements, separating AST assembly and validation."""
import argparse
import gc
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns as now

from corpus import ROOT, REFS, check_ref, kind, paths
from measure import metadata, extension_hashes
from small_files import write
from steps import load
from robot.utils import FileReader


def trial(package, inputs):
    contexts = {"suite": package.SuiteFileContext, "resource": package.ResourceFileContext,
                "init": package.InitFileContext}
    timings = [0, 0, 0]
    sections = statements = 0
    for source, mode, text in inputs:
        lexer = package._Lexer(contexts[mode](lang=package._language_config(None)), False)
        # Neither the RF statements nor the validated model survive a second pass.
        stream = lexer.consume(*package._scan(text, False, True), model=True)
        start = now()
        rows = list(stream)
        built = now()
        model = package._statements_to_model(iter(rows), None)
        model.source = source
        end = now()
        package.ConfigParser.parse(model)
        configured = now()
        package._ModelValidator().visit(model)
        validated = now()
        timings[0] += built - start
        timings[1] += end - built
        timings[2] += validated - configured
        sections += len(model.sections)
        statements += len(rows)
        del model, rows, stream
    return dict(statements=timings[0], blocks=timings[1], validate=timings[2],
                total=sum(timings), checksum=[sections, statements])


def run(out, labels):
    for ref in REFS:
        check_ref(ref)
    modules = {label: load(label) for label in labels}
    assert len(labels) == len(modules) and len(labels) in (1, 2)
    out.mkdir(parents=True, exist_ok=False)
    write(out / "extensions.json", {key: extension_hashes(m) for key, m in modules.items()})
    baseline = json.loads((ROOT / "results/baseline/environment.json").read_bytes())["datasets"]
    for ds in ("n1000", "helsinki", "spryker", "stress"):
        data = metadata(ds)
        assert data == baseline[ds]
        inputs = []
        for source in paths(ds):
            with FileReader(source, accept_text=True) as reader:
                inputs.append((source, kind(source), reader.read()))
        records = []
        for i in range(12):
            for position, label in enumerate(labels if i % 2 == 0 else reversed(labels)):
                gc.collect()
                record = trial(modules[label], inputs)
                records.append(dict(label=label, trial=i+1, position=position, **record))
                assert records[0]["checksum"] == record["checksum"]
        write(out / (ds + ".json"), dict(dataset=data, rows=records))
        print(ds, {label: [round(median(r[k] for r in records if r["label"] == label)/1e6, 2)
                           for k in ("statements", "blocks", "validate", "total")]
                   for label in labels}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("labels", nargs="+")
    args = parser.parse_args()
    run(args.out, args.labels)
