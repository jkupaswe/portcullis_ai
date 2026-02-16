"""
Map diff lines to SCIP symbols via tree-sitter spans + SCIP identity.

Three-tool strategy:
1. Tree-sitter: "which function/class owns line N?" (span lookup)
2. SCIP: "what is the fully-qualified symbol ID?" (identity)
3. Old-side: tree-sitter on old content, then name-match against HEAD graph
"""
import os
import sys
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple

from cli.diff_parser import FileDiff

logger = logging.getLogger(__name__)

# Supported file extensions mapped to language
SUPPORTED_EXTENSIONS = {
    '.py': 'python',
    '.ts': 'typescript',
    '.tsx': 'typescript',
    '.js': 'typescript',
    '.jsx': 'typescript',
}


def detect_language(file_path: str) -> Optional[str]:
    """Returns language string or None if unsupported."""
    ext = os.path.splitext(file_path)[1].lower()
    return SUPPORTED_EXTENSIONS.get(ext)


@dataclass
class SymbolSpan:
    """A function or class span from tree-sitter."""
    name: str
    qualified_name: str     # e.g., "AuthService.validate_token"
    kind: str               # "function" | "method" | "class" | "interface" | "type"
    start_line: int         # 1-indexed (extractor convention)
    end_line: int           # 1-indexed
    start_col: int
    parent_class: Optional[str] = None


@dataclass
class MappedSymbol:
    """A diff line resolved to a symbol identity."""
    symbol_id: Optional[str]    # SCIP fully-qualified ID (None if only name-matched)
    display_name: str           # Human-readable: "AuthService.validate_token"
    file_path: str
    change_type: str            # "modified" | "deleted" | "added"
    lines_affected: List[int] = field(default_factory=list)
    confidence: str = "high"    # "high" | "medium" | "low"
    edge_types: Dict[str, int] = field(default_factory=dict)


@dataclass
class SymbolMapping:
    """Complete mapping result for a diff."""
    symbols: List[MappedSymbol]
    resolution_stats: Dict[str, int]
    warnings: List[str]


# ====================== Extractor Cache ======================

_extractor_cache: Dict[str, object] = {}


def _get_extractor(language: str):
    """Get or create a tree-sitter extractor for the given language."""
    if language in _extractor_cache:
        return _extractor_cache[language]

    extractor = None
    try:
        if language == 'python':
            from services.extractors.languages.python_extractor import PythonExtractor
            extractor = PythonExtractor()
        elif language == 'typescript':
            from services.extractors.languages.typescript_extractor import TypeScriptExtractor
            extractor = TypeScriptExtractor()
    except ImportError as e:
        logger.warning("Could not import %s extractor: %s", language, e)
    except Exception as e:
        logger.warning("Could not create %s extractor: %s", language, e)

    _extractor_cache[language] = extractor
    return extractor


# ====================== Span Extraction ======================

def extract_spans_from_content(
    content: str,
    language: str = "python",
    file_path: str = "",
) -> List[SymbolSpan]:
    """
    Parse source code with tree-sitter and extract function/class/method spans.

    Uses the existing extractor infrastructure. SymbolInfo.line_number is 1-indexed
    (extractors add 1 to tree-sitter's 0-indexed start_point).

    Since SymbolInfo does not store end_line, we estimate it from the gap between
    consecutive symbols sorted by start line, using end of file for the last symbol.
    """
    extractor = _get_extractor(language)
    if extractor is None:
        return []

    try:
        symbols_dict = extractor.extract_symbols(content)
    except Exception as e:
        logger.warning("Tree-sitter parse failed for %s: %s", file_path, e)
        return []

    # Collect all symbols that define spans (functions, classes, methods)
    raw_items = []
    for sym in symbols_dict.get("functions", []):
        parent_class = None
        kind = "function"
        # Detect if this is a method by checking parent name in qualified_name
        raw_items.append((sym.name, kind, sym.line_number, sym.column, parent_class))

    for sym in symbols_dict.get("classes", []):
        # Interfaces and types come through as classes in the TS extractor
        kind_val = sym.type.value if hasattr(sym.type, 'value') else "class"
        if kind_val == "interface":
            kind = "interface"
        elif kind_val == "type":
            kind = "type"
        else:
            kind = "class"
        raw_items.append((sym.name, kind, sym.line_number, sym.column, None))

    if not raw_items:
        return []

    # Sort by start line
    raw_items.sort(key=lambda x: (x[2], x[3]))

    # Determine parent classes — a function starting after a class start and before
    # the class end is a method of that class. We estimate class spans using a
    # simple heuristic: class ends where next class begins, or at EOF.
    total_lines = content.count('\n') + 1

    # First pass: build class boundaries
    class_boundaries: List[Tuple[str, int, int]] = []  # (name, start, end_estimate)
    class_items = [(name, start_line) for (name, kind, start_line, col, _) in raw_items if kind == "class"]
    for idx, (cls_name, cls_start) in enumerate(class_items):
        if idx + 1 < len(class_items):
            cls_end = class_items[idx + 1][1] - 1
        else:
            cls_end = total_lines
        class_boundaries.append((cls_name, cls_start, cls_end))

    # Build spans with end-line estimation
    spans: List[SymbolSpan] = []
    for idx, (name, kind, start_line, col, _) in enumerate(raw_items):
        # Estimate end_line as (next symbol's start_line - 1) or EOF
        if idx + 1 < len(raw_items):
            end_line = raw_items[idx + 1][2] - 1
        else:
            end_line = total_lines

        # Make sure end_line >= start_line
        if end_line < start_line:
            end_line = start_line

        # Determine parent class for functions
        parent_class = None
        if kind == "function":
            for cls_name, cls_start, cls_end in class_boundaries:
                if cls_start < start_line <= cls_end:
                    parent_class = cls_name
                    kind = "method"
                    break

        qualified_name = name
        if parent_class:
            qualified_name = f"{parent_class}.{name}"

        spans.append(SymbolSpan(
            name=name,
            qualified_name=qualified_name,
            kind=kind,
            start_line=start_line,
            end_line=end_line,
            start_col=col,
            parent_class=parent_class,
        ))

    # Post-process: resolve "default" export names (TypeScript trap)
    if language == 'typescript' and file_path:
        for span in spans:
            if span.name == "default":
                stem = os.path.splitext(os.path.basename(file_path))[0]
                if stem == "index":
                    parent_dir = os.path.basename(os.path.dirname(file_path))
                    stem = parent_dir if parent_dir else "index"
                span.name = stem
                span.qualified_name = stem

    return spans


def find_enclosing_span(
    spans: List[SymbolSpan], line: int
) -> Optional[SymbolSpan]:
    """
    Find the innermost span that contains the given 1-indexed line.

    Prefers narrower (more specific) spans when nested. Methods are narrower
    than their enclosing class.
    """
    candidates = [s for s in spans if s.start_line <= line <= s.end_line]
    if not candidates:
        return None
    # Return the span with the latest start_line (innermost)
    return max(candidates, key=lambda s: s.start_line)


# ====================== SCIP Resolution ======================

def _resolve_scip_symbol(
    doc,  # models.scip_schemas.Document
    span: SymbolSpan,
) -> Optional[str]:
    """
    Try to resolve a tree-sitter span to a SCIP symbol ID using the document.

    SCIP uses 0-indexed lines; tree-sitter extractors output 1-indexed.
    """
    if doc is None:
        return None

    scip_line = span.start_line - 1  # Convert 1-indexed → 0-indexed

    # Strategy 1: Try at span's column
    result = doc.get_symbol_at(scip_line, span.start_col)
    if result:
        return result

    # Strategy 2: Scan all occurrences on this line for a definition
    for occ in doc.occurrences:
        if occ.range.start.line == scip_line and occ.is_definition():
            return occ.symbol

    # Strategy 3: Any occurrence on this line
    for occ in doc.occurrences:
        if occ.range.start.line == scip_line:
            return occ.symbol

    return None


# ====================== New-Side Resolution ======================

def resolve_new_side(
    file_diffs: List[FileDiff],
    scip_index,  # models.scip_schemas.Index or None
    repo_path: str = ".",
) -> Tuple[List[MappedSymbol], Dict[str, List[SymbolSpan]], List[str]]:
    """
    Resolve added/modified lines to symbols using the HEAD SCIP index.

    Returns:
        (mapped_symbols, file_spans_dict, warnings)
        file_spans_dict maps file_path -> list of spans for enrichment.
    """
    mapped: List[MappedSymbol] = []
    file_spans: Dict[str, List[SymbolSpan]] = {}
    warnings: List[str] = []

    for fd in file_diffs:
        if fd.is_deletion:
            continue

        path = fd.effective_path
        language = detect_language(path)
        if language is None:
            continue

        # Read current file content
        full_path = os.path.join(repo_path, path)
        try:
            with open(full_path, 'r', errors='replace') as f:
                content = f.read()
        except (FileNotFoundError, PermissionError) as e:
            warnings.append(f"Cannot read {path}: {e}")
            continue

        # Extract tree-sitter spans
        spans = extract_spans_from_content(content, language, path)
        file_spans[path] = spans

        if not spans:
            warnings.append(f"No spans extracted from {path}")
            continue

        # Get SCIP document
        doc = None
        if scip_index is not None:
            doc = scip_index.get_document(path)

        # Map added lines to symbols
        added_lines_by_symbol: Dict[str, List[int]] = {}  # qualified_name -> lines

        for hunk in fd.hunks:
            for line_num, _content in hunk.added_lines:
                span = find_enclosing_span(spans, line_num)
                if span:
                    key = span.qualified_name
                    if key not in added_lines_by_symbol:
                        added_lines_by_symbol[key] = []
                    added_lines_by_symbol[key].append(line_num)

        # Resolve each symbol
        for qname, lines in added_lines_by_symbol.items():
            # Find the span
            matching_spans = [s for s in spans if s.qualified_name == qname]
            if not matching_spans:
                continue
            span = matching_spans[0]

            # Try SCIP resolution
            symbol_id = _resolve_scip_symbol(doc, span) if doc else None

            change_type = "added" if fd.is_addition else "modified"

            mapped.append(MappedSymbol(
                symbol_id=symbol_id,
                display_name=qname,
                file_path=path,
                change_type=change_type,
                lines_affected=lines,
                confidence="high" if symbol_id else "medium",
            ))

    return mapped, file_spans, warnings


# ====================== Old-Side Resolution ======================

def resolve_old_side(
    file_diffs: List[FileDiff],
    git_service,
    scip_index,
    base_ref: str,
    graph,  # RustworkxDependencyGraph
) -> Tuple[List[MappedSymbol], List[str]]:
    """
    Resolve deleted lines to symbols using old file content + name matching.
    """
    mapped: List[MappedSymbol] = []
    warnings: List[str] = []

    # Build name lookup indexes from the graph
    file_name_index: Dict[Tuple[str, str], str] = {}   # (file_path, display_name) -> symbol_id
    name_only_index: Dict[str, List[str]] = {}          # display_name -> [symbol_ids]

    if graph is not None:
        for sym_id, sym_data in graph.iter_symbols():
            name = graph.get_display_name(sym_id)
            fpath = sym_data.get('file_path', '')
            file_name_index[(fpath, name)] = sym_id
            name_only_index.setdefault(name, []).append(sym_id)

    for fd in file_diffs:
        has_deletions = any(hunk.removed_lines for hunk in fd.hunks)
        if not has_deletions:
            continue

        old_path = fd.old_path or fd.effective_path
        language = detect_language(old_path)
        if language is None:
            continue

        # Get old file content
        try:
            old_content = git_service.repo.git.show(f"{base_ref}:{old_path}")
        except Exception as e:
            warnings.append(f"Cannot get old content for {old_path}: {e}")
            continue

        # Parse old content with tree-sitter
        old_spans = extract_spans_from_content(old_content, language, old_path)
        if not old_spans:
            continue

        # Map deleted lines to symbols
        deleted_by_symbol: Dict[str, List[int]] = {}

        for hunk in fd.hunks:
            for line_num, _content in hunk.removed_lines:
                span = find_enclosing_span(old_spans, line_num)
                if span:
                    key = span.qualified_name
                    if key not in deleted_by_symbol:
                        deleted_by_symbol[key] = []
                    deleted_by_symbol[key].append(line_num)

        # Resolve each deleted symbol against HEAD graph
        for qname, lines in deleted_by_symbol.items():
            symbol_id = None
            confidence = "medium"

            # Level 1: file_path + name (high confidence)
            new_path = fd.new_path or fd.old_path or ""
            key = (new_path, qname)
            if key in file_name_index:
                symbol_id = file_name_index[key]
                confidence = "high"
            else:
                # Try old_path for renames
                key = (old_path, qname)
                if key in file_name_index:
                    symbol_id = file_name_index[key]
                    confidence = "high"
                else:
                    # Level 2: name only (fallback)
                    candidates = name_only_index.get(qname, [])
                    if len(candidates) == 1:
                        symbol_id = candidates[0]
                        confidence = "medium"
                    elif len(candidates) > 1:
                        warnings.append(
                            f"Ambiguous match for deleted symbol '{qname}' — "
                            f"{len(candidates)} candidates, skipping."
                        )
                        continue

            mapped.append(MappedSymbol(
                symbol_id=symbol_id,
                display_name=qname,
                file_path=old_path,
                change_type="deleted",
                lines_affected=lines,
                confidence=confidence,
            ))

    return mapped, warnings


# ====================== Master Mapping ======================

def map_diff_to_symbols(
    file_diffs: List[FileDiff],
    scip_index,
    git_service,
    graph,
    base_ref: str,
    repo_path: str = ".",
) -> SymbolMapping:
    """
    Master mapping function. Resolves both sides of the diff.

    Only processes files with supported extensions. Skips binary, markdown,
    JSON, YAML, etc. silently.
    """
    # Filter to supported files
    supported_diffs = [
        fd for fd in file_diffs
        if detect_language(fd.effective_path) is not None
    ]

    all_symbols: List[MappedSymbol] = []
    all_warnings: List[str] = []
    file_spans: Dict[str, List[SymbolSpan]] = {}

    # Resolve new side (added/modified)
    new_symbols, new_spans, new_warnings = resolve_new_side(
        supported_diffs, scip_index, repo_path
    )
    all_symbols.extend(new_symbols)
    file_spans.update(new_spans)
    all_warnings.extend(new_warnings)

    # Resolve old side (deleted)
    old_symbols, old_warnings = resolve_old_side(
        supported_diffs, git_service, scip_index, base_ref, graph
    )
    all_symbols.extend(old_symbols)
    all_warnings.extend(old_warnings)

    # Deduplicate: merge symbols with same (symbol_id, display_name, file_path)
    deduped: Dict[str, MappedSymbol] = {}
    for sym in all_symbols:
        key = f"{sym.symbol_id or ''}:{sym.display_name}:{sym.file_path}"
        if key in deduped:
            existing = deduped[key]
            existing.lines_affected.extend(sym.lines_affected)
            # Keep higher confidence
            conf_order = {"high": 0, "medium": 1, "low": 2}
            if conf_order.get(sym.confidence, 2) < conf_order.get(existing.confidence, 2):
                existing.confidence = sym.confidence
                existing.symbol_id = sym.symbol_id or existing.symbol_id
        else:
            deduped[key] = sym

    # Calculate resolution stats
    total_lines = 0
    resolved_lines = 0
    for fd in supported_diffs:
        for hunk in fd.hunks:
            total_lines += len(hunk.added_lines) + len(hunk.removed_lines)
    for sym in deduped.values():
        resolved_lines += len(sym.lines_affected)

    return SymbolMapping(
        symbols=list(deduped.values()),
        resolution_stats={
            "lines_total": total_lines,
            "lines_resolved": resolved_lines,
            "lines_unresolved": total_lines - resolved_lines,
        },
        warnings=all_warnings,
    ), file_spans
