"""
Tracks dependency relationships and their evolution over time.

Updated to use NetworkX-based dependency graph and SymbolNameResolver.
"""
import sys
from typing import Dict, List, Optional, Set, Tuple, Any
from collections import defaultdict
from datetime import datetime, timezone

from models.temporal_schemas import (
    DependencyEdge, DependencyGraph, SymbolSnapshot,
    BreakingChangeRisk
)
from services.git_service import GitService

# Import the NetworkX graph from the graph module
from services.graph import (
    NetworkXDependencyGraph, 
    create_dependency_graph,
    ImpactAnalysis,
    CouplingMetrics
)

# Import source resolver
try:
    from .source_resolver import SourceResolver, DocumentSourceResolver
    HAS_SOURCE_RESOLVER = True
except ImportError:
    HAS_SOURCE_RESOLVER = False
    SourceResolver = None
    DocumentSourceResolver = None

# Import unified symbol name resolver
try:
    from .symbol_name_resolver import SymbolNameResolver, ResolvedSymbolInfo, SymbolCategory
    HAS_SYMBOL_NAME_RESOLVER = True
except ImportError:
    HAS_SYMBOL_NAME_RESOLVER = False
    SymbolNameResolver = None
    ResolvedSymbolInfo = None
    SymbolCategory = None


class DependencyTracker:
    """
    Tracks and analyzes code dependencies over time using NetworkX.
    
    This class provides:
    - Building dependency graphs from SCIP indices
    - Tracking dependency evolution across commits
    - Impact analysis for symbol changes
    - Coupling metrics and hotspot detection
    - Human-friendly symbol name resolution
    """
    
    def __init__(self, git_service: GitService, scip_service):
        self.git_service = git_service
        self.scip_service = scip_service
        
        # Cache of graphs by commit hash
        self._graphs: Dict[str, NetworkXDependencyGraph] = {}
        
        # Unified symbol name resolver
        self._name_resolver: Optional[SymbolNameResolver] = None
        
        # Initialize source resolver
        self._source_resolver = None
        self._doc_resolver = None
        
        if HAS_SOURCE_RESOLVER:
            repo_path = str(git_service.repo.working_dir)
            self._source_resolver = SourceResolver(repo_path)
            self._doc_resolver = DocumentSourceResolver(repo_path)
    
    def _get_name_resolver(self, index: Dict[str, Any]) -> Optional[SymbolNameResolver]:
        """Get or create symbol name resolver for an index."""
        if not HAS_SYMBOL_NAME_RESOLVER:
            return None
        
        if self._name_resolver is None:
            repo_path = str(self.git_service.repo.working_dir)
            self._name_resolver = SymbolNameResolver(index, repo_path)
        else:
            # Update with new index data
            self._name_resolver.update_index(index)
        
        return self._name_resolver
    
    async def build_graph_at_commit(
        self, 
        commit_hash: str
    ) -> NetworkXDependencyGraph:
        """
        Build a NetworkX dependency graph for a specific commit.
        
        Args:
            commit_hash: The git commit to build the graph for
            
        Returns:
            NetworkXDependencyGraph with all dependencies from the SCIP index
        """
        # Check cache first
        if commit_hash in self._graphs:
            return self._graphs[commit_hash]
        
        # Get index from store
        index = await self.scip_service.store.get_index(
            self.scip_service.repo_id if hasattr(self.scip_service, 'repo_id') else 'default',
            commit_hash
        )
        
        if not index:
            # Return empty graph if no index
            graph = create_dependency_graph(commit_hash)
            self._graphs[commit_hash] = graph
            return graph
        
        # Build the graph from the index
        graph = self._build_graph_from_index(index, commit_hash)
        
        self._graphs[commit_hash] = graph
        return graph
    
    def _build_graph_from_index(
        self,
        index: Dict[str, Any],
        commit_hash: str
    ) -> NetworkXDependencyGraph:
        """
        Build a NetworkX graph from a SCIP index.
        
        Extracts both symbols (nodes) and dependencies (edges).
        Uses SymbolNameResolver for human-friendly names.
        """
        graph = create_dependency_graph(commit_hash)
        
        # Get name resolver
        name_resolver = self._get_name_resolver(index)
        
        ROLE_DEFINITION = 1 << 0  # 1
        ROLE_IMPORT = 1 << 1      # 2
        
        seen_edges: Set[Tuple[str, str, str, int]] = set()
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            occurrences = doc.get("occurrences", [])
            symbols = doc.get("symbols", [])
            content = doc.get("text", "")
            
            # Build symbol display name map using name resolver
            symbol_display_map = {}
            symbol_info_map = {}
            
            for sym in symbols:
                full_sym = sym.get("symbol", "")
                if full_sym and name_resolver:
                    resolved = name_resolver.resolve(full_sym)
                    symbol_display_map[full_sym] = resolved.display_name
                    symbol_info_map[full_sym] = resolved
                elif full_sym:
                    symbol_display_map[full_sym] = self._extract_display_name(full_sym)
            
            # Resolve names from document source resolver as fallback
            resolved_names = {}
            if self._doc_resolver:
                resolved_names = self._doc_resolver.resolve_document_names(
                    doc, use_text_field=True
                )
            
            # Merge resolved names into symbol_display_map
            for full_sym, display_name in resolved_names.items():
                if full_sym not in symbol_display_map or not symbol_display_map[full_sym]:
                    symbol_display_map[full_sym] = display_name
            
            # Build definitions list for enclosure lookup AND add nodes for definitions
            definitions = []
            for occ in occurrences:
                roles = occ.get("symbol_roles", 0)
                if roles & ROLE_DEFINITION:
                    occ_range = occ.get("range", [0, 0, 0])
                    full_sym = occ.get("symbol", "")
                    
                    # Resolve display name
                    if full_sym in symbol_display_map:
                        display_name = symbol_display_map[full_sym]
                    elif name_resolver:
                        resolved = name_resolver.resolve(full_sym)
                        display_name = resolved.display_name
                        symbol_info_map[full_sym] = resolved
                    else:
                        display_name = self._extract_display_name(full_sym)
                    
                    kind = self._determine_kind_from_symbol(full_sym)
                    
                    definitions.append({
                        "symbol": full_sym,
                        "display_name": display_name,
                        "start_line": occ_range[0] if occ_range else 0,
                        "kind": kind
                    })
                    
                    # Add the definition as a node in the graph
                    qualified_name = display_name
                    category = kind
                    
                    if full_sym in symbol_info_map:
                        info = symbol_info_map[full_sym]
                        qualified_name = getattr(info, 'qualified_name', display_name)
                        category = getattr(info.category, 'value', kind) if hasattr(info, 'category') and info.category else kind
                    
                    graph.add_symbol(
                        symbol_id=full_sym,
                        name=display_name,
                        kind=kind,
                        file_path=file_path,
                        line_number=occ_range[0] if occ_range else 0,
                        qualified_name=qualified_name,
                        category=category
                    )
            
            # Sort by line descending for closest-match lookup
            definitions.sort(key=lambda d: d["start_line"], reverse=True)
            
            # Process occurrences to build edges (references/calls)
            for occ in occurrences:
                roles = occ.get("symbol_roles", 0)
                target_symbol = occ.get("symbol", "")
                occ_range = occ.get("range", [0, 0, 0])
                
                if not target_symbol:
                    continue
                
                # Skip definitions for dependency edges
                if roles & ROLE_DEFINITION:
                    continue
                
                # Find the source symbol (enclosing function/class)
                source_symbol = self._find_enclosing_source_symbol(
                    occ, definitions, file_path, symbol_display_map
                )
                
                # Determine dependency type
                if roles & ROLE_IMPORT:
                    dep_type = "import"
                else:
                    dep_type = "call"
                
                # Create edge key for deduplication
                edge_key = (source_symbol, target_symbol, dep_type, occ_range[0] if occ_range else 0)
                if edge_key in seen_edges:
                    continue
                seen_edges.add(edge_key)
                
                # Get resolved target info
                if target_symbol in symbol_info_map:
                    target_info = symbol_info_map[target_symbol]
                    target_display = target_info.display_name
                    target_qualified = target_info.qualified_name
                    target_category = target_info.category.value if target_info.category else "unknown"
                elif name_resolver:
                    target_info = name_resolver.resolve(target_symbol)
                    target_display = target_info.display_name
                    target_qualified = target_info.qualified_name
                    target_category = target_info.category.value if target_info.category else "unknown"
                elif target_symbol in symbol_display_map:
                    target_display = symbol_display_map[target_symbol]
                    target_qualified = target_display
                    target_category = "unknown"
                else:
                    target_display = self._extract_display_name(target_symbol)
                    target_qualified = target_display
                    target_category = "unknown"
                
                # Add edge with resolved names
                graph.add_dependency(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=dep_type,
                    first_seen=commit_hash,
                    last_seen=commit_hash,
                    strength=1.0,
                    source_file=file_path,
                    source_line=occ_range[0] if occ_range else 0,
                    target_display_name=target_display,
                    target_qualified_name=target_qualified,
                    target_category=target_category
                )
        
        return graph
    
    def _find_enclosing_source_symbol(
        self,
        occ: Dict[str, Any],
        definitions: List[Dict],
        file_path: str,
        symbol_display_map: Dict[str, str]
    ) -> str:
        """Find the enclosing function/class for an occurrence."""
        occ_range = occ.get("range", [0, 0, 0])
        occ_line = occ_range[0] if occ_range else 0
        
        enclosing_function = None
        enclosing_class = None
        enclosing_module = None
        
        for defn in definitions:
            if defn["start_line"] <= occ_line:
                kind = defn["kind"]
                if kind in ("function", "method") and enclosing_function is None:
                    enclosing_function = defn
                elif kind == "class" and enclosing_class is None:
                    enclosing_class = defn
                elif kind == "module" and enclosing_module is None:
                    enclosing_module = defn
        
        if enclosing_function:
            full_sym = enclosing_function["symbol"]
            return symbol_display_map.get(full_sym) or \
                   enclosing_function.get("display_name") or \
                   self._extract_display_name(full_sym)
        elif enclosing_class:
            full_sym = enclosing_class["symbol"]
            return symbol_display_map.get(full_sym) or \
                   enclosing_class.get("display_name") or \
                   self._extract_display_name(full_sym)
        elif enclosing_module:
            full_sym = enclosing_module["symbol"]
            return symbol_display_map.get(full_sym) or \
                   enclosing_module.get("display_name") or \
                   self._extract_display_name(full_sym)
        
        # Fallback: use file path as module name
        module_name = file_path.replace("/", ".").replace(".py", "")
        return f"{module_name}.<module>"
    
    def _determine_kind_from_symbol(self, symbol: str) -> str:
        """Determine symbol kind from SCIP symbol string."""
        if symbol.endswith("():") or "()" in symbol:
            if "#" in symbol:
                return "method"
            return "function"
        elif "#" in symbol:
            return "class"
        elif symbol.endswith(":"):
            return "module"
        else:
            return "variable"
    
    def _extract_display_name(self, full_symbol: str) -> str:
        """Extract the display name from a full SCIP symbol string."""
        if not full_symbol:
            return ""
        
        if full_symbol.startswith("local "):
            return full_symbol
        
        parts = full_symbol.split("/")
        if not parts:
            return full_symbol
        
        last_part = parts[-1]
        
        # Handle parameters
        if last_part.startswith("(") and last_part.endswith(")"):
            return last_part[1:-1]
        
        last_part = last_part.rstrip("().#:")
        last_part = last_part.strip("`")
        
        if "#" in last_part:
            last_part = last_part.split("#")[-1].rstrip("().")
        
        return last_part
    
    # ==================== Analysis Methods ====================
    
    def predict_impact(
        self,
        symbol: str,
        graph: Any  # Can be NetworkXDependencyGraph or DependencyGraph
    ) -> Dict[str, Any]:
        """
        Predict impact of changing a symbol.
        
        Uses the NetworkX graph's built-in impact analysis.
        Handles both NetworkXDependencyGraph and DependencyGraph types.
        """
        # Convert DependencyGraph dataclass to NetworkXDependencyGraph if needed
        if isinstance(graph, DependencyGraph):
            nx_graph = self._convert_to_networkx(graph)
        elif isinstance(graph, NetworkXDependencyGraph):
            nx_graph = graph
        else:
            # Fallback: return minimal impact info
            return {
                "symbol": symbol,
                "risk": "unknown",
                "risk_score": 0.0,
                "direct_dependents": [],
                "transitive_dependents": [],
                "total_affected": 0,
                "affected_files": []
            }
        
        analysis = nx_graph.analyze_impact(symbol)
        
        return {
            "symbol": symbol,
            "risk": analysis.risk_level,
            "risk_score": analysis.risk_score,
            "direct_dependents": analysis.direct_dependents,
            "transitive_dependents": analysis.transitive_dependents,
            "total_affected": analysis.total_affected,
            "affected_files": analysis.affected_files
        }
    
    def _convert_to_networkx(self, graph: DependencyGraph) -> NetworkXDependencyGraph:
        """Convert a DependencyGraph dataclass to NetworkXDependencyGraph."""
        nx_graph = create_dependency_graph(graph.commit_hash)
        
        # Add nodes from the graph's nodes dict
        for symbol_id, snapshot in graph.nodes.items():
            nx_graph.add_symbol(
                symbol_id=symbol_id,
                name=snapshot.name,
                kind=snapshot.kind,
                file_path=snapshot.file_path,
                line_number=snapshot.line_number
            )
        
        # Add edges
        for edge in graph.edges:
            nx_graph.add_dependency(
                source_symbol=edge.source_symbol,
                target_symbol=edge.target_symbol,
                dependency_type=edge.dependency_type,
                first_seen=edge.first_seen,
                last_seen=edge.last_seen,
                strength=edge.strength,
                source_file=edge.source_file
            )
        
        return nx_graph
    
    def get_coupling_metrics(
        self, 
        graph: "NetworkXDependencyGraph"
    ) -> Dict[str, Any]:
        """
        Get coupling metrics from a dependency graph.
        
        Args:
            graph: NetworkXDependencyGraph to analyze
            
        Returns:
            Dictionary with coupling metrics
        """
        # Use the graph's built-in method if available
        if hasattr(graph, 'get_coupling_metrics'):
            metrics = graph.get_coupling_metrics()
            return {
                "total_symbols": metrics.total_symbols,
                "total_dependencies": metrics.total_dependencies,
                "average_in_degree": metrics.average_in_degree,
                "average_out_degree": metrics.average_out_degree,
                "max_in_degree": metrics.max_in_degree,
                "max_out_degree": metrics.max_out_degree,
                "hotspot_count": metrics.hotspot_count,
                "circular_dependency_count": metrics.circular_dependency_count,
                "most_depended_on": metrics.most_depended_on,
                "most_dependent": metrics.most_dependent,
                "hotspots": metrics.hotspots
            }
        
        # Fallback: compute metrics manually
        hotspots = graph.find_hotspots() if hasattr(graph, 'find_hotspots') else []
        return {
            "total_symbols": graph.total_nodes,
            "total_dependencies": graph.total_edges,
            "average_in_degree": 0.0,
            "average_out_degree": 0.0,
            "max_in_degree": 0,
            "max_out_degree": 0,
            "hotspot_count": len(hotspots),
            "circular_dependency_count": len(graph.find_circular_dependencies()) if hasattr(graph, 'find_circular_dependencies') else 0,
            "most_depended_on": [],
            "most_dependent": [],
            "hotspots": [graph.get_display_name(h) for h in hotspots] if hasattr(graph, 'get_display_name') else hotspots
        }
    
    async def track_dependency_evolution(
        self,
        commits: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Track how dependencies evolved across commits.
        
        Returns a list of dependency change events.
        """
        evolution = []
        prev_edges: Set[Tuple[str, str]] = set()
        
        for commit_hash in commits:
            graph = await self.build_graph_at_commit(commit_hash)
            
            current_edges = set()
            for source, target, data in graph.iter_dependencies():
                current_edges.add((source, target))
            
            # Find additions
            for edge_key in current_edges - prev_edges:
                evolution.append({
                    "commit": commit_hash,
                    "type": "added",
                    "source": edge_key[0],
                    "target": edge_key[1]
                })
            
            # Find removals
            for edge_key in prev_edges - current_edges:
                evolution.append({
                    "commit": commit_hash,
                    "type": "removed",
                    "source": edge_key[0],
                    "target": edge_key[1]
                })
            
            prev_edges = current_edges
        
        return evolution
    
    # ==================== Legacy Compatibility ====================
    
    async def build_graph_at_commit_legacy(
        self, 
        commit_hash: str
    ) -> DependencyGraph:
        """
        Build a graph and return as DependencyGraph dataclass.
        
        For backward compatibility with code expecting the old type.
        """
        nx_graph = await self.build_graph_at_commit(commit_hash)
        return nx_graph.to_dependency_graph()