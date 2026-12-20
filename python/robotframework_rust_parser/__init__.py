"""Robot Framework parsing with a Rust front end. No global monkey-patching.

The adapter follows RF lexer.py and parser.py (Apache-2.0).
Copyright 2008-2015 Nokia Networks, 2016- Robot Framework Foundation.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from errno import EISDIR
from io import BufferedReader
from operator import index
import os
from os import close as _close_fd, open as _open_fd, read as _read_fd
from pathlib import Path
from stat import S_ISDIR, S_ISREG

from robot.conf import Languages, LanguagesLike
from robot.errors import DataError
from robot.parsing.lexer.blocklexers import (
    CommentSectionLexer, KeywordLexer, KeywordSectionLexer, SettingSectionLexer,
    TaskSectionLexer, TestCaseLexer, TestCaseSectionLexer, TestOrKeywordLexer,
    VariableSectionLexer,
)
from robot.parsing.lexer.lexer import (
    InitFileContext, Lexer, ResourceFileContext, SuiteFileContext,
)
from robot.parsing.lexer.statementlexers import SettingLexer
from robot.parsing.lexer.tokens import Token
from robot.parsing.model import File, Statement
from robot.parsing.model.blocks import ModelValidator
from robot.parsing.parser.parser import ConfigParser, _statements_to_model, _tokens_to_statements
from robot.utils import FileReader, get_error_message, Source

from . import _native
from ._native import count_many as count_many
from .project import FileChange, ProjectIndex

# Interpreter-local immutable references. Token instances are always fresh.
_factory = _native.Factory(Token)
_PATH_TYPE = type(Path())
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_BINARY", 0)
_BODIES = {
    TestCaseSectionLexer: TestCaseLexer,
    TaskSectionLexer: TestCaseLexer,
    KeywordSectionLexer: KeywordLexer,
}
_ENGLISH = Languages()
_SECTIONS = {
    Token.SETTING_HEADER: ("Settings", SettingSectionLexer),
    Token.VARIABLE_HEADER: ("Variables", VariableSectionLexer),
    Token.TESTCASE_HEADER: ("Test Cases", TestCaseSectionLexer),
    Token.TASK_HEADER: ("Tasks", TaskSectionLexer),
    Token.KEYWORD_HEADER: ("Keywords", KeywordSectionLexer),
    Token.COMMENT_HEADER: ("Comments", CommentSectionLexer),
}
_PREDICTED_TYPES = frozenset((
    Token.ASSIGN, Token.KEYWORD, Token.ARGUMENT, Token.VAR, Token.VARIABLE,
    Token.OPTION, Token.RETURN_STATEMENT,
))

__all__ = [
    "get_tokens", "get_resource_tokens", "get_init_tokens",
    "get_model", "get_resource_model", "get_init_model", "get_models",
    "Token", "Tokenizer", "tokenize_many", "count_many", "iter_models",
    "FileChange", "ProjectIndex",
]


def _language_config(lang):
    if lang is not None:
        # RF owns custom language resolution and caller-supplied Languages objects.
        return lang
    # RF builds the same title-cased English tables on every default parse.
    # Keep all mutable tables, language instances and regex state file-local.
    local = Languages(add_english=False)
    local.languages.append(type(_ENGLISH.languages[0])())
    local.headers = _ENGLISH.headers.copy()
    local.settings = _ENGLISH.settings.copy()
    local.bdd_prefixes = _ENGLISH.bdd_prefixes.copy()
    local.true_strings = _ENGLISH.true_strings.copy()
    local.false_strings = _ENGLISH.false_strings.copy()
    local.deprecations = _ENGLISH.deprecations.copy()
    return local


def _read_path(path):
    """Use a single descriptor for metadata and data on concrete pathlib paths."""
    name = str(path)
    fd = _open_fd(name, _READ_FLAGS)
    try:
        try:
            info = os.fstat(fd)
        except (OSError, ValueError):
            info = None
        if info and S_ISDIR(info.st_mode):
            raise IsADirectoryError(EISDIR, os.strerror(EISDIR), name)
        regular = info is not None and S_ISREG(info.st_mode)
        if regular and 0 < info.st_size <= 65536:
            # Request one extra byte to detect growth. Drain the same handle
            # after any short or oversized read, including a concurrent shrink.
            raw = _read_fd(fd, info.st_size + 1)
            if len(raw) != info.st_size:
                with open(fd, "rb", closefd=False) as stream:
                    raw += stream.read()
        else:
            with open(fd, "rb", closefd=False) as stream:
                raw = stream.read()
    finally:
        _close_fd(fd)
    # Match FileReader._decode, including lone CR and exactly one BOM.
    text = raw.decode("utf-8").removeprefix("\ufeff").replace("\r\n", "\n")
    return text, path if regular else None


def _read_model_source(lexer, source):
    """Return text and, when known, the regular file path used for this read."""
    # Custom Path implementations and caller-owned streams keep RF semantics.
    if type(source) is not _PATH_TYPE and (type(source) is not str or "\n" in source):
        return lexer._read(source), None
    try:
        if type(source) is _PATH_TYPE:
            return _read_path(source)
        with FileReader(source, accept_text=True) as reader:
            text = reader.read()
            if isinstance(reader.file, BufferedReader):
                try:
                    regular = S_ISREG(os.fstat(reader.file.fileno()).st_mode)
                except (OSError, ValueError):
                    # A missing handle must not make a successful RF read fail.
                    regular = False
                if regular:
                    return text, Path(source)
            return text, None
    except Exception:
        raise DataError(get_error_message())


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


class _ModelValidator(ModelValidator):
    """Use RF validation rules and context, specializing only field traversal."""

    def visit_File(self, node):
        for section in node.sections:
            self.visit(section)

    def visit_Block(self, node):
        if node._fields != ("header", "body"):
            # IF, TRY and nested loops have additional branches and end tokens.
            return super().visit_Block(node)
        with self.ctx.block(node):
            node.validate(self.ctx)
            if node.header is not None:
                self.visit(node.header)
            for child in node.body:
                self.visit(child)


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
            if index < 0:
                # Rust only tags rows with one data token. RF's header lexer
                # would assign that token's type and leave other cells intact.
                marker = row[~index]
                name, section = _SECTIONS[marker.type]
                ctx = self.lexer.ctx
                hints[i] = 0
                if isinstance(ctx, SuiteFileContext) and ctx.languages.headers.get(name) == name:
                    sections.append(section(ctx))
                    if model and (self.data_only or row[0].lineno == row[-1].lineno):
                        hints[i] = index
                    continue
                marker.type = None
            elif index:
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
                    # Only simple alphabetic call names can bypass nested
                    # dispatch. In particular, keep normalized ELSE IF with RF.
                    and (not body.lexers or not body.lexers[-1].accepts_more(row)
                         or (first_type == Token.KEYWORD and row[index].value.isalpha()))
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
                # RF chooses a new child here. Retain the RF lexer, context
                # and deferred lexing order, skipping failed constructor probes.
                name = data[0].value
                if sections and name and not name.startswith("*"):
                    section = sections[-1]
                    if type(section) is SettingSectionLexer:
                        child = SettingLexer(section.ctx)
                    elif len(data) == 1 and (factory := _BODIES.get(type(section))):
                        child = factory(section.ctx)
                    else:
                        self.lexer.input(data)
                        continue
                    section.lexers.append(child)
                    child.input(data)
                    continue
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

    def build(self, source, curdir, batch=None, path=None):
        if batch is None:
            text, path = _read_model_source(self, source)
            batch = _scan(text, self.data_only, True)
            del text
        if curdir:
            statements = _tokens_to_statements(self.consume(*batch), curdir)
        else:
            statements = self.consume(*batch, model=True)
        # FileParser normally stats the path again solely to populate File.source.
        model = _statements_to_model(statements, source if path is None else None)
        if path is not None:
            model.source = path
        ConfigParser.parse(model)
        _ModelValidator().visit(model)
        return model


def _tokens(context, source, data_only, tokenize_variables):
    lexer = _Lexer(context, data_only, tokenize_variables)
    return lexer.consume(*_scan(lexer._read(source), data_only, True))


def get_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
               lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified suite tokens with original RF type and position semantics."""
    return _tokens(SuiteFileContext(lang=_language_config(lang)), source, data_only, tokenize_variables)


def get_resource_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
                        lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified resource tokens."""
    return _tokens(ResourceFileContext(lang=_language_config(lang)), source, data_only, tokenize_variables)


def get_init_tokens(source: Source, data_only: bool = False, tokenize_variables: bool = False,
                    lang: LanguagesLike = None) -> Iterator[Token]:
    """Return classified suite initialization tokens."""
    return _tokens(InitFileContext(lang=_language_config(lang)), source, data_only, tokenize_variables)


def get_model(source: Source, data_only: bool = False, curdir: str | None = None,
              lang: LanguagesLike = None) -> File:
    """Build and validate an RF suite model."""
    return _Lexer(SuiteFileContext(lang=_language_config(lang)), data_only).build(source, curdir)


def get_resource_model(source: Source, data_only: bool = False, curdir: str | None = None,
                       lang: LanguagesLike = None) -> File:
    """Build and validate an RF resource model."""
    return _Lexer(ResourceFileContext(lang=_language_config(lang)), data_only).build(source, curdir)


def get_init_model(source: Source, data_only: bool = False, curdir: str | None = None,
                   lang: LanguagesLike = None) -> File:
    """Build and validate an RF initialization model."""
    return _Lexer(InitFileContext(lang=_language_config(lang)), data_only).build(source, curdir)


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
    texts, paths = [], []
    for source in items:
        text, path = _read_model_source(reader, source)
        texts.append(text)
        paths.append(path)
    try:
        batches = _factory.scan_many(texts, data_only, True, threads)
    except UnicodeEncodeError:
        batches = [_scan(text, data_only, True) for text in texts]
    models = []
    for source, batch, path in zip(items, batches, paths, strict=True):
        lexer = _Lexer(SuiteFileContext(lang=_language_config(lang)), data_only)
        models.append(lexer.build(source, curdir, batch, path))
    return models


def iter_models(sources: Iterable[Source], *, data_only: bool = False,
                curdir: str | None = None, lang: LanguagesLike = None,
                threads: int = 1, batch_size: int = 32) -> Iterator[File]:
    """Yield validated suites in order. One thread reads exactly one input at a time.

    Parallel scanning reads up to batch_size sources before yielding. A read
    failure aborts that window. Closing the generator discards pending tokens
    and releases its private pool. No caller-owned streams are closed.
    """
    threads, batch_size = index(threads), index(batch_size)
    if threads < 1 or batch_size < 1:
        raise ValueError("threads and batch_size must be positive")
    if threads == 1 or batch_size == 1:
        for source in sources:
            yield get_model(source, data_only, curdir, lang)
        return
    reader = Lexer(SuiteFileContext())
    inputs = iter(sources)
    pool = None
    while True:
        items, texts = [], []
        for _ in range(batch_size):
            try:
                source = next(inputs)
            except StopIteration:
                break
            # A generator can close a stream when asked for the next item.
            text, path = _read_model_source(reader, source)
            items.append((source, path))
            texts.append(text)
            del source, text
        if not items:
            return
        if pool is None and len(items) > 1:
            pool = _native.WindowPool(min(threads, len(items)))
        try:
            batches = _factory.scan_many(texts, data_only, True, min(threads, len(items)), pool)
        except UnicodeEncodeError:
            batches = [_scan(text, data_only, True) for text in texts]
        del texts
        # Release each window's staging lists as the consumer advances.
        final = len(items) < batch_size
        items.reverse()
        batches.reverse()
        while items:
            source, path = items.pop()
            lexer = _Lexer(SuiteFileContext(lang=_language_config(lang)), data_only)
            yield lexer.build(source, curdir, batches.pop(), path)
            del lexer, source
        if final:
            return
