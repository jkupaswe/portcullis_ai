"""Edge enrichment pipeline — Tree-sitter syntactic classification + import visibility filtering."""

from .edge_types import EdgeType
from .enrichment_telemetry import EnrichmentTelemetry
from .syntactic_context_classifier import (
    FileASTCache,
    classify_syntactic_context,
    resolve_edge_type,
    resolve_enclosing_scope,
)
from .import_visibility import ImportVisibilityFilter
from .symbol_table_extractor import SymbolTableExtractor
