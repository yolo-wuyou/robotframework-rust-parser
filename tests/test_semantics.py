"""The native candidate and the final RF stream have different responsibilities."""
from io import StringIO
import random

import pytest
from differential import evaluate, reference
from robot.variables.search import is_assign
import robotframework_rust_parser as parser
from robotframework_rust_parser import Token


def classified(line):
    [row], [first] = parser._scan("    " + line + "\n", False, True)
    assert first, line
    return [t.type for t in row[first:] if t.type not in
            (Token.SEPARATOR, Token.EOL, Token.COMMENT, Token.CONTINUATION)]


def test_native_candidates():
    assert classified("${a}    @{b}=    Foo    v") == [
        Token.ASSIGN, Token.ASSIGN, Token.KEYWORD, Token.ARGUMENT]
    assert classified("&{map}[${key}] =") == [Token.ASSIGN]
    assert classified("VAR    ${x}    a    separator=x    scope=local") == [
        Token.VAR, Token.VARIABLE, Token.ARGUMENT, Token.OPTION, Token.OPTION]
    assert classified("VAR    @{x}    separator=x    scope=local") == [
        Token.VAR, Token.VARIABLE, Token.ARGUMENT, Token.OPTION]
    assert classified("VAR    ${x}    scope=a    scope=b") == [
        Token.VAR, Token.VARIABLE, Token.ARGUMENT, Token.OPTION]
    assert classified("RETURN    ${x}") == [Token.RETURN_STATEMENT, Token.ARGUMENT]
    for line in ("IF    x    A", "${x}=    IF    x    A", "TRY", "FOR    a", "[Tags]    name"):
        assert parser._scan("    " + line, False, True)[1] == [0]


def test_assignment_against_variable_search():
    rng = random.Random(5616)
    samples = [r"${a\}}", r"${a\\}", r"${a}[a\]]", r"&{a}[][${x}]", "${x: int} =",
               "${x}\u00a0=", "@{}", "${{}}", "${x}==", "${a}[0]junk", "${a}[0][",
               "${" + "{" * 5000 + "x" + "}" * 5001]
    for _ in range(10000):
        base = "".join(rng.choices("x{}[]\\$@&🦀中1=", k=rng.randrange(14)))
        suffix = rng.choice(["}", "}=", "} =", "}[0]", "}[a[b]]=", "}", "}[", "", "}=="])
        samples.append(rng.choice(("\u0024{", "@{", "&{", "%{")) + base + suffix)
    for name in samples:
        expected = is_assign(name, allow_assign_mark=True, allow_nested=True, allow_items=True)
        assert (classified(name + "    Log")[0] == Token.ASSIGN) == expected, name


@pytest.mark.parametrize("body", [
    "    ${a}    @{b}    &{c}=    Log    hi\n    ${v}=\n    ${x}    IF    1    A    ELSE    B\n",
    "    ${a}    @{b}=    Log    hello\n    [Template]    Later\n",
    "    ${a}    Call    x\n*** Settings ***\nTest Template    K\n",
    "    ${a}    Call    x\n    ...    y\n    # trailing\n\n    ${x}=    ${y}    Finish\n",
    "    VAR    ${name}    ${CURDIR}    separator=,    scope=SUITE\n    RETURN    ${name}\n",
    "    VAR    ${n}    scope=a    scope=b\n    VAR    scope=X\n    VAR\n    RETURN\n",
    "| | VAR | @{xs} | 1 | separator=x | scope=TEST |\n| | RETURN | @{xs} |\n",
    "    IF    ${ok}\n        ${a}=    Foo\n        RETURN    1\n    END\n    ${a}    Foo\n",
    "    TRY\n        VAR    ${v}    b\n    FINALLY\n        RETURN\n    END\n",
    "    ${x}=    IF    1    A    ELSE IF    2    B    ELSE    C\n    ${x}    IF\n",
    "    ${x}=    RETURN    y\n    ${x}=    VAR    z\n    ${x}    [Setup]    test\n",
    "    VAR    ${x}    separator=x\n    ...    scope=SUITE\n    ${out}    Foo    ${x}\n",
])
@pytest.mark.parametrize("prefix", ["*** Test Cases ***\nT\n", "*** Keywords ***\nK\n",
                                    "*** Settings ***\n", "*** Comments ***\n"])
def test_semantic_context_and_restoration(prefix, body):
    for simple in (False, True):
        for name, option, values in [("get_model", "curdir", [None, "D:/测试"]),
                                      ("get_tokens", "tokenize_variables", [False, True])]:
            for value in values:
                options = {"data_only": simple, option: value}
                expected = evaluate(reference, name, StringIO(prefix + body), options)
                assert expected == evaluate(parser, name, StringIO(prefix + body), options)
