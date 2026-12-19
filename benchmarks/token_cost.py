"""Cost per fresh RF Token in CPython, plus population counts from old wheels."""
import csv
import gc
from pathlib import Path
from statistics import median
import sys
from timeit import Timer

from corpus import RF, paths

sys.path.insert(0, str(RF / "src"))
from robot.parsing.lexer.tokens import Token
import robotframework_rust_parser as parser


def slots(kind, value, line, column, new=Token.__new__):
    t = new(Token)
    t.type = kind
    t.value = value
    t.lineno = line
    t.col_offset = column
    t.error = None
    t._add_eos_before = t._add_eos_after = False
    return t


def new_init(kind, value, line, column, new=Token.__new__, init=Token.__init__):
    t = new(Token)
    init(t, kind, value, line, column)
    return t


def measure(out):
    if not parser._native.release:
        raise RuntimeError("Use a Release wheel")
    out.mkdir(parents=True, exist_ok=False)
    cases = {"default": Token, "slots": slots, "new_init": new_init}
    args = (Token.KEYWORD, "测试", 48, 4)
    for create in cases.values():
        t = create(*args)
        assert type(t) is Token
        assert all(getattr(t, name) == getattr(Token(*args), name) for name in Token.__slots__)
    samples = {k: [] for k in cases}
    with (out / "constructor.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["round", "position", "case", "iterations", "elapsed_seconds"])
        for i in range(24):
            offset = i // 2 % len(cases)
            order = list(cases)[offset:] + list(cases)[:offset]
            if i % 2:
                order.reverse()
            for pos, key in enumerate(order):
                timer = Timer("factory(kind, value, line, col)",
                              setup="kind, value, line, col = args",
                              globals={"factory": cases[key], "args": args})
                elapsed = timer.timeit(100000)
                writer.writerow([i, pos, key, 100000, elapsed])
                samples[key].append(elapsed * 10000)
    print({key: round(median(data), 2) for key, data in samples.items()}, "ns per object")
    with (out / "populations.csv").open("x", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["dataset", "files", "raw_tokens", "predicted_rows", "tokens_in_model", "model_rows"])
        for ds in ["helsinki", "spryker", "n10000", "stress"]:
            files = paths(ds)
            raw = predicted = kept = rows = 0
            for p in files:
                text = p.read_text(encoding="utf-8-sig")
                batch, hints = parser._scan(text, False, True)
                raw += sum(map(len, parser.Tokenizer().tokenize(text)))
                predicted += sum(bool(h) for h in hints)
                del batch
                lexer = parser._Lexer(parser.SuiteFileContext())
                for statement in lexer.consume(*parser._scan(text, False, True), model=True):
                    kept += len(statement.tokens)
                    rows += 1
            gc.collect()
            print(ds, raw, predicted, kept, rows)
            writer.writerow([ds, len(files), raw, predicted, kept, rows])


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
