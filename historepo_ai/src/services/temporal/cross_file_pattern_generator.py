"""
Generates regex search patterns for cross-file reference discovery.

Designed to be lightweight and produce agent-executable patterns
without over-engineering the solution.
"""
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
import re

from models.cross_file_search import CrossFileSearchInstruction

# Import symbol resolution types
try:
    from services.temporal.symbol_name_resolver import ResolvedSymbolInfo, SymbolCategory
    HAS_SYMBOL_RESOLVER = True
except ImportError:
    HAS_SYMBOL_RESOLVER = False
    # Fallback definitions
    from enum import Enum
    
    class SymbolCategory(Enum):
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
        scip_id: str = ""
        display_name: str = ""
        qualified_name: str = ""
        category: SymbolCategory = SymbolCategory.UNKNOWN
        kind: str = ""
        file_path: str = ""
        module_path: str = ""
        parent_display_name: str = ""


class CrossFilePatternGenerator:
    """
    Generates search patterns for agent-driven cross-file discovery.
    
    Pattern Strategy:
    - Classes: Import patterns + instantiation patterns
    - Functions: Import patterns + call patterns
    - Methods: Attribute access patterns (after resolving class)
    - Constants: Direct usage patterns
    """
    
    # Python-specific import patterns
    PYTHON_IMPORT_PATTERNS = [
        r"from\s+{module}\s+import\s+.*\b{name}\b",      # from x import Name
        r"from\s+{module}\s+import\s+\([^)]*{name}",     # from x import ( ... Name
        r"import\s+{module}",                             # import module (then module.Name)
    ]
    
    # Usage patterns by category
    PYTHON_USAGE_PATTERNS = {
        SymbolCategory.CLASS: [
            r"\b{name}\s*\(",                             # Instantiation: ClassName(
            r":\s*{name}\b",                              # Type hint: x: ClassName
            r"->\s*{name}\b",                             # Return type: -> ClassName
            r"\[{name}\]",                                # Generic: List[ClassName]
            r"isinstance\s*\([^,]+,\s*{name}\s*\)",       # isinstance check
            r"issubclass\s*\([^,]+,\s*{name}\s*\)",       # issubclass check
            r"class\s+\w+\s*\([^)]*{name}[^)]*\)",        # Inheritance
        ],
        SymbolCategory.FUNCTION: [
            r"\b{name}\s*\(",                             # Call: function_name(
            r"=\s*{name}\s*$",                            # Assignment: x = function_name
            r"\[[\"\']{name}[\"\']\]",                    # Dict key: funcs["function_name"]
        ],
        SymbolCategory.METHOD: [
            r"\.{name}\s*\(",                             # Method call: obj.method(
        ],
        SymbolCategory.CONSTANT: [
            r"\b{name}\b",                                # Direct usage
        ],
        SymbolCategory.MODULE: [
            r"import\s+{name}",                           # import module
            r"from\s+{name}\s+import",                    # from module import
        ],
    }
    
    def __init__(self):
        self._cache: Dict[str, CrossFileSearchInstruction] = {}
    
    def generate_instruction(
        self,
        symbol_info: ResolvedSymbolInfo,
        known_dependents: int = 0,
        known_files: Optional[List[str]] = None
    ) -> CrossFileSearchInstruction:
        """
        Generate search instructions for a symbol.
        
        Args:
            symbol_info: Resolved symbol information
            known_dependents: Number of dependents already found by SCIP
            known_files: Files already known to depend on this symbol
            
        Returns:
            CrossFileSearchInstruction for agent consumption
        """
        cache_key = f"{symbol_info.scip_id}:{known_dependents}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        
        patterns = self._build_patterns(symbol_info)
        usage_examples = self._build_usage_examples(symbol_info)
        rationale = self._build_rationale(symbol_info, known_dependents, known_files)
        
        instruction = CrossFileSearchInstruction(
            symbol_name=symbol_info.display_name,
            search_patterns=patterns,
            file_extensions=self._get_file_extensions(symbol_info),
            exclude_patterns=[
                "**/test_*", 
                "**/tests/**",
                "**/__pycache__/**", 
                "**/.*",
                "**/*.pyc",
                "**/venv/**",
                "**/.venv/**",
            ],
            context_lines=3,
            search_rationale=rationale,
            usage_patterns=usage_examples,
        )
        
        self._cache[cache_key] = instruction
        return instruction
    
    def generate_instruction_from_graph(
        self,
        symbol_id: str,
        graph: "RustworkxDependencyGraph",
        known_dependents: int = 0,
        known_files: Optional[List[str]] = None
    ) -> Optional[CrossFileSearchInstruction]:
        """
        Generate search instructions using graph data.
        
        Convenience method that builds ResolvedSymbolInfo from graph.
        """
        symbol_data = graph.get_symbol(symbol_id)
        if not symbol_data:
            return None
        
        # Build ResolvedSymbolInfo from graph data
        display_name = graph.get_display_name(symbol_id)
        kind = symbol_data.get("kind", "unknown")
        file_path = symbol_data.get("file_path", "")
        
        # Map kind to category
        category_map = {
            "class": SymbolCategory.CLASS,
            "function": SymbolCategory.FUNCTION,
            "method": SymbolCategory.METHOD,
            "module": SymbolCategory.MODULE,
            "variable": SymbolCategory.VARIABLE,
            "constant": SymbolCategory.CONSTANT,
        }
        category = category_map.get(kind, SymbolCategory.UNKNOWN)
        
        # Extract module path from file path
        module_path = self._file_path_to_module(file_path)
        
        symbol_info = ResolvedSymbolInfo(
            scip_id=symbol_id,
            display_name=display_name,
            qualified_name=f"{module_path}.{display_name}" if module_path else display_name,
            category=category,
            kind=kind,
            file_path=file_path,
            module_path=module_path,
            parent_display_name="",
        )
        
        return self.generate_instruction(symbol_info, known_dependents, known_files)
    
    def _build_patterns(self, symbol_info: ResolvedSymbolInfo) -> List[str]:
        """Build regex patterns for the symbol."""
        patterns = []
        name = re.escape(symbol_info.display_name)
        module = self._extract_module_for_pattern(symbol_info)
        
        # Import patterns (if we have module info)
        if module:
            for pattern in self.PYTHON_IMPORT_PATTERNS:
                if "{module}" in pattern:
                    patterns.append(pattern.format(name=name, module=module))
        
        # Always add simple import pattern
        patterns.append(rf"import\s+.*\b{name}\b")
        patterns.append(rf"from\s+\S+\s+import\s+.*\b{name}\b")
        
        # Usage patterns based on category
        category_patterns = self.PYTHON_USAGE_PATTERNS.get(
            symbol_info.category, 
            self.PYTHON_USAGE_PATTERNS.get(SymbolCategory.FUNCTION, [])
        )
        for pattern in category_patterns:
            patterns.append(pattern.format(name=name))
        
        # Deduplicate while preserving order
        seen = set()
        unique_patterns = []
        for p in patterns:
            if p not in seen:
                seen.add(p)
                unique_patterns.append(p)
        
        return unique_patterns
    
    def _extract_module_for_pattern(self, symbol_info: ResolvedSymbolInfo) -> Optional[str]:
        """Extract module path for import pattern matching."""
        if symbol_info.module_path:
            # Escape dots and allow partial matches
            return re.escape(symbol_info.module_path).replace(r"\.", r"\.?")
        
        # Try to extract from file path
        if symbol_info.file_path:
            module = self._file_path_to_module(symbol_info.file_path)
            if module:
                return re.escape(module).replace(r"\.", r"\.?")
        
        return None
    
    def _file_path_to_module(self, file_path: str) -> str:
        """Convert file path to Python module path."""
        if not file_path:
            return ""
        
        # Remove common prefixes
        for prefix in ["src/", "lib/", "historepo_ai/"]:
            if file_path.startswith(prefix):
                file_path = file_path[len(prefix):]
                break
        
        # Remove .py extension and convert slashes to dots
        if file_path.endswith(".py"):
            file_path = file_path[:-3]
        
        module = file_path.replace("/", ".").replace("\\", ".")
        
        # Remove __init__ suffix
        if module.endswith(".__init__"):
            module = module[:-9]
        
        return module
    
    def _build_usage_examples(self, symbol_info: ResolvedSymbolInfo) -> List[str]:
        """Build human-readable usage examples."""
        name = symbol_info.display_name
        module = symbol_info.module_path or "module"
        examples = []
        
        if symbol_info.category == SymbolCategory.CLASS:
            examples = [
                f"`from {module} import {name}`",
                f"`instance = {name}(...)`",
                f"`def func(x: {name}) -> ...`",
                f"`class Child({name}): ...`",
            ]
        elif symbol_info.category == SymbolCategory.FUNCTION:
            examples = [
                f"`from {module} import {name}`",
                f"`result = {name}(...)`",
                f"`callback = {name}`",
            ]
        elif symbol_info.category == SymbolCategory.METHOD:
            parent = symbol_info.parent_display_name or "instance"
            examples = [
                f"`{parent.lower()}.{name}(...)`",
                f"`result = obj.{name}()`",
            ]
        elif symbol_info.category == SymbolCategory.MODULE:
            examples = [
                f"`import {name}`",
                f"`from {name} import ...`",
            ]
        else:
            examples = [
                f"`from {module} import {name}`",
                f"`... {name} ...`",
            ]
        
        return examples
    
    def _build_rationale(
        self,
        symbol_info: ResolvedSymbolInfo,
        known_dependents: int,
        known_files: Optional[List[str]]
    ) -> str:
        """Build rationale for why cross-file search is needed."""
        category_name = symbol_info.category.value if hasattr(symbol_info.category, 'value') else str(symbol_info.category)
        
        if known_dependents == 0:
            return (
                f"SCIP found **no in-file dependents** for `{symbol_info.display_name}`. "
                f"This {category_name} may be used in other files through imports. "
                f"Cross-file search is **critical** to avoid missing breaking changes."
            )
        else:
            files_note = ""
            if known_files:
                file_list = ', '.join(f"`{f}`" for f in known_files[:3])
                files_note = f" (in {file_list}{'...' if len(known_files) > 3 else ''})"
            return (
                f"SCIP found **{known_dependents} dependents**{files_note} for `{symbol_info.display_name}`. "
                f"However, additional cross-file references may exist that weren't captured by static analysis. "
                f"Verify completeness before refactoring."
            )
    
    def _get_file_extensions(self, symbol_info: ResolvedSymbolInfo) -> List[str]:
        """Get relevant file extensions based on the symbol's language."""
        # For now, Python-focused
        return [".py", ".pyi"]


# Singleton instance for convenience
_pattern_generator: Optional[CrossFilePatternGenerator] = None


def get_pattern_generator() -> CrossFilePatternGenerator:
    """Get the singleton pattern generator instance."""
    global _pattern_generator
    if _pattern_generator is None:
        _pattern_generator = CrossFilePatternGenerator()
    return _pattern_generator