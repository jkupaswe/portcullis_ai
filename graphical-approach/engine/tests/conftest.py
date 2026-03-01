"""Shared fixtures for the Portcullis Engine test suite."""

from __future__ import annotations

import textwrap
from dataclasses import field
from pathlib import Path
from typing import List

import pytest

from portcullis_engine.tree_sitter_parser import CodeNode, ImportNode
from portcullis_engine.graph_analyzer import (
    AnalysisResults,
    ArchitecturalDriftInfo,
    CentralityResult,
    CommunityResult,
    CycleInfo,
)


# ---------------------------------------------------------------------------
# Path fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def engine_root() -> Path:
    """Root directory of the engine package source."""
    return Path(__file__).resolve().parent.parent / "portcullis_engine"


@pytest.fixture
def repo_root() -> Path:
    """Root directory of the whole portcullis_ai workspace."""
    return Path(__file__).resolve().parent.parent.parent.parent


# ---------------------------------------------------------------------------
# Temporary Python files for parsing
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_py_file(tmp_path: Path) -> Path:
    """Create a small but realistic Python source file for parser tests."""
    code = textwrap.dedent('''\
        """Module docstring."""

        import os
        import sys
        from pathlib import Path
        from typing import List, Optional

        CONSTANT = 42


        class Animal:
            """A base animal class."""

            def __init__(self, name: str) -> None:
                self.name = name

            def speak(self) -> str:
                return "..."

            async def fetch(self, url: str) -> bytes:
                """Fetch data from a URL."""
                return b""


        class Dog(Animal):
            """A dog is an animal."""

            @property
            def breed(self) -> str:
                return "unknown"

            def speak(self) -> str:
                return "Woof!"


        def standalone_function(x: int, y: int = 0) -> int:
            """Add two numbers."""
            return x + y


        async def async_helper() -> None:
            pass
    ''')
    p = tmp_path / "sample.py"
    p.write_text(code)
    return p


# ---------------------------------------------------------------------------
# Mock data factories
# ---------------------------------------------------------------------------

def make_centrality(name: str = "foo", score: float = 0.5, kind: str = "FUNCTION", file_path: str = "mod.py") -> CentralityResult:
    return CentralityResult(
        qualified_name=f"pkg.{name}",
        name=name,
        kind=kind,
        file_path=file_path,
        score=score,
    )


def make_community(name: str, community_id: int, kind: str = "MODULE") -> CommunityResult:
    return CommunityResult(
        qualified_name=f"pkg.{name}",
        name=name,
        kind=kind,
        file_path=f"{name}.py",
        community_id=community_id,
    )


def make_cycle(nodes: List[str]) -> CycleInfo:
    return CycleInfo(nodes=nodes)


def make_drift(src: str, tgt: str, src_comm: int = 0, tgt_comm: int = 1) -> ArchitecturalDriftInfo:
    return ArchitecturalDriftInfo(
        source_name=src,
        source_community=src_comm,
        source_kind="MODULE",
        target_name=tgt,
        target_community=tgt_comm,
        target_kind="FUNCTION",
        edge_type="IMPORTS",
    )


@pytest.fixture
def mock_analysis_results() -> AnalysisResults:
    """A rich AnalysisResults object with data in every field."""
    return AnalysisResults(
        node_count=100,
        edge_count=250,
        module_count=10,
        class_count=20,
        function_count=40,
        method_count=30,
        betweenness_centrality=[
            make_centrality("bridge_fn", 0.85),
            make_centrality("util_fn", 0.60),
            make_centrality("helper", 0.30),
        ],
        pagerank=[
            make_centrality("core_module", 0.12, kind="MODULE"),
            make_centrality("base_class", 0.09, kind="CLASS"),
        ],
        degree_centrality=[
            make_centrality("hub_node", 15.0),
        ],
        communities=[
            make_community("api", 0),
            make_community("db", 1),
            make_community("utils", 2),
        ],
        community_count=3,
        community_sizes={0: 1, 1: 1, 2: 1},
        cycles=[
            make_cycle(["pkg.a", "pkg.b", "pkg.a"]),
        ],
        architectural_drift=[
            make_drift("pkg.api", "pkg.db"),
        ],
        graph_properties={"density": 0.05, "num_components": 1},
        hub_nodes=[
            make_centrality("hub_node", 15.0),
        ],
    )


@pytest.fixture
def empty_analysis_results() -> AnalysisResults:
    """An AnalysisResults with all defaults (empty graph)."""
    return AnalysisResults()
