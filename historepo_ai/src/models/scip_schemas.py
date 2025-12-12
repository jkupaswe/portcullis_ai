"""
SCIP (Sourcegraph Code Intelligence Protocol) type definitions.

Based on the SCIP specification:
https://github.com/sourcegraph/scip/blob/main/scip.proto
"""
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import List, Optional, Dict, Set
from datetime import datetime


class SymbolRole(IntEnum):
    """Role of a symbol occurrence in the code."""
    UNSPECIFIED = 0
    DEFINITION = 1 << 0          # Symbol is defined here
    IMPORT = 1 << 1              # Symbol is imported
    WRITE_ACCESS = 1 << 2        # Symbol is written to
    READ_ACCESS = 1 << 3         # Symbol is read from
    GENERATED = 1 << 4           # Symbol is generated code
    TEST = 1 << 5                # Symbol is in test code
    FORWARD_DEFINITION = 1 << 6  # Forward declaration (C/C++)


class SyntaxKind(Enum):
    """Syntax kind for symbols."""
    UNSPECIFIED = "unspecified"
    COMMENT = "comment"
    PUNCTUATION_DELIMITER = "punctuation_delimiter"
    PUNCTUATION_BRACKET = "punctuation_bracket"
    KEYWORD = "keyword"
    IDENTIFIER_KEYWORD = "identifier_keyword"  # e.g., self, this
    IDENTIFIER_OPERATOR = "identifier_operator"
    IDENTIFIER = "identifier"
    IDENTIFIER_BUILTIN = "identifier_builtin"
    IDENTIFIER_NULL = "identifier_null"
    IDENTIFIER_CONSTANT = "identifier_constant"
    IDENTIFIER_MUTABLE_GLOBAL = "identifier_mutable_global"
    IDENTIFIER_PARAMETER = "identifier_parameter"
    IDENTIFIER_LOCAL = "identifier_local"
    IDENTIFIER_SHADOWED = "identifier_shadowed"
    IDENTIFIER_NAMESPACE = "identifier_namespace"
    IDENTIFIER_MODULE = "identifier_module"
    IDENTIFIER_FUNCTION = "identifier_function"
    IDENTIFIER_FUNCTION_DEFINITION = "identifier_function_definition"
    IDENTIFIER_MACRO = "identifier_macro"
    IDENTIFIER_MACRO_DEFINITION = "identifier_macro_definition"
    IDENTIFIER_TYPE = "identifier_type"
    IDENTIFIER_ATTRIBUTE = "identifier_attribute"
    REGEX_ESCAPE = "regex_escape"
    REGEX_REPEATED = "regex_repeated"
    REGEX_WILDCARD = "regex_wildcard"
    REGEX_DELIMITER = "regex_delimiter"
    REGEX_JOIN = "regex_join"
    STRING_LITERAL = "string_literal"
    STRING_LITERAL_KEY = "string_literal_key"
    STRING_LITERAL_ESCAPE = "string_literal_escape"
    STRING_LITERAL_SPECIAL = "string_literal_special"
    CHARACTER_LITERAL = "character_literal"
    NUMERIC_LITERAL = "numeric_literal"
    BOOLEAN_LITERAL = "boolean_literal"
    TAG = "tag"
    TAG_ATTRIBUTE = "tag_attribute"
    TAG_DELIMITER = "tag_delimiter"


class Language(Enum):
    """Supported programming languages."""
    PYTHON = "python"
    TYPESCRIPT = "typescript"
    JAVASCRIPT = "javascript"
    JAVA = "java"
    GO = "go"
    RUST = "rust"
    C = "c"
    CPP = "cpp"
    CSHARP = "csharp"


@dataclass
class Position:
    """A position in a source file."""
    line: int          # 0-indexed line number
    character: int     # 0-indexed character offset (UTF-16)
    
    def to_tuple(self) -> tuple:
        return (self.line, self.character)
    
    def __lt__(self, other: 'Position') -> bool:
        return self.to_tuple() < other.to_tuple()
    
    def __le__(self, other: 'Position') -> bool:
        return self.to_tuple() <= other.to_tuple()
    
    def __gt__(self, other: 'Position') -> bool:
        return self.to_tuple() > other.to_tuple()
    
    def __ge__(self, other: 'Position') -> bool:
        return self.to_tuple() >= other.to_tuple()
    
    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Position):
            return NotImplemented
        return self.to_tuple() == other.to_tuple()


@dataclass
class Range:
    """A range in a source file."""
    start: Position
    end: Position
    
    def contains(self, pos: Position) -> bool:
        return self.start <= pos <= self.end
    
    def to_scip_range(self) -> List[int]:
        """Convert to SCIP's compact range format [startLine, startChar, endLine, endChar]."""
        if self.start.line == self.end.line:
            # Single-line: [line, startChar, endChar]
            return [self.start.line, self.start.character, self.end.character]
        # Multi-line: [startLine, startChar, endLine, endChar]
        return [self.start.line, self.start.character, self.end.line, self.end.character]
    
    @classmethod
    def from_scip_range(cls, scip_range: List[int]) -> 'Range':
        """Parse SCIP's compact range format."""
        if len(scip_range) == 3:
            # Single-line
            return cls(
                start=Position(scip_range[0], scip_range[1]),
                end=Position(scip_range[0], scip_range[2])
            )
        # Multi-line
        return cls(
            start=Position(scip_range[0], scip_range[1]),
            end=Position(scip_range[2], scip_range[3])
        )


@dataclass
class Relationship:
    """A relationship between symbols."""
    symbol: str                      # Target symbol identifier
    is_reference: bool = False       # Reference relationship
    is_implementation: bool = False  # Implements relationship
    is_type_definition: bool = False # Type definition relationship
    is_definition: bool = False      # Definition relationship


@dataclass
class SymbolInformation:
    """
    Detailed information about a symbol.
    This is the SCIP equivalent of LSP's SymbolInformation.
    """
    symbol: str                              # Unique symbol identifier (SCIP symbol string)
    documentation: List[str] = field(default_factory=list)  # Docstrings/comments
    relationships: List[Relationship] = field(default_factory=list)
    kind: SyntaxKind = SyntaxKind.IDENTIFIER
    display_name: str = ""                   # Human-readable name
    signature_documentation: str = ""        # Type signature
    enclosing_symbol: str = ""               # Parent symbol (for methods in classes)


@dataclass
class Occurrence:
    """
    An occurrence of a symbol in a document.
    This represents where a symbol is used (defined, referenced, etc.)
    """
    range: Range
    symbol: str                              # SCIP symbol identifier
    symbol_roles: int = 0                    # Bitmask of SymbolRole values
    override_documentation: List[str] = field(default_factory=list)
    syntax_kind: SyntaxKind = SyntaxKind.IDENTIFIER
    diagnostics: List[str] = field(default_factory=list)
    enclosing_range: Optional[Range] = None  # Range of enclosing scope
    
    def is_definition(self) -> bool:
        return bool(self.symbol_roles & SymbolRole.DEFINITION)
    
    def is_reference(self) -> bool:
        return not self.is_definition()
    
    def is_import(self) -> bool:
        return bool(self.symbol_roles & SymbolRole.IMPORT)
    
    def is_write(self) -> bool:
        return bool(self.symbol_roles & SymbolRole.WRITE_ACCESS)
    
    def is_read(self) -> bool:
        return bool(self.symbol_roles & SymbolRole.READ_ACCESS)


@dataclass
class Document:
    """
    A SCIP-indexed document.
    Contains all symbols and occurrences for a single source file.
    """
    relative_path: str                       # Path relative to repo root
    language: Language
    occurrences: List[Occurrence] = field(default_factory=list)
    symbols: List[SymbolInformation] = field(default_factory=list)
    text: str = ""                           # Optional: source text
    
    def get_definitions(self) -> List[Occurrence]:
        """Get all definition occurrences."""
        return [o for o in self.occurrences if o.is_definition()]
    
    def get_references(self, symbol: str) -> List[Occurrence]:
        """Get all references to a specific symbol."""
        return [o for o in self.occurrences if o.symbol == symbol and o.is_reference()]
    
    def get_symbol_at(self, line: int, character: int) -> Optional[str]:
        """Get the symbol at a specific position."""
        pos = Position(line, character)
        for occ in self.occurrences:
            if occ.range.contains(pos):
                return occ.symbol
        return None
    
    def get_symbol_info(self, symbol: str) -> Optional[SymbolInformation]:
        """Get symbol information by symbol identifier."""
        for info in self.symbols:
            if info.symbol == symbol:
                return info
        return None


@dataclass
class Metadata:
    """Metadata about a SCIP index."""
    version: int = 1                         # SCIP protocol version
    tool_info: Dict[str, str] = field(default_factory=dict)
    project_root: str = ""
    text_document_encoding: str = "UTF-8"


@dataclass 
class Index:
    """
    A complete SCIP index for a repository snapshot.
    This represents all code intelligence data for a specific commit.
    """
    metadata: Metadata
    documents: List[Document] = field(default_factory=list)
    external_symbols: List[SymbolInformation] = field(default_factory=list)
    
    # Historepo-specific extensions
    commit_hash: str = ""
    indexed_at: datetime = field(default_factory=datetime.utcnow)
    parent_index_hash: str = ""              # For incremental indexing
    
    def get_document(self, path: str) -> Optional[Document]:
        """Get a document by path."""
        for doc in self.documents:
            if doc.relative_path == path:
                return doc
        return None
    
    def find_definition(self, symbol: str) -> Optional[tuple]:
        """Find where a symbol is defined. Returns (document, occurrence)."""
        for doc in self.documents:
            for occ in doc.occurrences:
                if occ.symbol == symbol and occ.is_definition():
                    return (doc, occ)
        return None
    
    def find_references(self, symbol: str) -> List[tuple]:
        """Find all references to a symbol. Returns list of (document, occurrence)."""
        refs = []
        for doc in self.documents:
            for occ in doc.occurrences:
                if occ.symbol == symbol and occ.is_reference():
                    refs.append((doc, occ))
        return refs
    
    def find_implementations(self, symbol: str) -> List[tuple]:
        """Find implementations of an interface/trait. Returns list of (document, symbol_info)."""
        impls = []
        for doc in self.documents:
            for info in doc.symbols:
                for rel in info.relationships:
                    if rel.symbol == symbol and rel.is_implementation:
                        impls.append((doc, info))
        return impls


# ============== Symbol String Utilities ==============

class SCIPSymbol:
    """
    Utilities for working with SCIP symbol strings.
    
    SCIP symbol format:
        scheme " " (package " ")? (descriptor " ")*
    
    Examples:
        scip-python python my_project 1.0.0 src/`utils.py`/helper().
        scip-java maven com.example:project 1.0.0 com/example/`MyClass`#method().
    """
    
    @staticmethod
    def parse(symbol: str) -> Dict[str, str]:
        """Parse a SCIP symbol string into components."""
        parts = symbol.split(" ")
        result = {
            "scheme": parts[0] if parts else "",
            "package": "",
            "descriptors": []
        }
        
        if len(parts) >= 2:
            # Package format: manager name version
            pkg_parts = []
            i = 1
            while i < len(parts) and not parts[i].startswith("`"):
                pkg_parts.append(parts[i])
                i += 1
            result["package"] = " ".join(pkg_parts)
            result["descriptors"] = parts[i:]
        
        return result
    
    @staticmethod
    def create(scheme: str, package: str, *descriptors: str) -> str:
        """Create a SCIP symbol string."""
        parts = [scheme]
        if package:
            parts.append(package)
        parts.extend(descriptors)
        return " ".join(parts)
    
    @staticmethod
    def descriptor_for_type(name: str) -> str:
        """Create a type descriptor."""
        return f"`{name}`#"
    
    @staticmethod
    def descriptor_for_method(name: str) -> str:
        """Create a method descriptor."""
        return f"{name}()."
    
    @staticmethod
    def descriptor_for_term(name: str) -> str:
        """Create a term/value descriptor."""
        return f"`{name}`."
    
    @staticmethod
    def descriptor_for_package(name: str) -> str:
        """Create a package/module descriptor."""
        return f"`{name}`/"
    
    @staticmethod
    def descriptor_for_parameter(name: str) -> str:
        """Create a parameter descriptor."""
        return f"({name})"
    
    @staticmethod
    def descriptor_for_local(index: int) -> str:
        """Create a local variable descriptor."""
        return f"local{index}"
    
    @staticmethod
    def get_display_name(symbol: str) -> str:
        """Extract a human-readable name from a symbol."""
        # Find the last descriptor
        parts = symbol.split(" ")
        if not parts:
            return ""
        
        last = parts[-1]
        # Remove descriptor suffixes
        for suffix in ["#", ".", "/", "(", ")"]:
            last = last.replace(suffix, "")
        # Remove backticks
        return last.strip("`")