"""Canonical native section candidates, RF fallback and AST traversal equivalence."""
from io import StringIO

import pytest
from differential import evaluate, freeze, reference, raw, ReferenceTokenizer
import robotframework_rust_parser as parser
from robot.conf import Languages
from robot.parsing.model.blocks import ModelValidator
from robot.parsing.lexer.tokens import Token


@pytest.mark.parametrize("name,kind", [
    ("Settings", Token.SETTING_HEADER), ("Variables", Token.VARIABLE_HEADER),
    ("Test Cases", Token.TESTCASE_HEADER), ("Tasks", Token.TASK_HEADER),
    ("Keywords", Token.KEYWORD_HEADER), ("Comments", Token.COMMENT_HEADER),
])
@pytest.mark.parametrize("pipe", [False, True])
def test_native_header_hint_and_all_contexts(name, kind, pipe):
    marker = "*** " + name + " ***"
    header = "| " + marker + " | # note |" if pipe else marker + "    # note"
    text = header + "\r\n# trailing comment\n\nNext\n    Foo    中文\n"
    for simple in (False, True):
        rows, hints = parser._scan(text, simple, True)
        assert hints[0] < 0
        assert rows[0][~hints[0]].type == kind
        assert raw(ReferenceTokenizer, text, simple) == raw(parser.Tokenizer, text, simple)
        for prefix in ("get_", "get_init_", "get_resource_"):
            for suffix in ("model", "tokens"):
                getter = prefix + suffix
                opts = dict(data_only=simple)
                assert evaluate(reference, getter, StringIO(text), opts) == evaluate(
                    parser, getter, StringIO(text), opts
                )


@pytest.mark.parametrize("header", [
    "*** Test Cases ***    extra",
    "    *** Keywords ***",
    "*** Test Case ***",
    "*** TEST CASES ***",
    "*** Testit ***",
    "***  Tasks  ***",
    "*** Tasks ***\n    ...    extra",
    "*** Invalid ***",
])
def test_noncanonical_markers(header):
    text = header + "\nExample\n    Log    x\n"
    assert parser._scan(text, False, True)[1][0] >= 0
    for simple in (False, True):
        for name in ("get_model", "get_tokens"):
            opts = dict(data_only=simple, lang="fi")
            assert evaluate(reference, name, text, opts) == evaluate(parser, name, text, opts)


def test_remapped_header_and_late_template():
    def languages():
        lang = Languages()
        lang.headers["Test Cases"] = "Keywords"
        return lang

    text = "*** Test Cases ***\nK\n    RETURN    hello\n"
    for name in ("get_tokens", "get_model"):
        assert evaluate(reference, name, text, {"lang": languages()}) == evaluate(
            parser, name, text, {"lang": languages()}
        )
    late = "*** Test Cases ***\nT\n    ${a}    Foo\n*** Settings ***\nTest Template    K\n"
    assert freeze(parser.get_model(late)) == freeze(reference.get_model(late))


def trace(validator, model):
    seen = []

    class RecordingValidator(validator):
        def visit(self, node):
            seen.append((type(node), tuple(type(n) for n in self.ctx.blocks)))
            super().visit(node)

    RecordingValidator().visit(model)
    return seen, freeze(model)


@pytest.mark.parametrize("body", [
    "*** Test Cases ***\nOne\n    Log    x\nEmpty\n*** Tasks ***\nOther\n",
    "*** Keywords ***\nK\n    IF    $a\n        Log    x\n    ELSE IF    $b\n        A\n    ELSE\n        B\n    END\n",
    "*** Keywords ***\nK\n    TRY\n        A\n    EXCEPT    AS    ${x}\n        B\n    FINALLY\n        RETURN\n    END\n",
    "*** Keywords ***\nK\n    FOR    ${x}    IN    a\n        WHILE    $cond\n            BREAK\n    END\n",
    "Language: fi\n*** Testit ***\nT\n    IF    $a    Call    x    ELSE    Fail\n",
    "*** Comments ***\n# c\n*** Variables ***\n${a}    value\n*** Settings ***\nLibrary    demo\n",
    "intro\n*** Invalid ***\nbroken\n*** Test Cases ***\nX    Foo\n    END\n",
])
def test_validator_visits_every_node_in_rf_order(body):
    model = reference.get_model(body)
    assert trace(parser._ModelValidator, reference.get_model(body)) == trace(
        ModelValidator, reference.get_model(body)
    )
    assert freeze(parser.get_model(body)) == freeze(model)
