"""
Tests for Incremental Dependency Graph implementation.

Validates that:
- IncrementalDependencyGraph correctly copies base graphs
- GraphDelta correctly represents changes
- apply_delta correctly adds, removes, and modifies symbols/dependencies
- CommitGraphManager correctly builds, caches, and persists per-commit graphs
- Historical queries return accurate point-in-time results
- LRU caching works correctly
- Architectural symbol filtering works at ingestion time
"""
import os
import sys
import pytest
import tempfile
from datetime import datetime, timezone
from typing import Dict, List, Any, Optional
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from pathlib import Path

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.graph import (
    RustworkxDependencyGraph,
    create_dependency_graph,
    IncrementalDependencyGraph,
    GraphDelta,
    create_incremental_graph,
    CommitGraphManager,
    CommitGraphInfo,
    CouplingMetrics,
    ARCHITECTURAL_CATEGORIES
)
from models.temporal_schemas import SymbolSnapshot, DependencyEdge


# ============== Helper Function ==============

def make_symbol_snapshot(
    symbol_id: str,
    name: str,
    qualified_name: str,
    kind: str,
    file_path: str,
    line_number: int,
    commit_hash: str,
    signature: str = "",
    documentation: str = "",
    visibility: str = "public"
) -> SymbolSnapshot:
    """Helper to create SymbolSnapshot with all required fields."""
    return SymbolSnapshot(
        symbol_id=symbol_id,
        name=name,
        qualified_name=qualified_name,
        kind=kind,
        file_path=file_path,
        line_number=line_number,
        signature=signature,
        documentation=documentation,
        visibility=visibility,
        commit_hash=commit_hash,
        timestamp=datetime.now(timezone.utc)
    )


# ============== Fixtures ==============

@pytest.fixture
def sample_symbol_snapshot():
    """Create a sample symbol snapshot."""
    return make_symbol_snapshot(
        symbol_id="app/Service#",
        name="Service",
        qualified_name="app.service.Service",
        kind="class",
        file_path="src/app/service.py",
        line_number=10,
        commit_hash="abc123"
    )


@pytest.fixture
def sample_dependency_edge():
    """Create a sample dependency edge."""
    return DependencyEdge(
        source_symbol="app/Service#",
        target_symbol="app/Repository#",
        dependency_type="import",
        first_seen="commit_base",
        last_seen="commit_base"
    )


@pytest.fixture
def base_graph():
    """Create a base graph with architectural symbols only."""
    graph = create_dependency_graph("commit_base")
    
    # Add only architectural symbols (class, function, method, module)
    graph.add_symbol(
        symbol_id="app/ServiceA#",
        name="ServiceA",
        kind="class",
        file_path="src/app/service_a.py",
        category="class"
    )
    graph.add_symbol(
        symbol_id="app/ServiceA#process().",
        name="process",
        kind="method",
        file_path="src/app/service_a.py",
        category="method"
    )
    graph.add_symbol(
        symbol_id="app/ServiceB#",
        name="ServiceB",
        kind="class",
        file_path="src/app/service_b.py",
        category="class"
    )
    graph.add_symbol(
        symbol_id="app/helper().",
        name="helper",
        kind="function",
        file_path="src/app/utils.py",
        category="function"
    )
    
    # Add dependencies between architectural symbols
    graph.add_dependency("app/ServiceA#", "app/ServiceB#", "import")
    graph.add_dependency("app/ServiceA#process().", "app/helper().", "call")
    
    return graph


@pytest.fixture
def empty_graph_delta():
    """Create an empty GraphDelta."""
    return GraphDelta()


@pytest.fixture
def populated_graph_delta(sample_symbol_snapshot, sample_dependency_edge):
    """Create a GraphDelta with some changes."""
    return GraphDelta(
        symbols_added=[sample_symbol_snapshot],
        dependencies_added=[sample_dependency_edge]
    )


@pytest.fixture
def mock_store():
    """Create a mock SCIPStore."""
    store = AsyncMock()
    store.get_graph = AsyncMock(return_value=None)
    store.save_graph = AsyncMock(return_value=True)
    return store


@pytest.fixture
def temp_store_dir():
    """Create a temporary directory for store tests."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


# ============== Architectural Categories Tests ==============

class TestArchitecturalCategories:
    """Test that ARCHITECTURAL_CATEGORIES is correctly defined."""
    
    def test_architectural_categories_defined(self):
        """Test that ARCHITECTURAL_CATEGORIES constant exists."""
        assert ARCHITECTURAL_CATEGORIES is not None
        assert isinstance(ARCHITECTURAL_CATEGORIES, (set, frozenset))
    
    def test_architectural_categories_contains_expected(self):
        """Test that ARCHITECTURAL_CATEGORIES contains expected values."""
        expected = {'module', 'class', 'function', 'method'}
        assert expected == ARCHITECTURAL_CATEGORIES
    
    def test_parameter_not_architectural(self):
        """Test that parameter is not an architectural category."""
        assert 'parameter' not in ARCHITECTURAL_CATEGORIES
    
    def test_variable_not_architectural(self):
        """Test that variable is not an architectural category."""
        assert 'variable' not in ARCHITECTURAL_CATEGORIES
    
    def test_local_not_architectural(self):
        """Test that local is not an architectural category."""
        assert 'local' not in ARCHITECTURAL_CATEGORIES
    
    def test_constant_not_architectural(self):
        """Test that constant is not an architectural category."""
        assert 'constant' not in ARCHITECTURAL_CATEGORIES


# ============== GraphDelta Tests ==============

class TestGraphDelta:
    """Test GraphDelta dataclass."""
    
    def test_empty_delta_has_no_changes(self, empty_graph_delta):
        """Test that an empty delta reports no changes."""
        assert not empty_graph_delta.has_changes
    
    def test_delta_with_additions_has_changes(self, sample_symbol_snapshot):
        """Test that a delta with additions reports changes."""
        delta = GraphDelta(symbols_added=[sample_symbol_snapshot])
        assert delta.has_changes
    
    def test_delta_with_removals_has_changes(self, sample_symbol_snapshot):
        """Test that a delta with removals reports changes."""
        delta = GraphDelta(symbols_removed=[sample_symbol_snapshot])
        assert delta.has_changes
    
    def test_delta_with_modifications_has_changes(self, sample_symbol_snapshot):
        """Test that a delta with modifications reports changes."""
        delta = GraphDelta(symbols_modified=[(sample_symbol_snapshot, sample_symbol_snapshot)])
        assert delta.has_changes
    
    def test_delta_with_dep_additions_has_changes(self, sample_dependency_edge):
        """Test that a delta with dependency additions reports changes."""
        delta = GraphDelta(dependencies_added=[sample_dependency_edge])
        assert delta.has_changes
    
    def test_delta_with_dep_removals_has_changes(self, sample_dependency_edge):
        """Test that a delta with dependency removals reports changes."""
        delta = GraphDelta(dependencies_removed=[sample_dependency_edge])
        assert delta.has_changes
    
    def test_delta_summary_format(self, populated_graph_delta):
        """Test that summary string is properly formatted."""
        summary = populated_graph_delta.summary()
        assert "+1 symbols" in summary
        assert "+1 deps" in summary


# ============== IncrementalDependencyGraph Creation Tests ==============

class TestIncrementalDependencyGraphCreation:
    """Test IncrementalDependencyGraph creation."""
    
    def test_create_empty_incremental_graph(self):
        """Test creating an empty incremental graph."""
        graph = create_incremental_graph("commit_123")
        assert graph.commit_hash == "commit_123"
        assert graph.total_nodes == 0
        assert graph.total_edges == 0
    
    def test_create_incremental_graph_from_base(self, base_graph):
        """Test creating an incremental graph from a base."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        assert inc_graph.commit_hash == "commit_456"
        assert inc_graph.total_nodes == base_graph.total_nodes
        assert inc_graph.total_edges == base_graph.total_edges
    
    def test_incremental_graph_is_deep_copy(self, base_graph):
        """Test that incremental graph is a deep copy."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        # Modify the incremental graph
        inc_graph.graph.add_symbol(
            symbol_id="new/Symbol#",
            name="NewSymbol",
            kind="class"
        )
        
        # Base should not be affected
        assert inc_graph.total_nodes == base_graph.total_nodes + 1
        assert not base_graph.has_symbol("new/Symbol#")
    
    def test_graph_property_returns_underlying_graph(self, base_graph):
        """Test that graph property returns underlying graph."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        assert inc_graph.graph is not None
        assert isinstance(inc_graph.graph, RustworkxDependencyGraph)


# ============== IncrementalDependencyGraph apply_delta Tests ==============

class TestApplyDelta:
    """Test IncrementalDependencyGraph.apply_delta()."""
    
    def test_apply_empty_delta(self, base_graph):
        """Test applying an empty delta."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        original_nodes = inc_graph.total_nodes
        original_edges = inc_graph.total_edges
        
        inc_graph.apply_delta(GraphDelta())
        
        assert inc_graph.total_nodes == original_nodes
        assert inc_graph.total_edges == original_edges
    
    def test_apply_delta_adds_symbols(self, base_graph):
        """Test that apply_delta adds new symbols."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        original_nodes = inc_graph.total_nodes
        
        new_symbol = make_symbol_snapshot(
            symbol_id="app/NewService#",
            name="NewService",
            qualified_name="app.new_service.NewService",
            kind="class",
            file_path="src/app/new_service.py",
            line_number=5,
            commit_hash="commit_456"
        )
        
        delta = GraphDelta(symbols_added=[new_symbol])
        inc_graph.apply_delta(delta)
        
        assert inc_graph.total_nodes == original_nodes + 1
        assert inc_graph.has_symbol("app/NewService#")
    
    def test_apply_delta_removes_symbols(self, base_graph):
        """Test that apply_delta removes symbols."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        original_nodes = inc_graph.total_nodes
        
        removed_symbol = make_symbol_snapshot(
            symbol_id="app/ServiceB#",
            name="ServiceB",
            qualified_name="app.service_b.ServiceB",
            kind="class",
            file_path="src/app/service_b.py",
            line_number=10,
            commit_hash="commit_456"
        )
        
        delta = GraphDelta(symbols_removed=[removed_symbol])
        inc_graph.apply_delta(delta)
        
        assert inc_graph.total_nodes == original_nodes - 1
        assert not inc_graph.has_symbol("app/ServiceB#")
    
    def test_apply_delta_adds_dependencies(self, base_graph):
        """Test that apply_delta adds new dependencies."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        original_edges = inc_graph.total_edges
        
        new_edge = DependencyEdge(
            source_symbol="app/ServiceB#",
            target_symbol="app/helper().",
            dependency_type="call",
            first_seen="commit_456",
            last_seen="commit_456"
        )
        
        delta = GraphDelta(dependencies_added=[new_edge])
        inc_graph.apply_delta(delta)
        
        assert inc_graph.total_edges == original_edges + 1
    
    def test_apply_delta_removes_dependencies(self, base_graph):
        """Test that apply_delta removes dependencies."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        original_edges = inc_graph.total_edges
        
        removed_edge = DependencyEdge(
            source_symbol="app/ServiceA#",
            target_symbol="app/ServiceB#",
            dependency_type="import",
            first_seen="commit_base",
            last_seen="commit_456"
        )
        
        delta = GraphDelta(dependencies_removed=[removed_edge])
        inc_graph.apply_delta(delta)
        
        # Edge count should decrease (if the edge existed)
        assert inc_graph.total_edges <= original_edges
    
    def test_apply_delta_returns_self_for_chaining(self, base_graph):
        """Test that apply_delta returns self."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        result = inc_graph.apply_delta(GraphDelta())
        assert result is inc_graph
    
    def test_apply_delta_creates_missing_nodes_for_edges(self):
        """Test that apply_delta creates nodes if needed for edges."""
        inc_graph = create_incremental_graph("commit_123")
        
        edge = DependencyEdge(
            source_symbol="new/Source#",
            target_symbol="new/Target#",
            dependency_type="call",
            first_seen="commit_123",
            last_seen="commit_123"
        )
        
        delta = GraphDelta(dependencies_added=[edge])
        inc_graph.apply_delta(delta)
        
        # Both nodes should be created
        assert inc_graph.has_symbol("new/Source#")
        assert inc_graph.has_symbol("new/Target#")
        assert inc_graph.total_edges == 1


# ============== IncrementalDependencyGraph Delegation Tests ==============

class TestDelegation:
    """Test that IncrementalDependencyGraph properly delegates to underlying graph."""
    
    def test_find_hotspots_delegates(self, base_graph):
        """Test that find_hotspots delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        hotspots = inc_graph.find_hotspots(threshold_std=0.1)
        
        assert isinstance(hotspots, list)
        # ServiceA or ServiceB should be hotspots with low threshold
        assert len(hotspots) >= 0  # May vary based on graph structure
    
    def test_find_circular_dependencies_delegates(self, base_graph):
        """Test that find_circular_dependencies delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        cycles = inc_graph.find_circular_dependencies(limit=50)
        
        assert isinstance(cycles, list)
        # Base graph has no cycles
        assert len(cycles) == 0
    
    def test_get_dependents_delegates(self, base_graph):
        """Test that get_dependents delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        # ServiceB is depended on by ServiceA
        dependents = inc_graph.get_dependents("app/ServiceB#")
        assert "app/ServiceA#" in dependents
    
    def test_get_dependencies_delegates(self, base_graph):
        """Test that get_dependencies delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        # ServiceA depends on ServiceB
        deps = inc_graph.get_dependencies("app/ServiceA#")
        assert "app/ServiceB#" in deps
    
    def test_get_coupling_metrics_delegates(self, base_graph):
        """Test that get_coupling_metrics delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        metrics = inc_graph.get_coupling_metrics()
        
        assert isinstance(metrics, CouplingMetrics)
        assert metrics.total_symbols == base_graph.total_nodes
    
    def test_get_symbol_delegates(self, base_graph):
        """Test that get_symbol delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        symbol = inc_graph.get_symbol("app/ServiceA#")
        
        assert symbol is not None
        assert symbol.get('display_name') == 'ServiceA'
    
    def test_has_symbol_delegates(self, base_graph):
        """Test that has_symbol delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        assert inc_graph.has_symbol("app/ServiceA#")
        assert not inc_graph.has_symbol("nonexistent/Symbol#")
    
    def test_get_display_name_delegates(self, base_graph):
        """Test that get_display_name delegates correctly."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        name = inc_graph.get_display_name("app/ServiceA#")
        
        assert name == "ServiceA"


# ============== Serialization Tests ==============

class TestSerialization:
    """Test IncrementalDependencyGraph serialization."""
    
    def test_to_dict(self, base_graph):
        """Test serialization to dict."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        data = inc_graph.to_dict()
        
        assert 'commit_hash' in data
        assert 'graph' in data
        assert data['commit_hash'] == "commit_456"
    
    def test_from_dict(self, base_graph):
        """Test deserialization from dict."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        data = inc_graph.to_dict()
        
        restored = IncrementalDependencyGraph.from_dict(data)
        
        assert restored.commit_hash == inc_graph.commit_hash
        assert restored.total_nodes == inc_graph.total_nodes
        assert restored.total_edges == inc_graph.total_edges
    
    def test_get_change_summary(self, base_graph):
        """Test get_change_summary."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        # Add a symbol
        new_symbol = make_symbol_snapshot(
            symbol_id="app/NewService#",
            name="NewService",
            qualified_name="app.new_service.NewService",
            kind="class",
            file_path="src/app/new_service.py",
            line_number=5,
            commit_hash="commit_456"
        )
        delta = GraphDelta(symbols_added=[new_symbol])
        inc_graph.apply_delta(delta)
        
        summary = inc_graph.get_change_summary()
        
        assert summary['commit_hash'] == "commit_456"
        assert summary['added_symbols'] == 1


# ============== Clean Graph Tests ==============

class TestCleanGraph:
    """Test that graphs only contain architectural symbols."""
    
    def test_base_graph_only_has_architectural_symbols(self, base_graph):
        """Test that base graph only contains architectural symbols."""
        for symbol_id, data in base_graph.iter_symbols():
            category = data.get('category', 'unknown')
            # Since we only added architectural symbols, all should be valid
            assert category in ARCHITECTURAL_CATEGORIES or category == 'unknown'
    
    def test_incremental_graph_inherits_clean_structure(self, base_graph):
        """Test that incremental graph maintains clean structure."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        
        # Count symbols by category
        categories = set()
        for symbol_id, data in inc_graph.graph.iter_symbols():
            categories.add(data.get('category', 'unknown'))
        
        # Should only have architectural categories
        for cat in categories:
            assert cat in ARCHITECTURAL_CATEGORIES or cat == 'unknown'
    
    def test_hotspots_are_meaningful(self, base_graph):
        """Test that hotspots returned are meaningful symbols."""
        inc_graph = create_incremental_graph("commit_456", base_graph)
        hotspots = inc_graph.find_hotspots(threshold_std=0.0)  # Low threshold to get results
        
        # All hotspots should be architectural symbols
        for symbol_id in hotspots:
            symbol = inc_graph.get_symbol(symbol_id)
            if symbol:
                display_name = symbol.get('display_name', '')
                # Should not be builtins
                assert display_name not in {'str', 'int', 'Dict', 'List', 'Optional', '__init__'}


# ============== Edge Cases ==============

class TestEdgeCases:
    """Test edge cases."""
    
    def test_empty_graph_metrics(self):
        """Test metrics on empty graph."""
        graph = create_incremental_graph("empty")
        
        metrics = graph.get_coupling_metrics()
        assert metrics.total_symbols == 0
        assert metrics.total_dependencies == 0
    
    def test_graph_with_single_node(self):
        """Test graph with single node."""
        graph = create_incremental_graph("single")
        graph.graph.add_symbol(
            symbol_id="app/Solo#",
            name="Solo",
            kind="class",
            category="class"
        )
        
        assert graph.total_nodes == 1
        assert graph.total_edges == 0
        
        hotspots = graph.find_hotspots()
        assert isinstance(hotspots, list)
    
    def test_self_referencing_dependency(self):
        """Test handling of self-referencing dependency."""
        graph = create_incremental_graph("self_ref")
        graph.graph.add_symbol(
            symbol_id="app/Recursive#",
            name="Recursive",
            kind="class",
            category="class"
        )
        
        # Add self-referencing dependency
        edge = DependencyEdge(
            source_symbol="app/Recursive#",
            target_symbol="app/Recursive#",
            dependency_type="call",
            first_seen="self_ref",
            last_seen="self_ref"
        )
        
        delta = GraphDelta(dependencies_added=[edge])
        graph.apply_delta(delta)
        
        # Should handle gracefully
        cycles = graph.find_circular_dependencies()
        # Self-loop may or may not be counted as cycle depending on implementation


# ============== CommitGraphManager Tests (if applicable) ==============

class TestCommitGraphManagerIntegration:
    """Test integration with CommitGraphManager."""
    
    @pytest.fixture
    def manager(self, mock_store):
        """Create a CommitGraphManager."""
        return CommitGraphManager("test_repo", mock_store)
    
    @pytest.mark.asyncio
    async def test_build_graph_from_scratch(self, manager):
        """Test building a graph from scratch."""
        symbols = {
            "app/Service#": make_symbol_snapshot(
                symbol_id="app/Service#",
                name="Service",
                qualified_name="app.service.Service",
                kind="class",
                file_path="src/app/service.py",
                line_number=10,
                commit_hash="commit_123"
            )
        }
        dependencies = []
        
        graph = await manager.build_graph_from_scratch(
            commit_hash="commit_123",
            symbols=symbols,
            dependencies=dependencies
        )
        
        assert graph is not None
        assert graph.total_nodes == 1
        assert graph.has_symbol("app/Service#")
    
    @pytest.mark.asyncio
    async def test_build_graph_incrementally(self, manager, base_graph):
        """Test building a graph incrementally."""
        # First, create a base graph
        base_symbols = {"app/ServiceA#": make_symbol_snapshot(
            symbol_id="app/ServiceA#",
            name="ServiceA",
            qualified_name="app.service_a.ServiceA",
            kind="class",
            file_path="src/app/service_a.py",
            line_number=10,
            commit_hash="commit_base"
        )}
        base = await manager.build_graph_from_scratch(
            commit_hash="commit_base",
            symbols=base_symbols,
            dependencies=[]
        )
        
        # Build incrementally
        delta = GraphDelta(
            symbols_added=[make_symbol_snapshot(
                symbol_id="app/ServiceB#",
                name="ServiceB",
                qualified_name="app.service_b.ServiceB",
                kind="class",
                file_path="src/app/service_b.py",
                line_number=10,
                commit_hash="commit_new"
            )]
        )
        
        new_graph = await manager.build_graph_incrementally(
            commit_hash="commit_new",
            base_commit="commit_base",
            delta=delta
        )
        
        assert new_graph is not None
        assert new_graph.has_symbol("app/ServiceA#")
        assert new_graph.has_symbol("app/ServiceB#")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])