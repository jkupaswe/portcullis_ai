"""
Unified Symbol Name Resolution Service.

Ensures all symbols throughout the temporal analysis pipeline have:
- Human-friendly display names
- Accurate symbol kind (class, function, method, variable, etc.)
- File location context
- Consistent resolution across all downstream uses

This is the single source of truth for symbol name resolution.
"""
import re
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
    
    SCIP Symbol Format Examples:
    - Class: scip-python python . 1.0.0 `utils.logger`/MinifierLogger#
    - Method: scip-python python . 1.0.0 `utils.logger`/MinifierLogger#log_error().
    - Parameter: scip-python python . 1.0.0 `utils.logger`/MinifierLogger#log_error().(self)
    - Function: scip-python python . 1.0.0 `utils.helper`/process_data().
    - Module: scip-python python . 1.0.0 `utils.logger`/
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
                    # SKIP unresolved local symbols - they shouldn't be cached
                    if scip_id.startswith("local "):
                        continue
                    
                    resolved = self._resolve_from_symbol_info(scip_id, sym, file_path)
                    self._cache[scip_id] = resolved
                    self._name_to_ids[resolved.display_name.lower()].append(scip_id)
            
            # Index from occurrences with definitions
            for occ in doc.get("occurrences", []):
                scip_id = occ.get("symbol", "")
                roles = occ.get("symbol_roles", 0)
                
                # Only index definitions (role bit 0)
                if scip_id and (roles & 1):
                    # SKIP unresolved local symbols
                    if scip_id.startswith("local "):
                        # BUT: Check if it was resolved by source_resolver
                        resolved_name = occ.get("resolved_name")
                        if resolved_name and resolved_name != scip_id:
                            # Use the resolved name instead
                            resolved = self._resolve_from_occurrence(scip_id, occ, doc, file_path)
                            # Override with actual resolved name
                            resolved.display_name = resolved_name
                            resolved.qualified_name = self._build_qualified_name_with_resolved(
                                resolved_name, file_path
                            )
                            self._cache[scip_id] = resolved
                            self._name_to_ids[resolved_name.lower()].append(scip_id)
                        # else: Skip - unresolved local symbol
                        continue
                    
                    if scip_id not in self._cache:
                        resolved = self._resolve_from_occurrence(scip_id, occ, doc, file_path)
                        self._cache[scip_id] = resolved
                        self._name_to_ids[resolved.display_name.lower()].append(scip_id)
        
        print(f"[SymbolNameResolver] Indexed {len(self._cache)} symbols", file=sys.stderr)
    
    def _build_qualified_name_with_resolved(self, resolved_name: str, file_path: Optional[str]) -> str:
        """Build qualified name using a resolved display name."""
        parts = []
        
        # Extract module from file path
        if file_path:
            module = file_path.replace("/", ".").replace("\\", ".")
            if module.endswith(".py"):
                module = module[:-3]
            parts.append(module)
        
        parts.append(resolved_name)
        return ".".join(parts)
    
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
        
        # IMPORTANT: Don't cache unresolved local symbols
        if scip_id.startswith("local "):
            # Return a temporary result but DON'T cache it
            return self._parse_scip_symbol(scip_id)
        
        # Parse and resolve (non-local symbols)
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
        """
        Extract human-readable name from SCIP ID.
        
        SCIP Format Analysis:
        - `module.path`/ClassName#methodName().(paramName)
        - After `/` and before `#` = class name
        - After `#` and before `().` = method name
        - Inside final `()` after `().` = parameter name
        """
        if not scip_id:
            return ""
        
        # Handle local variables: "local 0", "local 1", etc.
        if scip_id.startswith("local "):
            return scip_id
        
        # Get the last meaningful segment after the package info
        # Split by space first to skip "scip-python python . 1.0.0"
        parts = scip_id.split(" ")
        if len(parts) < 4:
            return scip_id
        
        # The descriptor part is everything after the version
        descriptor = " ".join(parts[4:]) if len(parts) > 4 else parts[-1]
        
        # 1. Check for PARAMETER: pattern is methodName().(paramName)
        param_match = re.search(r'\.\(([^)]+)\)$', descriptor)
        if param_match:
            return param_match.group(1)
        
        # 2. Check for METHOD: pattern is ClassName#methodName().
        method_match = re.search(r'#([^#(]+)\(\)\.?$', descriptor)
        if method_match:
            return method_match.group(1)
        
        # 3. Check for CLASS: pattern is /ClassName# or /`ClassName`#
        class_match = re.search(r'/`?([^`#/]+)`?#$', descriptor)
        if class_match:
            return class_match.group(1)
        
        # 4. Check for MODULE: pattern ends with /
        if descriptor.endswith('/'):
            # Extract module name from backticks
            module_match = re.search(r'`([^`]+)`/$', descriptor)
            if module_match:
                # Return just the last part of the module path
                module_path = module_match.group(1)
                return module_path.split('.')[-1]
        
        # 5. Check for standalone FUNCTION: pattern is functionName().
        func_match = re.search(r'/`?([^`#/]+)`?\(\)\.?$', descriptor)
        if func_match:
            return func_match.group(1)
        
        # 6. Check for VARIABLE: pattern is /`varName`. or /varName.
        var_match = re.search(r'/`?([^`#/]+)`?\.?$', descriptor)
        if var_match:
            name = var_match.group(1)
            # Don't return if it looks like a file path
            if not name.endswith('.py'):
                return name
        
        # Fallback: try to extract something meaningful
        # Split by common delimiters and get the last clean part
        for delim in ['#', '/']:
            if delim in descriptor:
                last_part = descriptor.split(delim)[-1]
                # Clean up
                clean = last_part.strip('`').rstrip('().')
                if clean and not clean.startswith('('):
                    return clean
        
        return scip_id

    def _determine_kind(self, scip_id: str, sym: Optional[Dict] = None) -> SymbolKind:
        """
        Determine symbol kind from SCIP ID and optional symbol info.
        
        Detection order (most specific first):
        1. Parameter: has ().(name) at the end
        2. Method: has # followed by name()
        3. Class: ends with # (after class name)
        4. Function: has () but no #
        5. Module: ends with /
        6. Variable: everything else
        """
        # Check symbol info first (from SCIP index)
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
        
        if not scip_id:
            return SymbolKind.UNKNOWN
        
        # Local variables
        if scip_id.startswith("local "):
            return SymbolKind.VARIABLE
        
        # 1. PARAMETER: ends with ().(name)
        # Pattern: methodName().(paramName)
        if re.search(r'\.\([^)]+\)$', scip_id):
            return SymbolKind.PARAMETER
        
        # 2. METHOD: has # and ()
        # Pattern: ClassName#methodName().
        if '#' in scip_id and re.search(r'#[^#]+\(\)', scip_id):
            return SymbolKind.METHOD
        
        # 3. CLASS: ends with # (after class name, not method)
        # Pattern: /ClassName# or /`ClassName`#
        if scip_id.rstrip().endswith('#'):
            return SymbolKind.CLASS
        
        # 4. PROPERTY: has # but no ()
        # Pattern: ClassName#propertyName.
        if '#' in scip_id and '()' not in scip_id:
            return SymbolKind.PROPERTY
        
        # 5. FUNCTION: has () but no #
        # Pattern: /functionName().
        if '()' in scip_id and '#' not in scip_id:
            return SymbolKind.FUNCTION
        
        # 6. MODULE: ends with /
        if scip_id.rstrip().endswith('/'):
            return SymbolKind.MODULE
        
        # Default to variable
        return SymbolKind.VARIABLE

    def _kind_to_category(self, kind: SymbolKind) -> SymbolCategory:
        """Convert SymbolKind to broader SymbolCategory."""
        mapping = {
            SymbolKind.FUNCTION: SymbolCategory.FUNCTION,
            SymbolKind.METHOD: SymbolCategory.METHOD,
            SymbolKind.CLASS: SymbolCategory.CLASS,
            SymbolKind.VARIABLE: SymbolCategory.VARIABLE,
            SymbolKind.CONSTANT: SymbolCategory.CONSTANT,
            SymbolKind.PARAMETER: SymbolCategory.PARAMETER,
            SymbolKind.MODULE: SymbolCategory.MODULE,
            SymbolKind.INTERFACE: SymbolCategory.CLASS,
            SymbolKind.PROPERTY: SymbolCategory.PROPERTY,
            SymbolKind.IMPORT: SymbolCategory.IMPORT,
            SymbolKind.ENUM: SymbolCategory.CLASS,
            SymbolKind.UNKNOWN: SymbolCategory.UNKNOWN,
        }
        return mapping.get(kind, SymbolCategory.UNKNOWN)

    def _build_qualified_name(self, scip_id: str, file_path: Optional[str]) -> str:
        """
        Build a fully qualified name from SCIP ID.
        
        Examples:
        - Class: utils.logger.MinifierLogger
        - Method: utils.logger.MinifierLogger.log_error
        - Parameter: utils.logger.MinifierLogger.log_error.self
        """
        parts = []
        
        # Extract module from file path or SCIP ID
        module_path = self._extract_module_path(scip_id, file_path)
        if module_path:
            parts.append(module_path)
        
        # Parse the SCIP descriptor part
        scip_parts = scip_id.split(" ")
        if len(scip_parts) < 4:
            return self._extract_display_name(scip_id)
        
        descriptor = " ".join(scip_parts[4:]) if len(scip_parts) > 4 else scip_parts[-1]
        
        # Extract class name (after / and before #)
        class_match = re.search(r'/`?([^`#/]+)`?#', descriptor)
        if class_match:
            parts.append(class_match.group(1))
        
        # Extract method name (after # and before ().)
        method_match = re.search(r'#([^#(]+)\(\)', descriptor)
        if method_match:
            parts.append(method_match.group(1))
        
        # Extract parameter name (inside final parentheses)
        param_match = re.search(r'\.\(([^)]+)\)$', descriptor)
        if param_match:
            parts.append(param_match.group(1))
        
        # If we got nothing from the descriptor, try display name
        if len(parts) <= 1:
            display = self._extract_display_name(scip_id)
            if display and display != scip_id:
                if parts:
                    parts.append(display)
                else:
                    return display
        
        return ".".join(parts) if parts else self._extract_display_name(scip_id)

    def _extract_module_path(self, scip_id: str, file_path: Optional[str]) -> Optional[str]:
        """Extract Python module path from SCIP ID or file path."""
        # Try to extract from SCIP ID first (more accurate)
        # Pattern: `module.path`/
        module_match = re.search(r'`([^`]+)`/', scip_id)
        if module_match:
            return module_match.group(1)
        
        # Fallback to file path
        if file_path:
            module = file_path.replace("/", ".").replace("\\", ".")
            if module.endswith(".py"):
                module = module[:-3]
            # Remove common prefixes
            for prefix in ["src.", "lib.", "historepo_ai."]:
                if module.startswith(prefix):
                    module = module[len(prefix):]
            return module
        
        return None
    
    def _extract_class_name(self, scip_id: str) -> Optional[str]:
        """Extract class name from SCIP ID if present."""
        # Pattern: /ClassName# or /`ClassName`#
        class_match = re.search(r'/`?([^`#/]+)`?#', scip_id)
        if class_match:
            return class_match.group(1)
        return None

    def _extract_method_name(self, scip_id: str) -> Optional[str]:
        """Extract method name from SCIP ID if present."""
        # Pattern: #methodName().
        method_match = re.search(r'#([^#(]+)\(\)', scip_id)
        if method_match:
            return method_match.group(1)
        return None

    def _extract_parent_from_symbol(self, scip_id: str) -> Tuple[Optional[str], Optional[str]]:
        """Extract parent symbol from SCIP ID structure."""
        # For parameters, parent is the method
        param_match = re.search(r'\.\([^)]+\)$', scip_id)
        if param_match:
            # Remove the parameter part to get method
            method_scip = scip_id[:param_match.start()] + '.'
            method_name = self._extract_method_name(scip_id)
            return method_scip, method_name
        
        # For methods, parent is the class
        if '#' in scip_id and '()' in scip_id:
            # Extract class part
            class_match = re.search(r'^(.*?#)([^(]+)\(\)', scip_id)
            if class_match:
                class_scip = class_match.group(1)
                class_name = self._extract_class_name(scip_id)
                return class_scip, class_name
        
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