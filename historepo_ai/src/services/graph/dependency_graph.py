"""
Dependency graph for symbol analysis.

Uses rustworkx (5-50x faster) with NetworkX fallback.

ARCHITECTURAL FOCUS:
This graph is designed to contain ONLY architecturally meaningful symbols:
- module, class, function, method

Filtering happens at INGESTION time in DependencyTracker, so all query
methods return clean, meaningful results without additional filtering.

DUAL GRAPH ARCHITECTURE (NEW):
- _graph: Main dependency graph (all edge types)
- _inheritance_graph: Inheritance-only subgraph for O(1) subclass queries
"""
import logging
import sys
from typing import Dict, List, Optional, Set, Tuple, Any, Iterator
from dataclasses import dataclass, field
from collections import defaultdict

from models.edge_types import EdgeType
from models.package_schema import COUPLING_NORMALIZER

logger = logging.getLogger(__name__)

# Try rustworkx first (preferred), fall back to networkx
try:
    import rustworkx as rx
    HAS_RUSTWORKX = True
except ImportError:
    HAS_RUSTWORKX = False
    rx = None

# Fallback to NetworkX if rustworkx not available
try:
    import networkx as nx
    HAS_NETWORKX = True
except ImportError:
    HAS_NETWORKX = False
    nx = None

# Export flag for compatibility
HAS_GRAPH_LIBRARY = HAS_RUSTWORKX or HAS_NETWORKX

# Re-export for backward compatibility (but no longer used for filtering)
HAS_NETWORKX_GRAPH = HAS_GRAPH_LIBRARY


@dataclass
class CouplingMetrics:
    """Metrics about code coupling in the dependency graph."""
    total_symbols: int
    total_dependencies: int
    average_in_degree: float
    average_out_degree: float
    max_in_degree: int
    max_out_degree: int
    most_depended_on: List[Dict[str, Any]] = field(default_factory=list)
    most_dependent: List[Dict[str, Any]] = field(default_factory=list)
    hotspots: List[str] = field(default_factory=list)


@dataclass
class ImpactAnalysis:
    """Analysis of the impact of changing a symbol."""
    symbol_id: str
    display_name: str
    direct_dependents: int
    transitive_dependents: int
    affected_files: List[str]
    risk_level: str  # "critical", "high", "medium", "low", "none"
    risk_score: float  # 0.0 to 1.0
    dependents_by_type: Dict[str, int] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)


@dataclass
class DependencyEdge:
    """Represents a dependency between two symbols."""
    source: str
    target: str
    dependency_type: str = "reference"
    source_file: str = ""
    source_line: int = 0


class RustworkxDependencyGraph:
    """
    High-performance dependency graph using rustworkx or networkx.
    """
    
    ARCHITECTURAL_FOCUS = """
    This graph contains only architecturally meaningful symbols
    (classes, functions, methods, modules). Filtering is done at
    ingestion time by DependencyTracker, so all methods return
    clean results without additional filtering.
    """
    
    DUAL_GRAPH_ARCHITECTURE = """
    - _graph: Primary graph containing ALL dependencies
    - _inheritance_graph: Subset containing only inheritance edges
    
    The inheritance graph enables O(V+E) subclass queries which is
    critical for breaking change detection (modifying a base class
    with 12 subclasses is far more dangerous than one with 12 callers).
    """
    
    def __init__(self, commit_hash: str = ""):
        self.commit_hash = commit_hash
        
        # Create the primary graph
        if HAS_RUSTWORKX:
            self._graph = rx.PyDiGraph()
            self._inheritance_graph = rx.PyDiGraph()  # NEW: Inheritance-only graph
        elif HAS_NETWORKX:
            self._graph = nx.DiGraph()
            self._inheritance_graph = nx.DiGraph()  # NEW
        else:
            raise ImportError("No graph library available (rustworkx or networkx)")
        
        # Symbol ID to graph index mapping (main graph)
        self._symbol_to_idx: Dict[str, int] = {}
        self._idx_to_symbol: Dict[int, str] = {}
        
        # NEW: Inheritance graph mappings (may have different indices)
        self._inheritance_symbol_to_idx: Dict[str, int] = {}
        self._inheritance_idx_to_symbol: Dict[int, str] = {}
        
        # Package graph (Option B: separate graph, parallel to _inheritance_graph)
        if HAS_RUSTWORKX:
            self._package_graph = rx.PyDiGraph()
        elif HAS_NETWORKX:
            self._package_graph = nx.DiGraph()

        # Package graph index mappings
        self._pkg_id_to_idx: Dict[str, int] = {}
        self._pkg_idx_to_id: Dict[int, str] = {}

        # Lookup caches
        self._file_to_package: Dict[str, str] = {}
        self._package_info: Dict[str, Dict[str, Any]] = {}  # package_id -> metadata

        # Caches (invalidated on modification)
        self._hotspots_cache: Optional[List[str]] = None
        self._circular_deps_cache: Optional[List[Tuple[str, str]]] = None
        self._subclasses_cache: Dict[str, List[str]] = {}  # NEW: Subclass cache
    
    @property
    def total_nodes(self) -> int:
        """Total number of symbols in the graph."""
        if HAS_RUSTWORKX:
            return self._graph.num_nodes()
        return self._graph.number_of_nodes()
    
    @property
    def total_edges(self) -> int:
        """Total number of dependencies in the graph."""
        if HAS_RUSTWORKX:
            return self._graph.num_edges()
        return self._graph.number_of_edges()
    
    @property
    def inheritance_edge_count(self) -> int:
        """Total number of inheritance relationships."""
        if HAS_RUSTWORKX:
            return self._inheritance_graph.num_edges()
        return self._inheritance_graph.number_of_edges()
    
    def _is_external_symbol(self, symbol_id: str) -> bool:
        """
        Check if a symbol is external (from stdlib or third-party).

        External symbols are "Boundary Nodes" - we track inheritance TO them
        but don't traverse INTO their hierarchy.

        Examples:
            Local:    "scip-python python . 1.0.0 `myapp.models`/User#"
            External: "scip-python python pydantic 1.0 `pydantic`/BaseModel#"
        """
        # Python local project symbols
        if symbol_id.startswith("scip-python python . "):
            return False
        if symbol_id.startswith("scip-python python local"):
            return False

        # TypeScript / JavaScript project workspace symbols
        _TS_RUNTIME = (
            "scip-typescript npm typescript ",
            "scip-typescript npm @types/",
            "scip-javascript npm typescript ",
        )
        if symbol_id.startswith(("scip-typescript npm ", "scip-javascript npm ")):
            for rt in _TS_RUNTIME:
                if symbol_id.startswith(rt):
                    return True  # runtime/stdlib = external
            return False  # workspace package = local

        # Local variable references
        if symbol_id.startswith("local "):
            return False

        # Everything else (Python stdlib, third-party) is external
        return True
    
    def add_symbol(
        self,
        symbol_id: str,
        name: str = "",
        kind: str = "unknown",
        file_path: str = "",
        line_number: int = 0,
        category: str = "unknown",
        qualified_name: str = "",
        module_path: str = "",
        visibility: str = "public",
        documentation: str = "",
        project_root: str = "",
    ) -> int:
        """
        Add a symbol (node) to the graph.
        
        Note: Filtering should be done by the caller (DependencyTracker).
        This method adds whatever it's given.
        """
        if symbol_id in self._symbol_to_idx:
            return self._symbol_to_idx[symbol_id]
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        
        # Check if external (for boundary node flagging)
        is_external = self._is_external_symbol(symbol_id)
        
        node_data = {
            "symbol_id": symbol_id,
            "display_name": name or self._extract_display_name(symbol_id),
            "kind": kind,
            "category": category if category != "unknown" else ("external" if is_external else category),
            "file_path": file_path,
            "line_number": line_number,
            "qualified_name": qualified_name,
            "module_path": module_path,
            "visibility": visibility,
            "documentation": documentation,
            "is_external": is_external,  # Flag for boundary nodes
            "project_root": project_root,  # Sub-project identifier for boundary enforcement
        }
        
        if HAS_RUSTWORKX:
            idx = self._graph.add_node(node_data)
        else:
            idx = len(self._symbol_to_idx)
            self._graph.add_node(idx, **node_data)
        
        self._symbol_to_idx[symbol_id] = idx
        self._idx_to_symbol[idx] = symbol_id
        
        return idx
    
    def update_symbol(
        self,
        symbol_id: str,
        name: str = None,
        kind: str = None,
        file_path: str = None,
        line_number: int = None,
        category: str = None,
        qualified_name: str = None,
        module_path: str = None,
        visibility: str = None,
        documentation: str = None,
        signature: str = None
    ) -> bool:
        """Update an existing symbol's attributes."""
        if symbol_id not in self._symbol_to_idx:
            return False
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            current_data = self._graph[idx]
        else:
            current_data = dict(self._graph.nodes[idx])
        
        # Update only provided fields
        if name is not None:
            current_data["display_name"] = name
        if kind is not None:
            current_data["kind"] = kind
        if file_path is not None:
            current_data["file_path"] = file_path
        if line_number is not None:
            current_data["line_number"] = line_number
        if category is not None:
            current_data["category"] = category
        if qualified_name is not None:
            current_data["qualified_name"] = qualified_name
        if module_path is not None:
            current_data["module_path"] = module_path
        if visibility is not None:
            current_data["visibility"] = visibility
        if documentation is not None:
            current_data["documentation"] = documentation
        if signature is not None:
            current_data["signature"] = signature
        
        if HAS_RUSTWORKX:
            self._graph[idx] = current_data
        else:
            for key, value in current_data.items():
                self._graph.nodes[idx][key] = value
        
        return True
    
    def add_dependency(
        self,
        source_symbol: str,
        target_symbol: str,
        dependency_type: str = "reference",
        source_file: str = "",
        source_line: int = 0,
        source_column: int = 0,
        classification_source: str = "",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        Add a dependency (edge) between two symbols.

        Also adds to inheritance graph if dependency_type is "inheritance".

        Note: Both symbols must already exist in the graph.

        Args:
            metadata: Additional metadata to store on the edge (e.g.,
                      edge_types_aggregated on DEPENDS_ON edges).
        """
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False

        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()  # NEW: Invalidate subclass cache

        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]

        edge_data = {
            "dependency_type": dependency_type,
            "source_file": source_file,
            "source_line": source_line,
            "source_column": source_column,
            "classification_source": classification_source,
        }
        if metadata:
            edge_data.update(metadata)
        
        if HAS_RUSTWORKX:
            self._graph.add_edge(source_idx, target_idx, edge_data)
        else:
            self._graph.add_edge(source_idx, target_idx, **edge_data)
        
        # If inheritance or overrides edge, add to inheritance graph
        if dependency_type in (EdgeType.INHERITANCE, EdgeType.OVERRIDES):
            self._add_to_inheritance_graph(source_symbol, target_symbol)

        return True
    
    def _add_to_inheritance_graph(self, child: str, parent: str):
        """
        Add inheritance relationship: child extends parent.
        
        Edge direction: child -> parent (child depends on parent)
        This allows us to find all subclasses by finding predecessors.
        """
        # Ensure nodes exist in inheritance graph
        for symbol in [child, parent]:
            if symbol not in self._inheritance_symbol_to_idx:
                idx = len(self._inheritance_symbol_to_idx)
                is_external = self._is_external_symbol(symbol)
                
                node_data = {
                    "symbol_id": symbol,
                    "display_name": self._extract_display_name(symbol),
                    "is_external": is_external  # Boundary node flag
                }
                
                if HAS_RUSTWORKX:
                    actual_idx = self._inheritance_graph.add_node(node_data)
                else:
                    actual_idx = idx
                    self._inheritance_graph.add_node(actual_idx, **node_data)
                
                self._inheritance_symbol_to_idx[symbol] = actual_idx
                self._inheritance_idx_to_symbol[actual_idx] = symbol
        
        # Add edge: child -> parent
        child_idx = self._inheritance_symbol_to_idx[child]
        parent_idx = self._inheritance_symbol_to_idx[parent]
        
        if HAS_RUSTWORKX:
            self._inheritance_graph.add_edge(child_idx, parent_idx, {})
        else:
            self._inheritance_graph.add_edge(child_idx, parent_idx)
        
        # Invalidate subclasses cache
        self._subclasses_cache.clear()
    
    def get_subclasses(self, symbol_id: str, include_external: bool = False) -> List[str]:
        """
        Get all classes that inherit from this symbol (direct + transitive).
        
        Uses inheritance graph for O(V+E) traversal.
        Stops at external boundary nodes unless include_external=True.
        
        Args:
            symbol_id: The parent class to find subclasses of
            include_external: If True, include external classes in results
            
        Returns:
            List of symbol IDs that are subclasses
        """
        cache_key = f"{symbol_id}:{include_external}"
        if cache_key in self._subclasses_cache:
            return self._subclasses_cache[cache_key]
        
        if symbol_id not in self._inheritance_symbol_to_idx:
            return []
        
        parent_idx = self._inheritance_symbol_to_idx[symbol_id]
        subclasses = []
        
        # BFS to find all nodes that point TO this parent (its children/subclasses)
        visited = set()
        queue = [parent_idx]
        
        while queue:
            current = queue.pop(0)
            
            # Get nodes that point to current (its children/subclasses)
            if HAS_RUSTWORKX:
                predecessors = list(self._inheritance_graph.predecessor_indices(current))
            else:
                predecessors = list(self._inheritance_graph.predecessors(current))
            
            for pred_idx in predecessors:
                if pred_idx in visited:
                    continue
                visited.add(pred_idx)
                
                child_symbol = self._inheritance_idx_to_symbol.get(pred_idx)
                if not child_symbol:
                    continue
                
                # Check boundary node
                if HAS_RUSTWORKX:
                    node_data = self._inheritance_graph[pred_idx]
                else:
                    node_data = dict(self._inheritance_graph.nodes[pred_idx])
                
                if node_data.get("is_external", False) and not include_external:
                    continue
                
                subclasses.append(child_symbol)
                queue.append(pred_idx)
        
        self._subclasses_cache[cache_key] = subclasses
        return subclasses
    
    def get_inheritance_depth(self, symbol_id: str) -> int:
        """Get depth in inheritance hierarchy (0 = no parents tracked)."""
        if symbol_id not in self._inheritance_symbol_to_idx:
            return 0
        
        idx = self._inheritance_symbol_to_idx[symbol_id]
        
        # Count successors (parents) - traverse up the hierarchy
        depth = 0
        visited = set()
        current = [idx]
        
        while current:
            next_level = []
            for node in current:
                if node in visited:
                    continue
                visited.add(node)
                
                if HAS_RUSTWORKX:
                    parents = list(self._inheritance_graph.successor_indices(node))
                else:
                    parents = list(self._inheritance_graph.successors(node))
                
                if parents:
                    depth += 1
                    next_level.extend(parents)
            current = next_level
        
        return depth

    # ==================== Structural Edge Query Methods ====================

    def get_contained_symbols(self, symbol_id: str) -> List[str]:
        """
        Get symbols directly contained by this symbol via CONTAINS edges.

        For a module: returns classes and top-level functions
        For a class: returns methods and nested functions
        For a function/method: returns nothing (no containment)

        # TODO(perf): This method is O(E) per call due to edge iteration.
        # Acceptable for V1 (Deep History) which queries specific hotspots.
        # For V2, index edges by type at construction time for O(1) lookup.
        """
        result = []
        if symbol_id not in self._symbol_to_idx:
            return result

        idx = self._symbol_to_idx[symbol_id]
        if HAS_RUSTWORKX:
            for succ_idx in self._graph.successor_indices(idx):
                edge_data = self._graph.get_edge_data(idx, succ_idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.CONTAINS:
                    succ_symbol = self._idx_to_symbol.get(succ_idx)
                    if succ_symbol:
                        result.append(succ_symbol)
        else:
            for succ_idx in self._graph.successors(idx):
                edge_data = self._graph.get_edge_data(idx, succ_idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.CONTAINS:
                    succ_symbol = self._idx_to_symbol.get(succ_idx)
                    if succ_symbol:
                        result.append(succ_symbol)
        return result

    def get_container(self, symbol_id: str) -> Optional[str]:
        """
        Get the symbol that contains this symbol (its enclosing scope).

        For a method: returns its class
        For a class: returns its module
        For a module: returns None

        # TODO(perf): O(E) per call. See get_contained_symbols TODO.
        """
        if symbol_id not in self._symbol_to_idx:
            return None

        idx = self._symbol_to_idx[symbol_id]
        if HAS_RUSTWORKX:
            for pred_idx in self._graph.predecessor_indices(idx):
                edge_data = self._graph.get_edge_data(pred_idx, idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.CONTAINS:
                    return self._idx_to_symbol.get(pred_idx)
        else:
            for pred_idx in self._graph.predecessors(idx):
                edge_data = self._graph.get_edge_data(pred_idx, idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.CONTAINS:
                    return self._idx_to_symbol.get(pred_idx)
        return None

    def get_overrides(self, method_symbol_id: str) -> List[str]:
        """
        Get all methods that override this method (in subclasses).

        Returns symbol_ids of override methods. These are methods
        where an OVERRIDES edge points FROM the override TO this method.

        # TODO(perf): O(E) per call. See get_contained_symbols TODO.
        """
        overrides = []
        if method_symbol_id not in self._symbol_to_idx:
            return overrides

        idx = self._symbol_to_idx[method_symbol_id]
        if HAS_RUSTWORKX:
            for pred_idx in self._graph.predecessor_indices(idx):
                edge_data = self._graph.get_edge_data(pred_idx, idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.OVERRIDES:
                    pred_symbol = self._idx_to_symbol.get(pred_idx)
                    if pred_symbol:
                        overrides.append(pred_symbol)
        else:
            for pred_idx in self._graph.predecessors(idx):
                edge_data = self._graph.get_edge_data(pred_idx, idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.OVERRIDES:
                    pred_symbol = self._idx_to_symbol.get(pred_idx)
                    if pred_symbol:
                        overrides.append(pred_symbol)
        return overrides

    def get_overridden_method(self, method_symbol_id: str) -> Optional[str]:
        """
        Get the base method that this method overrides.

        Returns the symbol_id of the base method, or None if this
        method doesn't override anything.
        """
        if method_symbol_id not in self._symbol_to_idx:
            return None

        idx = self._symbol_to_idx[method_symbol_id]
        if HAS_RUSTWORKX:
            for succ_idx in self._graph.successor_indices(idx):
                edge_data = self._graph.get_edge_data(idx, succ_idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.OVERRIDES:
                    return self._idx_to_symbol.get(succ_idx)
        else:
            for succ_idx in self._graph.successors(idx):
                edge_data = self._graph.get_edge_data(idx, succ_idx)
                if edge_data and edge_data.get("dependency_type") == EdgeType.OVERRIDES:
                    return self._idx_to_symbol.get(succ_idx)
        return None

    def get_class_methods(self, class_symbol_id: str) -> List[str]:
        """
        Get all methods defined in this class.

        Convenience method: filters get_contained_symbols() to
        only return symbols with kind == "method".
        """
        contained = self.get_contained_symbols(class_symbol_id)
        return [
            s for s in contained
            if self.get_symbol(s).get("kind") == "method"
        ]

    def get_public_api_surface(self, symbol_id: str) -> List[str]:
        """
        Get the public API surface of a symbol.

        For a class: public methods and attributes
        For a module: public classes and functions

        Filters contained symbols by visibility == "public".
        """
        contained = self.get_contained_symbols(symbol_id)
        return [
            s for s in contained
            if self.get_symbol(s).get("visibility") == "public"
        ]

    # ==================== Package Graph Methods ====================

    def build_package_graph(self, package_data: "PackageGraphData") -> None:
        """
        Populate the package graph from discovery results.

        Called once after _build_graph_from_index() completes all symbol
        nodes and edges. This mirrors how _inheritance_graph is populated
        during add_dependency() -- except package graph is batch-built
        from the PackageGraphData output.

        Args:
            package_data: Result from discover_packages_and_build_graph_data()
        """
        # Store file-to-package mapping for fast lookups
        self._file_to_package = dict(package_data.file_to_package)

        # Create PACKAGE nodes
        for pkg_id, pkg_info in package_data.packages.items():
            node_data = {
                # Core fields (populated now)
                "package_id": pkg_id,
                "package_path": pkg_info.package_path,
                "language": pkg_info.language,
                "domain": pkg_info.domain,
                "parent_package_id": pkg_info.parent_package_id,
                "symbol_count": len(package_data.containment.get(pkg_id, set())),
                # Reserved slots (explicit defaults)
                "visibility": "public",
                "stability": "stable",
                "is_generated": False,
            }
            self._package_info[pkg_id] = node_data

            if HAS_RUSTWORKX:
                idx = self._package_graph.add_node(node_data)
            else:
                idx = len(self._pkg_id_to_idx)
                self._package_graph.add_node(idx, **node_data)

            self._pkg_id_to_idx[pkg_id] = idx
            self._pkg_idx_to_id[idx] = pkg_id

        # Create DEPENDS_ON edges between packages
        for (source_pkg, target_pkg), edge_meta in package_data.cross_package_edges.items():
            if source_pkg not in self._pkg_id_to_idx or target_pkg not in self._pkg_id_to_idx:
                continue

            source_idx = self._pkg_id_to_idx[source_pkg]
            target_idx = self._pkg_id_to_idx[target_pkg]

            edge_data = {"dependency_type": "depends_on"}
            edge_data.update(edge_meta)

            if HAS_RUSTWORKX:
                self._package_graph.add_edge(source_idx, target_idx, edge_data)
            else:
                self._package_graph.add_edge(source_idx, target_idx, **edge_data)

        # Log coupling strength distribution for normalizer calibration
        if package_data.cross_package_edges:
            strengths = [
                meta.get("coupling_strength", 0.0)
                for meta in package_data.cross_package_edges.values()
            ]
            if strengths:
                avg = sum(strengths) / len(strengths)
                logger.debug(
                    f"[PackageGraph] Coupling strengths: "
                    f"min={min(strengths):.2f}, avg={avg:.2f}, max={max(strengths):.2f}, "
                    f"n={len(strengths)}"
                )
                # Warn if distribution suggests normalizer is miscalibrated
                saturated = sum(1 for s in strengths if s >= 1.0) / len(strengths)
                negligible = sum(1 for s in strengths if s < 0.1) / len(strengths)
                if saturated > 0.8:
                    logger.warning(
                        f"[PackageGraph] {saturated:.0%} of coupling strengths are saturated at 1.0. "
                        f"COUPLING_NORMALIZER ({COUPLING_NORMALIZER}) may be too low."
                    )
                elif negligible > 0.8:
                    logger.warning(
                        f"[PackageGraph] {negligible:.0%} of coupling strengths are below 0.1. "
                        f"COUPLING_NORMALIZER ({COUPLING_NORMALIZER}) may be too high."
                    )

        logger.info(
            f"[PackageGraph] Built: {len(self._pkg_id_to_idx)} packages, "
            f"{self._package_graph.num_edges() if HAS_RUSTWORKX else self._package_graph.number_of_edges()} depends_on edges"
        )

    @property
    def package_count(self) -> int:
        """Number of packages in the package graph."""
        if HAS_RUSTWORKX:
            return self._package_graph.num_nodes()
        return self._package_graph.number_of_nodes()

    @property
    def package_edge_count(self) -> int:
        """Number of DEPENDS_ON edges between packages."""
        if HAS_RUSTWORKX:
            return self._package_graph.num_edges()
        return self._package_graph.number_of_edges()

    def get_package_for_file(self, file_path: str) -> Optional[str]:
        """Get the package_id for a given file path."""
        return self._file_to_package.get(file_path)

    def get_package_for_symbol(self, symbol_id: str) -> Optional[str]:
        """Get the package_id for a given symbol."""
        data = self.get_symbol(symbol_id)
        if data:
            return self._file_to_package.get(data.get("file_path", ""))
        return None

    def get_package_info(self, package_id: str) -> Optional[Dict[str, Any]]:
        """Get metadata for a package."""
        return self._package_info.get(package_id)

    def get_package_dependencies(self, package_id: str) -> List[Dict[str, Any]]:
        """
        Get packages that this package depends on.

        Returns list of dicts: [{"package_id": ..., "edge_types": {"call": N}, "total": N}, ...]
        """
        if package_id not in self._pkg_id_to_idx:
            return []

        pkg_idx = self._pkg_id_to_idx[package_id]
        deps = []

        if HAS_RUSTWORKX:
            for succ_idx in self._package_graph.successor_indices(pkg_idx):
                edge_data = self._package_graph.get_edge_data(pkg_idx, succ_idx)
                target_id = self._pkg_idx_to_id.get(succ_idx, "")
                if target_id and edge_data:
                    deps.append({
                        "package_id": target_id,
                        "edge_types": edge_data.get("edge_types_aggregated", {}),
                        "total": edge_data.get("cross_boundary_edge_count", 0),
                    })
        elif HAS_NETWORKX:
            for succ in self._package_graph.successors(pkg_idx):
                edge_data = self._package_graph.get_edge_data(pkg_idx, succ)
                target_id = self._pkg_idx_to_id.get(succ, "")
                if target_id and edge_data:
                    deps.append({
                        "package_id": target_id,
                        "edge_types": edge_data.get("edge_types_aggregated", {}),
                        "total": edge_data.get("cross_boundary_edge_count", 0),
                    })

        return deps

    def get_package_dependents(self, package_id: str) -> List[Dict[str, Any]]:
        """
        Get packages that depend on this package.

        Returns list of dicts: [{"package_id": ..., "edge_types": {"call": N}, "total": N}, ...]
        """
        if package_id not in self._pkg_id_to_idx:
            return []

        pkg_idx = self._pkg_id_to_idx[package_id]
        deps = []

        if HAS_RUSTWORKX:
            for pred_idx in self._package_graph.predecessor_indices(pkg_idx):
                edge_data = self._package_graph.get_edge_data(pred_idx, pkg_idx)
                source_id = self._pkg_idx_to_id.get(pred_idx, "")
                if source_id and edge_data:
                    deps.append({
                        "package_id": source_id,
                        "edge_types": edge_data.get("edge_types_aggregated", {}),
                        "total": edge_data.get("cross_boundary_edge_count", 0),
                    })
        elif HAS_NETWORKX:
            for pred in self._package_graph.predecessors(pkg_idx):
                edge_data = self._package_graph.get_edge_data(pred, pkg_idx)
                source_id = self._pkg_idx_to_id.get(pred, "")
                if source_id and edge_data:
                    deps.append({
                        "package_id": source_id,
                        "edge_types": edge_data.get("edge_types_aggregated", {}),
                        "total": edge_data.get("cross_boundary_edge_count", 0),
                    })

        return deps

    def get_symbols_in_package(self, package_id: str) -> List[str]:
        """Get all symbol IDs contained in a package."""
        result = []
        for symbol_id, data in self.iter_symbols():
            fp = data.get("file_path", "")
            if self._file_to_package.get(fp) == package_id:
                result.append(symbol_id)
        return result

    def iter_packages(self):
        """Iterate all packages. Yields (package_id, package_data) tuples."""
        for pkg_id, data in self._package_info.items():
            yield pkg_id, data

    def iter_package_dependencies(self):
        """Iterate all DEPENDS_ON edges. Yields (source_pkg, target_pkg, edge_data)."""
        if HAS_RUSTWORKX:
            for edge_idx in self._package_graph.edge_indices():
                endpoints = self._package_graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints:
                    source_idx, target_idx = endpoints
                    source_id = self._pkg_idx_to_id.get(source_idx)
                    target_id = self._pkg_idx_to_id.get(target_idx)
                    edge_data = self._package_graph.get_edge_data_by_index(edge_idx)
                    if source_id and target_id:
                        yield source_id, target_id, edge_data
        elif HAS_NETWORKX:
            for u, v, data in self._package_graph.edges(data=True):
                source_id = self._pkg_idx_to_id.get(u)
                target_id = self._pkg_idx_to_id.get(v)
                if source_id and target_id:
                    yield source_id, target_id, data

    def has_symbol(self, symbol_id: str) -> bool:
        """Check if a symbol exists in the graph."""
        return symbol_id in self._symbol_to_idx
    
    def get_symbol(self, symbol_id: str) -> Optional[Dict[str, Any]]:
        """Get symbol data by ID."""
        if symbol_id not in self._symbol_to_idx:
            return None
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            return dict(self._graph[idx])
        else:
            return dict(self._graph.nodes[idx])
    
    def remove_symbol(self, symbol_id: str) -> bool:
        """
        Remove a symbol (node) from the graph.
        
        Also removes all edges connected to this symbol.
        """
        if symbol_id not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            self._graph.remove_node(idx)
        else:
            self._graph.remove_node(idx)
        
        # Update mappings
        del self._symbol_to_idx[symbol_id]
        del self._idx_to_symbol[idx]
        
        # Also remove from inheritance graph if present
        if symbol_id in self._inheritance_symbol_to_idx:
            inh_idx = self._inheritance_symbol_to_idx[symbol_id]
            if HAS_RUSTWORKX:
                try:
                    self._inheritance_graph.remove_node(inh_idx)
                except Exception:
                    pass
            else:
                try:
                    self._inheritance_graph.remove_node(inh_idx)
                except Exception:
                    pass
            del self._inheritance_symbol_to_idx[symbol_id]
            del self._inheritance_idx_to_symbol[inh_idx]
        
        return True
    
    def remove_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Remove a dependency (edge) from the graph."""
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        # Invalidate caches
        self._hotspots_cache = None
        self._circular_deps_cache = None
        self._subclasses_cache.clear()
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if HAS_RUSTWORKX:
            try:
                edge_indices = self._graph.edge_indices_from_endpoints(source_idx, target_idx)
                if edge_indices:
                    self._graph.remove_edge(edge_indices[0])
            except Exception:
                return False
        else:
            try:
                self._graph.remove_edge(source_idx, target_idx)
            except Exception:
                return False
        
        # Also remove from inheritance graph if present
        if (source_symbol in self._inheritance_symbol_to_idx and 
            target_symbol in self._inheritance_symbol_to_idx):
            inh_source = self._inheritance_symbol_to_idx[source_symbol]
            inh_target = self._inheritance_symbol_to_idx[target_symbol]
            try:
                if HAS_RUSTWORKX:
                    edge_indices = self._inheritance_graph.edge_indices_from_endpoints(inh_source, inh_target)
                    if edge_indices:
                        self._inheritance_graph.remove_edge(edge_indices[0])
                else:
                    self._inheritance_graph.remove_edge(inh_source, inh_target)
            except Exception:
                pass
        
        return True
    
    def has_dependency(self, source_symbol: str, target_symbol: str) -> bool:
        """Check if a dependency exists between two symbols."""
        if source_symbol not in self._symbol_to_idx:
            return False
        if target_symbol not in self._symbol_to_idx:
            return False
        
        source_idx = self._symbol_to_idx[source_symbol]
        target_idx = self._symbol_to_idx[target_symbol]
        
        if HAS_RUSTWORKX:
            return self._graph.has_edge(source_idx, target_idx)
        else:
            return self._graph.has_edge(source_idx, target_idx)
    
    def get_display_name(self, symbol_id: str) -> str:
        """Get the display name for a symbol."""
        data = self.get_symbol(symbol_id)
        if data:
            return data.get("display_name", symbol_id)
        return self._extract_display_name(symbol_id)
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract a human-readable name from a SCIP symbol ID using type-first parsing."""
        from services.scip.scip_symbol_parser import extract_display_name
        return extract_display_name(symbol_id)
    
    def get_dependents(self, symbol_id: str) -> List[str]:
        """Get symbols that depend on this symbol (predecessors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            predecessor_indices = self._graph.predecessor_indices(idx)
            return [self._idx_to_symbol[i] for i in predecessor_indices if i in self._idx_to_symbol]
        else:
            predecessors = self._graph.predecessors(idx)
            return [self._idx_to_symbol[i] for i in predecessors if i in self._idx_to_symbol]
    
    def get_transitive_dependents(self, symbol_id: str, max_depth: int = 10) -> Set[str]:
        """Get all transitive dependents via BFS, stopping at external nodes."""
        if symbol_id not in self._symbol_to_idx:
            return set()
        
        visited = set()
        queue = [(symbol_id, 0)]
        
        while queue:
            current, depth = queue.pop(0)
            if current in visited or depth > max_depth:
                continue
            visited.add(current)
            
            # Stop traversal at external nodes
            symbol_data = self.get_symbol(current)
            if symbol_data and symbol_data.get("is_external", False):
                continue
            
            for dep in self.get_dependents(current):
                if dep not in visited:
                    queue.append((dep, depth + 1))
        
        visited.discard(symbol_id)
        return visited
    
    def get_dependencies(self, symbol_id: str) -> List[str]:
        """Get symbols this symbol depends on (successors)."""
        if symbol_id not in self._symbol_to_idx:
            return []
        
        idx = self._symbol_to_idx[symbol_id]
        
        if HAS_RUSTWORKX:
            successor_indices = self._graph.successor_indices(idx)
            return [self._idx_to_symbol[i] for i in successor_indices if i in self._idx_to_symbol]
        else:
            successors = self._graph.successors(idx)
            return [self._idx_to_symbol[i] for i in successors if i in self._idx_to_symbol]
    
    def get_centrality(self, centrality_type: str = "in_degree") -> Dict[str, float]:
        """Get centrality metrics for all symbols."""
        result = {}
        
        if HAS_RUSTWORKX:
            if centrality_type == "in_degree":
                for idx in self._graph.node_indices():
                    symbol_id = self._idx_to_symbol.get(idx)
                    if symbol_id:
                        result[symbol_id] = float(self._graph.in_degree(idx))
            elif centrality_type == "out_degree":
                for idx in self._graph.node_indices():
                    symbol_id = self._idx_to_symbol.get(idx)
                    if symbol_id:
                        result[symbol_id] = float(self._graph.out_degree(idx))
        else:
            if centrality_type == "in_degree":
                centrality = nx.in_degree_centrality(self._graph)
            elif centrality_type == "out_degree":
                centrality = nx.out_degree_centrality(self._graph)
            else:
                centrality = nx.in_degree_centrality(self._graph)
            
            for idx, value in centrality.items():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    result[symbol_id] = value
        
        return result
    
    def find_hotspots(self, threshold_std: float = 1.5) -> List[str]:
        """
        Find symbols with unusually high in-degree (many dependents).
        """
        if self._hotspots_cache is not None:
            return self._hotspots_cache
        
        if self.total_nodes == 0:
            return []
        
        # Calculate in-degrees
        in_degrees: Dict[str, int] = {}
        
        if HAS_RUSTWORKX:
            for idx in self._graph.node_indices():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
        else:
            for idx in self._graph.nodes():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
        
        if not in_degrees:
            return []
        
        # Calculate threshold
        values = list(in_degrees.values())
        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / len(values)
        std_dev = variance ** 0.5
        threshold = mean + (threshold_std * std_dev)
        
        # Find hotspots
        hotspots = [
            symbol_id for symbol_id, degree in sorted(
                in_degrees.items(), key=lambda x: -x[1]
            )
            if degree >= threshold and degree > 0
        ]
        
        self._hotspots_cache = hotspots
        return hotspots
    
    def find_circular_dependencies(self, limit: int = 50) -> List[Tuple[str, str]]:
        """Find circular dependencies in the graph."""
        if self._circular_deps_cache is not None:
            return self._circular_deps_cache[:limit]
        
        cycles = []
        
        try:
            if HAS_RUSTWORKX:
                simple_cycles = rx.simple_cycles(self._graph)
            else:
                simple_cycles = list(nx.simple_cycles(self._graph))
            
            for cycle in simple_cycles:
                if len(cycles) >= limit:
                    break
                if len(cycle) >= 2:
                    for i in range(len(cycle)):
                        src_idx = cycle[i]
                        tgt_idx = cycle[(i + 1) % len(cycle)]
                        
                        if src_idx in self._idx_to_symbol and tgt_idx in self._idx_to_symbol:
                            src = self._idx_to_symbol[src_idx]
                            tgt = self._idx_to_symbol[tgt_idx]
                            cycles.append((src, tgt))
        except Exception as e:
            print(f"[Graph] Error finding cycles: {e}", file=sys.stderr)
        
        self._circular_deps_cache = cycles
        return cycles[:limit]
    
    def analyze_impact(self, symbol_id: str) -> ImpactAnalysis:
        """Analyze the impact of changing a symbol."""
        if symbol_id not in self._symbol_to_idx:
            return ImpactAnalysis(
                symbol_id=symbol_id,
                display_name=self._extract_display_name(symbol_id),
                direct_dependents=0,
                transitive_dependents=0,
                affected_files=[],
                risk_level="none",
                risk_score=0.0
            )
        
        display_name = self.get_display_name(symbol_id)
        direct = self.get_dependents(symbol_id)
        transitive = self.get_transitive_dependents(symbol_id)
        
        # Get affected files
        affected_files: Set[str] = set()
        for dep in transitive | set(direct):
            data = self.get_symbol(dep)
            if data and data.get("file_path"):
                affected_files.add(data["file_path"])
        
        # NEW: Check for subclasses - inheritance is more severe
        subclasses = self.get_subclasses(symbol_id)
        
        # Calculate risk with inheritance boost
        total_dependents = len(transitive)
        
        if subclasses:
            # Inheritance makes it more severe
            if total_dependents > 10 or len(subclasses) > 5:
                risk_level = "critical"
                risk_score = 1.0
            elif total_dependents > 5 or len(subclasses) > 2:
                risk_level = "high"
                risk_score = 0.8
            else:
                risk_level = "medium"
                risk_score = 0.6
        elif total_dependents > 20:
            risk_level = "critical"
            risk_score = 1.0
        elif total_dependents > 10:
            risk_level = "high"
            risk_score = 0.8
        elif total_dependents > 5:
            risk_level = "medium"
            risk_score = 0.5
        elif total_dependents > 0:
            risk_level = "low"
            risk_score = 0.3
        else:
            risk_level = "none"
            risk_score = 0.0
        
        return ImpactAnalysis(
            symbol_id=symbol_id,
            display_name=display_name,
            direct_dependents=len(direct),
            transitive_dependents=len(transitive),
            affected_files=list(affected_files),
            risk_level=risk_level,
            risk_score=risk_score,
            dependents_by_type={"subclasses": len(subclasses)}  # NEW
        )
    
    def get_coupling_metrics(self) -> CouplingMetrics:
        """Get coupling metrics for the entire graph."""
        if self.total_nodes == 0:
            return CouplingMetrics(
                total_symbols=0,
                total_dependencies=0,
                average_in_degree=0.0,
                average_out_degree=0.0,
                max_in_degree=0,
                max_out_degree=0,
                most_depended_on=[],
                most_dependent=[],
                hotspots=[]
            )
        
        in_degrees: Dict[str, int] = {}
        out_degrees: Dict[str, int] = {}
        
        if HAS_RUSTWORKX:
            for idx in self._graph.node_indices():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
                    out_degrees[symbol_id] = self._graph.out_degree(idx)
        else:
            for idx in self._graph.nodes():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    in_degrees[symbol_id] = self._graph.in_degree(idx)
                    out_degrees[symbol_id] = self._graph.out_degree(idx)
        
        total_in = sum(in_degrees.values())
        total_out = sum(out_degrees.values())
        num_nodes = len(in_degrees)
        
        # Top 10 most depended on (highest in-degree)
        sorted_in = sorted(in_degrees.items(), key=lambda x: -x[1])[:10]
        most_depended_on = [
            {"symbol": s, "display_name": self.get_display_name(s), "count": c}
            for s, c in sorted_in
        ]
        
        # Top 10 most dependent (highest out-degree)
        sorted_out = sorted(out_degrees.items(), key=lambda x: -x[1])[:10]
        most_dependent = [
            {"symbol": s, "display_name": self.get_display_name(s), "count": c}
            for s, c in sorted_out
        ]
        
        return CouplingMetrics(
            total_symbols=num_nodes,
            total_dependencies=self.total_edges,
            average_in_degree=total_in / num_nodes if num_nodes > 0 else 0.0,
            average_out_degree=total_out / num_nodes if num_nodes > 0 else 0.0,
            max_in_degree=max(in_degrees.values()) if in_degrees else 0,
            max_out_degree=max(out_degrees.values()) if out_degrees else 0,
            most_depended_on=most_depended_on,
            most_dependent=most_dependent,
            hotspots=self.find_hotspots()
        )
    
    def get_dependency_insights(self) -> Dict[str, Any]:
        """Get detailed dependency insights."""
        if self.total_nodes == 0:
            return {
                'total_dependencies': 0,
                'cross_module_dependencies': 0,
                'average_deps_per_symbol': 0,
                'cross_module_ratio': 0,
                'high_fan_out_symbols': [],
                'high_fan_in_symbols': [],
                'inheritance_edges': 0  # NEW
            }
        
        total_edges = self.total_edges
        cross_module = 0
        
        for source, target, data in self.iter_dependencies():
            source_data = self.get_symbol(source)
            target_data = self.get_symbol(target)
            
            if source_data and target_data:
                source_file = source_data.get('file_path', '')
                target_file = target_data.get('file_path', '')
                
                if source_file and target_file and source_file != target_file:
                    cross_module += 1
        
        # Find high fan-out
        fan_out: List[Tuple[str, int]] = []
        for symbol_id, _ in self.iter_symbols():
            deps = self.get_dependencies(symbol_id)
            if len(deps) > 5:
                fan_out.append((symbol_id, len(deps)))
        fan_out.sort(key=lambda x: x[1], reverse=True)
        
        # Find high fan-in
        fan_in: List[Tuple[str, int]] = []
        for symbol_id, _ in self.iter_symbols():
            dependents = self.get_dependents(symbol_id)
            if len(dependents) > 5:
                fan_in.append((symbol_id, len(dependents)))
        fan_in.sort(key=lambda x: x[1], reverse=True)
        
        return {
            'total_dependencies': total_edges,
            'cross_module_dependencies': cross_module,
            'average_deps_per_symbol': total_edges / self.total_nodes if self.total_nodes > 0 else 0,
            'cross_module_ratio': cross_module / total_edges if total_edges > 0 else 0,
            'high_fan_out_symbols': [
                {'symbol': s, 'display_name': self.get_display_name(s), 'count': c}
                for s, c in fan_out[:10]
            ],
            'high_fan_in_symbols': [
                {'symbol': s, 'display_name': self.get_display_name(s), 'count': c}
                for s, c in fan_in[:10]
            ],
            'inheritance_edges': self.inheritance_edge_count  # NEW
        }
    
    def iter_symbols(self) -> Iterator[Tuple[str, Dict[str, Any]]]:
        """Iterate over all symbols in the graph."""
        if HAS_RUSTWORKX:
            for idx in self._graph.node_indices():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    yield symbol_id, dict(self._graph[idx])
        else:
            for idx in self._graph.nodes():
                symbol_id = self._idx_to_symbol.get(idx)
                if symbol_id:
                    yield symbol_id, dict(self._graph.nodes[idx])
    
    def iter_dependencies(self) -> Iterator[Tuple[str, str, Dict[str, Any]]]:
        """Iterate over all dependencies in the graph."""
        if HAS_RUSTWORKX:
            for edge_idx in self._graph.edge_indices():
                endpoints = self._graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints:
                    source_idx, target_idx = endpoints
                    source = self._idx_to_symbol.get(source_idx)
                    target = self._idx_to_symbol.get(target_idx)
                    if source and target:
                        edge_data = self._graph.get_edge_data_by_index(edge_idx)
                        yield source, target, dict(edge_data) if edge_data else {}
        else:
            for source_idx, target_idx, data in self._graph.edges(data=True):
                source = self._idx_to_symbol.get(source_idx)
                target = self._idx_to_symbol.get(target_idx)
                if source and target:
                    yield source, target, dict(data)
    
    def _normalize_dependency_type(self, raw: Any) -> str:
        """Normalize dependency type values (string/enum/etc) to a lowercase string."""
        if raw is None:
            return "reference"
        if isinstance(raw, str):
            return raw.lower()
        # Handle enum types
        value = getattr(raw, "value", None)
        if isinstance(value, str):
            return value.lower()
        return str(raw).lower()
    
    def count_edges_by_type(self, symbol_id: str) -> Dict[str, int]:
        """
        Count incoming edges to a symbol grouped by dependency type.
        
        Returns dict like: {"call": 5, "import": 2, "instantiation": 1}
        """
        counts: Dict[str, int] = defaultdict(int)
        
        if not self.has_symbol(symbol_id):
            return dict(counts)
        
        node_idx = self._symbol_to_idx.get(symbol_id)
        if node_idx is None:
            return dict(counts)
        
        # Get incoming edges
        if HAS_RUSTWORKX:
            for pred_idx in self._graph.predecessor_indices(node_idx):
                edge_data = self._graph.get_edge_data(pred_idx, node_idx)
                if edge_data:
                    dep_type = edge_data.get("dependency_type", "unknown")
                    counts[dep_type] += 1
        elif HAS_NETWORKX:
            for pred in self._graph.predecessors(symbol_id):
                edge_data = self._graph.get_edge_data(pred, symbol_id)
                if edge_data:
                    dep_type = edge_data.get("dependency_type", "unknown")
                    counts[dep_type] += 1
        
        return dict(counts)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize graph to dictionary."""
        nodes = []
        for symbol_id, data in self.iter_symbols():
            node_dict = {
                "id": symbol_id,
                "symbol_id": symbol_id,
                "display_name": data.get("display_name", ""),
                "category": data.get("category", "unknown"),
                "kind": data.get("kind", "unknown"),
                "file_path": data.get("file_path", ""),
                "line_number": data.get("line_number", 0),
                "qualified_name": data.get("qualified_name", ""),
                "module_path": data.get("module_path", ""),
                "visibility": data.get("visibility", "public"),
                "documentation": data.get("documentation", ""),
                "is_external": data.get("is_external", False)  # NEW
            }
            nodes.append(node_dict)
        
        edges = []
        _CORE_EDGE_KEYS = {"dependency_type", "source_file", "source_line",
                           "source_column", "classification_source"}
        for source, target, data in self.iter_dependencies():
            edge_dict = {
                "source": source,
                "target": target,
                "dependency_type": data.get("dependency_type", "reference"),
                "source_file": data.get("source_file", ""),
                "source_line": data.get("source_line", 0),
                "source_column": data.get("source_column", 0),
                "classification_source": data.get("classification_source", ""),
            }
            # Nest any additional metadata under a single key to prevent
            # collision with future named edge fields
            extra = {k: v for k, v in data.items() if k not in _CORE_EDGE_KEYS}
            if extra:
                edge_dict["metadata"] = extra
            edges.append(edge_dict)
        
        # NEW: Serialize inheritance graph
        inheritance_edges = []
        if HAS_RUSTWORKX:
            for edge_idx in self._inheritance_graph.edge_indices():
                endpoints = self._inheritance_graph.get_edge_endpoints_by_index(edge_idx)
                if endpoints:
                    child_idx, parent_idx = endpoints
                    child = self._inheritance_idx_to_symbol.get(child_idx)
                    parent = self._inheritance_idx_to_symbol.get(parent_idx)
                    if child and parent:
                        inheritance_edges.append({"child": child, "parent": parent})
        else:
            for child_idx, parent_idx in self._inheritance_graph.edges():
                child = self._inheritance_idx_to_symbol.get(child_idx)
                parent = self._inheritance_idx_to_symbol.get(parent_idx)
                if child and parent:
                    inheritance_edges.append({"child": child, "parent": parent})
        
        # Serialize package graph
        package_nodes = []
        for pkg_id, data in self._package_info.items():
            package_nodes.append(data)

        package_edges = []
        for source_id, target_id, edge_data in self.iter_package_dependencies():
            package_edges.append({
                "source": source_id,
                "target": target_id,
                **edge_data,
            })

        file_to_package = dict(self._file_to_package)

        return {
            "commit_hash": self.commit_hash,
            "nodes": nodes,
            "edges": edges,
            "inheritance_edges": inheritance_edges,
            "package_nodes": package_nodes,
            "package_edges": package_edges,
            "file_to_package": file_to_package,
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RustworkxDependencyGraph":
        """Deserialize graph from dictionary."""
        graph = cls(commit_hash=data.get("commit_hash", ""))
        
        for node in data.get("nodes", []):
            graph.add_symbol(
                symbol_id=node.get("symbol_id", node.get("id", "")),
                name=node.get("display_name", ""),
                kind=node.get("kind", "unknown"),
                category=node.get("category", "unknown"),
                file_path=node.get("file_path", ""),
                line_number=node.get("line_number", 0),
                qualified_name=node.get("qualified_name", ""),
                module_path=node.get("module_path", ""),
                visibility=node.get("visibility", "public"),
                documentation=node.get("documentation", "")
            )
        
        for edge in data.get("edges", []):
            graph.add_dependency(
                source_symbol=edge.get("source", ""),
                target_symbol=edge.get("target", ""),
                dependency_type=edge.get("dependency_type", "reference"),
                source_file=edge.get("source_file", ""),
                source_line=edge.get("source_line", 0),
                source_column=edge.get("source_column", 0),
                classification_source=edge.get("classification_source", ""),
                metadata=edge.get("metadata"),  # Un-nest additional metadata
            )
        
        # NEW: Restore inheritance graph
        for ie in data.get("inheritance_edges", []):
            graph._add_to_inheritance_graph(ie["child"], ie["parent"])

        # Restore package graph
        for pkg_data in data.get("package_nodes", []):
            pkg_id = pkg_data.get("package_id", "")
            if not pkg_id:
                continue
            graph._package_info[pkg_id] = pkg_data
            if HAS_RUSTWORKX:
                idx = graph._package_graph.add_node(pkg_data)
            else:
                idx = len(graph._pkg_id_to_idx)
                graph._package_graph.add_node(idx, **pkg_data)
            graph._pkg_id_to_idx[pkg_id] = idx
            graph._pkg_idx_to_id[idx] = pkg_id

        for pkg_edge in data.get("package_edges", []):
            source_id = pkg_edge.get("source", "")
            target_id = pkg_edge.get("target", "")
            if source_id in graph._pkg_id_to_idx and target_id in graph._pkg_id_to_idx:
                s_idx = graph._pkg_id_to_idx[source_id]
                t_idx = graph._pkg_id_to_idx[target_id]
                edge_data = {k: v for k, v in pkg_edge.items() if k not in ("source", "target")}
                if HAS_RUSTWORKX:
                    graph._package_graph.add_edge(s_idx, t_idx, edge_data)
                else:
                    graph._package_graph.add_edge(s_idx, t_idx, **edge_data)

        graph._file_to_package = data.get("file_to_package", {})

        return graph
    
    def to_dependency_graph(self) -> "DependencyGraph":
        """Convert to legacy DependencyGraph type for backward compatibility."""
        from models.temporal_schemas import DependencyGraph as LegacyGraph, DependencyEdge as LegacyEdge, SymbolSnapshot
        
        nodes: Dict[str, SymbolSnapshot] = {}
        edges: List[LegacyEdge] = []
        
        for symbol_id, data in self.iter_symbols():
            nodes[symbol_id] = SymbolSnapshot(
                symbol_id=symbol_id,
                name=data.get("display_name", ""),
                qualified_name=data.get("qualified_name", ""),
                kind=data.get("kind", "unknown"),
                file_path=data.get("file_path", ""),
                line_number=data.get("line_number", 0),
                signature="",
                documentation=data.get("documentation", ""),
                visibility=data.get("visibility", "public"),
                commit_hash=self.commit_hash,
                timestamp=None
            )
        
        for source, target, data in self.iter_dependencies():
            edges.append(LegacyEdge(
                source_symbol=source,
                target_symbol=target,
                dependency_type=data.get("dependency_type", "reference"),
                file_path=data.get("source_file", ""),
                line_number=data.get("source_line", 0)
            ))
        
        return LegacyGraph(
            commit_hash=self.commit_hash,
            edges=edges,
            nodes=nodes,
            hotspots=[self.get_display_name(h) for h in self.find_hotspots()],
            circular_deps=self.find_circular_dependencies()
        )


# ==================== Backward Compatibility Alias ====================
NetworkXDependencyGraph = RustworkxDependencyGraph


# ==================== Factory Function ====================

def create_dependency_graph(
    commit_hash: str = "",
    from_dict: Optional[Dict[str, Any]] = None
) -> RustworkxDependencyGraph:
    """Factory function to create a dependency graph."""
    if from_dict:
        return RustworkxDependencyGraph.from_dict(from_dict)
    return RustworkxDependencyGraph(commit_hash)