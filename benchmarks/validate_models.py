"""Compare traversal cost on the same already constructed, valid RF models."""
import gc
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns as clock

from steps import extension_hashes, load, metadata, paths, reference
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tests"))
from differential import freeze
from robot.parsing.model.blocks import ModelValidator


def run(out, candidate):
    module = load(candidate)
    models = [reference.get_model(source) for source in paths("n1000")]
    expected = [freeze(model) for model in models]
    assert len(models) == 1000
    samples = []
    for trial in range(12):
        for name in (["python", candidate] if trial % 2 == 0 else [candidate, "python"]):
            validator = ModelValidator if name == "python" else module._ModelValidator
            gc.collect()
            start = clock()
            for model in models:
                validator().visit(model)
            samples.append(dict(trial=trial+1, mode=name, elapsed_ns=clock()-start))
            # Repeated visits must not change any errors, tokens or node fields.
            assert [freeze(model) for model in models] == expected
    with out.open("x", encoding="utf8") as stream:
        json.dump(dict(dataset=metadata("n1000"), extension=extension_hashes(module), rows=samples),
                  stream, indent=1)
    for name in ["python", candidate]:
        print(name, median(r["elapsed_ns"] for r in samples if r["mode"] == name)/1e6)


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
