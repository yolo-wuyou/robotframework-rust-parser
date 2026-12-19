"""Check that token text reuse never leaks a mutable token between rows or files."""
from io import StringIO

from differential import ReferenceTokenizer, evaluate, raw, reference
import robotframework_rust_parser as candidate


def test_repeated_text_and_evicting_a_slot():
    lines = [
        "    Log    " + value + "    a    " + "    ".join(["same"] * 18) + "\n"
        for value in ("🦀", "🦀", "中文", "中文", "x", "x", "a" * 128, "b" * 129)
    ]
    source = "*** Test Cases ***\nCase\n" + "".join(lines) * 5
    for simple in (False, True):
        assert raw(ReferenceTokenizer, source, simple) == raw(candidate.Tokenizer, source, simple)
        expected = evaluate(reference, "get_model", StringIO(source), {"data_only": simple})
        assert expected == evaluate(candidate, "get_model", StringIO(source), {"data_only": simple})
        one, two = candidate.get_models([source, source], data_only=simple, threads=2)
        a, b = one.sections[0].body[0].body[:2]
        c = two.sections[0].body[0].body[0]
        a.get_token(candidate.Token.ARGUMENT).value = "changed"
        assert a.args[0] == "changed"
        assert b.args[0] == c.args[0] == "🦀"


def test_stream_still_owns_public_tokens_after_model_construction():
    source = "*** Keywords ***\nDemo\n" + "    Log    text\n" * 32
    stream = candidate.get_tokens(source)
    candidate.get_model(source)
    assert list(stream) == list(reference.get_tokens(source))


def test_chunk_boundaries_and_retained_rows():
    data = ("| | Log | 中🦀 |\r\n    ...    next\u2028# tail\n\n" * 97
            + "    Log" + "    value" * 500 + "\r\n"
            + "    ...    extra\n" * 500 + "\tLog\tend")
    for simple in (False, True):
        assert raw(ReferenceTokenizer, data, simple) == raw(candidate.Tokenizer, data, simple)
        expected = list(ReferenceTokenizer().tokenize(data, simple))
        iterator = candidate.Tokenizer().tokenize(data, simple)
        first = next(iterator)
        assert list(iterator) == expected[1:]
        assert first == expected[0]


def test_chunk_has_a_bounded_lookahead():
    data = "    Log    value\n" * 100
    rows, cursor = candidate._factory.raw_chunk(data, False, 0, 1)
    assert len(rows) == 48
    assert cursor == (len("    Log    value\n") * 48, 49)
    assert rows[-1][-1].lineno == 48
    assert candidate._factory.raw_chunk("", False, 0, 1) == ([[]], None)
