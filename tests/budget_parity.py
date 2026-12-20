"""Check bounded refreshes against path-based accounting and a fixed-point oracle."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from random import Random
import tempfile

from differential import ROOT, differences, reference, robot
from iter_parity import snapshot
from manifest_parity import oracle
import robotframework_rust_parser as rf

SEED = 715616
CAPS = (0, 400, 1500, 300, None, 1700, 75, 750, None, 0)


def retain(raw, graph, available, cap):
    # Short, uncompressed inputs. Stable sort preserves manifest tie order.
    if cap is None:
        return set(available)
    keys = [p for p in raw if p in available]
    kept = set()
    for p in sorted(keys, key=lambda p: (-sum(p in links for links in graph.values()), len(raw[p]))):
        if len(raw[p]) <= cap:
            kept.add(p)
            cap -= len(raw[p])
    return kept


def run(out, threads):
    assert rf._native.release
    out.mkdir(parents=True, exist_ok=False)
    work = Path(tempfile.mkdtemp(prefix="cap-", dir=ROOT / ".local"))
    files = [work / f"{i:02}.robot" for i in range(25)]
    rng = Random(SEED)
    index = rf.ProjectIndex(threads=threads)
    old, prior, kept = {}, {}, set()
    counts = Counter()
    with (out / "differences.jsonl").open("x", encoding="utf8") as log:
        def check(tag, expected, actual):
            counts["comparisons"] += 1
            if expected != actual:
                counts["mismatches"] += 1
                log.write(json.dumps(dict(cycle=cycle, tag=tag,
                                          changes=list(differences(expected, actual))), default=str)
                          .replace(json.dumps(str(work))[1:-1], "<fixtures>") + "\n")
                log.flush()

        def accounting(tag, contents):
            check(tag, (cap, len(contents), sum(map(len, contents.values())),
                        len(contents)-len(kept), sum(len(contents[p]) for p in kept)),
                  (index.max_cache_bytes, len(index), index.cached_bytes,
                   index.evicted_files, index.stored_bytes))

        for cycle in range(100):
            cap = CAPS[cycle % len(CAPS)]
            index.max_cache_bytes = cap
            kept = retain(old, prior, kept, cap)
            accounting("resize", old)
            active = rng.sample(files, 21)
            raw, graph = {}, {}
            for p in active:
                data = old.get(p, f"*** Test Cases ***\nCase {p.stem} A\n    Log    中文\n".encode())
                if rng.randrange(5) == 0:
                    data = data.replace(b" A\n", b" B\n") if b" A\n" in data else data.replace(b" B\n", b" A\n")
                if rng.randrange(7) == 0:
                    data += b"    No Operation\n"
                assert len(data) < 2048
                if old.get(p) != data:
                    p.write_bytes(data)
                    os.utime(p, ns=(1700000000000000000,)*2)
                raw[p] = data
                graph[p] = (set(rng.sample(active, rng.randrange(3))) if p not in prior or rng.randrange(8) == 0
                            else prior[p].intersection(active))
            forced = rng.sample(active, cycle % 3)
            misses = set(old) - kept
            expected = []
            for kind, path in oracle(old, raw, prior, graph, set(forced) | misses):
                if path in misses and kind == "modified" and len(old[path]) == len(raw[path]):
                    kind = "invalidated"
                expected.append((kind, path.name))
            mapping = {p: sorted(links)*2 for p, links in graph.items()}
            events = list(index.update(active, dependencies=mapping, invalidated=forced))
            check("ordered delta", expected, [(e.kind, e.path.name) for e in events])
            for event in events:
                counts[event.kind] += 1
                left = snapshot(reference.get_model(event.path), False) if event.path in raw else None
                right = snapshot(event.model, False) if event.model is not None else None
                check(event.path.name, left, right)
            kept = retain(raw, graph, raw, cap)
            accounting("commit", raw)
            old, prior = raw, graph

    summary = dict(robot=robot.__version__, seed=SEED, cycles=100, threads=threads, caps=CAPS,
                   **dict(counts, mismatches=counts["mismatches"]))
    with (out / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2)
        stream.write("\n")
    print(summary, flush=True)
    return int(bool(counts["mismatches"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    raise SystemExit(run(args.out, args.threads))
