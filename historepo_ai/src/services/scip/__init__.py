"""SCIP (Sourcegraph Code Intelligence Protocol) services."""

from .base_scip_extractor import SCIPExtractor, SCIPExtractorError, SCIPIndexerConfig
from .scip_factory import (
    SCIPExtractorFactory,
    get_scip_extractor,
    get_scip_extractor_for_file,
    get_available_scip_languages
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
    
    # Symbol Resolution (NEW)
    "SymbolResolver",
    "SymbolMatch",
    "HAS_SYMBOL_RESOLVER",
]