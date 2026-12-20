"""Check scratch staging and measured cost admission against an independent oracle."""
import argparse
from collections import Counter
from functools import cmp_to_key
import json
import os
from pathlib import Path
from random import Random
import tempfile

from differential import ROOT, differences, reference, robot
from iter_parity import snapshot
from manifest_parity import oracle
import robotframework_rust_parser as rf

SEED = 801715
CAPS = (0, 400, 1500, 300, None, 1700, 75, 750, None, 0)


def retain_cost(raw, graph, available, times, cap):
    """Mirror Rust Snapshot::select with measured ns/byte cross-products."""
    if cap is None:
        return set(available)
    keys = [p for p in raw if p in available]
    users = {p: sum(p in links for links in graph.values()) for p in raw}
    kept = {p for p in keys if len(raw[p]) == 0}
    candidates = [p for p in keys if 0 < len(raw[p]) <= cap]

    def compare(a, b):
        if users[b] != users[a]:
            return -1 if users[a] > users[b] else 1
        left = times[a] * len(raw[b])
        right = times[b] * len(raw[a])
        if left != right:
            return -1 if left > right else 1
        if len(raw[a]) != len(raw[b]):
            return -1 if len(raw[a]) < len(raw[b]) else 1
        return 0

    for p in sorted(candidates, key=cmp_to_key(compare)):
        if len(raw[p]) <= cap:
            kept.add(p)
            cap -= len(raw[p])
    return kept


def expected_staged(active, raw, old, kept, cap):
    if cap is None:
        return 0
    remaining = cap
    written = 0
    for p in active:
        fresh = not (p in kept and old.get(p) == raw[p])
        if fresh:
            length = len(raw[p])
            if length <= remaining:
                remaining -= length
            else:
                written += length
    return written


def run(out, threads):
    assert rf._native.release
    out.mkdir(parents=True, exist_ok=False)
    work = Path(tempfile.mkdtemp(prefix="stage-", dir=ROOT / ".local"))
    scratch = work / "scratch"
    scratch.mkdir()
    files = [work / f"{i:02}.robot" for i in range(25)]
    rng = Random(SEED)
    index = rf.ProjectIndex(threads=threads, cache_policy="cost", staging_dir=scratch)
    old, prior, kept, old_times = {}, {}, set(), {}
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

        def accounting(tag, contents, staged=None):
            expected = (cap, len(contents), sum(map(len, contents.values())),
                        len(contents) - len(kept), sum(len(contents[p]) for p in kept))
            actual = (index.max_cache_bytes, len(index), index.cached_bytes,
                      index.evicted_files, index.stored_bytes)
            if staged is not None:
                expected = (*expected, staged, False)
                actual = (*actual, index.staged_bytes, bool(list(scratch.iterdir())))
            check(tag, expected, actual)

        for cycle in range(100):
            cap = CAPS[cycle % len(CAPS)]
            index.max_cache_bytes = cap
            kept = retain_cost(old, prior, kept, old_times, cap)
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
                    os.utime(p, ns=(1700000000000000000,) * 2)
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
            staged = expected_staged(active, raw, old, kept, cap)
            mapping = {p: sorted(links) * 2 for p, links in graph.items()}
            events = list(index.update(active, dependencies=mapping, invalidated=forced))
            check("ordered delta", expected, [(e.kind, e.path.name) for e in events])
            reparsed = {e.path for e in events if e.kind != "removed"}
            for event in events:
                counts[event.kind] += 1
                left = snapshot(reference.get_model(event.path), False) if event.path in raw else None
                right = snapshot(event.model, False) if event.model is not None else None
                check(event.path.name, left, right)
            times = dict(zip(active, index.rebuild_ns))
            check("timings", (len(active), True),
                  (len(index.rebuild_ns),
                   all(times[p] > 0 and (p in reparsed or times[p] == old_times[p]) for p in active)))
            kept = retain_cost(raw, graph, raw, times, cap)
            accounting("commit", raw, staged=staged)
            old, prior, old_times = raw, graph, times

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
