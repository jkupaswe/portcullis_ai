"""
Symbol Resolver - Translates human-friendly names to SCIP addresses.

This is the core "glue" that enables the Copilot agent to work with
natural symbol names instead of opaque SCIP strings.

Key Features:
- Fuzzy matching by name, location, or qualified path
- Confidence scoring for ambiguous matches
- Caching for performance
- Context-aware resolution
"""
import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any, Set
from dataclasses import dataclass
from collections import defaultdict

from models.semantic_anchor import (
    SemanticAnchor, ResolutionContext, ResolvedSymbol,
    SymbolKind, ResolutionStrategy, DependencyNode,
    DependencyEdge, InteractionType, SemanticDependencyGraph
)


@dataclass
class SymbolMatch:
    """A potential match for a symbol resolution query."""
    scip_id: str
    display_name: str
    file_path: str
    line_number: int
    kind: SymbolKind
    score: float  # 0.0 to 1.0
    match_reason: str


class SymbolResolver:
    """
    Resolves human-friendly symbol names to SCIP addresses.
    
    Usage:
        resolver = SymbolResolver(scip_index)
        
        # Resolve by name only (fuzzy)
        result = resolver.resolve("SemanticAwareCompressionEngine")
        
        # Resolve with location context
        result = resolver.resolve(
            "SemanticAwareCompressionEngine",
            file_path="engine/semantic_compression_engine.py"
        )
        
        # Get the SCIP ID for dependency tracking
        scip_id = result.scip_id
    """
    
    def __init__(self, scip_index: Dict[str, Any], repo_path: str = "."):
        """
        Initialize resolver with a SCIP index.
        
        Args:
            scip_index: The SCIP index (dict with 'documents' key)
            repo_path: Repository root path
        """
        self.repo_path = Path(repo_path).resolve()
        self._index = scip_index
        
        # Build lookup tables for fast resolution
        self._symbol_by_name: Dict[str, List[SymbolMatch]] = defaultdict(list)
        self._symbol_by_file: Dict[str, List[SymbolMatch]] = defaultdict(list)
        self._symbol_by_scip: Dict[str, SymbolMatch] = {}
        self._all_scip_ids: Set[str] = set()
        
        # Build the lookup tables
        self._build_lookup_tables()
    
    def _build_lookup_tables(self):
        """Build fast lookup tables from the SCIP index."""
        resolved_names = self._index.get("_resolved_names", {})
        for doc in self._index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            # Index symbols (definitions)
            for sym in doc.get("symbols", []):
                scip_id = sym.get("symbol", "")
                if not scip_id:
                    continue
                
                self._all_scip_ids.add(scip_id)
                
                # Extract human-readable name
                resolved_info = resolved_names.get(scip_id, {})
                display_name = (
                    resolved_info.get("display_name")
                    or sym.get("display_name")
                    or sym.get("resolved_name")
                    or self._extract_display_name(scip_id)
                )
                kind = self._determine_kind(scip_id)
                
                # Find the definition line
                line_number = self._find_definition_line(doc, scip_id)
                
                match = SymbolMatch(
                    scip_id=scip_id,
                    display_name=display_name,
                    file_path=file_path,
                    line_number=line_number,
                    kind=kind,
                    score=1.0,
                    match_reason="exact"
                )
                
                self._symbol_by_scip[scip_id] = match
                self._symbol_by_name[display_name.lower()].append(match)
                self._symbol_by_file[file_path].append(match)
            
            # Also index occurrences with DEFINITION role
            for occ in doc.get("occurrences", []):
                scip_id = occ.get("symbol", "")
                roles = occ.get("symbol_roles", 0)
                
                # Only index definitions
                if not (roles & 1):  # DEFINITION = 1
                    continue
                
                if scip_id in self._symbol_by_scip:
                    continue  # Already indexed from symbols
                
                self._all_scip_ids.add(scip_id)
                
                resolved_info = resolved_names.get(scip_id, {})
                display_name = (
                    resolved_info.get("display_name")
                    or occ.get("resolved_name")
                    or self._extract_display_name(scip_id)
                )
                kind = self._determine_kind(scip_id)
                
                occ_range = occ.get("range", [0])
                line_number = occ_range[0] if occ_range else 0
                
                match = SymbolMatch(
                    scip_id=scip_id,
                    display_name=display_name,
                    file_path=file_path,
                    line_number=line_number,
                    kind=kind,
                    score=1.0,
                    match_reason="occurrence_definition"
                )
                
                self._symbol_by_scip[scip_id] = match
                self._symbol_by_name[display_name.lower()].append(match)
                self._symbol_by_file[file_path].append(match)
        
        print(f"[SymbolResolver] Indexed {len(self._symbol_by_scip)} symbols", file=sys.stderr)
        print(f"[SymbolResolver] Unique names: {len(self._symbol_by_name)}", file=sys.stderr)

    def get_stats(self) -> Dict[str, Any]:
        """Return resolver index statistics for telemetry."""
        sample_names = list(self._symbol_by_name.keys())[:10]
        return {
            "total_symbols": len(self._symbol_by_scip),
            "unique_names": len(self._symbol_by_name),
            "total_scip_ids": len(self._all_scip_ids),
            "files_with_symbols": len(self._symbol_by_file),
            "sample_names": sample_names,
        }
    
    def resolve(
        self,
        name: str,
        kind: Optional[SymbolKind] = None,
        file_path: Optional[str] = None,
        module: Optional[str] = None,
        line_number: Optional[int] = None,
        strategy: ResolutionStrategy = ResolutionStrategy.FUZZY_LOCATION
    ) -> Optional[ResolvedSymbol]:
        """
        Resolve a human-friendly symbol name to its SCIP address.
        
        Args:
            name: Symbol name (e.g., "SemanticAwareCompressionEngine")
            kind: Optional symbol kind filter
            file_path: Optional file path to narrow search
            module: Optional Python module path
            line_number: Optional line number for precise matching
            strategy: How to match (exact, fuzzy_name, fuzzy_location, qualified)
        
        Returns:
            ResolvedSymbol with SCIP ID and confidence, or None if not found
        """
        candidates = self._find_candidates(name, kind, file_path, module, line_number)
        
        if not candidates:
            print(f"[SymbolResolver] No candidates found for '{name}'", file=sys.stderr)
            return None
        
        # Sort by score (best match first)
        candidates.sort(key=lambda m: m.score, reverse=True)
        
        best = candidates[0]
        alternatives = [c.scip_id for c in candidates[1:5]]  # Top 5 alternatives
        
        anchor = SemanticAnchor(
            name=name,
            kind=kind or best.kind,
            file_path=file_path or best.file_path,
            module=module,
            line_number=line_number or best.line_number
        )
        
        return ResolvedSymbol(
            anchor=anchor,
            scip_id=best.scip_id,
            confidence=best.score,
            resolution_strategy=strategy,
            alternatives=alternatives,
            display_name=best.display_name
        )
    
    def resolve_anchor(
        self,
        anchor: SemanticAnchor,
        context: Optional[ResolutionContext] = None
    ) -> Optional[ResolvedSymbol]:
        """
        Resolve a SemanticAnchor to its SCIP address.
        
        Args:
            anchor: The semantic anchor with human-friendly identification
            context: Optional resolution context
        
        Returns:
            ResolvedSymbol with SCIP ID
        """
        return self.resolve(
            name=anchor.name,
            kind=anchor.kind if anchor.kind != SymbolKind.UNKNOWN else None,
            file_path=anchor.file_path,
            module=anchor.module,
            line_number=anchor.line_number
        )
    
    def _find_candidates(
        self,
        name: str,
        kind: Optional[SymbolKind],
        file_path: Optional[str],
        module: Optional[str],
        line_number: Optional[int]
    ) -> List[SymbolMatch]:
        """Find candidate matches for a symbol."""
        candidates = []
        name_lower = name.lower()
        
        # Strategy 1: Exact name match
        if name_lower in self._symbol_by_name:
            for match in self._symbol_by_name[name_lower]:
                score = 1.0
                
                # Boost score for matching criteria
                if file_path and self._paths_match(match.file_path, file_path):
                    score += 0.3
                if kind and match.kind == kind:
                    score += 0.2
                if line_number and match.line_number == line_number:
                    score += 0.2
                if module and module in match.file_path:
                    score += 0.1
                
                candidates.append(SymbolMatch(
                    scip_id=match.scip_id,
                    display_name=match.display_name,
                    file_path=match.file_path,
                    line_number=match.line_number,
                    kind=match.kind,
                    score=min(score, 1.0),
                    match_reason="exact_name"
                ))
        
        # Strategy 2: Partial name match (for qualified names like MyClass.method)
        if "." in name:
            parts = name.split(".")
            last_part = parts[-1].lower()
            
            if last_part in self._symbol_by_name:
                for match in self._symbol_by_name[last_part]:
                    # Check if SCIP ID contains the full qualified path
                    if all(p.lower() in match.scip_id.lower() for p in parts):
                        score = 0.9
                        if file_path and self._paths_match(match.file_path, file_path):
                            score += 0.1
                        
                        candidates.append(SymbolMatch(
                            scip_id=match.scip_id,
                            display_name=match.display_name,
                            file_path=match.file_path,
                            line_number=match.line_number,
                            kind=match.kind,
                            score=score,
                            match_reason="qualified_name"
                        ))
        
        # Strategy 3: File-based search (if file_path provided but no name match)
        if file_path and not candidates:
            normalized_path = self._normalize_path(file_path)
            
            for fp, matches in self._symbol_by_file.items():
                if self._paths_match(fp, normalized_path):
                    for match in matches:
                        # Fuzzy name matching within file
                        if name_lower in match.display_name.lower():
                            candidates.append(SymbolMatch(
                                scip_id=match.scip_id,
                                display_name=match.display_name,
                                file_path=match.file_path,
                                line_number=match.line_number,
                                kind=match.kind,
                                score=0.7,
                                match_reason="file_fuzzy"
                            ))
        
        # Strategy 4: Fuzzy substring match across all symbols
        if not candidates:
            for display_name, matches in self._symbol_by_name.items():
                if name_lower in display_name or display_name in name_lower:
                    for match in matches:
                        score = 0.5
                        if file_path and self._paths_match(match.file_path, file_path):
                            score += 0.2
                        
                        candidates.append(SymbolMatch(
                            scip_id=match.scip_id,
                            display_name=match.display_name,
                            file_path=match.file_path,
                            line_number=match.line_number,
                            kind=match.kind,
                            score=score,
                            match_reason="fuzzy_substring"
                        ))
        
        # Filter by kind if specified
        if kind:
            candidates = [c for c in candidates if c.kind == kind or c.kind == SymbolKind.UNKNOWN]
        
        return candidates
    
    def find_all_references(
        self,
        resolved: ResolvedSymbol
    ) -> List[Dict[str, Any]]:
        """
        Find all references to a resolved symbol.
        
        Args:
            resolved: A resolved symbol with SCIP ID
        
        Returns:
            List of references with file, line, and context
        """
        references = []
        scip_id = resolved.scip_id
        
        for doc in self._index.get("documents", []):
            file_path = doc.get("relative_path", "")
            text = doc.get("text", "")
            lines = text.split("\n") if text else []
            
            for occ in doc.get("occurrences", []):
                occ_symbol = occ.get("symbol", "")
                roles = occ.get("symbol_roles", 0)
                
                # Match the symbol
                if occ_symbol != scip_id:
                    continue
                
                is_definition = bool(roles & 1)
                is_import = bool(roles & 2)
                
                occ_range = occ.get("range", [0, 0, 0])
                line_num = occ_range[0] if occ_range else 0
                
                # Get code snippet
                snippet = ""
                if lines and 0 <= line_num < len(lines):
                    snippet = lines[line_num].strip()
                
                references.append({
                    "file": file_path,
                    "line": line_num + 1,  # 1-indexed for display
                    "is_definition": is_definition,
                    "is_import": is_import,
                    "snippet": snippet,
                    "interaction": self._determine_interaction(snippet, resolved.anchor.name, is_import)
                })
        
        return references
    
    def build_dependency_graph(
        self,
        resolved: ResolvedSymbol,
        max_depth: int = 1
    ) -> SemanticDependencyGraph:
        """
        Build a dependency graph centered on a symbol.
        
        Args:
            resolved: The resolved symbol to analyze
            max_depth: How many levels of dependencies to include
        
        Returns:
            SemanticDependencyGraph with nodes and edges
        """
        graph = SemanticDependencyGraph()
        
        # Add the central node
        central_id = self._hash_scip_id(resolved.scip_id)
        central_node = DependencyNode(
            id=central_id,
            label=resolved.display_name or resolved.anchor.name,
            kind=resolved.anchor.kind,
            location=f"{resolved.anchor.file_path}:{resolved.anchor.line_number or 0}",
            file_path=resolved.anchor.file_path or "",
            line_number=resolved.anchor.line_number or 0,
            scip_id=resolved.scip_id
        )
        graph.add_node(central_node)
        
        # Find all references (dependents)
        references = self.find_all_references(resolved)
        
        for ref in references:
            if ref["is_definition"]:
                continue  # Skip the definition itself
            
            # Create a node for the dependent file/context
            source_id = self._hash_scip_id(f"{ref['file']}:{ref['line']}")
            
            # Try to find the enclosing symbol
            enclosing = self._find_enclosing_symbol(ref["file"], ref["line"])
            
            if enclosing:
                source_node = DependencyNode(
                    id=self._hash_scip_id(enclosing["scip_id"]),
                    label=enclosing["display_name"],
                    kind=SymbolKind(enclosing.get("kind", "unknown")),
                    location=f"{ref['file']}:{ref['line']}",
                    file_path=ref["file"],
                    line_number=ref["line"],
                    scip_id=enclosing["scip_id"]
                )
            else:
                # Use file-level context
                source_node = DependencyNode(
                    id=source_id,
                    label=Path(ref["file"]).stem,
                    kind=SymbolKind.MODULE,
                    location=f"{ref['file']}:{ref['line']}",
                    file_path=ref["file"],
                    line_number=ref["line"],
                    scip_id=f"file:{ref['file']}"
                )
            
            if source_node.id not in graph.nodes:
                graph.add_node(source_node)
            
            # Create edge
            interaction = InteractionType(ref.get("interaction", "unknown"))
            edge = DependencyEdge(
                source_id=source_node.id,
                target_id=central_id,
                interaction=interaction,
                source_file=ref["file"],
                source_line=ref["line"],
                snippet=ref.get("snippet")
            )
            graph.add_edge(edge)
        
        # Compute hotspots (high in-degree)
        in_degrees = defaultdict(int)
        for edge in graph.edges:
            in_degrees[edge.target_id] += 1
        
        if in_degrees:
            avg_degree = sum(in_degrees.values()) / len(in_degrees)
            graph.hotspots = [
                node_id for node_id, degree in in_degrees.items()
                if degree > avg_degree * 1.5
            ]
        
        return graph
    
    def _find_enclosing_symbol(
        self,
        file_path: str,
        line_number: int
    ) -> Optional[Dict[str, Any]]:
        """Find the symbol that encloses a given line."""
        normalized_path = self._normalize_path(file_path)
        
        # Get all symbols in this file
        file_symbols = []
        for match in self._symbol_by_file.get(normalized_path, []):
            if match.line_number <= line_number:
                file_symbols.append(match)
        
        # Also check original path
        for fp, matches in self._symbol_by_file.items():
            if self._paths_match(fp, file_path):
                for match in matches:
                    if match.line_number <= line_number:
                        file_symbols.append(match)
        
        if not file_symbols:
            return None
        
        # Find the closest enclosing symbol (closest line before)
        file_symbols.sort(key=lambda m: m.line_number, reverse=True)
        closest = file_symbols[0]
        
        return {
            "scip_id": closest.scip_id,
            "display_name": closest.display_name,
            "kind": closest.kind.value,
            "line_number": closest.line_number
        }
    
    def _determine_interaction(
        self,
        snippet: str,
        symbol_name: str,
        is_import: bool
    ) -> str:
        """Determine how a symbol is being used from code context."""
        if is_import:
            return InteractionType.IMPORT.value
        
        snippet_lower = snippet.lower()
        name_lower = symbol_name.lower()
        
        # Check for instantiation: SymbolName(...)
        if re.search(rf'\b{re.escape(name_lower)}\s*\(', snippet_lower):
            # Could be call or instantiation
            # Check if it looks like a class (capitalized)
            if symbol_name[0].isupper():
                return InteractionType.INSTANTIATION.value
            return InteractionType.CALL.value
        
        # Check for inheritance: class Foo(SymbolName)
        if re.search(rf'class\s+\w+\s*\([^)]*{re.escape(name_lower)}', snippet_lower):
            return InteractionType.INHERITANCE.value
        
        # Check for attribute access: something.symbol_name
        if re.search(rf'\.\s*{re.escape(name_lower)}', snippet_lower):
            return InteractionType.ATTRIBUTE_ACCESS.value
        
        # Check for type annotation: -> SymbolName or : SymbolName
        if re.search(rf'[-:]\s*{re.escape(name_lower)}', snippet_lower):
            return InteractionType.TYPE_REFERENCE.value
        
        # Check for assignment
        if "=" in snippet and name_lower in snippet_lower.split("=")[1]:
            return InteractionType.ASSIGNMENT.value
        
        return InteractionType.UNKNOWN.value
    
    def _extract_display_name(self, scip_id: str) -> str:
        """Extract human-readable name from SCIP ID using type-first parsing."""
        from services.scip.scip_symbol_parser import extract_display_name
        return extract_display_name(scip_id)
    
    def _determine_kind(self, scip_id: str, sym: Optional[Dict] = None) -> SymbolKind:
        """Determine symbol kind from SCIP ID and optional symbol info."""
        # Check symbol info first
        if sym and "kind" in sym:
            kind_value = sym["kind"]
            kind_map = {
                "function": SymbolKind.FUNCTION,
                "method": SymbolKind.METHOD,
                "class": SymbolKind.CLASS,
                "variable": SymbolKind.VARIABLE,
                "constant": SymbolKind.CONSTANT,
                "parameter": SymbolKind.PARAMETER,
                "module": SymbolKind.MODULE,
                "interface": SymbolKind.INTERFACE,
                "property": SymbolKind.PROPERTY,
            }
            if isinstance(kind_value, str) and kind_value.lower() in kind_map:
                return kind_map[kind_value.lower()]
        
        # Infer from symbol structure
        if not scip_id:
            return SymbolKind.UNKNOWN
        
        # Parameters: methodName().(paramName) - check BEFORE stripping parentheses
        # Pattern: ends with .(name) where name doesn't contain ()
        if re.search(r'\.\([^()]+\)$', scip_id):
            return SymbolKind.PARAMETER
        
        # Local variables
        if scip_id.startswith("local "):
            return SymbolKind.VARIABLE
        
        # Methods: ClassName#methodName().
        if "#" in scip_id:
            if "()" in scip_id:
                return SymbolKind.METHOD
            return SymbolKind.PROPERTY
        
        # Functions: functionName().
        if "()" in scip_id or "()." in scip_id:
            return SymbolKind.FUNCTION
        
        # Modules: end with /
        if scip_id.endswith("/"):
            return SymbolKind.MODULE
        
        # Classes: `ClassName`#
        if scip_id.endswith("#"):
            return SymbolKind.CLASS
        
        return SymbolKind.VARIABLE
    
    def _find_definition_line(self, doc: Dict[str, Any], scip_id: str) -> int:
        """Find the line number where a symbol is defined."""
        for occ in doc.get("occurrences", []):
            if occ.get("symbol") == scip_id:
                roles = occ.get("symbol_roles", 0)
                if roles & 1:  # DEFINITION
                    occ_range = occ.get("range", [0])
                    return occ_range[0] if occ_range else 0
        return 0
    
    def _paths_match(self, path1: str, path2: str) -> bool:
        """Check if two paths refer to the same file."""
        if path1 == path2:
            return True
        
        # Normalize and compare
        norm1 = self._normalize_path(path1)
        norm2 = self._normalize_path(path2)
        
        if norm1 == norm2:
            return True
        
        # Check if one ends with the other
        if norm1.endswith(norm2) or norm2.endswith(norm1):
            return True
        
        return False
    
    def _normalize_path(self, path: str) -> str:
        """Normalize a file path."""
        if not path:
            return ""

        path_obj = Path(path).expanduser()
        repo_path = self.repo_path

        if path_obj.is_absolute():
            try:
                return path_obj.resolve().relative_to(repo_path).as_posix()
            except ValueError:
                return path_obj.resolve().as_posix().lstrip("/")

        normalized = path_obj.as_posix().lstrip("/")
        repo_str = repo_path.as_posix().lstrip("/")
        if normalized.startswith(repo_str):
            normalized = normalized[len(repo_str):].lstrip("/")

        return normalized
    
    def _hash_scip_id(self, scip_id: str) -> str:
        """Create a short hash of a SCIP ID for use as node ID."""
        return hashlib.sha256(scip_id.encode()).hexdigest()[:12]
