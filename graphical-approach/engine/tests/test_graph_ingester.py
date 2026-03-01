"""Tests for the graph ingester module.

All tests are unit-level – no live Memgraph. We test data preparation,
the node_id_map structure, and class construction.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portcullis_engine.graph_ingester import (
    GraphIngester,
    NODE_BATCH,
    EDGE_BATCH,
)
from portcullis_engine.tree_sitter_parser import CodeNode, ImportNode
from portcullis_engine.scip_parser import SCIPRelationship, SCIPOccurrence


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

class TestConstants:

    def test_batch_sizes(self):
        assert NODE_BATCH == 500
        assert EDGE_BATCH == 500


# ---------------------------------------------------------------------------
# GraphIngester construction
# ---------------------------------------------------------------------------

class TestGraphIngesterInit:

    def test_creates_driver(self):
        ingester = GraphIngester("bolt://localhost:99999")
        assert ingester._driver is not None
        assert ingester._node_id_map == {}
        ingester.close()


# ---------------------------------------------------------------------------
# CodeNode / ImportNode structure
# ---------------------------------------------------------------------------

class TestCodeNodeStructure:

    def test_code_node_defaults(self):
        node = CodeNode(
            kind="FUNCTION",
            name="foo",
            qualified_name="pkg.foo",
            file_path="pkg/foo.py",
            start_line=1,
            end_line=5,
            start_col=0,
            end_col=0,
        )
        assert node.docstring is None
        assert node.parameters == []
        assert node.return_type is None
        assert node.base_classes == []
        assert node.is_async is False
        assert node.decorators == []
        assert node.scip_symbol is None
        assert node.is_test is False

    def test_code_node_full(self):
        node = CodeNode(
            kind="METHOD",
            name="bar",
            qualified_name="pkg.Cls.bar",
            file_path="pkg/cls.py",
            start_line=10,
            end_line=20,
            start_col=4,
            end_col=0,
            docstring="Do something.",
            parameters=["self", "x", "y"],
            return_type="int",
            base_classes=[],
            is_async=True,
            decorators=["staticmethod"],
            scip_symbol="scip-id",
        )
        assert node.is_async is True
        assert len(node.parameters) == 3
        assert node.decorators == ["staticmethod"]

    def test_code_node_is_test_flag(self):
        node = CodeNode(
            kind="FUNCTION",
            name="test_example",
            qualified_name="tests.test_example",
            file_path="tests/test_ex.py",
            start_line=1,
            end_line=5,
            start_col=0,
            end_col=0,
            is_test=True,
        )
        assert node.is_test is True


class TestImportNodeStructure:

    def test_import_node_bare(self):
        imp = ImportNode(
            file_path="main.py",
            module="os",
            names=[],
        )
        assert imp.alias is None
        assert imp.line == 0

    def test_import_node_from(self):
        imp = ImportNode(
            file_path="main.py",
            module="pathlib",
            names=["Path"],
            alias=None,
            line=5,
        )
        assert imp.names == ["Path"]
        assert imp.module == "pathlib"


# ---------------------------------------------------------------------------
# SCIP structures used by ingester
# ---------------------------------------------------------------------------

class TestSCIPStructuresForIngester:

    def test_scip_relationship(self):
        rel = SCIPRelationship(
            source_symbol="src_sym",
            target_symbol="tgt_sym",
            kind="REFERENCES",
        )
        assert rel.kind == "REFERENCES"

    def test_scip_occurrence(self):
        occ = SCIPOccurrence(
            symbol="sym",
            file_path="foo.py",
            line=42,
            start_col=0,
            end_col=10,
            is_definition=False,
        )
        assert occ.is_definition is False
        assert occ.line == 42
