"""Python-only control. Avoid probing every lexer for ordinary calls.

Derived from Robot Framework parsing/lexer/lexer.py (Apache-2.0).
Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
"""
from functools import partial

from robot.parsing.lexer.blocklexers import TestOrKeywordLexer
from robot.parsing.lexer.lexer import (
    Lexer, SuiteFileContext, ResourceFileContext, InitFileContext, Tokenizer,
)
from robot.parsing.lexer.statementlexers import KeywordCallLexer
from robot.parsing.parser.parser import _get_model

SPECIAL = frozenset("FOR IF TRY WHILE GROUP VAR RETURN END ELSE EXCEPT FINALLY BREAK CONTINUE".split())


class DirectLexer(Lexer):
    def input(self, source):
        sections = self.lexer.lexers
        for row in Tokenizer().tokenize(self._read(source), self.data_only):
            self.statements.append(row)
            data = [t for t in row if t.type is None]
            if not data:
                continue
            if (len(data) > 1 and not data[0].value and sections and sections[-1].lexers
                    and isinstance(body := sections[-1].lexers[-1], TestOrKeywordLexer)):
                word = data[1].value
                if (word and word[0] not in "[$@&" and word not in SPECIAL and word != "ELSE IF"
                        and (not body.lexers or not body.lexers[-1].accepts_more(data))):
                    call = KeywordCallLexer(body.ctx)
                    call.input(data[1:])
                    body.lexers.append(call)
                    continue
            self.lexer.input(data)


def tokens(ctx, source, data_only=False, tokenize_variables=False, lang=None):
    lexer = DirectLexer(ctx(lang=lang), data_only, tokenize_variables)
    lexer.input(source)
    return lexer.get_tokens()


def model(ctx, source, data_only=False, curdir=None, lang=None):
    return _get_model(partial(tokens, ctx), source, data_only, curdir, lang)


get_model = partial(model, SuiteFileContext)
get_resource_model = partial(model, ResourceFileContext)
get_init_model = partial(model, InitFileContext)
