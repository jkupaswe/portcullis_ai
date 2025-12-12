"""
Unified Symbol Name Resolution Service.

Ensures all symbols throughout the temporal analysis pipeline have:
- Human-friendly display names
- Accurate symbol kind (class, function, method, variable, etc.)
- File location context
- Consistent resolution across all downstream uses

This is the single source of truth for symbol name resolution.
"""
import sys
import hashlib
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict

from models.semantic_anchor import SymbolKind


class SymbolCategory(Enum):
    """Broad category of symbols for LLM understanding."""
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    VARIABLE = "variable"
    CONSTANT = "constant"
    PARAMETER = "parameter"
    MODULE = "module"
    IMPORT = "import"
    PROPERTY = "property"
    LOCAL = "local"
    UNKNOWN = "unknown"


@dataclass
class ResolvedSymbolInfo:
    """
    Complete resolved information about a symbol.
    
    This is what gets persisted and used throughout the system.
    Designed to be human and LLM friendly.
    """
    # Original SCIP identifier (for lookups)
    scip_id: str
    
    # Human-friendly name (e.g., "SemanticAwareCompressionEngine")
    display_name: str
    
    # Qualified name for disambiguation (e.g., "engine.semantic_compression_engine.SemanticAwareCompressionEngine")
    qualified_name: str
    
    # Symbol category for LLM context
    category: SymbolCategory
    
    # More specific kind from SCIP
    kind: SymbolKind
    
    # Location information
    file_path: Optional[str] = None
    line_number: Optional[int] = None
    
    # Parent context (e.g., class name for methods)
    parent_symbol: Optional[str] = None
    parent_display_name: Optional[str] = None
    
    # Additional context for LLM
    signature: Optional[str] = None
    documentation: Optional[str] = None
    
    # Module/package context
    module_path: Optional[str] = None
    
    # Short hash for graph IDs
    short_id: str = ""
    
    def __post_init__(self):
        if not self.short_id:
            self.short_id = hashlib.sha256(self.scip_id.encode()).hexdigest()[:12]
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "scip_id": self.scip_id,
            "display_name": self.display_name,
            "qualified_name": self.qualified_name,
            "category": self.category.value,
            "kind": self.kind.value,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "parent_symbol": self.parent_symbol,
            "parent_display_name": self.parent_display_name,
            "signature": self.signature,
            "documentation": self.documentation,
            "module_path": self.module_path,
            "short_id": self.short_id
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ResolvedSymbolInfo":
        """Create from dictionary."""
        return cls(
            scip_id=data.get("scip_id", ""),
            display_name=data.get("display_name", ""),
            qualified_name=data.get("qualified_name", ""),
            category=SymbolCategory(data.get("category", "unknown")),
            kind=SymbolKind(data.get("kind", "unknown")),
            file_path=data.get("file_path"),
            line_number=data.get("line_number"),
            parent_symbol=data.get("parent_symbol"),
            parent_display_name=data.get("parent_display_name"),
            signature=data.get("signature"),
            documentation=data.get("documentation"),
            module_path=data.get("module_path"),
            short_id=data.get("short_id", "")
        )
    
    def to_llm_description(self) -> str:
        """Generate a description suitable for LLM context."""
        parts = []
        
        # Category and name
        if self.category == SymbolCategory.METHOD:
            if self.parent_display_name:
                parts.append(f"{self.category.value} `{self.parent_display_name}.{self.display_name}`")
            else:
                parts.append(f"{self.category.value} `{self.display_name}`")
        else:
            parts.append(f"{self.category.value} `{self.display_name}`")
        
        # Location
        if self.file_path:
            loc = self.file_path
            if self.line_number:
                loc += f":{self.line_number}"
            parts.append(f"in {loc}")
        
        # Module context
        if self.module_path and self.module_path != self.file_path:
            parts.append(f"(module: {self.module_path})")
        
        return " ".join(parts)


class SymbolNameResolver:
    """
    Unified symbol name resolution service.
    
    Uses the SCIP index to resolve all symbols to human-friendly names
    with complete metadata. Results are cached and can be persisted.
    
    Usage:
        resolver = SymbolNameResolver(scip_index)
        resolved = resolver.resolve("scip-python python ... /MyClass#method().")
        print(resolved.display_name)  # "method"
        print(resolved.qualified_name)  # "module.MyClass.method"
        print(resolved.category)  # SymbolCategory.METHOD
    """
    
    def __init__(self, scip_index: Optional[Dict[str, Any]] = None, repo_path: str = "."):
        self.repo_path = repo_path
        self._index = scip_index or {}
        
        # Resolution cache: scip_id -> ResolvedSymbolInfo
        self._cache: Dict[str, ResolvedSymbolInfo] = {}
        
        # Reverse lookup: display_name -> List[scip_id]
        self._name_to_ids: Dict[str, List[str]] = defaultdict(list)
        
        # Build lookup tables if index provided
        if scip_index:
            self._build_lookup_tables()
    
    def update_index(self, scip_index: Dict[str, Any]):
        """Update the SCIP index and rebuild lookup tables."""
        self._index = scip_index
        self._cache.clear()
        self._name_to_ids.clear()
        self._build_lookup_tables()
    
    def _build_lookup_tables(self):
        """Build fast lookup tables from the SCIP index."""
        for doc in self._index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            # Index from symbols list
            for sym in doc.get("symbols", []):
                scip_id = sym.get("symbol", "")
                if scip_id:
                    resolved = self._resolve_from_symbol_info(scip_id, sym, file_path)
                    self._cache[scip_id] = resolved
                    self._name_to_ids[resolved.display_name.lower()].append(scip_id)
            
            # Index from occurrences with definitions
            for occ in doc.get("occurrences", []):
                scip_id = occ.get("symbol", "")
                roles = occ.get("symbol_roles", 0)
                
                # Only index definitions (role bit 0)
                if scip_id and (roles & 1):
                    if scip_id not in self._cache:
                        resolved = self._resolve_from_occurrence(scip_id, occ, doc, file_path)
                        self._cache[scip_id] = resolved
                        self._name_to_ids[resolved.display_name.lower()].append(scip_id)
        
        print(f"[SymbolNameResolver] Indexed {len(self._cache)} symbols", file=sys.stderr)
    
    def resolve(self, scip_id: str) -> ResolvedSymbolInfo:
        """
        Resolve a SCIP symbol ID to human-friendly information.
        
        Args:
            scip_id: Full SCIP symbol string
            
        Returns:
            ResolvedSymbolInfo with display name, category, etc.
        """
        # Check cache first
        if scip_id in self._cache:
            return self._cache[scip_id]
        
        # Parse and resolve
        resolved = self._parse_scip_symbol(scip_id)
        self._cache[scip_id] = resolved
        self._name_to_ids[resolved.display_name.lower()].append(scip_id)
        
        return resolved
    
    def resolve_batch(self, scip_ids: List[str]) -> Dict[str, ResolvedSymbolInfo]:
        """Resolve multiple symbols at once."""
        results = {}
        for scip_id in scip_ids:
            results[scip_id] = self.resolve(scip_id)
        return results
    
    def find_by_name(self, name: str) -> List[ResolvedSymbolInfo]:
        """Find all symbols matching a display name."""
        name_lower = name.lower()
        scip_ids = self._name_to_ids.get(name_lower, [])
        return [self._cache[sid] for sid in scip_ids if sid in self._cache]
    
    def _resolve_from_symbol_info(
        self,
        scip_id: str,
        sym: Dict[str, Any],
        file_path: str
    ) -> ResolvedSymbolInfo:
        """Resolve from a SymbolInformation entry."""
        display_name = sym.get("display_name") or self._extract_display_name(scip_id)
        kind = self._determine_kind(scip_id, sym)
        category = self._kind_to_category(kind)
        
        # Extract parent context
        enclosing = sym.get("enclosing_symbol", "")
        parent_display = self._extract_display_name(enclosing) if enclosing else None
        
        # Build qualified name
        qualified = self._build_qualified_name(scip_id, file_path)
        
        # Extract module path
        module_path = self._extract_module_path(scip_id, file_path)
        
        # Get documentation
        docs = sym.get("documentation", [])
        doc_text = "\n".join(docs) if docs else None
        
        return ResolvedSymbolInfo(
            scip_id=scip_id,
            display_name=display_name,
            qualified_name=qualified,
            category=category,
            kind=kind,
            file_path=file_path,
            parent_symbol=enclosing if enclosing else None,
            parent_display_name=parent_display,
            documentation=doc_text,
            module_path=module_path
        )
    
    def _resolve_from_occurrence(
        self,
        scip_id: str,
        occ: Dict[str, Any],
        doc: Dict[str, Any],
        file_path: str
    ) -> ResolvedSymbolInfo:
        """Resolve from an occurrence entry."""
        # Check if there's a resolved_name (from source resolver)
        display_name = occ.get("resolved_name") or self._extract_display_name(scip_id)
        
        kind = self._determine_kind(scip_id)
        category = self._kind_to_category(kind)
        
        # Get line number from range
        range_data = occ.get("range", [])
        line_number = range_data[0] + 1 if range_data else None
        
        # Find enclosing symbol
        parent_symbol = self._find_enclosing_symbol(occ, doc)
        parent_display = self._extract_display_name(parent_symbol) if parent_symbol else None
        
        # Build qualified name
        qualified = self._build_qualified_name(scip_id, file_path)
        
        # Extract module path
        module_path = self._extract_module_path(scip_id, file_path)
        
        return ResolvedSymbolInfo(
            scip_id=scip_id,
            display_name=display_name,
            qualified_name=qualified,
            category=category,
            kind=kind,
            file_path=file_path,
            line_number=line_number,
            parent_symbol=parent_symbol,
            parent_display_name=parent_display,
            module_path=module_path
        )
    
    def _parse_scip_symbol(self, scip_id: str) -> ResolvedSymbolInfo:
        """Parse a SCIP symbol string that's not in the index."""
        display_name = self._extract_display_name(scip_id)
        kind = self._determine_kind(scip_id)
        category = self._kind_to_category(kind)
        
        # Try to extract file path from symbol
        file_path = self._extract_file_from_symbol(scip_id)
        
        # Extract parent from symbol structure
        parent_symbol, parent_display = self._extract_parent_from_symbol(scip_id)
        
        # Build qualified name
        qualified = self._build_qualified_name(scip_id, file_path)
        
        # Extract module path
        module_path = self._extract_module_path(scip_id, file_path)
        
        return ResolvedSymbolInfo(
            scip_id=scip_id,
            display_name=display_name,
            qualified_name=qualified,
            category=category,
            kind=kind,
            file_path=file_path,
            parent_symbol=parent_symbol,
            parent_display_name=parent_display,
            module_path=module_path
        )
    
    def _extract_display_name(self, scip_id: str) -> str:
        """Extract human-readable name from SCIP ID."""
        if not scip_id:
            return ""
        
        # Handle local variables: "local 0", "local 1", etc.
        if scip_id.startswith("local "):
            return scip_id
        
        # Split by "/" to get path segments
        parts = scip_id.split("/")
        if not parts:
            return scip_id
        
        last_part = parts[-1]
        
        # Handle parameters: methodName().(paramName)
        if last_part.startswith("(") and last_part.endswith(")"):
            return last_part[1:-1]
        
        # Remove trailing punctuation: ()., #, :
        last_part = last_part.rstrip("().#:")
        
        # Remove backticks
        last_part = last_part.strip("`")
        
        # Handle method notation: ClassName#methodName
        if "#" in last_part:
            method_part = last_part.split("#")[-1]
            method_part = method_part.rstrip("().")
            return method_part
        
        return last_part
    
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
        
        # Parameters: ().(name)
        if "().(" in scip_id or scip_id.endswith(")"):
            if "(" in scip_id.split("/")[-1]:
                last = scip_id.split("/")[-1]
                if last.startswith("("):
                    return SymbolKind.PARAMETER
        
        # Methods: ClassName#methodName().
        if "#" in scip_id:
            if "()" in scip_id or "()." in scip_id:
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
        
        # Local variables
        if "local " in scip_id:
            return SymbolKind.VARIABLE
        
        return SymbolKind.VARIABLE
    
    def _kind_to_category(self, kind: SymbolKind) -> SymbolCategory:
        """Convert SymbolKind to broader SymbolCategory."""
        mapping = {
            SymbolKind.CLASS: SymbolCategory.CLASS,
            SymbolKind.FUNCTION: SymbolCategory.FUNCTION,
            SymbolKind.METHOD: SymbolCategory.METHOD,
            SymbolKind.VARIABLE: SymbolCategory.VARIABLE,
            SymbolKind.CONSTANT: SymbolCategory.CONSTANT,
            SymbolKind.PARAMETER: SymbolCategory.PARAMETER,
            SymbolKind.MODULE: SymbolCategory.MODULE,
            SymbolKind.IMPORT: SymbolCategory.IMPORT,
            SymbolKind.PROPERTY: SymbolCategory.PROPERTY,
            SymbolKind.INTERFACE: SymbolCategory.CLASS,
            SymbolKind.ENUM: SymbolCategory.CLASS,
        }
        return mapping.get(kind, SymbolCategory.UNKNOWN)
    
    def _build_qualified_name(self, scip_id: str, file_path: Optional[str]) -> str:
        """Build a qualified name from SCIP ID."""
        parts = []
        
        # Extract module from file path
        if file_path:
            module = file_path.replace("/", ".").replace("\\", ".")
            if module.endswith(".py"):
                module = module[:-3]
            parts.append(module)
        
        # Parse SCIP path segments
        scip_parts = scip_id.split("/")
        for part in scip_parts:
            # Skip scheme and package info
            if part.startswith("scip-") or part in ("python", ".", "local"):
                continue
            if part.startswith("`") and part.endswith("`"):
                continue  # Skip file markers
            
            # Clean up the part
            clean = part.strip("`").rstrip("().#:")
            if clean and clean not in ("", "."):
                if "#" in clean:
                    subparts = clean.split("#")
                    parts.extend(p for p in subparts if p)
                else:
                    parts.append(clean)
        
        return ".".join(parts) if parts else self._extract_display_name(scip_id)
    
    def _extract_module_path(self, scip_id: str, file_path: Optional[str]) -> Optional[str]:
        """Extract Python module path."""
        import re
        
        # Try from SCIP symbol
        if "`" in scip_id:
            matches = re.findall(r'`([^`]+)`', scip_id)
            for match in matches:
                if "/" not in match and not match.endswith(".py"):
                    return match
        
        # Fall back to file path
        if file_path:
            module = file_path.replace("/", ".").replace("\\", ".")
            if module.endswith(".py"):
                module = module[:-3]
            return module
        
        return None
    
    def _extract_file_from_symbol(self, scip_id: str) -> Optional[str]:
        """Try to extract file path from SCIP symbol."""
        import re
        matches = re.findall(r'`([^`]+\.py)`', scip_id)
        if matches:
            return matches[0]
        return None
    
    def _extract_parent_from_symbol(self, scip_id: str) -> Tuple[Optional[str], Optional[str]]:
        """Extract parent symbol from SCIP ID structure."""
        if "#" not in scip_id:
            return None, None
        
        parts = scip_id.rsplit("#", 1)
        if len(parts) == 2:
            parent_scip = parts[0] + "#"
            parent_display = self._extract_display_name(parent_scip)
            return parent_scip, parent_display
        
        return None, None
    
    def _find_enclosing_symbol(self, occ: Dict[str, Any], doc: Dict[str, Any]) -> Optional[str]:
        """Find the enclosing symbol for an occurrence."""
        occ_range = occ.get("range", [])
        if not occ_range:
            return None
        
        occ_line = occ_range[0]
        
        candidates = []
        for other_occ in doc.get("occurrences", []):
            other_roles = other_occ.get("symbol_roles", 0)
            if not (other_roles & 1):
                continue
            
            other_range = other_occ.get("range", [])
            if not other_range:
                continue
            
            other_line = other_range[0]
            other_symbol = other_occ.get("symbol", "")
            
            if other_line < occ_line:
                kind = self._determine_kind(other_symbol)
                if kind in (SymbolKind.CLASS, SymbolKind.FUNCTION, SymbolKind.METHOD):
                    candidates.append((other_line, other_symbol))
        
        if candidates:
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1]
        
        return None
    
    def get_all_resolved(self) -> Dict[str, ResolvedSymbolInfo]:
        """Get all resolved symbols from cache."""
        return dict(self._cache)
    
    def to_dict(self) -> Dict[str, Dict[str, Any]]:
        """Serialize all resolved symbols to dict."""
        return {scip_id: info.to_dict() for scip_id, info in self._cache.items()}
    
    def from_dict(self, data: Dict[str, Dict[str, Any]]):
        """Load resolved symbols from dict."""
        for scip_id, info_dict in data.items():
            resolved = ResolvedSymbolInfo.from_dict(info_dict)
            self._cache[scip_id] = resolved
            self._name_to_ids[resolved.display_name.lower()].append(scip_id)