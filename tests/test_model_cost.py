"""Guard the RF dispatch boundaries used by the flat model builder."""
import pytest

from differential import evaluate, reference
import robotframework_rust_parser as rf
from robot.parsing.parser.blockparsers import KeywordParser, TestCaseParser as CaseParser
from robot.parsing.parser.fileparser import FileParser


def test_parser_tables_follow_rf():
    root = FileParser()
    assert rf._SECTION_MODELS == {k: v.__annotations__["model"] for k, v in root.parsers.items()}
    model = reference.get_model("*** Test Cases ***\nT\n    Call\n*** Keywords ***\nK\n    Log    x\n")
    for parser, section in zip((CaseParser, KeywordParser), model.sections, strict=True):
        active = parser(section.body[0])
        assert active.parsers.keys() == rf._NESTED
        assert active.unhandled_tokens == rf.Token.HEADER_TOKENS | rf._NAMES


def test_context_restored_after_nested_exception(monkeypatch):
    validator = rf._ModelValidator()
    model = reference.get_model("*** Keywords ***\nK\n    TRY\n        Log    x\n    FINALLY\n        Fail\n    END\n")
    child = model.sections[0].body[0].body[0].next.body[0]

    def broken(ctx):
        assert ctx.in_finally and ctx.in_keyword
        raise RuntimeError("during validation")

    monkeypatch.setattr(child, "validate", broken)
    with pytest.raises(RuntimeError, match="during validation"):
        validator.visit(model)
    assert not validator.ctx.blocks


@pytest.mark.parametrize("source", [
    "language: fi\n*** Testit ***\nNimi\n    Log    a\n",
    "*** Tasks ***\nA\n    GROUP    Name\n    IF    $x\nB\n    Log    b\n",
    "intro\n*** Settings ***\nTest Template    K\n*** Test Cases ***\nT\n| | ${x} | Call | y |\n",
    "*** Keywords ***\nK\n    TRY\n        Fail\n    EXCEPT\n        RETURN    x\n*** Variables ***\n${v}    x\n",
    "*** Keywords ***\nK\n    ${x}    ${y}    Call\n    ${x}=\n    IF    $x    Log    a    ELSE    Fail\n",
    "*** Test Cases ***\nT\n    FOR    ${x}    IN    a\n        BREAK\n    END\n    END\n    Log    x\n",
    "| *** Test Cases *** |\n| T |\n| | VAR | ${v} | x |\n| | Log | ${v} | # note |\n",
    "*** Invalid ***\nBad\n*** Comments ***\nhello\n*** Tasks ***\nA\n*** Test Cases ***\nB\n",
])
def test_flat_nested_transition_and_diagnostics(source):
    for name in ("get_model", "get_resource_model", "get_init_model"):
        for simple in (False, True):
            args = dict(data_only=simple)
            assert evaluate(rf, name, source, args) == evaluate(reference, name, source, args)
