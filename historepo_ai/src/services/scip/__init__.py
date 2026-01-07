"""SCIP (Sourcegraph Code Intelligence Protocol) services."""

from .base_scip_extractor import SCIPExtractor, SCIPExtractorError, SCIPIndexerConfig
from .scip_factory import (
    SCIPExtractorFactory,
    get_scip_extractor,
    get_scip_extractor_for_file,
    get_available_scip_languages
)

# Type-first SCIP symbol parser (canonical implementation)
from .scip_symbol_parser import (
    SymbolType,
    ARCHITECTURAL_TYPES,
    determine_symbol_type,
    extract_descriptor,
    extract_name_by_type,
    parse_scip_symbol,
    extract_display_name,
    is_architectural_symbol,
    get_symbol_type_value,
)

# Symbol resolver (Semantic Translation Layer)
try:
    from .symbol_resolver import SymbolResolver, SymbolMatch
    HAS_SYMBOL_RESOLVER = True
except ImportError as e:
    HAS_SYMBOL_RESOLVER = False
    SymbolResolver = None
    SymbolMatch = None

# Language-specific extractors (optional - may fail if dependencies missing)
_extractors = {}

try:
    from .python_scip_extractor import PythonSCIPExtractor, PythonSCIPExtractorWithFallback
    _extractors['python'] = PythonSCIPExtractor
except ImportError:
    pass

# Add other language extractors as needed...

__all__ = [
    # Core
    "SCIPExtractor",
    "SCIPExtractorError",
    "SCIPIndexerConfig",
    
    # Factory
    "SCIPExtractorFactory",
    "get_scip_extractor",
    "get_scip_extractor_for_file",
    "get_available_scip_languages",
    
    # Type-First Symbol Parser (canonical implementation)
    "SymbolType",
    "ARCHITECTURAL_TYPES",
    "determine_symbol_type",
    "extract_descriptor",
    "extract_name_by_type",
    "parse_scip_symbol",
    "extract_display_name",
    "is_architectural_symbol",
    "get_symbol_type_value",
    
    # Symbol Resolution
    "SymbolResolver",
    "SymbolMatch",
    "HAS_SYMBOL_RESOLVER",
]