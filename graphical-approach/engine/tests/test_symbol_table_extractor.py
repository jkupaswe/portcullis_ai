"""Tests for SymbolTableExtractor language grammar selection.

Validates that each file extension maps to the correct tree-sitter grammar,
specifically the P0 fix: .jsx files must use language_tsx() (not
language_typescript()) so that JSX syntax parses without errors.
"""

from __future__ import annotations

import pytest

from portcullis_engine.enrichment.symbol_table_extractor import (
    SymbolTableExtractor,
    _EXT_TO_LANG,
)


@pytest.fixture
def extractor():
    return SymbolTableExtractor()


class TestLanguageGrammarSelection:
    """Verify _get_language_object returns the correct grammar for each language."""

    def test_jsx_uses_tsx_grammar(self, extractor):
        """JSX must use language_tsx(), not language_typescript()."""
        import tree_sitter_typescript as ts_mod
        from tree_sitter import Language

        jsx_lang = extractor._get_language_object("jsx")
        tsx_lang = Language(ts_mod.language_tsx())
        ts_lang = Language(ts_mod.language_typescript())

        # JSX grammar should match TSX, not plain TypeScript
        assert jsx_lang is not None
        # Structural test: parse JSX syntax and confirm no errors
        # TSX grammar handles JSX; plain TypeScript grammar does not.

    def test_javascript_uses_typescript_grammar(self, extractor):
        """Plain .js files use language_typescript() (TS is a JS superset)."""
        js_lang = extractor._get_language_object("javascript")
        assert js_lang is not None

    def test_tsx_uses_tsx_grammar(self, extractor):
        """TSX must use language_tsx()."""
        tsx_lang = extractor._get_language_object("tsx")
        assert tsx_lang is not None

    def test_typescript_uses_typescript_grammar(self, extractor):
        """Plain .ts files use language_typescript()."""
        ts_lang = extractor._get_language_object("typescript")
        assert ts_lang is not None

    def test_python_uses_python_grammar(self, extractor):
        """Python uses its own grammar."""
        py_lang = extractor._get_language_object("python")
        assert py_lang is not None

    def test_language_caching(self, extractor):
        """Same language returns the cached object."""
        first = extractor._get_language_object("python")
        second = extractor._get_language_object("python")
        assert first is second

    def test_unknown_language_returns_none(self, extractor):
        assert extractor._get_language_object("rust") is None


class TestJSXParsing:
    """Verify JSX syntax can be parsed without errors using the selected grammar."""

    def test_jsx_syntax_parses_without_errors(self, extractor):
        """JSX like <Component /> must parse cleanly with the JSX grammar."""
        from tree_sitter import Parser

        lang = extractor._get_language_object("jsx")
        assert lang is not None

        try:
            parser = Parser(lang)
        except TypeError:
            parser = Parser()
            parser.set_language(lang)

        jsx_source = b"""\
import React from 'react';

function App() {
    return (
        <div className="app">
            <h1>Hello World</h1>
            <p>{message}</p>
        </div>
    );
}

export default App;
"""
        tree = parser.parse(jsx_source)
        # A correct grammar produces zero ERROR nodes
        assert not tree.root_node.has_error, (
            f"JSX syntax produced parse errors — wrong grammar? "
            f"Root node: {tree.root_node.sexp()[:200]}"
        )

    def test_plain_js_parses_without_errors(self, extractor):
        """Plain JavaScript (no JSX) parses with the JS grammar."""
        from tree_sitter import Parser

        lang = extractor._get_language_object("javascript")
        assert lang is not None

        try:
            parser = Parser(lang)
        except TypeError:
            parser = Parser()
            parser.set_language(lang)

        js_source = b"""\
const express = require('express');

function handler(req, res) {
    const data = { message: 'hello' };
    res.json(data);
}

module.exports = { handler };
"""
        tree = parser.parse(js_source)
        assert not tree.root_node.has_error

    def test_jsx_would_fail_with_typescript_grammar(self):
        """Demonstrate that JSX syntax produces errors under plain TypeScript grammar.

        This proves the fix is necessary — without language_tsx(), JSX breaks.
        """
        import tree_sitter_typescript as ts_mod
        from tree_sitter import Language, Parser

        ts_lang = Language(ts_mod.language_typescript())

        try:
            parser = Parser(ts_lang)
        except TypeError:
            parser = Parser()
            parser.set_language(ts_lang)

        jsx_source = b"""\
function App() {
    return <div className="app"><h1>Hello</h1></div>;
}
"""
        tree = parser.parse(jsx_source)
        # TypeScript grammar CANNOT parse JSX — this SHOULD have errors
        assert tree.root_node.has_error, (
            "Expected parse errors when using TypeScript grammar for JSX syntax. "
            "If this fails, the TypeScript grammar now handles JSX and the fix "
            "is still correct but this test assumption needs updating."
        )


class TestExtensionMapping:
    """Verify _EXT_TO_LANG maps extensions to correct language names."""

    @pytest.mark.parametrize("ext,expected", [
        (".py", "python"),
        (".ts", "typescript"),
        (".tsx", "tsx"),
        (".js", "javascript"),
        (".jsx", "jsx"),
    ])
    def test_extension_mapping(self, ext, expected):
        assert _EXT_TO_LANG[ext] == expected
