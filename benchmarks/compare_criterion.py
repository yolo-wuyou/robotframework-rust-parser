"""Alternate two local Release benchmark executables without reusing Criterion baselines."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CASES = ("space", "pipes", "continued")


def measure(previous, candidate, out):
    bins = {"windows": previous.resolve(), "preview": candidate.resolve()}
    work = Path(tempfile.mkdtemp(dir=ROOT / ".local", prefix="criterion-pair-"))
    hashes = {name: sha256(path.read_bytes()).hexdigest() for name, path in bins.items()}
    samples = []
    with out.open("x", encoding="utf8") as handle:
        for trial in range(10):
            for pos, name in enumerate(reversed(bins) if trial % 2 else bins):
                print(trial + 1, pos, name, flush=True)
                home = work / f"{trial}-{pos}"
                home.mkdir()
                subprocess.run([bins[name], "--bench", "--noplot"], cwd=home, check=True,
                               env=dict(os.environ, CRITERION_HOME=str(home)))
                for case in CASES:
                    raw = json.loads((home / "tokenizer" / case / "new/sample.json").read_bytes())
                    assert len(raw["iters"]) == len(raw["times"]) == 20
                    samples.append(dict(trial=trial+1, position=pos, label=name, case=case, **raw))
        assert hashes == {name: sha256(path.read_bytes()).hexdigest() for name, path in bins.items()}
        json.dump(dict(sha256=hashes, samples=samples), handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("previous", "candidate", "out"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    measure(args.previous, args.candidate, args.out)
