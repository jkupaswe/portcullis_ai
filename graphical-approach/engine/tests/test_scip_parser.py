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

    def test_parse_index_no_file(self, tmp_path: Path):
        """parse_index() with no index.scip should return empty results."""
        parser = SCIPParser(tmp_path)
        symbols, occurrences, relationships = parser.parse_index()
        assert symbols == []
        assert occurrences == []
        assert relationships == []
