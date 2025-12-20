"""
Tracks dependency relationships and their evolution over time.

Updated to use NetworkX-based dependency graph and SymbolNameResolver.

ARCHITECTURAL FILTERING:
Only tracks architecturally meaningful symbols:
- module: File/module containers
- class: Class definitions  
- function: Standalone functions
- method: Methods within classes

Excludes implementation details:
- parameter: Function/method parameters
- variable: Local/instance variables
- local: Block-scoped variables
- constant: Configuration values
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
from services.breaking_change.schemas import DependencyType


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


# ==================== Architectural Category Filter ====================

# Only these categories represent architectural components
ARCHITECTURAL_CATEGORIES = frozenset({'module', 'class', 'function', 'method'})

def is_architectural_symbol(category: str, symbol_id: str = "") -> bool:
    """
    Determine if a symbol represents an architectural component.
    
    Architectural symbols are the building blocks of system design:
    - module: File/package containers
    - class: Object definitions
    - function: Standalone logic units
    - method: Class behaviors
    
    Non-architectural (implementation details):
    - parameter: Function arguments
    - variable: State containers
    - local: Block-scoped variables
    - constant: Configuration values
    - property: Class attributes (getters/setters)
    
    Args:
        category: Symbol category from SCIP
        symbol_id: Full SCIP symbol ID for additional context
        
    Returns:
        True if the symbol should be included in the dependency graph
    """
    # Primary filter: category must be architectural
    if category not in ARCHITECTURAL_CATEGORIES:
        return False
    
    # Secondary filter: exclude external/stdlib symbols
    if symbol_id:
        # Only include local project symbols
        is_local = (
            symbol_id.startswith("scip-python python local") or
            symbol_id.startswith("scip-python python . ")
        )
        if not is_local:
            return False
    
    return True


class DependencyTracker:
    """
    Tracks and analyzes code dependencies over time using NetworkX.
    
    PHASE 1 ENHANCEMENT:
    Now detects instantiation vs method_call vs static_call for better
    impact analysis and breaking change risk assessment.
    
    ARCHITECTURAL FOCUS:
    This class only tracks dependencies between architectural components:
    - Classes, Functions, Methods, Modules
    
    It excludes implementation details like:
    - Parameters, Variables, Locals, Constants
    
    This provides:
    - Clean dependency graphs for impact analysis
    - Accurate hotspot detection (no noise from builtins)
    - Meaningful coupling metrics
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
            try:
                repo_path = git_service.repo.working_dir if hasattr(git_service, 'repo') else "."
                self._source_resolver = SourceResolver(repo_path)
                self._doc_resolver = DocumentSourceResolver(repo_path)
            except Exception as e:
                print(f"[DependencyTracker] Could not init source resolver: {e}", file=sys.stderr)
    
    def _get_name_resolver(self, index: Dict[str, Any]) -> Optional[SymbolNameResolver]:
        """Get or create symbol name resolver for an index."""
        if not HAS_SYMBOL_NAME_RESOLVER:
            return None
        
        if self._name_resolver is None:
            self._name_resolver = SymbolNameResolver(index)
        else:
            self._name_resolver.update_index(index)
        
        return self._name_resolver
    
    async def build_graph_at_commit(
        self, 
        commit_hash: str
    ) -> NetworkXDependencyGraph:
        """
        Build a NetworkX dependency graph for a specific commit.
        
        Only includes architecturally meaningful symbols:
        - module, class, function, method
        
        Excludes implementation details:
        - parameter, variable, local, constant
        
        Args:
            commit_hash: The git commit to build the graph for
            
        Returns:
            NetworkXDependencyGraph with architectural dependencies only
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
        
        # Build the graph from the index (with architectural filtering)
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
        
        ARCHITECTURAL FILTERING:
        Only adds symbols with category in {module, class, function, method}.
        Only adds edges where BOTH source and target are architectural symbols.
        
        This ensures the graph contains only meaningful architectural dependencies.
        """
        graph = create_dependency_graph(commit_hash)
        
        # Get name resolver
        name_resolver = self._get_name_resolver(index)
        
        ROLE_DEFINITION = 1 << 0  # 1
        ROLE_IMPORT = 1 << 1      # 2
        
        # Track which symbols we've added (for edge filtering)
        added_symbols: Set[str] = set()
        
        # Deferred edges (we add these after all symbols are processed)
        pending_edges: List[Tuple[str, str, str, str, int]] = []
        
        seen_edges: Set[Tuple[str, str, str, int]] = set()
        
        # Statistics for debugging
        stats = {
            'total_occurrences': 0,
            'definitions_seen': 0,
            'symbols_added': 0,
            'symbols_skipped_category': 0,
            'symbols_skipped_external': 0,
            'edges_added': 0,
            'edges_skipped_missing_node': 0,
        }
        
        # First pass: Add all architectural symbols as nodes
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            occurrences = doc.get("occurrences", [])
            
            # Build symbol info lookup
            symbols_info: Dict[str, Dict[str, Any]] = {}
            for sym in doc.get("symbols", []):
                sym_id = sym.get("symbol", "")
                if sym_id:
                    symbols_info[sym_id] = sym
            
            # Track definitions in this document for edge source detection
            definitions: Dict[str, Dict[str, Any]] = {}
            
            for occ in occurrences:
                stats['total_occurrences'] += 1
                symbol_id = occ.get("symbol", "")
                if not symbol_id:
                    continue
                
                # Check if this is a local project symbol
                if not self._is_local_project_symbol(symbol_id):
                    stats['symbols_skipped_external'] += 1
                    continue
                
                roles = occ.get("symbol_roles", 0)
                is_definition = (roles & ROLE_DEFINITION) != 0
                
                range_data = occ.get("range", {})
                line_number = range_data.get("start", {}).get("line", 0) if isinstance(range_data, dict) else 0
                
                # Resolve symbol info
                resolved = None
                if name_resolver:
                    resolved = name_resolver.resolve(symbol_id)
                
                # Determine category
                category = self._determine_category_from_scip(symbol_id, resolved)
                
                # ARCHITECTURAL FILTER: Only add symbols in architectural categories
                if not is_architectural_symbol(category, symbol_id):
                    stats['symbols_skipped_category'] += 1
                    continue
                
                if is_definition:
                    stats['definitions_seen'] += 1
                    definitions[symbol_id] = occ
                    
                    # Only add if not already in graph
                    if not graph.has_symbol(symbol_id):
                        # Get display name
                        if resolved:
                            display_name = resolved.display_name
                            qualified_name = resolved.qualified_name
                            module_path = resolved.module_path or ""
                        else:
                            display_name = self._extract_display_name(symbol_id)
                            qualified_name = self._build_qualified_name(symbol_id, file_path)
                            module_path = self._extract_module_path(symbol_id, file_path)
                        
                        graph.add_symbol(
                            symbol_id=symbol_id,
                            name=display_name,
                            kind=category,  # Use category as kind for consistency
                            file_path=file_path,
                            line_number=line_number,
                            category=category,
                            qualified_name=qualified_name,
                            module_path=module_path,
                            visibility=self._determine_visibility(symbol_id, display_name),
                            documentation=symbols_info.get(symbol_id, {}).get("documentation", "")
                        )
                        added_symbols.add(symbol_id)
                        stats['symbols_added'] += 1
                
                # Collect edges for second pass
                if not is_definition and symbol_id:
                    # Find the enclosing source symbol
                    source_symbol = self._find_enclosing_source_symbol(
                        occ, definitions, file_path, {}
                    )
                    
                    if source_symbol and source_symbol != symbol_id:
                        edge_key = (source_symbol, symbol_id, file_path, line_number)
                        if edge_key not in seen_edges:
                            seen_edges.add(edge_key)
                            dep_type = self._determine_dependency_type_enhanced(
                                            source_symbol, symbol_id, occ, symbols_info
                                        )
                            pending_edges.append((source_symbol, symbol_id, dep_type, file_path, line_number))
        
        # Second pass: Add edges only if BOTH endpoints exist in graph
        for source_symbol, target_symbol, dep_type, file_path, line_number in pending_edges:
            if graph.has_symbol(source_symbol) and graph.has_symbol(target_symbol):
                graph.add_dependency(
                    source_symbol=source_symbol,
                    target_symbol=target_symbol,
                    dependency_type=dep_type,
                    source_file=file_path,
                    source_line=line_number
                )
                stats['edges_added'] += 1
            else:
                stats['edges_skipped_missing_node'] += 1
        
        print(f"[DependencyTracker] Graph built: {stats}", file=sys.stderr)
        print(f"[DependencyTracker] Final: {graph.total_nodes} nodes, {graph.total_edges} edges", file=sys.stderr)
        
        return graph
    
    def _extract_display_name(self, symbol_id: str) -> str:
        """Extract human-friendly display name from SCIP symbol ID."""
        import re
        
        # Parameter: ends with ().(name)
        param_match = re.search(r'\.\(([^)]+)\)$', symbol_id)
        if param_match:
            return param_match.group(1)
        
        # Method: has # followed by name()
        method_match = re.search(r'#([^#(]+)\(\)', symbol_id)
        if method_match:
            return method_match.group(1)
        
        # Class: after / and before #
        class_match = re.search(r'/`?([^`#/]+)`?#', symbol_id)
        if class_match:
            return class_match.group(1)
        
        # Function: ends with name().
        func_match = re.search(r'/`?([^`#/]+)`?\(\)\.?$', symbol_id)
        if func_match:
            return func_match.group(1)
        
        # Module: in backticks followed by /
        module_match = re.search(r'`([^`]+)`/', symbol_id)
        if module_match:
            parts = module_match.group(1).split('.')
            return parts[-1] if parts else module_match.group(1)
        
        # Fallback: last segment
        parts = symbol_id.rstrip('().#/').split('/')
        if parts:
            return parts[-1].strip('`').split('.')[-1]
        
        return symbol_id
    
    def _find_enclosing_source_symbol(
        self,
        occ: Dict[str, Any],
        definitions: Dict[str, Dict[str, Any]],
        file_path: str,
        doc_symbols: Dict[str, Any]
    ) -> Optional[str]:
        """Find the enclosing definition that contains this reference."""
        ref_line = occ.get("range", {}).get("start", {}).get("line", 0)
        
        # Find the closest definition that starts before this reference
        best_match = None
        best_line = -1
        
        for sym_id, def_occ in definitions.items():
            def_line = def_occ.get("range", {}).get("start", {}).get("line", 0)
            if def_line <= ref_line and def_line > best_line:
                best_line = def_line
                best_match = sym_id
        
        return best_match
    
    def _is_local_project_symbol(self, symbol_id: str) -> bool:
        """Check if symbol is from the local project (not stdlib/external)."""
        return (
            symbol_id.startswith("scip-python python local") or
            symbol_id.startswith("scip-python python . ")
        )
    
    def _determine_category_from_scip(
        self, 
        symbol_id: str, 
        resolved: Optional["ResolvedSymbolInfo"] = None
    ) -> str:
        """
        Determine symbol category from SCIP symbol ID structure.
        
        Returns one of:
        - class: Class definitions
        - method: Methods within classes
        - function: Standalone functions
        - module: Module-level symbols
        - parameter: Function/method parameters
        - property: Class attributes
        - variable: Other variables
        - local: Local variables
        - constant: Constants
        """
        import re
        
        if resolved and resolved.category and resolved.category.value != "unknown":
            return resolved.category.value
        
        # Parameter: ends with ().(name)
        if re.search(r'\.\([^)]+\)$', symbol_id):
            return "parameter"
        
        # Method: has # followed by name()
        if re.search(r'#[^#(]+\(\)', symbol_id):
            return "method"
        
        # Class: ends with # (after class name)
        if re.search(r'/[^/]+#$', symbol_id):
            return "class"
        
        # Property: has # but no ()
        if '#' in symbol_id and '()' not in symbol_id:
            return "property"
        
        # Function: has () but no #
        if '()' in symbol_id and '#' not in symbol_id:
            return "function"
        
        # Module: ends with /
        if symbol_id.rstrip().endswith('/'):
            return "module"
        
        # Check for constants (ALL_CAPS)
        name = self._extract_display_name(symbol_id)
        if name.isupper() and '_' in name:
            return "constant"
        
        return "variable"
    
    def _determine_visibility(self, sym: Dict) -> str:
        """
        Determine symbol visibility from Python naming conventions.
        
        Python visibility rules:
        - Names starting with __ (but not ending with __) are private (name-mangled)
        - Names starting with _ are protected/private
        - Names starting with __ and ending with __ are special/magic (public)
        - Everything else is public
        
        Args:
            sym: Symbol dict from SCIP (may have 'symbol' or occurrence data)
            
        Returns:
            'public' or 'private'
        """
        # Try to get the symbol name from various sources
        symbol_id = ""
        if isinstance(sym, dict):
            symbol_id = sym.get('symbol', '') or sym.get('symbol_id', '')
        elif isinstance(sym, str):
            symbol_id = sym
        
        # Extract the display name from the symbol ID
        display_name = self._extract_display_name(symbol_id)
        
        if not display_name:
            # Default to public if we can't determine
            return 'public'
        
        # Check Python naming conventions
        # __name__ (dunder methods) are public
        if display_name.startswith('__') and display_name.endswith('__'):
            return 'public'
        
        # __name (name-mangled) are private
        if display_name.startswith('__'):
            return 'private'
        
        # _name (single underscore) are conventionally private
        if display_name.startswith('_'):
            return 'private'
        
        # Everything else is public
        return 'public'
    
    def _determine_dependency_type(self, occ: Dict[str, Any], target_symbol: str) -> str:
        """
        Determine the type of dependency from an occurrence.
        
        PHASE 1 ENHANCEMENT: Now distinguishes between:
        - instantiation: Class reference for object creation
        - method_call: Instance method invocation
        - static_call: Static/class method invocation
        - call: Function call
        - inheritance: Class inheritance
        - import: Module import
        - reference: Generic reference (fallback)
        
        Args:
            occ: Occurrence dictionary from SCIP
            target_symbol: The target symbol being referenced
            
        Returns:
            Dependency type string
        """
        symbol = occ.get("symbol", target_symbol)
        roles = occ.get("symbol_roles", 0)
        
        # Check for import (role bit 0x10 = 16)
        if roles & 0x10:
            return "import"
        
        # PHASE 1: Instantiation detection
        # Class symbols end with # and role 8 = reference (not definition)
        if self._is_class_instantiation(symbol, roles):
            return "instantiation"
        
        # PHASE 1: Method call detection
        if self._is_method_call(symbol):
            # Distinguish static/class methods from instance methods
            if self._is_static_or_class_method(symbol, occ):
                return "static_call"
            return "method_call"
        
        # Check for inheritance (role contains inheritance bit)
        if self._is_inheritance_reference(occ):
            return "inheritance"
        
        # Check for function call
        if self._is_function_call(symbol):
            return "call"
        
        # Check for attribute access
        if self._is_attribute_access(symbol):
            return "attribute_access"
        
        # Default to reference
        return "reference"
    
    def _is_class_instantiation(self, symbol: str, roles: int) -> bool:
        """
        PHASE 1: Detect if this occurrence is a class instantiation.
        
        SCIP represents class references with symbols ending in #
        When the role is 8 (reference, not definition), and the symbol
        ends with #, it's likely an instantiation.
        
        Examples:
            scip-python python . 1.0.0 `engine.semantic`/SemanticAwareCompressionEngine#
            
        Args:
            symbol: SCIP symbol ID
            roles: Symbol roles bitmask
            
        Returns:
            True if this is likely a class instantiation
        """
        # Must be a reference (role 8), not a definition (role 1)
        is_reference = roles == 8 or bool(roles & 0x08 and not (roles & 0x01))
        
        # Class symbols end with # but don't have method markers
        # Pattern: ends with # and doesn't have ().
        is_class_ref = (
            symbol.endswith("#") and
            "()." not in symbol and
            "()" not in symbol.rstrip("#")
        )
        
        return bool(is_reference and is_class_ref)
    
    def _is_method_call(self, symbol: str) -> bool:
        """
        PHASE 1: Detect if this symbol represents a method call.
        
        Method calls have # (class marker) followed by method name and ().
        
        Examples:
            scip-python python . 1.0.0 `module`/ClassName#method_name().
            scip-python python python-stdlib 3.10 builtins/dict#get().
            
        Args:
            symbol: SCIP symbol ID
            
        Returns:
            True if this is a method call
        """
        # Must have # (class context) and (). (method marker)
        return "#" in symbol and "()." in symbol
    
    def _is_static_or_class_method(self, symbol: str, occ: Dict[str, Any]) -> bool:
        """
        PHASE 1: Detect if a method call is to a static or class method.
        
        Uses naming heuristics to detect common patterns:
        - from_* (factory methods)
        - create_* (factory methods)
        - parse_* (parsers)
        - get_instance (singleton)
        
        Args:
            symbol: SCIP symbol ID
            occ: Occurrence dictionary
            
        Returns:
            True if likely a static or class method call
        """
        if "#" not in symbol:
            return False
        
        # Extract method name from symbol
        method_part = symbol.split("#")[-1]
        method_name = method_part.replace("().", "").replace("()", "")
        
        # Common static/class method naming patterns
        static_patterns = [
            "from_",       # Factory methods like from_dict, from_string
            "create_",     # Factory methods
            "parse_",      # Parser class methods
            "get_instance", # Singleton pattern
            "register",    # Registry patterns
            "make_",       # Factory pattern
            "build_",      # Builder pattern
        ]
        
        for pattern in static_patterns:
            if method_name.startswith(pattern):
                return True
        
        return False
    
    def _is_function_call(self, symbol: str) -> bool:
        """
        PHASE 1: Detect if this symbol represents a function call (not method).
        
        Functions have (). but no # (not in a class context).
        
        Examples:
            scip-python python . 1.0.0 `utils.helper`/process_data().
            
        Args:
            symbol: SCIP symbol ID
            
        Returns:
            True if this is a function call
        """
        # Has (). marker but no # (not a method)
        has_call_marker = "()." in symbol or symbol.endswith("()")
        is_not_method = "#" not in symbol
        is_not_param = "().(" not in symbol  # Exclude parameters
        
        return has_call_marker and is_not_method and is_not_param
    
    def _is_attribute_access(self, symbol: str) -> bool:
        """
        PHASE 1: Detect if this symbol represents attribute/property access.
        
        Attributes have # (class context) but no () (not callable).
        
        Examples:
            scip-python python . 1.0.0 `module`/ClassName#attribute.
            
        Args:
            symbol: SCIP symbol ID
            
        Returns:
            True if this is an attribute access
        """
        has_class_context = "#" in symbol
        is_not_callable = "()" not in symbol
        is_not_class_ref = not symbol.endswith("#")
        
        return has_class_context and is_not_callable and is_not_class_ref
    
    def _is_inheritance_reference(self, occ: Dict[str, Any]) -> bool:
        """
        PHASE 1: Detect if this occurrence represents an inheritance relationship.
        
        Args:
            occ: Occurrence dictionary
            
        Returns:
            True if this is an inheritance reference
        """
        roles = occ.get("symbol_roles", 0)
        
        # SCIP role bit for inheritance/implementation
        INHERITANCE_ROLE = 0x20
        
        return bool(roles & INHERITANCE_ROLE)
    
    # ==================== Analysis Methods ====================
    
    def predict_impact(
        self,
        symbol: str,
        graph: Any
    ) -> Dict[str, Any]:
        """Predict the impact of changing a symbol."""
        if isinstance(graph, NetworkXDependencyGraph):
            impact = graph.analyze_impact(symbol)
            return {
                "symbol": symbol,
                "direct_dependents": impact.direct_dependents,
                "transitive_dependents": impact.transitive_dependents,
                "affected_files": impact.affected_files,
                "risk_level": impact.risk_level.value if hasattr(impact.risk_level, 'value') else str(impact.risk_level),
                "risk_score": impact.risk_score
            }
        
        # Legacy fallback
        return {
            "symbol": symbol,
            "direct_dependents": 0,
            "transitive_dependents": 0,
            "affected_files": [],
            "risk_level": "unknown",
            "risk_score": 0.0
        }
    
    def get_coupling_metrics(
        self, 
        graph: "NetworkXDependencyGraph"
    ) -> Dict[str, Any]:
        """Get coupling metrics from the graph."""
        metrics = graph.get_coupling_metrics()
        return {
            "total_symbols": metrics.total_symbols,
            "total_dependencies": metrics.total_dependencies,
            "average_in_degree": metrics.average_in_degree,
            "average_out_degree": metrics.average_out_degree,
            "max_in_degree": metrics.max_in_degree,
            "max_out_degree": metrics.max_out_degree,
            "most_depended_on": metrics.most_depended_on[:10] if isinstance(metrics.most_depended_on, list) else [],
            "most_dependent": metrics.most_dependent[:10] if isinstance(metrics.most_dependent, list) else [],
            "hotspots": metrics.hotspots[:10] if isinstance(metrics.hotspots, list) else []
        }
    
    async def track_dependency_evolution(
        self,
        commits: List[str]
    ) -> List[Dict[str, Any]]:
        """Track how dependencies evolve across commits."""
        evolution = []
        
        for commit in commits:
            graph = await self.build_graph_at_commit(commit)
            metrics = self.get_coupling_metrics(graph)
            evolution.append({
                "commit": commit,
                "metrics": metrics
            })
        
        return evolution
    
    # ==================== Legacy Compatibility ====================
    
    async def build_graph_at_commit_legacy(
        self, 
        commit_hash: str
    ) -> DependencyGraph:
        """Build a legacy DependencyGraph for backward compatibility."""
        nx_graph = await self.build_graph_at_commit(commit_hash)
        return nx_graph.to_dependency_graph()