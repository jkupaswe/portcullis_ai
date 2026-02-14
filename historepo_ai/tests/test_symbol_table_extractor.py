"""
Unit tests for the Polyglot Symbol Table Extractor.

Tests cover:
- Python import binding extraction (from/import/alias/relative)
- TypeScript import binding extraction (named/default/namespace/alias)
- Source root detection from __init__.py boundaries
- Module-keyed index normalization with ancestor package indexing
- Relative import resolution with source root stripping
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from services.extractors.symbol_table_extractor import (
    SymbolTableExtractor,
    ImportBinding,
)


@pytest.fixture
def extractor():
    return SymbolTableExtractor()


# ── Python: from X import Y ──────────────────────────────────────────

class TestPythonFromImport:
    def test_simple_from_import(self, extractor):
        code = b"from os.path import join"
        bindings = extractor.extract_bindings(code, "python")
        assert "join" in bindings
        b = bindings["join"]
        assert b.module_path == "os.path"
        assert b.original_name == "join"
        assert b.is_namespace is False

    def test_multiple_from_import(self, extractor):
        code = b"from typing import Dict, List, Optional"
        bindings = extractor.extract_bindings(code, "python")
        assert "Dict" in bindings
        assert "List" in bindings
        assert "Optional" in bindings
        for name in ("Dict", "List", "Optional"):
            assert bindings[name].module_path == "typing"

    def test_from_import_with_alias(self, extractor):
        code = b"from collections import OrderedDict as OD"
        bindings = extractor.extract_bindings(code, "python")
        assert "OD" in bindings
        b = bindings["OD"]
        assert b.module_path == "collections"
        assert b.original_name == "OrderedDict"
        assert b.local_name == "OD"


# ── Python: import X / import X as Y ─────────────────────────────────

class TestPythonImportStatement:
    def test_simple_import(self, extractor):
        code = b"import os"
        bindings = extractor.extract_bindings(code, "python")
        assert "os" in bindings
        b = bindings["os"]
        assert b.module_path == "os"
        assert b.is_namespace is True

    def test_dotted_import(self, extractor):
        code = b"import os.path"
        bindings = extractor.extract_bindings(code, "python")
        assert "os" in bindings
        b = bindings["os"]
        assert b.is_namespace is True

    def test_aliased_import(self, extractor):
        code = b"import pandas as pd"
        bindings = extractor.extract_bindings(code, "python")
        assert "pd" in bindings
        b = bindings["pd"]
        assert b.local_name == "pd"
        assert b.module_path == "pandas"
        assert b.original_name == "pandas"
        assert b.is_namespace is True


# ── Python: relative imports ──────────────────────────────────────────

class TestPythonRelativeImport:
    def test_single_dot_import(self, extractor):
        code = b"from . import utils"
        bindings = extractor.extract_bindings(code, "python")
        assert "utils" in bindings
        b = bindings["utils"]
        assert b.module_path == "."

    def test_dotted_relative_import(self, extractor):
        code = b"from .utils import logger"
        bindings = extractor.extract_bindings(code, "python")
        assert "logger" in bindings
        b = bindings["logger"]
        assert b.module_path == ".utils"

    def test_double_dot_relative(self, extractor):
        code = b"from ..models import Schema"
        bindings = extractor.extract_bindings(code, "python")
        assert "Schema" in bindings
        b = bindings["Schema"]
        assert b.module_path == "..models"

    def test_relative_aliased(self, extractor):
        code = b"from .helpers import MyHelper as MH"
        bindings = extractor.extract_bindings(code, "python")
        assert "MH" in bindings
        b = bindings["MH"]
        assert b.module_path == ".helpers"
        assert b.original_name == "MyHelper"


# ── TypeScript: named imports ─────────────────────────────────────────

class TestTypeScriptNamedImport:
    def test_simple_named_import(self, extractor):
        code = b"import { Foo } from './bar'"
        bindings = extractor.extract_bindings(code, "typescript")
        assert "Foo" in bindings
        b = bindings["Foo"]
        assert b.module_path == "./bar"
        assert b.original_name == "Foo"

    def test_aliased_named_import(self, extractor):
        code = b"import { Foo as Bar } from './baz'"
        bindings = extractor.extract_bindings(code, "typescript")
        assert "Bar" in bindings
        b = bindings["Bar"]
        assert b.module_path == "./baz"
        assert b.original_name == "Foo"
        assert b.local_name == "Bar"

    def test_multiple_named_imports(self, extractor):
        code = b"import { A, B, C } from './lib'"
        bindings = extractor.extract_bindings(code, "typescript")
        assert "A" in bindings
        assert "B" in bindings
        assert "C" in bindings
        for name in ("A", "B", "C"):
            assert bindings[name].module_path == "./lib"


# ── TypeScript: default + namespace imports ───────────────────────────

class TestTypeScriptDefaultAndNamespace:
    def test_default_import(self, extractor):
        code = b"import React from 'react'"
        bindings = extractor.extract_bindings(code, "typescript")
        assert "React" in bindings
        b = bindings["React"]
        assert b.module_path == "react"

    def test_namespace_import(self, extractor):
        code = b"import * as vscode from 'vscode'"
        bindings = extractor.extract_bindings(code, "typescript")
        assert "vscode" in bindings
        b = bindings["vscode"]
        assert b.module_path == "vscode"


# ── Source Root Detection ─────────────────────────────────────────────

class TestSourceRootDetection:
    def test_detects_source_roots_from_init_py(self):
        """__init__.py in historepo_ai/src/services/ but NOT in historepo_ai/src/
        means historepo_ai/src is a source root."""
        from services.temporal.dependency_tracker import DependencyTracker

        index = {
            "documents": [
                {"relative_path": "historepo_ai/src/services/__init__.py"},
                {"relative_path": "historepo_ai/src/services/graph/__init__.py"},
                {"relative_path": "historepo_ai/src/services/temporal/__init__.py"},
                {"relative_path": "historepo_ai/src/models/__init__.py"},
                {"relative_path": "historepo_ai/tests/test_graph.py"},
            ]
        }
        roots = DependencyTracker._detect_source_roots(index)
        assert "historepo_ai/src" in roots

    def test_empty_index_returns_fallback(self):
        from services.temporal.dependency_tracker import DependencyTracker
        roots = DependencyTracker._detect_source_roots({"documents": []})
        assert roots == [""]


# ── Relative Import Resolution ────────────────────────────────────────

class TestRelativeImportResolution:
    def test_single_dot(self):
        from services.temporal.dependency_tracker import DependencyTracker
        result = DependencyTracker._resolve_relative_import(
            ".", "historepo_ai/src/services/temporal/tracker.py",
            source_roots=["historepo_ai/src"],
        )
        assert result == "services.temporal"

    def test_single_dot_with_remainder(self):
        from services.temporal.dependency_tracker import DependencyTracker
        result = DependencyTracker._resolve_relative_import(
            ".utils", "historepo_ai/src/services/temporal/tracker.py",
            source_roots=["historepo_ai/src"],
        )
        assert result == "services.temporal.utils"

    def test_double_dot(self):
        from services.temporal.dependency_tracker import DependencyTracker
        result = DependencyTracker._resolve_relative_import(
            "..", "historepo_ai/src/services/temporal/tracker.py",
            source_roots=["historepo_ai/src"],
        )
        assert result == "services"

    def test_no_source_root(self):
        from services.temporal.dependency_tracker import DependencyTracker
        result = DependencyTracker._resolve_relative_import(
            ".utils", "services/temporal/tracker.py",
            source_roots=[""],
        )
        assert result == "services.temporal.utils"


# ── Mixed Imports (comprehensive) ─────────────────────────────────────

class TestMixedImports:
    def test_python_mixed_file(self, extractor):
        code = b"""
import os
import pandas as pd
from typing import Dict, List
from collections import OrderedDict as OD
from .utils import helper
"""
        bindings = extractor.extract_bindings(code, "python")
        assert "os" in bindings
        assert "pd" in bindings
        assert "Dict" in bindings
        assert "List" in bindings
        assert "OD" in bindings
        assert "helper" in bindings

        assert bindings["pd"].module_path == "pandas"
        assert bindings["pd"].is_namespace is True
        assert bindings["OD"].original_name == "OrderedDict"
        assert bindings["helper"].module_path == ".utils"

    def test_typescript_mixed_file(self, extractor):
        code = b"""
import React from 'react';
import { useState, useEffect } from 'react';
import { Foo as Bar } from './foo';
import * as vscode from 'vscode';
"""
        bindings = extractor.extract_bindings(code, "typescript")
        assert "React" in bindings
        assert "useState" in bindings
        assert "useEffect" in bindings
        assert "Bar" in bindings
        assert "vscode" in bindings

        assert bindings["Bar"].original_name == "Foo"
        assert bindings["Bar"].module_path == "./foo"


# ── Edge cases ────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_empty_source(self, extractor):
        bindings = extractor.extract_bindings(b"", "python")
        assert bindings == {}

    def test_no_imports(self, extractor):
        code = b"x = 1\nprint(x)\n"
        bindings = extractor.extract_bindings(code, "python")
        assert bindings == {}

    def test_unsupported_language(self, extractor):
        bindings = extractor.extract_bindings(b"use std::io;", "rust")
        assert bindings == {}
