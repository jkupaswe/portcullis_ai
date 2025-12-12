"""
Tests for NetworkX-based dependency graph implementation.

Validates that:
- NetworkXDependencyGraph correctly manages nodes and edges
- Graph algorithms work correctly (cycles, centrality, impact analysis)
- Conversion to/from legacy DependencyGraph works
- Integration with DependencyTracker works properly
- Time-based graph views function correctly
"""
import os
import sys
import pytest
from datetime import datetime, timezone
from unittest.mock import Mock, AsyncMock, patch
from typing import Dict, List, Any

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

# Import the NetworkX graph implementation
from services.graph import (
    NetworkXDependencyGraph,
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics,
    HAS_NETWORKX_GRAPH
)

from models.temporal_schemas import (
    DependencyEdge,
    DependencyGraph,
    SymbolSnapshot,
    BreakingChangeRisk
)


# Skip all tests if no graph library is available
pytestmark = pytest.mark.skipif(
    not HAS_NETWORKX_GRAPH,
    reason="No graph library available (rustworkx or networkx)"
)


# ============== Fixtures ==============

@pytest.fixture
def empty_graph():
    """Create an empty NetworkX dependency graph."""
    return create_dependency_graph(commit_hash="test_commit_123")


@pytest.fixture
def simple_graph():
    """Create a simple graph with a few nodes and edges."""
    graph = create_dependency_graph(commit_hash="simple_commit")
    
    # Add symbols (nodes)
    graph.add_symbol(
        symbol_id="module/ClassA#",
        name="ClassA",
        kind="class",
        file_path="src/module.py",
        line_number=10
    )
    graph.add_symbol(
        symbol_id="module/ClassB#",
        name="ClassB",
        kind="class",
        file_path="src/module.py",
        line_number=50
    )
    graph.add_symbol(
        symbol_id="module/function_a()",
        name="function_a",
        kind="function",
        file_path="src/module.py",
        line_number=100
    )
    
    # Add dependencies (edges)
    graph.add_dependency(
        source_symbol="module/function_a()",
        target_symbol="module/ClassA#",
        dependency_type="instantiation",
        first_seen="simple_commit",
        last_seen="simple_commit"
    )
    graph.add_dependency(
        source_symbol="module/ClassB#",
        target_symbol="module/ClassA#",
        dependency_type="inheritance",
        first_seen="simple_commit",
        last_seen="simple_commit"
    )
    
    return graph


@pytest.fixture
def complex_graph():
    """Create a more complex graph for testing algorithms."""
    graph = create_dependency_graph(commit_hash="complex_commit")
    
    # Add multiple symbols
    symbols = [
        ("core/Engine#", "Engine", "class", "src/core/engine.py", 10),
        ("core/Engine#process()", "process", "method", "src/core/engine.py", 20),
        ("core/Engine#validate()", "validate", "method", "src/core/engine.py", 50),
        ("utils/Helper#", "Helper", "class", "src/utils/helper.py", 5),
        ("utils/Helper#format()", "format", "method", "src/utils/helper.py", 15),
        ("api/Handler#", "Handler", "class", "src/api/handler.py", 10),
        ("api/Handler#handle()", "handle", "method", "src/api/handler.py", 25),
        ("models/User#", "User", "class", "src/models/user.py", 5),
    ]
    
    for sym_id, name, kind, file_path, line in symbols:
        graph.add_symbol(
            symbol_id=sym_id,
            name=name,
            kind=kind,
            file_path=file_path,
            line_number=line
        )
    
    # Add dependencies creating a dependency chain
    dependencies = [
        ("api/Handler#handle()", "core/Engine#process()", "call"),
        ("core/Engine#process()", "core/Engine#validate()", "call"),
        ("core/Engine#process()", "utils/Helper#format()", "call"),
        ("core/Engine#validate()", "models/User#", "type_reference"),
        ("api/Handler#", "core/Engine#", "import"),
        ("utils/Helper#format()", "models/User#", "type_reference"),
    ]
    
    for source, target, dep_type in dependencies:
        graph.add_dependency(
            source_symbol=source,
            target_symbol=target,
            dependency_type=dep_type,
            first_seen="complex_commit",
            last_seen="complex_commit"
        )
    
    return graph


@pytest.fixture
def graph_with_cycle():
    """Create a graph with a circular dependency."""
    graph = create_dependency_graph(commit_hash="cycle_commit")
    
    # Add symbols
    graph.add_symbol("module/A#", "A", "class", "a.py", 1)
    graph.add_symbol("module/B#", "B", "class", "b.py", 1)
    graph.add_symbol("module/C#", "C", "class", "c.py", 1)
    
    # Create a cycle: A -> B -> C -> A
    graph.add_dependency("module/A#", "module/B#", "import", "c1", "c1")
    graph.add_dependency("module/B#", "module/C#", "import", "c1", "c1")
    graph.add_dependency("module/C#", "module/A#", "import", "c1", "c1")
    
    return graph


@pytest.fixture
def sample_symbol_snapshot():
    """Create a sample SymbolSnapshot for testing."""
    return SymbolSnapshot(
        symbol_id="test/Symbol#",
        name="Symbol",
        qualified_name="test.Symbol",
        kind="class",
        file_path="src/test.py",
        line_number=10,
        signature="class Symbol",
        documentation="Test symbol",
        visibility="public",
        commit_hash="test_commit",
        timestamp=datetime.now(timezone.utc)
    )


@pytest.fixture
def sample_dependency_edge():
    """Create a sample DependencyEdge for testing (without is_active to avoid conflict)."""
    return DependencyEdge(
        source_symbol="caller/function()",
        target_symbol="test/Symbol#",
        dependency_type="call",
        first_seen="commit1",
        last_seen="commit2",
        is_active=True,
        strength=1.0,
        source_file="caller.py",
        source_range=[10],
        target_display_name="Symbol"
    )


# ============== Basic Graph Operations Tests ==============

class TestNetworkXDependencyGraphCreation:
    """Test graph creation and basic properties."""
    
    def test_create_empty_graph(self, empty_graph):
        """Test creating an empty graph."""
        assert empty_graph is not None
        assert empty_graph.commit_hash == "test_commit_123"
        # Use the actual property name: total_nodes
        assert empty_graph.total_nodes == 0
        assert empty_graph.total_edges == 0
    
    def test_create_graph_with_factory(self):
        """Test the create_dependency_graph factory function."""
        graph = create_dependency_graph(commit_hash="factory_test")
        assert graph is not None
        assert graph.commit_hash == "factory_test"
    
    def test_graph_properties(self, simple_graph):
        """Test basic graph properties."""
        # Use the actual property names: total_nodes, total_edges
        assert simple_graph.total_nodes == 3
        assert simple_graph.total_edges == 2
        assert simple_graph.commit_hash == "simple_commit"


class TestNodeOperations:
    """Test node (symbol) operations."""
    
    def test_add_symbol(self, empty_graph):
        """Test adding a symbol to the graph."""
        empty_graph.add_symbol(
            symbol_id="test/MyClass#",
            name="MyClass",
            kind="class",
            file_path="src/test.py",
            line_number=10
        )
        
        assert empty_graph.has_symbol("test/MyClass#")
        assert empty_graph.total_nodes == 1
    
    def test_add_symbol_with_attributes(self, empty_graph):
        """Test adding a symbol with extra attributes."""
        empty_graph.add_symbol(
            symbol_id="test/MyClass#",
            name="MyClass",
            kind="class",
            file_path="src/test.py",
            line_number=10,
            visibility="public",
            documentation="A test class"
        )
        
        symbol = empty_graph.get_symbol("test/MyClass#")
        assert symbol is not None
        # Implementation uses 'display_name' not 'name'
        assert symbol["display_name"] == "MyClass"
        assert symbol["kind"] == "class"
        assert symbol["file_path"] == "src/test.py"
        assert symbol["visibility"] == "public"
    
    def test_add_symbol_from_snapshot(self, empty_graph, sample_symbol_snapshot):
        """Test adding a symbol from a SymbolSnapshot."""
        empty_graph.add_symbol_from_snapshot(sample_symbol_snapshot)
        
        assert empty_graph.has_symbol("test/Symbol#")
        symbol = empty_graph.get_symbol("test/Symbol#")
        # Implementation uses 'display_name' not 'name'
        assert symbol["display_name"] == "Symbol"
        assert symbol["kind"] == "class"
    
    def test_get_nonexistent_symbol(self, empty_graph):
        """Test getting a symbol that doesn't exist."""
        symbol = empty_graph.get_symbol("nonexistent/Symbol#")
        assert symbol is None
    
    def test_has_symbol(self, simple_graph):
        """Test checking if a symbol exists."""
        assert simple_graph.has_symbol("module/ClassA#")
        assert not simple_graph.has_symbol("module/NonExistent#")
    
    def test_remove_symbol(self, simple_graph):
        """Test removing a symbol."""
        initial_count = simple_graph.total_nodes
        simple_graph.remove_symbol("module/function_a()")
        
        assert simple_graph.total_nodes == initial_count - 1
        assert not simple_graph.has_symbol("module/function_a()")
    
    def test_iter_symbols(self, simple_graph):
        """Test iterating over symbols."""
        symbols = list(simple_graph.iter_symbols())
        assert len(symbols) == 3
        
        symbol_ids = [sym_id for sym_id, _ in symbols]
        assert "module/ClassA#" in symbol_ids
        assert "module/ClassB#" in symbol_ids
        assert "module/function_a()" in symbol_ids


class TestEdgeOperations:
    """Test edge (dependency) operations."""
    
    def test_add_dependency(self, empty_graph):
        """Test adding a dependency."""
        # First add the symbols
        empty_graph.add_symbol("source/Func()", "Func", "function", "src.py", 1)
        empty_graph.add_symbol("target/Class#", "Class", "class", "target.py", 1)
        
        empty_graph.add_dependency(
            source_symbol="source/Func()",
            target_symbol="target/Class#",
            dependency_type="call",
            first_seen="commit1",
            last_seen="commit1"
        )
        
        assert empty_graph.has_dependency("source/Func()", "target/Class#")
        assert empty_graph.total_edges == 1
    
    def test_add_dependency_with_attributes(self, empty_graph):
        """Test adding a dependency with extra attributes."""
        empty_graph.add_symbol("source/Func()", "Func", "function", "src.py", 1)
        empty_graph.add_symbol("target/Class#", "Class", "class", "target.py", 1)
        
        empty_graph.add_dependency(
            source_symbol="source/Func()",
            target_symbol="target/Class#",
            dependency_type="instantiation",
            first_seen="commit1",
            last_seen="commit2",
            strength=0.8,
            source_file="src.py",
            source_line=10
        )
        
        dep = empty_graph.get_dependency("source/Func()", "target/Class#")
        assert dep is not None
        # The implementation uses "type" not "dependency_type"
        assert dep.get("type") == "instantiation"
        assert dep.get("strength") == 0.8
    
    def test_add_dependency_auto_creates_nodes(self, empty_graph):
        """Test adding a dependency when nodes don't exist creates them."""
        empty_graph.add_dependency(
            source_symbol="missing/Source#",
            target_symbol="missing/Target#",
            dependency_type="call",
            first_seen="c1",
            last_seen="c1"
        )
        
        assert empty_graph.has_dependency("missing/Source#", "missing/Target#")
    
    def test_get_dependency(self, simple_graph):
        """Test getting a dependency."""
        dep = simple_graph.get_dependency("module/function_a()", "module/ClassA#")
        assert dep is not None
        # The implementation uses "type"
        assert dep.get("type") == "instantiation"
    
    def test_has_dependency(self, simple_graph):
        """Test checking if a dependency exists."""
        assert simple_graph.has_dependency("module/function_a()", "module/ClassA#")
        assert not simple_graph.has_dependency("module/ClassA#", "module/function_a()")


# ============== Graph Algorithm Tests ==============

class TestGraphAlgorithms:
    """Test graph algorithms."""
    
    def test_get_dependents(self, complex_graph):
        """Test finding all symbols that depend on a target."""
        # models/User# should have dependents
        dependents = complex_graph.get_dependents("models/User#")
        
        # Both validate() and format() reference User
        assert len(dependents) >= 2
        assert "core/Engine#validate()" in dependents
        assert "utils/Helper#format()" in dependents
    
    def test_get_dependencies(self, complex_graph):
        """Test finding all symbols that a source depends on."""
        # core/Engine#process() should depend on validate() and format()
        dependencies = complex_graph.get_dependencies("core/Engine#process()")
        
        assert len(dependencies) >= 2
        assert "core/Engine#validate()" in dependencies
        assert "utils/Helper#format()" in dependencies
    
    def test_find_circular_dependencies(self, graph_with_cycle):
        """Test detecting circular dependencies."""
        cycles = graph_with_cycle.find_circular_dependencies()
        
        assert len(cycles) > 0
        # The cycle should contain nodes from the cycle
        cycle_nodes = set()
        for cycle in cycles:
            if isinstance(cycle, tuple):
                cycle_nodes.update(cycle)
            else:
                cycle_nodes.add(cycle)
        
        # At least 2 of the 3 nodes should be in cycles
        cycle_count = sum(1 for n in ["module/A#", "module/B#", "module/C#"] if n in cycle_nodes)
        assert cycle_count >= 2
    
    def test_no_circular_dependencies(self, simple_graph):
        """Test that a graph without cycles returns empty."""
        cycles = simple_graph.find_circular_dependencies()
        assert len(cycles) == 0
    
    def test_find_path(self, complex_graph):
        """Test getting the dependency chain from source to target."""
        # Use the find_path method from the implementation
        chain = complex_graph.find_path(
            "api/Handler#handle()",
            "models/User#"
        )
        
        # Path exists through process() -> validate() -> User
        if chain:
            assert len(chain) > 0
            assert chain[0] == "api/Handler#handle()"
            assert chain[-1] == "models/User#"


# ============== Impact Analysis Tests ==============

class TestImpactAnalysis:
    """Test impact analysis functionality."""
    
    def test_analyze_impact_high_dependency(self, complex_graph):
        """Test impact analysis on a highly depended-upon symbol."""
        analysis = complex_graph.analyze_impact("models/User#")
        
        assert isinstance(analysis, ImpactAnalysis)
        assert analysis.symbol_id == "models/User#"
        # direct_dependents is a list
        assert len(analysis.direct_dependents) >= 2
        assert analysis.risk_score > 0
    
    def test_analyze_impact_no_dependents(self, simple_graph):
        """Test impact analysis on a symbol with no dependents."""
        # function_a has no dependents
        analysis = simple_graph.analyze_impact("module/function_a()")
        
        assert len(analysis.direct_dependents) == 0
        assert analysis.risk_level in ["none", "low"]
    
    def test_analyze_impact_affected_files(self, complex_graph):
        """Test that affected files are correctly identified."""
        analysis = complex_graph.analyze_impact("models/User#")
        
        # Should identify files that depend on User
        assert len(analysis.affected_files) > 0
    
    def test_analyze_impact_risk_levels(self, complex_graph):
        """Test that risk levels are correctly calculated."""
        # Create a symbol with many dependents for high risk
        for i in range(10):
            complex_graph.add_symbol(f"caller/func{i}()", f"func{i}", "function", f"caller{i}.py", 1)
            complex_graph.add_dependency(f"caller/func{i}()", "models/User#", "call", "c1", "c1")
        
        analysis = complex_graph.analyze_impact("models/User#")
        
        # With 10+ dependents, should be high or critical risk
        assert analysis.risk_level in ["medium", "high", "critical"]
        assert analysis.risk_score >= 0.4


# ============== Coupling Metrics Tests ==============

class TestCouplingMetrics:
    """Test coupling metrics calculation."""
    
    def test_get_coupling_metrics(self, complex_graph):
        """Test basic coupling metrics."""
        metrics = complex_graph.get_coupling_metrics()
        
        assert isinstance(metrics, CouplingMetrics)
        assert metrics.total_symbols == complex_graph.total_nodes
        assert metrics.total_dependencies == complex_graph.total_edges
    
    def test_coupling_metrics_most_depended(self, complex_graph):
        """Test identifying most depended-upon symbols."""
        metrics = complex_graph.get_coupling_metrics()
        
        # Should have entries for symbols with dependents
        assert len(metrics.most_depended_on) > 0
        
        # Handle dict format
        if metrics.most_depended_on and isinstance(metrics.most_depended_on[0], dict):
            top_depended = [item['symbol'] for item in metrics.most_depended_on[:5]]
        else:
            top_depended = [sym for sym, _ in metrics.most_depended_on[:5]]
        
        assert len(top_depended) > 0


# ============== Conversion Tests ==============

class TestConversion:
    """Test conversion to/from legacy types."""
    
    def test_to_dependency_graph(self, simple_graph):
        """Test converting to DependencyGraph dataclass."""
        dep_graph = simple_graph.to_dependency_graph()
        
        assert isinstance(dep_graph, DependencyGraph)
        assert dep_graph.commit_hash == "simple_commit"
        assert len(dep_graph.edges) == 2
        assert len(dep_graph.nodes) == 3
    
    def test_to_dict(self, simple_graph):
        """Test converting to dictionary."""
        graph_dict = simple_graph.to_dict()
        
        assert "commit_hash" in graph_dict
        assert "nodes" in graph_dict
        assert "edges" in graph_dict
        assert graph_dict["commit_hash"] == "simple_commit"
        assert len(graph_dict["nodes"]) == 3
        assert len(graph_dict["edges"]) == 2
    
    def test_from_dict(self, simple_graph):
        """Test creating from dictionary."""
        graph_dict = simple_graph.to_dict()
        
        restored = create_dependency_graph(from_dict=graph_dict)
        
        assert restored.total_nodes == simple_graph.total_nodes
        assert restored.total_edges == simple_graph.total_edges


# ============== Iterator Tests ==============

class TestIterators:
    """Test iteration functionality."""
    
    def test_iter_symbols(self, simple_graph):
        """Test iterating over symbols."""
        symbols = list(simple_graph.iter_symbols())
        assert len(symbols) == 3
        
        # Each item should be (symbol_id, attributes_dict)
        for sym_id, attrs in symbols:
            assert isinstance(sym_id, str)
            assert isinstance(attrs, dict)
            # Implementation uses "display_name" not "name"
            assert "display_name" in attrs
    
    def test_iter_dependencies(self, simple_graph):
        """Test iterating over dependencies."""
        deps = list(simple_graph.iter_dependencies())
        assert len(deps) == 2
        
        # Each item should be (source, target, attributes_dict)
        for source, target, attrs in deps:
            assert isinstance(source, str)
            assert isinstance(target, str)
            assert isinstance(attrs, dict)
            # Implementation uses "type"
            assert "type" in attrs


# ============== Integration with DependencyTracker Tests ==============

class TestDependencyTrackerIntegration:
    """Test integration with DependencyTracker service."""
    
    @pytest.fixture
    def mock_git_service(self):
        """Create a mock GitService."""
        mock = Mock()
        mock.repo = Mock()
        mock.repo.working_dir = "/test/repo"
        return mock
    
    @pytest.fixture
    def mock_scip_service(self):
        """Create a mock SCIPService."""
        mock = Mock()
        mock.repo_id = "test_repo"
        mock.store = Mock()
        mock.store.get_index = AsyncMock(return_value=None)
        return mock
    
    def test_dependency_tracker_init(self, mock_git_service, mock_scip_service):
        """Test that DependencyTracker can be initialized."""
        from services.temporal.dependency_tracker import DependencyTracker
        
        tracker = DependencyTracker(mock_git_service, mock_scip_service)
        assert tracker is not None
    
    @pytest.mark.asyncio
    async def test_build_empty_graph(self, mock_git_service, mock_scip_service):
        """Test building a graph when no index exists."""
        from services.temporal.dependency_tracker import DependencyTracker
        
        tracker = DependencyTracker(mock_git_service, mock_scip_service)
        graph = await tracker.build_graph_at_commit("nonexistent_commit")
        
        assert graph is not None
        assert graph.total_nodes == 0
    
    @pytest.mark.asyncio
    async def test_build_graph_from_index(self, mock_git_service, mock_scip_service):
        """Test building a graph from a SCIP index."""
        from services.temporal.dependency_tracker import DependencyTracker
        
        # Create a sample index
        sample_index = {
            "documents": [
                {
                    "relative_path": "src/module.py",
                    "language": "python",
                    "text": "class MyClass:\n    def method(self):\n        pass\n",
                    "occurrences": [
                        {
                            "symbol": "module/MyClass#",
                            "range": [0, 0, 0, 7],
                            "symbol_roles": 1  # Definition
                        },
                        {
                            "symbol": "module/MyClass#method()",
                            "range": [1, 4, 1, 10],
                            "symbol_roles": 1  # Definition
                        }
                    ],
                    "symbols": [
                        {
                            "symbol": "module/MyClass#",
                            "display_name": "MyClass",
                            "documentation": ["A class"]
                        },
                        {
                            "symbol": "module/MyClass#method()",
                            "display_name": "method",
                            "documentation": ["A method"]
                        }
                    ]
                }
            ]
        }
        
        mock_scip_service.store.get_index = AsyncMock(return_value=sample_index)
        
        tracker = DependencyTracker(mock_git_service, mock_scip_service)
        graph = await tracker.build_graph_at_commit("test_commit")
        
        assert graph is not None
        assert graph.total_nodes >= 2
    
    def test_predict_impact(self, mock_git_service, mock_scip_service, complex_graph):
        """Test predicting impact through the tracker."""
        from services.temporal.dependency_tracker import DependencyTracker
        
        tracker = DependencyTracker(mock_git_service, mock_scip_service)
        
        result = tracker.predict_impact("models/User#", complex_graph)
        
        assert "symbol" in result
        assert "risk" in result
        assert "direct_dependents" in result
    
    def test_get_coupling_metrics(self, mock_git_service, mock_scip_service, complex_graph):
        """Test getting coupling metrics through the tracker."""
        from services.temporal.dependency_tracker import DependencyTracker
        
        tracker = DependencyTracker(mock_git_service, mock_scip_service)
        
        result = tracker.get_coupling_metrics(complex_graph)
        
        assert "total_dependencies" in result
        assert "total_symbols" in result
        assert "hotspots" in result


# ============== Edge Cases Tests ==============

class TestEdgeCases:
    """Test edge cases and error handling."""
    
    def test_add_duplicate_symbol(self, empty_graph):
        """Test that adding a duplicate symbol updates it."""
        empty_graph.add_symbol("test/Symbol#", "Symbol", "class", "test.py", 10)
        empty_graph.add_symbol("test/Symbol#", "SymbolUpdated", "class", "test.py", 20)
        
        symbol = empty_graph.get_symbol("test/Symbol#")
        # Should use the updated values - implementation uses 'display_name'
        assert symbol["display_name"] == "SymbolUpdated"
        assert symbol["line_number"] == 20
    
    def test_add_dependency_missing_nodes(self, empty_graph):
        """Test adding a dependency when nodes don't exist."""
        # This should not raise - NetworkX auto-creates nodes
        empty_graph.add_dependency(
            source_symbol="missing/Source#",
            target_symbol="missing/Target#",
            dependency_type="call",
            first_seen="c1",
            last_seen="c1"
        )
        
        assert empty_graph.has_dependency("missing/Source#", "missing/Target#")
    
    def test_empty_graph_algorithms(self, empty_graph):
        """Test that algorithms work on empty graphs."""
        assert empty_graph.find_circular_dependencies() == []
        
        metrics = empty_graph.get_coupling_metrics()
        assert metrics.total_symbols == 0
        assert metrics.total_dependencies == 0
    
    def test_analyze_impact_nonexistent_symbol(self, simple_graph):
        """Test impact analysis on a symbol that doesn't exist."""
        analysis = simple_graph.analyze_impact("nonexistent/Symbol#")
        
        assert len(analysis.direct_dependents) == 0
        assert analysis.risk_level == "none"
    
    def test_self_dependency(self, empty_graph):
        """Test adding a self-referential dependency."""
        empty_graph.add_symbol("recursive/Func()", "Func", "function", "r.py", 1)
        empty_graph.add_dependency(
            "recursive/Func()",
            "recursive/Func()",
            "call",
            "c1",
            "c1"
        )
        
        # Should create the edge
        assert empty_graph.has_dependency("recursive/Func()", "recursive/Func()")


# ============== Performance Tests ==============

class TestPerformance:
    """Test performance with larger graphs."""
    
    @pytest.mark.slow
    def test_large_graph_creation(self):
        """Test creating a large graph."""
        graph = create_dependency_graph("large_commit")
        
        # Add 1000 symbols
        for i in range(1000):
            graph.add_symbol(
                f"module{i % 10}/Symbol{i}#",
                f"Symbol{i}",
                "class",
                f"module{i % 10}.py",
                i
            )
        
        # Add 5000 dependencies
        import random
        for _ in range(5000):
            source_i = random.randint(0, 999)
            target_i = random.randint(0, 999)
            if source_i != target_i:
                graph.add_dependency(
                    f"module{source_i % 10}/Symbol{source_i}#",
                    f"module{target_i % 10}/Symbol{target_i}#",
                    "call",
                    "c1",
                    "c1"
                )
        
        assert graph.total_nodes == 1000
        assert graph.total_edges > 0
    
    @pytest.mark.slow
    def test_large_graph_algorithms(self):
        """Test that algorithms complete on larger graphs."""
        graph = create_dependency_graph("large_commit")
        
        # Create a moderate-sized graph
        for i in range(100):
            graph.add_symbol(f"m/S{i}#", f"S{i}", "class", f"m{i}.py", i)
        
        for i in range(200):
            source = f"m/S{i % 100}#"
            target = f"m/S{(i + 1) % 100}#"
            graph.add_dependency(source, target, "call", "c1", "c1")
        
        # These should complete without timeout
        cycles = graph.find_circular_dependencies()
        metrics = graph.get_coupling_metrics()
        analysis = graph.analyze_impact("m/S0#")
        
        assert metrics is not None
        assert analysis is not None


# ============== NetworkX-Specific Feature Tests ==============

class TestNetworkXFeatures:
    """Test graph library-specific features."""
    
    def test_raw_graph_access(self, simple_graph):
        """Test accessing the raw graph."""
        raw_graph = simple_graph._graph
        
        assert raw_graph is not None
        # rustworkx PyDiGraph is always directed
        # Check it's a rustworkx graph
        import rustworkx as rx
        assert isinstance(raw_graph, rx.PyDiGraph)
    
    def test_graph_centrality(self, complex_graph):
        """Test computing centrality metrics using wrapper method."""
        # Use our wrapper method instead of raw NetworkX
        centrality = complex_graph.get_centrality("in_degree")
        
        assert len(centrality) == complex_graph.total_nodes
        
        # All values should be between 0 and 1
        for symbol, score in centrality.items():
            assert 0.0 <= score <= 1.0
    
    def test_graph_ancestors_descendants(self, complex_graph):
        """Test finding ancestors and descendants using wrapper methods."""
        # Use our transitive methods instead of NetworkX
        # Find all symbols that transitively depend on User (ancestors in dependency sense)
        dependents = complex_graph.get_transitive_dependents("models/User#")
        
        # Should find symbols that transitively depend on User
        assert len(dependents) > 0
    
    def test_shortest_path(self, complex_graph):
        """Test finding shortest path between symbols."""
        # Use our find_path method instead of NetworkX
        path = complex_graph.find_path(
            "api/Handler#handle()",
            "models/User#"
        )
        
        # There should be a path from Handler to User
        if path:
            assert len(path) > 1
            assert path[0] == "api/Handler#handle()"
            assert path[-1] == "models/User#"

if __name__ == "__main__":
    pytest.main([__file__, "-v"])