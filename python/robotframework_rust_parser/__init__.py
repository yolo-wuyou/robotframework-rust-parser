"""Robot Framework parsing with a Rust front end. No global monkey-patching.

The adapter follows RF lexer.py and parser.py (Apache-2.0).
Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator

from robot.conf import LanguagesLike
from robot.parsing.lexer.blocklexers import KeywordLexer, TestCaseLexer, TestOrKeywordLexer
from robot.parsing.lexer.lexer import (
    InitFileContext, Lexer, ResourceFileContext, SuiteFileContext,
)
from robot.parsing.lexer.tokens import Token
from robot.parsing.model import File, Statement
from robot.parsing.parser.parser import ConfigParser, _statements_to_model, _tokens_to_statements
from robot.utils import Source

from . import _native
from ._native import count_many as count_many

# Interpreter-local immutable references. Token instances are always fresh.
_factory = _native.Factory(Token)
_PREDICTED_TYPES = frozenset((
    Token.ASSIGN, Token.KEYWORD, Token.ARGUMENT, Token.VAR, Token.VARIABLE,
    Token.OPTION, Token.RETURN_STATEMENT,
))

__all__ = [
    "get_tokens", "get_resource_tokens", "get_init_tokens",
    "get_model", "get_resource_model", "get_init_model", "get_models",
    "Token", "Tokenizer", "tokenize_many", "count_many",
]


def _scan(data: str, data_only: bool, predict: bool):
    try:
        return _factory.scan(data, data_only, predict)
    except UnicodeEncodeError:
        # Python streams can contain lone surrogates, which Rust str cannot represent.
        from robot.parsing.lexer.tokenizer import Tokenizer as PythonTokenizer
        rows = list(PythonTokenizer().tokenize(data, data_only))
        return rows, [0] * len(rows)


class Tokenizer:
    """Split raw Unicode into logical statements of unclassified RF tokens."""

    def tokenize(self, data: str, data_only: bool = False) -> Iterator[list[Token]]:
        """Yield one list per logical statement, including the empty-input group."""
        try:
            rows, cursor = _factory.raw_chunk(data, data_only, 0, 1)
        except UnicodeEncodeError:
            from robot.parsing.lexer.tokenizer import Tokenizer as PythonTokenizer
            yield from PythonTokenizer().tokenize(data, data_only)
            return
        while True:
            yield from rows
            if cursor is None:
                return
            # Drop our references before the next conversion. A caller that
            # keeps an earlier list still owns independent RF tokens.
            del rows
            rows, cursor = _factory.raw_chunk(data, data_only, *cursor)


class _Lexer(Lexer):
    def _split_trailing_commented_and_empty_lines(self, row):
        if not row or row[0].lineno == row[-1].lineno:
            return (row,)
        return super()._split_trailing_commented_and_empty_lines(row)

    def consume(self, rows, hints, *, model=False):
        self.statements = rows
        sections = self.lexer.lexers
        templates = {}
        for i, (row, index) in enumerate(zip(rows, hints, strict=True)):
            if index:
                hints[i] = 0
                # A native candidate has a single unmaterialized indentation
                # cell, optionally preceded by a pipe separator.
                pos = 0 if type(row[0]) is int else 1
                children = sections[-1].lexers if sections else ()
                body = children[-1] if children else None
                first_type = row[index].type
                if (
                    isinstance(body, TestOrKeywordLexer)
                    and (first_type != Token.RETURN_STATEMENT or isinstance(body, KeywordLexer))
                    and (not body.lexers or not body.lexers[-1].accepts_more(row))
                ):
                    row.pop(pos)
                    if model and (self.data_only or row[0].lineno == row[-1].lineno):
                        # Statement stores tuple(tokens). Release the staging
                        # list here and allow RF to retain the exact tuple.
                        rows[i] = tuple(row)
                        hints[i] = index
                    if isinstance(body, TestCaseLexer) and first_type != Token.VAR:
                        templates.setdefault(body.ctx, []).append(rows[i])
                    continue
                # The syntax is call-like, but context may be a setting, a
                # comment section or a nested block owned by the RF lexer.
                row[pos] = Token(None, "", row[index].lineno, row[pos])
                for t in row[index:]:
                    if t.type in _PREDICTED_TYPES:
                        t.type = None
            data = row[:] if self.data_only else [t for t in row if t.type is None]
            if data:
                self.lexer.input(data)
        # RF lexes settings first, even if written later. Its public stream is lazy.
        if model:
            self.lexer.lex()
            stream = self._statements(hints)
        else:
            stream = super().get_tokens()
        for context, calls in templates.items():
            if context.template_set:
                for call in calls:
                    for token in call:
                        if token.type in (Token.KEYWORD, Token.ASSIGN):
                            token.type = Token.ARGUMENT
        return stream

    def _statements(self, hints):
        ignored = {None, Token.COMMENT} if self.data_only else {None}
        inline_if = Token.INLINE_IF
        for row, direct in zip(self.statements, hints, strict=True):
            if direct:
                yield Statement.from_tokens(row)
            else:
                groups = (row,) if self.data_only else self._split_trailing_commented_and_empty_lines(row)
                for group in groups:
                    # A single RF statement already has a known boundary.
                    # Preserve the upstream path for virtual ENDs, inline test
                    # bodies and any other statements requiring embedded EOS.
                    visible = []
                    for token in group:
                        if token.type in ignored:
                            continue
                        if token._add_eos_before or token._add_eos_after or token.type == inline_if:
                            yield from _tokens_to_statements(self._get_tokens((group,)), None)
                            break
                        visible.append(token)
                    else:
                        if visible:
                            yield Statement.from_tokens(visible)

    def build(self, source, curdir, batch=None):
        if batch is None:
            batch = _scan(self._read(source), self.data_only, True)
        if curdir:
            statements = _tokens_to_statements(self.consume(*batch), curdir)
        else:
            statements = self.consume(*batch, model=True)
        model = _statements_to_model(statements, source)
        ConfigParser.parse(model)
        model.validate_model()
        return model


def _tokens(context, source, data_only, tokenize_variables):
    lexer = _Lexer(context, data_only, tokenize_variables)
    return lexer.consume(*_scan(lexer._read(source), data_only, True))


def get_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
               lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified suite tokens with original RF type and position semantics."""
    return _tokens(SuiteFileContext(lang=lang), source, data_only, tokenize_variables)


def get_resource_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
                        lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified resource tokens."""
    return _tokens(ResourceFileContext(lang=lang), source, data_only, tokenize_variables)


def get_init_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
                    lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified suite initialization tokens."""
    return _tokens(InitFileContext(lang=lang), source, data_only, tokenize_variables)


def get_model(source: Source, data_only: bool = False, curdir: str | None = None,
              lang: LanguagesLike = None) -> File:
    """Build and validate an RF suite model."""
    return _Lexer(SuiteFileContext(lang=lang), data_only).build(source, curdir)


def get_resource_model(source: Source, data_only: bool = False, curdir: str | None = None,
                       lang: LanguagesLike = None) -> File:
    """Build and validate an RF resource model."""
    return _Lexer(ResourceFileContext(lang=lang), data_only).build(source, curdir)


def get_init_model(source: Source, data_only: bool = False, curdir: str | None = None,
                   lang: LanguagesLike = None) -> File:
    """Build and validate an RF initialization model."""
    return _Lexer(InitFileContext(lang=lang), data_only).build(source, curdir)


def tokenize_many(texts: Iterable[str], *, data_only: bool = False,
                  threads: int = 1) -> list[list[list[Token]]]:
    """Split raw strings in input order. Only the native scanning step runs in parallel."""
    inputs = list(texts)
    try:
        return [rows for rows, _ in _factory.scan_many(inputs, data_only, False, threads)]
    except UnicodeEncodeError:
        return [_scan(text, data_only, False)[0] for text in inputs]


def get_models(sources: Iterable[Source], *, data_only: bool = False, curdir: str | None = None,
               lang: LanguagesLike = None, threads: int = 1) -> list[File]:
    """Parse a batch of suite sources. Read serially, scan in parallel, build in order."""
    items = list(sources)
    reader = Lexer(SuiteFileContext())
    texts = [reader._read(source) for source in items]
    try:
        batches = _factory.scan_many(texts, data_only, True, threads)
    except UnicodeEncodeError:
        batches = [_scan(text, data_only, True) for text in texts]
    models = []
    for source, batch in zip(items, batches, strict=True):
        lexer = _Lexer(SuiteFileContext(lang=lang), data_only)
        models.append(lexer.build(source, curdir, batch))
    return models
