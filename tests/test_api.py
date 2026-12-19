import inspect
from io import BytesIO, StringIO
import random

import pytest

from differential import ReferenceTokenizer, evaluate, freeze, raw, reference
import robotframework_rust_parser as candidate

CASES = [
    "",
    "  \r\n\t# comment\r# more\n",
    "*** Test Cases ***\r\n中文🦀\r\n    Log    👋 e\u0301    ${名字}   # 注释\r\n",
    "| *** Tasks *** |\n| 任务 |\n| | Log | | a || b | # c |\n",
    "*** Keywords ***\nK\n    [Arguments]    ${x}\n    RETURN    ${x}\n",
    "*** Test Cases ***\nCase\n    ...\n    ...    # empty\n    ...    value",
    "*** Variables ***\n${name}    ${x}    ${CURDIR}\n&{d}    a=1\n",
    "*** Settings ***\nLibrary    Foo    AS    Example\nLibrary    Bar    WITH NAME    Ba\n",
    "*** Not a Section ***\n   Bad    ${unclosed\n*** Test Cases ***\nX\n    END\n    IF\n",
    "*** Test Cases ***\nX    No Operation\n    ${v}=    IF    $x    A    ELSE    B\n",
    "*** Test Cases ***\nX\n    Log    a\n    [Template]    Later\n    Value    b\n",
    "*** Test Cases ***\nX\n    Call    a\n*** Settings ***\nTest Template    K\n",
    "*** Test Cases ***\nX\n    IF    $x\n        Log    a\n    ELSE\n        Fail\n    END\n    Log    b\n",
    "*** Test Cases ***\nX\n    TRY\n        A\n    EXCEPT    AS    ${e}\n        B\n    FINALLY\n        C\n    END\n",
    "*** Keywords ***\nK\n    GROUP    A\n        WHILE    True\n            BREAK\n        END\n    END\n",
    "*** Comments ***\n    Log    x\n    IF    y\n",
    "Language: fi\n*** Testit ***\nTapaus\n    Log    \u00a0väli\n",
    "Language: invalid-robot-language\n*** Test Cases ***\nX\n    Log    x\n",
    "*** Test Cases ***\nX\n    Log    \ud800\n",
    "| *** Test Cases *** |\n| Case |\n| | Log | | 🦀 |\n| | ... | | # more |\n| | ... | a |\n",
    "*** Keywords ***\nK\n    Log    a\n" + "    ...    b\n" * 1024 + "    Log    c\n",
    "*** Keywords ***\nK\n    Log\x1f\x1ftwo\x1fspaces\n ...\t# 段尾\n| | ... | | |\n",
    "| *** Settings *** |\n| | Unknown | a |\n| *** Comments *** |\n| | Log | b |\n",
    "*** Test Cases ***\n    Log    a\nT    Log    first\n    IF    $x    Log    a    ELSE    B\n",
    "*** Test Cases ***\nT\n| | IF | $x |\n| | Log | a |\n| | END |\n| | Log | b |\n",
    "*** Keywords ***\nK\n    ...\n    ...    Call    b\n    Log    ok\n    # tail\n\n",
]


@pytest.mark.parametrize("text", CASES)
@pytest.mark.parametrize("simple", [True, False])
def test_equivalence(text, simple):
    assert raw(ReferenceTokenizer, text, simple) == raw(candidate.Tokenizer, text, simple)
    for prefix in ("get_", "get_init_", "get_resource_"):
        for suffix, options in [
            ("tokens", {"tokenize_variables": True}),
            ("tokens", {"tokenize_variables": False}),
            ("model", {"curdir": "D:/测试"}),
        ]:
            options.update(data_only=simple)
            name = prefix + suffix
            expected = evaluate(reference, name, StringIO(text), options)
            assert expected == evaluate(candidate, name, StringIO(text), options)


def test_fresh_public_tokens():
    source = "*** Test Cases ***\nCase\n    Log    text\n    Log    text\n"
    first = list(candidate.get_tokens(source))
    again = list(candidate.get_tokens(source))
    assert all(isinstance(t, reference.Token) for t in first)
    assert len({id(t) for t in first + again}) == len(first) + len(again)
    next(t for t in first if t.type == reference.Token.KEYWORD).value = "changed"
    assert list(reference.get_tokens(source)) == again


def test_seeded_unicode_differential():
    rng = random.Random(5616)
    atoms = ["", " ", "  ", "\t", "|", " | ", "#", "...", "\\", "⚙", "中", "Log", "a",
             "\r", "\n", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x1f",
             "\x85", "\xa0", "\u2028", "\u2029", "\u3000", "\u200b", "\x00"]
    for _ in range(5000):
        text = "".join(rng.choices(atoms, k=rng.randrange(48)))
        for simple in (False, True):
            assert raw(ReferenceTokenizer, text, simple) == raw(candidate.Tokenizer, text, simple), repr(text)


def test_reader_contract(tmp_path):
    path = tmp_path / "中文.robot"
    path.write_bytes(b"\xef\xbb\xbf*** Test Cases ***\r\nCase\r\n    Log    hello\n")
    missing = tmp_path / "gone.robot"
    for factory in (lambda: path, lambda: str(path), lambda: missing, lambda: BytesIO(path.read_bytes()),
                    lambda: BytesIO(b"\xff"), lambda: StringIO(CASES[2])):
        for name in ("get_tokens", "get_model"):
            left, right = factory(), factory()
            assert evaluate(reference, name, left, {}) == evaluate(candidate, name, right, {})
            if hasattr(right, "closed"):
                assert not right.closed


@pytest.mark.parametrize("threads", [1, 2, 8])
@pytest.mark.parametrize("simple", [True, False])
def test_batch(threads, simple):
    texts = [CASES[i] for i in (3, 2, 15, 0, 5, 2, 12)]
    actual = candidate.tokenize_many(texts, threads=threads, data_only=simple)
    expected = [list(ReferenceTokenizer().tokenize(t, simple)) for t in texts]
    assert actual == expected
    assert candidate.count_many(texts, threads=threads, data_only=simple) == [
        sum(map(len, rows)) for rows in expected
    ]
    models = candidate.get_models(iter(texts), threads=threads, data_only=simple, curdir="/suite")
    assert [freeze(m) for m in models] == [
        freeze(reference.get_model(t, simple, "/suite")) for t in texts
    ]
    assert models[1] is not models[5]
    assert models[1].sections[0] is not models[5].sections[0]
    assert candidate.get_models([], threads=threads) == []


def test_explicit_language_and_errors():
    for name in ("get_tokens", "get_model"):
        for lang in ("fi", ["fi", "zh-CN"], "not-a-language"):
            text = "*** Testit ***\nEsimerkki\n    Log    Hei\n"
            assert evaluate(reference, name, text, dict(lang=lang)) == evaluate(
                candidate, name, text, dict(lang=lang)
            )
    for func in (candidate.count_many, candidate.tokenize_many, candidate.get_models):
        with pytest.raises(ValueError):
            func(["text"], threads=0)


def test_signatures_and_original_identity():
    assert candidate.Token is reference.Token
    for kind in ("tokens", "model"):
        for prefix in ("get_", "get_init_", "get_resource_"):
            name = prefix + kind
            def signature(module):
                return [(p.name, p.default, p.kind)
                        for p in inspect.signature(getattr(module, name)).parameters.values()]
            assert signature(reference) == signature(candidate)
            assert getattr(reference, name).__module__.startswith("robot.parsing.")


@pytest.mark.parametrize("simple", [False, True])
def test_model_shortcut_and_batch_without_curdir(simple):
    # Exercise direct statement creation including the late template lookup.
    texts = CASES + [
        "*** Test Cases ***\nCase\n    Log    one\n    ...    two\n    # end\n\n",
        "| *** Test Cases *** |\n| Case |\n| | Call | | b |\n",
        "*** Tasks ***\nX\n    Log    a\n    [Template]    K\n    Another    b\n",
        "*** Keywords ***\nK\n    Log    hello\n    Log    world\n",
        "*** Test Cases ***\nA\n    Log    x\n    \t# comment\nB\n    No Operation\n",
    ]
    expected = [freeze(reference.get_model(t, simple)) for t in texts]
    assert expected == [freeze(candidate.get_model(t, simple)) for t in texts]
    assert expected == [freeze(m) for m in candidate.get_models(texts, data_only=simple, threads=4)]


def test_large_chunk_boundary_with_continuation():
    text = ("*** Test Cases ***\nX\n" + "    Log    payload🦀\n" * 1021
            + "    Log    ${x}\n    ...    继续\n# note\n" + "    Log    more\n" * 8000)
    for simple in (False, True):
        assert raw(ReferenceTokenizer, text, simple) == raw(candidate.Tokenizer, text, simple)
    assert evaluate(reference, "get_model", text, {}) == evaluate(candidate, "get_model", text, {})


def test_exception_comparison_preserves_token_prefix():
    text = "*** Test Cases ***\nCase\n    Log    ${broken\n"
    result = evaluate(reference, "get_tokens", text, dict(tokenize_variables=True))
    assert result[:3] == ("exception", "robot.errors", "VariableError")
    assert result[4] and result[4][0][2] == reference.Token.TESTCASE_HEADER
    assert result == evaluate(candidate, "get_tokens", text, dict(tokenize_variables=True))
