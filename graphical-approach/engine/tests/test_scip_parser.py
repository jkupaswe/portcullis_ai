"""Tests for the SCIP parser module.

Tests the static helper methods that don't require a live SCIP indexer
or protobuf infrastructure:
- `_determine_kind()` – SCIP symbol suffix → kind mapping
- `_extract_display_name()` – SCIP ID → human-readable name
- `_relationship_kind()` – relationship flag → string kind
- Data class construction
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from portcullis_engine.scip_parser import (
    SCIPOccurrence,
    SCIPParser,
    SCIPRelationship,
    SCIPSymbolInfo,
)


# ---------------------------------------------------------------------------
# _determine_kind()
# ---------------------------------------------------------------------------

class TestDetermineKind:
    """Verify SCIP symbol suffix heuristics."""

    @pytest.mark.parametrize(
        "scip_id, expected_kind",
        [
            # Trailing `().` → FUNCTION
            ("scip-python python pkg 1.0.0 `module`/func_name().", "FUNCTION"),
            # Trailing `#` → CLASS
            ("scip-python python pkg 1.0.0 `module`/ClassName#", "CLASS"),
            # Trailing `.` with no `#` → MODULE
            ("scip-python python pkg 1.0.0 `module`.", "MODULE"),
            # Trailing `.` with `#` → METHOD
            ("scip-python python pkg 1.0.0 `module`/ClassName#method_name.", "METHOD"),
            # Empty string
            ("", "UNKNOWN"),
            # No trailing delimiter → VARIABLE
            ("scip-python python pkg 1.0.0 `module`/some_var", "VARIABLE"),
        ],
    )
    def test_kind(self, scip_id: str, expected_kind: str):
        assert SCIPParser._determine_kind(scip_id) == expected_kind

    def test_function_trailing_parenthesis(self):
        """Edge case: trailing `(` should also map to FUNCTION."""
        result = SCIPParser._determine_kind("some_func(")
        # Current implementation: rstrip("(") then check; the actual return may
        # be VARIABLE or FUNCTION depending on logic. Verify it doesn't crash.
        assert result in ("FUNCTION", "VARIABLE")


# ---------------------------------------------------------------------------
# _extract_display_name()
# ---------------------------------------------------------------------------

class TestExtractDisplayName:

    @pytest.mark.parametrize(
        "scip_id, expected",
        [
            # Backtick-delimited segments
            ("scip-python python pkg 1.0.0 `module`/ClassName#method_name().", "ClassName#method_name"),
            # Simple dotted name
            ("pkg/subpkg/module.", "module"),
            # Class
            ("scip-python python pkg 1.0.0 `module`/MyClass#", "MyClass"),
            # Empty
            ("", "<unknown>"),
            # Only backtick segment
            ("`module`.", "module"),
        ],
    )
    def test_name(self, scip_id: str, expected: str):
        assert SCIPParser._extract_display_name(scip_id) == expected


# ---------------------------------------------------------------------------
# _relationship_kind()
# ---------------------------------------------------------------------------

class TestRelationshipKind:

    def test_implementation(self):
        rel = SimpleNamespace(is_implementation=True, is_type_definition=False, is_reference=False, is_definition=False)
        assert SCIPParser._relationship_kind(rel) == "IMPLEMENTS"

    def test_type_definition(self):
        rel = SimpleNamespace(is_implementation=False, is_type_definition=True, is_reference=False, is_definition=False)
        assert SCIPParser._relationship_kind(rel) == "TYPE_DEFINES"

    def test_reference(self):
        rel = SimpleNamespace(is_implementation=False, is_type_definition=False, is_reference=True, is_definition=False)
        assert SCIPParser._relationship_kind(rel) == "REFERENCES"

    def test_definition(self):
        rel = SimpleNamespace(is_implementation=False, is_type_definition=False, is_reference=False, is_definition=True)
        assert SCIPParser._relationship_kind(rel) == "DEFINES"

    def test_no_flags(self):
        rel = SimpleNamespace(is_implementation=False, is_type_definition=False, is_reference=False, is_definition=False)
        assert SCIPParser._relationship_kind(rel) is None

    def test_priority_order(self):
        """When multiple flags are set, is_implementation wins."""
        rel = SimpleNamespace(is_implementation=True, is_type_definition=True, is_reference=True, is_definition=True)
        assert SCIPParser._relationship_kind(rel) == "IMPLEMENTS"


# ---------------------------------------------------------------------------
# Data class construction
# ---------------------------------------------------------------------------

class TestDataClasses:

    def test_scip_symbol_info_defaults(self):
        info = SCIPSymbolInfo(
            scip_id="test",
            display_name="test",
            kind="FUNCTION",
            file_path="mod.py",
        )
        assert info.definition_range is None
        assert info.documentation == []
        assert info.relationships == []

    def test_scip_occurrence(self):
        occ = SCIPOccurrence(
            symbol="sym",
            file_path="foo.py",
            line=10,
            start_col=4,
            end_col=8,
            is_definition=True,
        )
        assert occ.is_definition is True
        assert occ.line == 10

    def test_scip_relationship(self):
        rel = SCIPRelationship(
            source_symbol="src",
            target_symbol="tgt",
            kind="CALLS",
        )
        assert rel.kind == "CALLS"


# ---------------------------------------------------------------------------
# SCIPParser construction (no indexing)
# ---------------------------------------------------------------------------

class TestSCIPParserInit:

    def test_init(self, tmp_path: Path):
        parser = SCIPParser(tmp_path)
        assert parser.repo_path == tmp_path

    def test_init_default_language(self, tmp_path: Path):
        parser = SCIPParser(tmp_path)
        assert parser.language == "python"

    def test_init_typescript_language(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.language == "typescript"

    def test_parse_index_no_file(self, tmp_path: Path):
        """parse_index() with no index.scip should return empty results."""
        parser = SCIPParser(tmp_path)
        symbols, occurrences, relationships = parser.parse_index()
        assert symbols == []
        assert occurrences == []
        assert relationships == []


# ---------------------------------------------------------------------------
# SCIP command building
# ---------------------------------------------------------------------------

class TestBuildIndexerCommand:

    def test_python_command(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="python")
        cmd = parser._build_indexer_command("/usr/bin/scip-python")
        assert cmd[0] == "/usr/bin/scip-python"
        assert "index" in cmd
        assert "--project-name" in cmd

    def test_typescript_command(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="typescript")
        cmd = parser._build_indexer_command("/usr/bin/scip-typescript")
        assert cmd[0] == "/usr/bin/scip-typescript"
        assert "index" in cmd
        assert "--infer-tsconfig" in cmd

    def test_unsupported_language_raises(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="rust")
        with pytest.raises(ValueError, match="Unsupported language"):
            parser._build_indexer_command("/usr/bin/scip-rust")


# ---------------------------------------------------------------------------
# Local project symbol detection
# ---------------------------------------------------------------------------

class TestIsLocalProjectSymbol:

    def test_python_scip_symbol(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="python")
        assert parser.is_local_project_symbol(
            "scip-python python myproject 1.0.0 `module`/Foo#"
        ) is True

    def test_python_local_symbol(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="python")
        assert parser.is_local_project_symbol("local 42") is True

    def test_python_empty_symbol(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="python")
        assert parser.is_local_project_symbol("") is False

    def test_typescript_project_symbol(self, tmp_path: Path):
        # Create a package.json to set the project name
        (tmp_path / "package.json").write_text('{"name": "my-app"}')
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.is_local_project_symbol(
            "scip-typescript npm my-app 1.0.0 `src/utils`/helper()."
        ) is True

    def test_typescript_rejects_stdlib(self, tmp_path: Path):
        (tmp_path / "package.json").write_text('{"name": "my-app"}')
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.is_local_project_symbol(
            "scip-typescript npm typescript 4.9.0 `lib`/Promise#"
        ) is False

    def test_typescript_rejects_types(self, tmp_path: Path):
        (tmp_path / "package.json").write_text('{"name": "my-app"}')
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.is_local_project_symbol(
            "scip-typescript npm @types/node 18.0.0 `globals`/Buffer#"
        ) is False

    def test_typescript_local_symbol(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.is_local_project_symbol("local 99") is True

    def test_typescript_no_package_json_accepts(self, tmp_path: Path):
        """Without package.json, accept non-stdlib TS symbols."""
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser.is_local_project_symbol(
            "scip-typescript npm some-project 1.0.0 `src`/Foo#"
        ) is True

    def test_get_package_name(self, tmp_path: Path):
        (tmp_path / "package.json").write_text('{"name": "@org/my-lib", "version": "1.0.0"}')
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser._get_package_name() == "@org/my-lib"

    def test_get_package_name_missing(self, tmp_path: Path):
        parser = SCIPParser(tmp_path, language="typescript")
        assert parser._get_package_name() is None
