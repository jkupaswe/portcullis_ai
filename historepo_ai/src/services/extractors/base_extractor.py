"""Base classes for language-agnostic symbol extraction."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Set
from enum import Enum


class SymbolType(Enum):
    """Types of code symbols we can extract."""
    FUNCTION = "function"
    METHOD = "method"
    CLASS = "class"
    INTERFACE = "interface"
    IMPORT = "import"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ENUM = "enum"
    TYPE = "type"
    STRUCT = "struct"
    TRAIT = "trait"
    MODULE = "module"


@dataclass
class SymbolInfo:
    """Information about a code symbol."""
    name: str
    type: SymbolType
    line_number: int
    column: int = 0  # Column offset (0-indexed) for accurate source positions
    parameters: List[str] = field(default_factory=list)
    return_type: Optional[str] = None
    is_async: bool = False
    is_exported: bool = False
    docstring: Optional[str] = None
    modifiers: Set[str] = field(default_factory=set)

    def __hash__(self):
        return hash((self.name, self.type, self.line_number, self.column))
    
    def __eq__(self, other):
        if not isinstance(other, SymbolInfo):
            return False
        return (self.name == other.name and
                self.type == other.type and
                self.line_number == other.line_number and
                self.column == other.column)

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "name": self.name,
            "type": self.type.value,
            "line_number": self.line_number,
            "column": self.column,
            "parameters": self.parameters,
            "return_type": self.return_type,
            "is_async": self.is_async,
            "is_exported": self.is_exported,
            "docstring": self.docstring,
            "modifiers": list(self.modifiers)
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SymbolInfo":
        """Create SymbolInfo from dictionary."""
        return cls(
            name=data["name"],
            type=SymbolType(data["type"]),
            line_number=data["line_number"],
            column=data.get("column", 0),  # Default for backward compatibility
            parameters=data.get("parameters", []),
            return_type=data.get("return_type"),
            is_async=data.get("is_async", False),
            is_exported=data.get("is_exported", False),
            docstring=data.get("docstring"),
            modifiers=set(data.get("modifiers", []))
        )


class BaseExtractor(ABC):
    """Abstract base class for symbol extractors."""
    
    @abstractmethod
    def extract_symbols(self, code: str) -> Dict[str, List[SymbolInfo]]:
        """
        Extract symbols from code.
        
        Returns:
            Dict with keys: 'functions', 'classes', 'imports', 'variables', 'constants'
        """
        pass
    
    @abstractmethod
    def get_language_name(self) -> str:
        """Return the language name this extractor handles."""
        pass
    
    def extract_symbol_names(self, code: str, symbol_type: SymbolType) -> List[str]:
        """Extract just the names of a specific symbol type."""
        symbols = self.extract_symbols(code)
        type_key = symbol_type.value + 's'
        return [s.name for s in symbols.get(type_key, [])]
    
    def get_all_symbol_names(self, code: str) -> Dict[str, List[str]]:
        """Extract all symbol names grouped by type."""
        symbols = self.extract_symbols(code)
        return {
            key: [s.name for s in value]
            for key, value in symbols.items()
        }
    
    def count_symbols(self, code: str) -> Dict[str, int]:
        """Count symbols by type."""
        symbols = self.extract_symbols(code)
        return {key: len(value) for key, value in symbols.items()}