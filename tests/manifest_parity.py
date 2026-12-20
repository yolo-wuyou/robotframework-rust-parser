"""Compare a sequence of mixed file and dependency updates to a Python fixed point."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from random import Random
import tempfile

from differential import ROOT, differences, reference, robot
from iter_parity import snapshot
import robotframework_rust_parser as candidate

SEED = 5616


def oracle(old, raw, prior, graph, forced):
    # Use paths, not ordinal positions. Iterate all edges until the set stops
    # growing. No knowledge of how the native implementation orders its queue.
    invalid = set(forced)
    for path, text in raw.items():
        if old.get(path) != text or graph[path] != prior.get(path):
            invalid.add(path)
    while True:
        pending = {p for p in raw if graph[p].intersection(invalid)}
        if pending <= invalid:
            break
        invalid |= pending
    yield from (("removed", p) for p in old if p not in raw)
    for p in raw:
        if p not in old:
            yield "added", p
        elif old[p] != raw[p]:
            yield "modified", p
        elif p in invalid:
            yield "invalidated", p


def run(out, threads, cycles):
    assert candidate._native.release and cycles > 0
    out.mkdir(parents=True, exist_ok=False)
    work = Path(tempfile.mkdtemp(prefix="manifest-", dir=ROOT / ".local"))
    rng = Random(SEED)
    index = candidate.ProjectIndex(threads=threads)
    choices = [work / f"file-{i:02}.robot" for i in range(36)]
    active = choices[:26]
    old, prior = {}, {}
    counts = Counter()
    with (out / "differences.jsonl").open("x", encoding="utf8") as log:
        def check(tag, want, got):
            counts["comparisons"] += 1
            if want != got:
                counts["mismatches"] += 1
                diff = list(differences(want, got))
                log.write(json.dumps(dict(cycle=cycle, tag=tag, changes=diff), default=str)
                          .replace(json.dumps(str(work))[1:-1], "<fixtures>") + "\n")
                log.flush()

        for cycle in range(cycles):
            if cycle and cycle % 3 == 0:
                # Retain the original files. Only the manifest changes.
                replacement = rng.choice([p for p in choices if p not in active])
                active[rng.randrange(len(active))] = replacement
            rng.shuffle(active)
            raw, graph = {}, {}
            for path in active:
                tag = choices.index(path)
                count = 2 if tag % 4 else 170
                initial = (f"*** Test Cases ***\r\nCase {tag} A\r\n" + "    Log    🦀\r\n"*count).encode()
                content = old.get(path, initial)
                if rng.randrange(12) == 0:
                    content = initial.replace(b" A\r", b" B\r") if content == initial else initial
                if old.get(path) != content:
                    path.write_bytes(content)
                    os.utime(path, ns=(1700000000000000000, 1700000000000000000))
                raw[path] = content
                links = prior.get(path, set()).intersection(active)
                if path not in prior or rng.randrange(9) == 0:
                    links = set(rng.sample(active, rng.randrange(4)))
                graph[path] = links
            forced = rng.sample(active, cycle % 3)
            # Deliberately repeat edges and change their input order.
            mapping = {p: sorted(links, reverse=bool(cycle % 2))*2 for p, links in graph.items()}
            expected = list(oracle(old, raw, prior, graph, forced))
            events = list(index.update(active, dependencies=mapping, invalidated=forced))
            got = [(event.kind, event.path) for event in events]
            check("sequence", [(k, p.name) for k, p in expected], [(k, p.name) for k, p in got])
            for event in events:
                counts[event.kind] += 1
                saved = None if event.model is None else snapshot(event.model, False)
                wanted = None if event.path not in raw else snapshot(reference.get_model(event.path), False)
                check(event.path.name, wanted, saved)
            check("length", len(raw), len(index))
            check("original bytes", sum(map(len, raw.values())), index.cached_bytes)
            check("retained bytes bounded by raw", True, 0 < index.stored_bytes <= index.cached_bytes)
            check("unchanged", [], [(e.kind, e.path.name)
                                    for e in index.update(active, dependencies=mapping)])
            old, prior = raw, graph
    summary = dict(robot=robot.__version__, seed=SEED, cycles=cycles, threads=threads,
                   **dict(counts, mismatches=counts["mismatches"]))
    with (out / "summary.json").open("x", encoding="utf8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    print(summary, flush=True)
    return int(bool(counts["mismatches"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--cycles", type=int, default=100)
    args = parser.parse_args()
    raise SystemExit(run(args.out, args.threads, args.cycles))
