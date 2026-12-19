"""Robot Framework parsing with a Rust front end. No global monkey-patching.

The adapter follows RF lexer.py and parser.py (Apache-2.0).
Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator

from robot.conf import LanguagesLike
from robot.parsing.lexer.blocklexers import TestCaseLexer, TestOrKeywordLexer
from robot.parsing.lexer.lexer import (
    InitFileContext, Lexer, ResourceFileContext, SuiteFileContext,
)
from robot.parsing.lexer.tokens import Token
from robot.parsing.model import File
from robot.parsing.parser.parser import _get_model
from robot.utils import Source

from . import _native
from ._native import count_many as count_many

__all__ = [
    "get_tokens", "get_resource_tokens", "get_init_tokens",
    "get_model", "get_resource_model", "get_init_model", "get_models",
    "Token", "Tokenizer", "tokenize_many", "count_many",
]


def _scan(data: str, data_only: bool, predict: bool):
    try:
        return _native.scan(data, data_only, predict)
    except UnicodeEncodeError:
        # Python streams can contain lone surrogates, which Rust str cannot represent.
        from robot.parsing.lexer.tokenizer import Tokenizer as PythonTokenizer
        rows = list(PythonTokenizer().tokenize(data, data_only))
        return rows, [0] * len(rows)


class Tokenizer:
    """Split raw Unicode into logical statements of unclassified RF tokens."""

    def tokenize(self, data: str, data_only: bool = False) -> Iterator[list[Token]]:
        """Yield one list per logical statement, including the empty-input group."""
        rows, _ = _scan(data, data_only, False)
        yield from rows


class _Lexer(Lexer):
    def consume(self, rows, hints):
        self.statements = rows
        sections = self.lexer.lexers
        templates = {}
        for row, index in zip(rows, hints, strict=True):
            if index:
                children = sections[-1].lexers if sections else ()
                body = children[-1] if children else None
                if isinstance(body, TestOrKeywordLexer) and (
                    not body.lexers or not body.lexers[-1].accepts_more(row)
                ):
                    if isinstance(body, TestCaseLexer):
                        templates.setdefault(body.ctx, []).append(row[index])
                    continue
                # The syntax is call-like, but context may be a setting, a
                # comment section or a nested block owned by the RF lexer.
                for t in row[index:]:
                    if t.type in (Token.KEYWORD, Token.ARGUMENT):
                        t.type = None
            data = row[:] if self.data_only else [t for t in row if t.type is None]
            if data:
                self.lexer.input(data)
        # RF lexes settings first, even if written later. Its public stream is lazy.
        stream = super().get_tokens()
        for context, keywords in templates.items():
            if context.template_set:
                for keyword in keywords:
                    keyword.type = Token.ARGUMENT
        return stream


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
    return _get_model(get_tokens, source, data_only, curdir, lang)


def get_resource_model(source: Source, data_only: bool = False, curdir: str | None = None,
                       lang: LanguagesLike = None) -> File:
    """Build and validate an RF resource model."""
    return _get_model(get_resource_tokens, source, data_only, curdir, lang)


def get_init_model(source: Source, data_only: bool = False, curdir: str | None = None,
                   lang: LanguagesLike = None) -> File:
    """Build and validate an RF initialization model."""
    return _get_model(get_init_tokens, source, data_only, curdir, lang)


def tokenize_many(texts: Iterable[str], *, data_only: bool = False,
                  threads: int = 1) -> list[list[list[Token]]]:
    """Split raw strings in input order. Only the native scanning step runs in parallel."""
    inputs = list(texts)
    try:
        return [rows for rows, _ in _native.scan_many(inputs, data_only, False, threads)]
    except UnicodeEncodeError:
        return [_scan(text, data_only, False)[0] for text in inputs]


def get_models(sources: Iterable[Source], *, data_only: bool = False, curdir: str | None = None,
               lang: LanguagesLike = None, threads: int = 1) -> list[File]:
    """Parse a batch of suite sources. Read serially, scan in parallel, build in order."""
    items = list(sources)
    reader = Lexer(SuiteFileContext())
    texts = [reader._read(source) for source in items]
    try:
        batches = _native.scan_many(texts, data_only, True, threads)
    except UnicodeEncodeError:
        batches = [_scan(text, data_only, True) for text in texts]
    models = []
    for source, batch in zip(items, batches, strict=True):
        lexer = _Lexer(SuiteFileContext(lang=lang), data_only)
        def tokens(source, data_only, lang, *, current=lexer, prepared=batch):
            return current.consume(*prepared)
        models.append(_get_model(tokens, source, data_only, curdir, lang))
    return models
