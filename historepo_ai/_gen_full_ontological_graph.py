#!/usr/bin/env python3
"""Generate a full-directory ontological relationship graph for historepo_ai.

SCIP-primary architecture: uses the SCIP index as the authoritative source
for symbol definitions and references, with SymbolTableExtractor for
per-file import bindings and tree-sitter for edge type classification.

Resolution pipeline (mirrors dependency_tracker.py production pattern):
  Phase 1: SCIP index → definitions (ROLE_DEFINITION occurrences)
  Phase 2: SymbolTableExtractor → per-file import binding tables
  Phase 3: Module symbol index (source-root-normalized, barrel-aware)
  Phase 4: Reference resolution (SCIP ID → binding table → skip)
  Phase 5: Tree-sitter edge type classification (shared infrastructure)

Output formats:
  svg      — Graphviz SVG with nested package clusters and edge-type breakdowns
  arch-md  — Compact ARCHITECTURE.md optimized for LLM consumption

Usage:
    python _gen_full_ontological_graph.py [--dry-run] [--force-reindex]
    python _gen_full_ontological_graph.py --output-format arch-md
"""
import sys, os, re, time, json, gzip, logging, subprocess, argparse, math
from datetime import datetime, timezone
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Set, Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT  = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from tree_sitter import Parser, Node
from services.graph.syntactic_context_classifier import (
    SyntacticContext,
    FileASTCache,
    LANGUAGE_REGISTRY,
    classify_syntactic_context,
    resolve_edge_type,
    resolve_enclosing_scope,
    ParsedFile,
)
from services.graph.package_discovery import (
    PackageInfo,
    discover_python_packages,
    build_file_to_package_map,
    classify_domain,
)
from services.extractors.symbol_table_extractor import (
    SymbolTableExtractor,
    ImportBinding,
)
from services.scip.scip_symbol_parser import (
    extract_display_name,
    determine_symbol_type,
    SymbolType,
)
from models.edge_types import EdgeType
from models.node_types import CONTAINER_NODE_TYPES

import graphviz

# ── Configuration ─────────────────────────────────────────────────
SRC_ROOT = os.path.join(_SCRIPT_DIR, 'src')

EXCLUDE_FILES = {'scip_pb2.py'}

# SCIP symbol role bit flags (from SCIP protocol)
ROLE_DEFINITION = 1
ROLE_IMPORT = 2
ROLE_WRITE_ACCESS = 4
ROLE_READ_ACCESS = 8


# ── Data structures ──────────────────────────────────────────────

@dataclass
class SCIPDefinition:
    """A symbol definition extracted from the SCIP index."""
    symbol_id: str       # Full SCIP ID — globally unique
    file_path: str       # Repo-relative path (as stored in SCIP document)
    display_name: str    # Human-readable name (e.g., "validate_code_not_empty")
    kind: str            # class, function, method, module, property, variable, constant
    language: str        # "python" or "typescript"
    line_start: int      # 0-indexed start line
    line_end: int        # 0-indexed end line (hydrated from tree-sitter or heuristic)


@dataclass
class OntologicalEdge:
    """A resolved edge in the ontological graph."""
    source_id: str
    target_id: str
    source_file: str
    target_file: str
    edge_type: str
    source_display: str
    target_display: str
    line: int
    language: str = "python"


@dataclass
class ResolutionStats:
    """Tracks resolution pipeline statistics."""
    scip_direct_resolved: int = 0
    binding_resolved: int = 0
    unresolved: int = 0
    local_skipped: int = 0
    external_skipped: int = 0
    parameter_skipped: int = 0
    self_edges_skipped: int = 0
    non_architectural_source: int = 0
    fallback_to_module: int = 0
    duplicate_edges: int = 0
    edges_created: int = 0
    # Unresolved details for debugging
    unresolved_details: Dict[str, int] = field(default_factory=lambda: defaultdict(int))


# ── SCIP Symbol Utilities ────────────────────────────────────────
# Extracted from dependency_tracker.py — pure functions, no service deps.

def is_local_project_symbol(symbol_id: str) -> bool:
    """Check if symbol is from the local project (not stdlib/external).

    Must handle both Python and TypeScript SCIP prefixes.
    Production's DependencyTracker._is_local_project_symbol() logic,
    extracted as a standalone pure function.
    """
    if symbol_id.startswith("local "):
        return True

    # Python local-project symbols
    if symbol_id.startswith("scip-python python . "):
        return True
    if symbol_id.startswith("scip-python python local"):
        return True
    # scip-python with explicit project name
    if symbol_id.startswith("scip-python python historepository-ai "):
        return True

    # Reject Python stdlib / third-party
    if symbol_id.startswith("scip-python python python-stdlib"):
        return False
    if symbol_id.startswith("scip-python python "):
        return False

    # TypeScript local project symbols
    _TS_RUNTIME_PREFIXES = (
        "scip-typescript npm typescript ",
        "scip-typescript npm @types/",
        "scip-javascript npm typescript ",
    )
    if symbol_id.startswith(("scip-typescript npm ", "scip-javascript npm ")):
        for rt in _TS_RUNTIME_PREFIXES:
            if symbol_id.startswith(rt):
                return False
        return True

    if symbol_id.startswith("scip-"):
        return True

    return False


def should_include_definition(symbol_id: str) -> bool:
    """Broader filter for ontological graph — includes properties/constants.

    Different from is_architectural_symbol() which only includes
    module/class/function/method. The ontological graph needs properties,
    constants, and module-level variables as edge *targets* (a function
    can reference a constant, a class can reference a property).

    Excludes:
    - local N temporaries (non-unique IDs)
    - Function parameters ().(name)
    - External/stdlib symbols
    """
    if symbol_id.startswith("local "):
        return False
    if "().(" in symbol_id:
        return False  # Skip function parameters
    if not is_local_project_symbol(symbol_id):
        return False
    return True


def should_include_as_source(kind: str) -> bool:
    """Stricter filter for edge sources — architectural only.

    References *from* parameters/variables are noise. Only
    module, class, function, method can be edge sources.
    """
    return kind in {'module', 'class', 'function', 'method'}


def classify_symbol_kind(symbol_id: str) -> str:
    """Determine symbol kind from SCIP symbol ID structure.

    Uses scip_symbol_parser.determine_symbol_type() and maps to
    string kind for consistency with existing graph schema.
    """
    sym_type = determine_symbol_type(symbol_id)
    return sym_type.value


def canonicalize_scip_id(symbol_id: str) -> str:
    """Canonicalize a SCIP symbol ID to prevent node splitting.

    Extracted from dependency_tracker.canonicalize_scip_id().
    """
    if not symbol_id or not symbol_id.startswith("scip-"):
        return symbol_id

    s = symbol_id.rstrip()
    if s.endswith('(') and '#' in s:
        s = s + ').'
    if s.endswith(')') and not s.endswith(').') and '#' in s:
        if not ('().(' in s):
            s = s + '.'

    return s


def make_module_symbol_id(file_path: str) -> str:
    """Create a SCIP-style module symbol ID from file path.

    Extracted from dependency_tracker._make_module_symbol_id().
    """
    module_path = file_path.replace("/", ".").replace("\\", ".")
    if module_path.endswith(".py"):
        module_path = module_path[:-3]
    return f"scip-python python historepository-ai 1.0.0 `{module_path}`/"


def extract_module_path_from_scip(symbol_id: str) -> str:
    """Extract dot-separated module path from SCIP symbol's backtick section.

    For Python: backtick content is the module path
      e.g., `src.services.temporal.breaking_change_detector` → src.services.temporal.breaking_change_detector
    """
    backtick_match = re.search(r'`([^`]+)`', symbol_id)
    if backtick_match:
        return backtick_match.group(1)
    return ""


# ── SCIP Index Loading ───────────────────────────────────────────

def generate_scip_index(repo_root: str, force: bool = False) -> Dict[str, Any]:
    """Generate or load a SCIP index for the Python codebase.

    Caches as scip_index.json.gz for subsequent runs.
    """
    cache_path = os.path.join(repo_root, 'historepo_ai', 'scip_index.json.gz')

    if not force and os.path.isfile(cache_path):
        print(f'  Loading cached SCIP index from {cache_path}')
        with gzip.open(cache_path, 'rt', encoding='utf-8') as f:
            return json.load(f)

    # Generate SCIP index via scip-python CLI
    project_dir = os.path.join(repo_root, 'historepo_ai')
    scip_output = '/tmp/historepo_ai_index.scip'

    print('  Running scip-python index...')
    result = subprocess.run(
        ['scip-python', 'index', '.', '--project-version', '1.0.0',
         '--output', scip_output],
        cwd=project_dir,
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f'  WARNING: scip-python exited with code {result.returncode}')
        if result.stderr:
            print(f'  {result.stderr[:500]}')

    if not os.path.isfile(scip_output):
        raise RuntimeError(f"scip-python did not produce output at {scip_output}")

    # Parse protobuf to dict
    from google.protobuf import json_format
    import scip_pb2

    with open(scip_output, 'rb') as f:
        index = scip_pb2.Index()
        index.ParseFromString(f.read())

    index_dict = json_format.MessageToDict(index, preserving_proto_field_name=True)

    # Cache for next run
    with gzip.open(cache_path, 'wt', encoding='utf-8') as f:
        json.dump(index_dict, f)

    return index_dict


# ── Phase 1: Extract Definitions from SCIP ───────────────────────

def extract_definitions_from_scip(
    scip_index: Dict[str, Any],
    repo_root: str,
) -> Tuple[Dict[str, SCIPDefinition], Dict[str, List[Dict[str, Any]]]]:
    """Extract symbol definitions from SCIP index.

    Returns:
        Tuple of (definitions dict, definitions_by_file for scope lookup)
    """
    definitions: Dict[str, SCIPDefinition] = {}
    definitions_by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Initialize AST cache for tree-sitter range hydration
    ast_cache = FileASTCache(max_size=8)

    for doc in scip_index.get("documents", []):
        file_path = doc.get("relative_path", "")
        if not file_path:
            continue

        # Build local symbol info lookup
        doc_symbols = {s.get("symbol", ""): s for s in doc.get("symbols", [])}

        for occ in doc.get("occurrences", []):
            symbol_id = occ.get("symbol", "")
            symbol_roles = occ.get("symbol_roles", 0)

            # Canonicalize to prevent node splitting
            symbol_id = canonicalize_scip_id(symbol_id)

            if not symbol_id:
                continue

            # Only create nodes from definitions
            if not (symbol_roles & ROLE_DEFINITION):
                continue

            # Apply the broader ontological filter
            if not should_include_definition(symbol_id):
                continue

            # Determine kind
            kind = classify_symbol_kind(symbol_id)

            # Extract metadata
            display = extract_display_name(symbol_id)
            range_data = occ.get("range", [0, 0, 0])
            line_start = range_data[0] if isinstance(range_data, list) else 0

            # Hydrate end line from tree-sitter (same pattern as dependency_tracker)
            if len(range_data) == 4:
                line_end = range_data[2]
            else:
                line_end = None

            if line_end is None:
                parsed_file = ast_cache.get_or_parse(file_path, repo_root)
                if parsed_file is not None:
                    lang_key = parsed_file.language_key
                    container_types = CONTAINER_NODE_TYPES.get(lang_key, set())
                    if container_types:
                        col = range_data[1] if len(range_data) > 1 else 0
                        point = (line_start, col)
                        node = parsed_file.tree.root_node.descendant_for_point_range(
                            point, point
                        )
                        # Soft retry for SCIP/tree-sitter column drift
                        MISS_INDICATORS = {
                            "module", "program", "comment", "line_comment",
                            "block_comment", "expression_statement", "ERROR",
                        }
                        if node is not None and node.type in MISS_INDICATORS:
                            if col > 0:
                                retry = parsed_file.tree.root_node.descendant_for_point_range(
                                    (line_start, col - 1), (line_start, col - 1)
                                )
                                if retry is not None and retry.type not in MISS_INDICATORS:
                                    node = retry
                            if node.type in MISS_INDICATORS:
                                retry = parsed_file.tree.root_node.descendant_for_point_range(
                                    (line_start, col + 1), (line_start, col + 1)
                                )
                                if retry is not None and retry.type not in MISS_INDICATORS:
                                    node = retry

                        if node is not None:
                            container = node
                            walk_depth = 0
                            while container is not None and walk_depth < 10:
                                if container.type in container_types:
                                    line_end = container.end_point[0]
                                    break
                                container = container.parent
                                walk_depth += 1

            if line_end is None:
                line_end = line_start + 200  # Fallback heuristic

            defn = SCIPDefinition(
                symbol_id=symbol_id,
                file_path=file_path,
                display_name=display,
                kind=kind,
                language="python",
                line_start=line_start,
                line_end=line_end,
            )
            definitions[symbol_id] = defn

            definitions_by_file[file_path].append({
                "symbol_id": symbol_id,
                "line": line_start,
                "end_line": line_end,
                "kind": kind,
            })

    # Sort definitions by line for binary search in scope resolution
    for file_path in definitions_by_file:
        definitions_by_file[file_path].sort(key=lambda d: d["line"])

    ast_cache.clear()
    return definitions, definitions_by_file


# ── Phase 2: Build Per-File Binding Tables ───────────────────────

def build_binding_tables(
    all_file_paths: List[str],
    repo_root: str,
) -> Dict[str, Dict[str, ImportBinding]]:
    """Build per-file import binding tables using SymbolTableExtractor.

    Uses tree-sitter S-expression queries (same as production pipeline
    Pass 1.5 in dependency_tracker._build_graph_from_index).

    Args:
        all_file_paths: Repo-relative file paths (as in SCIP documents)
        repo_root: Absolute path to repository root

    Returns:
        {file_path: {local_name: ImportBinding}}
    """
    extractor = SymbolTableExtractor()
    binding_tables: Dict[str, Dict[str, ImportBinding]] = {}

    for fp in all_file_paths:
        bindings = extractor.extract_bindings_for_file(fp, source_root=repo_root)
        if bindings:
            binding_tables[fp] = bindings

    return binding_tables


# ── Phase 3: Build Module Symbol Index ───────────────────────────

def detect_source_roots(scip_index: Dict[str, Any]) -> List[str]:
    """Detect Python source roots from __init__.py boundaries.

    Extracted from DependencyTracker._detect_source_roots() —
    pure function, no service dependencies.
    """
    init_paths = set()
    for doc in scip_index.get("documents", []):
        fp = doc.get("relative_path", "")
        if fp.endswith("__init__.py"):
            init_paths.add(fp)

    roots = set()
    for init_path in init_paths:
        pkg_dir = "/".join(init_path.split("/")[:-1])
        if not pkg_dir:
            continue

        parts = pkg_dir.split("/")
        for i in range(len(parts) - 1, -1, -1):
            parent = "/".join(parts[:i]) if i > 0 else ""
            parent_init = f"{parent}/__init__.py" if parent else "__init__.py"
            if parent_init not in init_paths:
                root = "/".join(parts[:i + 1]) if i >= 0 else ""
                if root:
                    roots.add(root)
                break

    # Also check common patterns
    py_dirs = set()
    for doc in scip_index.get("documents", []):
        fp = doc.get("relative_path", "")
        if fp.endswith(".py"):
            parts = fp.split("/")
            for i in range(1, len(parts)):
                py_dirs.add("/".join(parts[:i]))
    for d in py_dirs:
        if d.endswith("/src") or d == "src":
            roots.add(d)

    detected = sorted(roots, key=len)
    return detected if detected else [""]


def build_module_symbol_index(
    definitions: Dict[str, SCIPDefinition],
    source_roots: List[str],
) -> Dict[str, Dict[str, SCIPDefinition]]:
    """Build the module-keyed symbol index for O(1) resolution.

    Replicates the pattern from dependency_tracker.py Pass 1.75:
    - Extracts backtick module path from each definition's SCIP ID
    - Normalizes through detected source roots (physical → logical paths)
    - Indexes under ancestor packages for barrel-file re-exports

    Structure: {logical_module_path: {symbol_name: SCIPDefinition}}
    """
    module_index: Dict[str, Dict[str, SCIPDefinition]] = defaultdict(dict)

    for sym_id, defn in definitions.items():
        backtick_match = re.search(r'`([^`]+)`', sym_id)
        if not backtick_match:
            continue

        raw_module = backtick_match.group(1)

        # Extract symbol name from after the backtick section
        after_backtick = sym_id[backtick_match.end():]
        name_part = after_backtick.lstrip("/").rstrip("().#")
        if "#" in name_part:
            name_part = name_part.split("#")[-1]
        if not name_part:
            continue

        # Source root normalization: physical → logical paths
        logical_paths = {raw_module}
        for root in source_roots:
            dotted_root = root.replace("/", ".")
            if raw_module.startswith(dotted_root + "."):
                logical_paths.add(raw_module[len(dotted_root) + 1:])
            elif raw_module == dotted_root:
                logical_paths.add("")

        # Index under ALL logical path variants
        for logical_module in logical_paths:
            if not logical_module:
                continue
            module_index[logical_module][name_part] = defn
            slash_path = logical_module.replace(".", "/")
            if slash_path != logical_module:
                module_index[slash_path][name_part] = defn

            # Ancestor package indexing for barrel files (re-exports)
            parts = logical_module.split(".")
            for depth in range(len(parts) - 1, 0, -1):
                ancestor = ".".join(parts[:depth])
                if name_part not in module_index[ancestor]:
                    module_index[ancestor][name_part] = defn

    return dict(module_index)


# ── Phase 4: Reference Resolution ────────────────────────────────

def resolve_relative_import(
    module: str,
    importing_file_path: str,
    source_roots: List[str],
) -> str:
    """Resolve Python relative import to absolute logical module path.

    Extracted from DependencyTracker._resolve_relative_import() —
    pure function, identical logic.
    """
    dots = len(module) - len(module.lstrip("."))
    remainder = module[dots:]

    logical_path = importing_file_path.replace("\\", "/")
    if source_roots:
        for root in sorted(source_roots, key=len, reverse=True):
            prefix = root + "/" if root else ""
            if logical_path.startswith(prefix):
                logical_path = logical_path[len(prefix):]
                break

    parts = logical_path.split("/")
    parts = parts[:-1]  # Remove filename

    levels_up = dots - 1
    if levels_up > 0 and levels_up < len(parts):
        parts = parts[:-levels_up]

    base = ".".join(parts)
    if remainder:
        return f"{base}.{remainder}" if base else remainder
    return base


def resolve_binding_to_definition(
    binding: ImportBinding,
    bare_name: str,
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    importing_file_path: str = "",
    source_roots: Optional[List[str]] = None,
) -> Optional[SCIPDefinition]:
    """Resolve an import binding to a SCIPDefinition.

    Replicates dependency_tracker._resolve_binding_to_scip_id() logic
    but returns SCIPDefinition instead of raw SCIP ID string.
    """
    module = binding.module_path
    name = binding.original_name or bare_name

    # Handle Python relative imports
    if module.startswith(".") and importing_file_path:
        module = resolve_relative_import(
            module, importing_file_path, source_roots or [],
        )

    # Direct lookup
    if module in module_symbol_index and name in module_symbol_index[module]:
        return module_symbol_index[module][name]

    # Try dotted <-> slash variants
    slash_module = module.replace(".", "/")
    dotted_module = module.replace("/", ".")
    for variant in (slash_module, dotted_module):
        if variant != module and variant in module_symbol_index:
            if name in module_symbol_index[variant]:
                return module_symbol_index[variant][name]

    return None


def resolve_reference(
    symbol_id: str,
    source_file: str,
    definitions: Dict[str, SCIPDefinition],
    binding_tables: Dict[str, Dict[str, ImportBinding]],
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    source_roots: List[str],
    stats: ResolutionStats,
) -> Optional[SCIPDefinition]:
    """Resolve a SCIP reference to its target definition.

    Resolution priority:
    1. SCIP symbol ID direct lookup (authoritative when available)
    2. SymbolTableExtractor binding → module_symbol_index (O(1) disambiguation)
    3. Log and skip (silence > stupidity)
    """
    # Priority 1: Direct SCIP ID lookup
    if symbol_id in definitions:
        stats.scip_direct_resolved += 1
        return definitions[symbol_id]

    # Priority 2: SymbolTableExtractor binding resolution
    display = extract_display_name(symbol_id)
    bindings = binding_tables.get(source_file, {})

    if display in bindings:
        binding = bindings[display]
        target = resolve_binding_to_definition(
            binding, display, module_symbol_index,
            importing_file_path=source_file,
            source_roots=source_roots,
        )
        if target:
            stats.binding_resolved += 1
            return target

    # Priority 3: Unresolved
    stats.unresolved += 1
    stats.unresolved_details[display] += 1
    return None


def find_enclosing_definition(
    definitions_for_file: List[Dict[str, Any]],
    line: int,
) -> Optional[str]:
    """Find the enclosing definition for a line number.

    Uses the sorted definitions list to find the innermost
    enclosing scope (same heuristic as dependency_tracker).
    """
    enclosing = None
    enclosing_line = -1

    for defn in definitions_for_file:
        if defn["line"] <= line <= defn.get("end_line", defn["line"] + 1000):
            if enclosing is None or defn["line"] > enclosing_line:
                enclosing = defn["symbol_id"]
                enclosing_line = defn["line"]

    return enclosing


# ── Phase 5: Build Complete Edge Set ─────────────────────────────

def build_edges(
    scip_index: Dict[str, Any],
    definitions: Dict[str, SCIPDefinition],
    definitions_by_file: Dict[str, List[Dict[str, Any]]],
    binding_tables: Dict[str, Dict[str, ImportBinding]],
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    source_roots: List[str],
    repo_root: str,
    stats: ResolutionStats,
) -> List[OntologicalEdge]:
    """Build edges from SCIP reference occurrences.

    For each non-definition SCIP occurrence:
    1. Resolve target via resolve_reference()
    2. Find enclosing source via AST scope resolution + SCIP def line map
    3. Classify edge type via tree-sitter + SCIP symbol kind
    4. Deduplicate
    """
    edges: List[OntologicalEdge] = []
    seen_edges: Set[Tuple[str, str, str]] = set()

    # Build SCIP definition line map for AST scope resolver join
    scip_def_line_map: Dict[str, Dict[int, str]] = defaultdict(dict)
    for fp, defs in definitions_by_file.items():
        for defn in defs:
            scip_def_line_map[fp][defn["line"]] = defn["symbol_id"]

    # AST cache for tree-sitter parsing
    ast_cache = FileASTCache(max_size=8)
    scope_hits = 0
    scope_misses = 0
    ts_classifications = 0

    previous_file_path = None

    for doc in scip_index.get("documents", []):
        file_path = doc.get("relative_path", "")
        if not file_path:
            continue

        # Evict previous file from AST cache when moving to next document
        if previous_file_path and previous_file_path != file_path:
            ast_cache.evict(previous_file_path)
        previous_file_path = file_path

        for occ in doc.get("occurrences", []):
            symbol_id = occ.get("symbol", "")
            symbol_roles = occ.get("symbol_roles", 0)

            # Skip definitions
            if symbol_roles & ROLE_DEFINITION:
                continue

            # Canonicalize target symbol
            target_symbol = canonicalize_scip_id(symbol_id)
            if not target_symbol:
                continue

            # Skip local temporaries
            if target_symbol.startswith("local "):
                stats.local_skipped += 1
                continue

            # Skip external/stdlib
            if not is_local_project_symbol(target_symbol):
                stats.external_skipped += 1
                continue

            # Skip parameter references — ().(name) symbols are function params
            # These are excluded from definitions and would always be "unresolved"
            if '().(' in target_symbol:
                stats.parameter_skipped += 1
                continue

            # Skip bare unqualified references (no backtick = no module path)
            # These have non-unique IDs that collide across files.
            if '`' not in target_symbol:
                # Try to resolve via binding table
                display = extract_display_name(target_symbol)
                bindings = binding_tables.get(file_path, {})
                if display in bindings:
                    binding = bindings[display]
                    resolved = resolve_binding_to_definition(
                        binding, display, module_symbol_index,
                        importing_file_path=file_path,
                        source_roots=source_roots,
                    )
                    if resolved:
                        target_symbol = resolved.symbol_id
                        stats.binding_resolved += 1
                    else:
                        stats.unresolved += 1
                        stats.unresolved_details[display] += 1
                        continue
                else:
                    stats.local_skipped += 1
                    continue

            # Resolve target
            target_def = resolve_reference(
                target_symbol, file_path, definitions,
                binding_tables, module_symbol_index,
                source_roots, stats,
            )
            if not target_def:
                continue

            # Get line and column number of the reference
            range_data = occ.get("range", [0, 0, 0])
            ref_line = range_data[0] if isinstance(range_data, list) else 0
            ref_column = range_data[1] if isinstance(range_data, list) and len(range_data) > 1 else 0

            # Find enclosing source symbol via AST scope resolution
            source_symbol = None
            parsed_file = ast_cache.get_or_parse(file_path, repo_root)

            if parsed_file is not None:
                scope = resolve_enclosing_scope(parsed_file, ref_line, ref_column)
                if scope.enclosing_scope_line is not None:
                    file_defs = scip_def_line_map.get(file_path, {})
                    for offset in (0, -1, 1):
                        candidate = file_defs.get(scope.enclosing_scope_line + offset)
                        if candidate:
                            source_symbol = candidate
                            scope_hits += 1
                            break
                    if not source_symbol:
                        scope_misses += 1

            # Fallback: heuristic (line-number nearest definition)
            if not source_symbol:
                source_symbol = find_enclosing_definition(
                    definitions_by_file.get(file_path, []),
                    ref_line,
                )

            if not source_symbol:
                source_symbol = make_module_symbol_id(file_path)
                stats.fallback_to_module += 1

            # Filter: edge sources must be architectural
            source_def = definitions.get(source_symbol)
            source_kind = source_def.kind if source_def else classify_symbol_kind(source_symbol)
            if not should_include_as_source(source_kind):
                stats.non_architectural_source += 1
                continue

            # Skip self-edges
            if source_symbol == target_def.symbol_id:
                stats.self_edges_skipped += 1
                continue

            # Classify edge type using tree-sitter syntactic context + SCIP symbol kind
            if parsed_file is not None:
                syntactic_ctx = classify_syntactic_context(
                    parsed_file, ref_line, ref_column
                )
                edge_type = resolve_edge_type(syntactic_ctx, target_def.symbol_id, symbol_roles)
                ts_classifications += 1
            else:
                # Fallback heuristic from SCIP symbol structure
                sym_type = determine_symbol_type(target_def.symbol_id)
                if symbol_roles & ROLE_IMPORT:
                    edge_type = EdgeType.IMPORT
                elif sym_type == SymbolType.CLASS:
                    edge_type = EdgeType.INSTANTIATION
                elif sym_type in (SymbolType.FUNCTION, SymbolType.METHOD):
                    edge_type = EdgeType.CALL
                else:
                    edge_type = EdgeType.REFERENCE

            # Deduplicate
            edge_key = (source_symbol, target_def.symbol_id, edge_type)
            if edge_key in seen_edges:
                stats.duplicate_edges += 1
                continue
            seen_edges.add(edge_key)

            source_display = source_def.display_name if source_def else extract_display_name(source_symbol)

            edges.append(OntologicalEdge(
                source_id=source_symbol,
                target_id=target_def.symbol_id,
                source_file=file_path,
                target_file=target_def.file_path,
                edge_type=edge_type,
                source_display=source_display,
                target_display=target_def.display_name,
                line=ref_line,
                language="python",
            ))
            stats.edges_created += 1

    ast_cache.clear()

    # Log scope resolution stats
    total_scope = scope_hits + scope_misses
    if total_scope > 0:
        print(f'  [Scope Resolver] AST hits={scope_hits} '
              f'({scope_hits / total_scope * 100:.1f}%) '
              f'misses={scope_misses}')
    print(f'  [Tree-sitter] Edge type classifications: {ts_classifications}')

    return edges


# ── Import Edge Extraction (Python AST) ──────────────────────────
# Kept: creates explicit "import" edge type — distinct from resolution.

def extract_import_edges_from_bindings(
    binding_tables: Dict[str, Dict[str, ImportBinding]],
    definitions: Dict[str, SCIPDefinition],
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    source_roots: List[str],
) -> List[OntologicalEdge]:
    """Create import edges from SymbolTableExtractor binding tables.

    For each binding in each file, resolve to target definition and
    create an import edge from the file's module symbol to the target.
    """
    import_edges: List[OntologicalEdge] = []
    seen: Set[Tuple[str, str]] = set()

    for file_path, bindings in binding_tables.items():
        source_id = make_module_symbol_id(file_path)

        for local_name, binding in bindings.items():
            target = resolve_binding_to_definition(
                binding, local_name, module_symbol_index,
                importing_file_path=file_path,
                source_roots=source_roots,
            )
            if not target:
                continue

            edge_key = (source_id, target.symbol_id)
            if edge_key in seen:
                continue
            seen.add(edge_key)

            import_edges.append(OntologicalEdge(
                source_id=source_id,
                target_id=target.symbol_id,
                source_file=file_path,
                target_file=target.file_path,
                edge_type=EdgeType.IMPORT,
                source_display=os.path.basename(file_path).replace('.py', ''),
                target_display=target.display_name,
                line=binding.line,
                language="python",
            ))

    return import_edges


# ── File discovery ───────────────────────────────────────────────
def discover_files(src_root: str) -> List[str]:
    """Walk src/ tree and return repo-relative paths for all Python files."""
    files = []
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        for fn in sorted(filenames):
            if not fn.endswith('.py') or fn in EXCLUDE_FILES:
                continue
            abs_path = os.path.join(dirpath, fn)
            rel = os.path.relpath(abs_path, _REPO_ROOT)
            files.append(rel)
    return sorted(files)


# ── Extract definitions (for SVG display — class/function summaries) ──
def extract_display_definitions(filepath: str, content: str) -> List[Dict[str, Any]]:
    """Extract definitions for SVG file node display.

    Returns list of dicts with name, kind, line, end_line, parent, bases.
    Uses regex (fast, display-only — not used for resolution).
    """
    defs = []
    lines = content.split('\n')
    current_class = None
    current_class_indent = -1

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        if stripped.startswith('class '):
            match = re.match(r'class\s+(\w+)\s*(?:\(([^)]*)\))?', stripped)
            if match:
                name = match.group(1)
                bases_str = match.group(2) or ''
                bases = [b.strip() for b in bases_str.split(',')
                         if b.strip() and b.strip() != 'object']
                end = i + 1
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                        break
                    end = j + 1
                defs.append({
                    'name': name, 'kind': 'class', 'file': filepath,
                    'line': i, 'end_line': end, 'bases': bases, 'parent': None,
                })
                current_class = name
                current_class_indent = indent

        elif stripped.startswith('def ') or stripped.startswith('async def '):
            match = re.match(r'(?:async\s+)?def\s+(\w+)', stripped)
            if match:
                name = match.group(1)
                parent = current_class if indent > current_class_indent and current_class else None
                kind = 'method' if parent else 'function'
                end = i + 1
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() and len(lines[j]) - len(lines[j].lstrip()) <= indent:
                        break
                    end = j + 1
                defs.append({
                    'name': name, 'kind': kind, 'file': filepath,
                    'line': i, 'end_line': end, 'parent': parent, 'bases': [],
                })

        if indent <= current_class_indent and stripped and not stripped.startswith('class ') and not stripped.startswith('#'):
            if not stripped.startswith('def ') and not stripped.startswith('async def ') and not stripped.startswith('@'):
                current_class = None
                current_class_indent = -1

    return defs


# ── Package boundary detection ───────────────────────────────────
def discover_package_hierarchy(all_files: List[str]) -> Tuple[
    Dict[str, PackageInfo],
    Dict[str, str],
]:
    """Use the package_discovery module to detect __init__.py-based boundaries."""
    py_file_paths: Set[str] = set()
    for fp in all_files:
        if 'src/' in fp:
            idx = fp.index('src/') + len('src/')
            py_file_paths.add(fp[idx:])
        else:
            parts = fp.split('/')
            py_file_paths.add('/'.join(parts[1:]) if len(parts) > 1 else parts[0])

    packages = discover_python_packages(py_file_paths, SRC_ROOT)
    file_to_pkg = build_file_to_package_map(py_file_paths, packages, 'python')

    return packages, file_to_pkg


def get_package_for_file(filepath: str, file_to_pkg: Dict[str, str]) -> str:
    """Map a repo-relative filepath to its package ID."""
    if 'src/' in filepath:
        idx = filepath.index('src/') + len('src/')
        rel = filepath[idx:]
    else:
        parts = filepath.split('/')
        rel = '/'.join(parts[1:]) if len(parts) > 1 else parts[0]

    pkg = file_to_pkg.get(rel)
    if pkg:
        return pkg

    parts = rel.split('/')
    if len(parts) == 1:
        return 'root'
    return '.'.join(parts[:-1])


# ── Edge type colour map ─────────────────────────────────────────
EDGE_COLORS = {
    EdgeType.CALL:             '#2563eb',
    EdgeType.INSTANTIATION:    '#7c3aed',
    EdgeType.INHERITANCE:      '#dc2626',
    EdgeType.IMPORT:           '#6b7280',
    EdgeType.TYPE_REFERENCE:   '#059669',
    EdgeType.PARAMETER_TYPE:   '#0891b2',
    EdgeType.RETURN_TYPE:      '#0d9488',
    EdgeType.ATTRIBUTE_ACCESS: '#d97706',
    EdgeType.ASSIGNMENT:       '#9333ea',
    EdgeType.ARGUMENT:         '#ea580c',
    EdgeType.REFERENCE:        '#94a3b8',
    EdgeType.IMPLEMENTATION:   '#e11d48',
    EdgeType.UNKNOWN:          '#cbd5e1',
}

EDGE_STYLES = {
    EdgeType.INHERITANCE:      'bold',
    EdgeType.IMPLEMENTATION:   'bold,dashed',
    EdgeType.CALL:             'solid',
    EdgeType.INSTANTIATION:    'solid',
    EdgeType.TYPE_REFERENCE:   'dashed',
    EdgeType.PARAMETER_TYPE:   'dashed',
    EdgeType.RETURN_TYPE:      'dashed',
    EdgeType.IMPORT:           'dotted',
}

# Edge type abbreviations for labels
EDGE_ABBREV = {
    'call': 'C', 'instantiation': 'I', 'inheritance': 'Inh',
    'import': 'Imp', 'type_reference': 'TR', 'parameter_type': 'PT',
    'return_type': 'RT', 'attribute_access': 'AA', 'assignment': 'As',
    'argument': 'Ar', 'reference': 'Ref', 'implementation': 'Im',
    'unknown': '?',
}

# Package cluster colour palette (fill, border, text)
PACKAGE_COLORS = [
    ('#dbeafe', '#2563eb', '#1e3a8a'),   # blue
    ('#fef9c3', '#eab308', '#854d0e'),   # yellow
    ('#ede9fe', '#8b5cf6', '#5b21b6'),   # violet
    ('#ccfbf1', '#14b8a6', '#115e59'),   # teal
    ('#fce7f3', '#db2777', '#831843'),   # pink
    ('#f3e8ff', '#a855f7', '#7e22ce'),   # purple
    ('#dcfce7', '#22c55e', '#166534'),   # green
    ('#fef3c7', '#d97706', '#92400e'),   # amber
    ('#e0e7ff', '#6366f1', '#3730a3'),   # indigo
    ('#fff7ed', '#ea580c', '#9a3412'),   # orange
    ('#f0fdf4', '#16a34a', '#14532d'),   # emerald
    ('#fdf2f8', '#ec4899', '#9d174d'),   # fuchsia
    ('#f0f9ff', '#0284c7', '#075985'),   # sky
    ('#fafaf9', '#78716c', '#44403c'),   # stone
    ('#f5f3ff', '#7c3aed', '#4c1d95'),   # violet2
    ('#ecfdf5', '#059669', '#064e3b'),   # emerald2
    ('#cffafe', '#06b6d4', '#0e7490'),   # cyan
    ('#fee2e2', '#ef4444', '#991b1b'),   # red
]


# ── ARCHITECTURE.md rendering ─────────────────────────────────────
def _render_arch_md(
    all_files: List[str],
    definitions: Dict[str, SCIPDefinition],
    edges: List[OntologicalEdge],
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]],
    edge_type_counts: Dict[str, int],
    pkg_info: Dict[str, PackageInfo],
    file_to_pkg: Dict[str, str],
    all_display_defs: Dict[str, List[Dict[str, Any]]],
    stats: ResolutionStats,
    total_defs: int,
) -> None:
    """Render a compact ARCHITECTURE.md optimized for LLM consumption.

    Produces a token-efficient text format (not JSON, not SVG) containing:
    - Codebase summary (files, packages, definitions, resolution rate)
    - Package structure tree with file counts and descriptions
    - Module dependency map (file → files with edge counts and types)
    - Architectural hotspots (high in-degree nodes)
    - Cross-package boundary summary
    - Circular dependency report
    - Key interfaces for CLI integration
    - Edge type reference
    """
    total_cross = sum(sum(v for v in et.values()) for et in cross_file_edges.values())
    total_processed = stats.scip_direct_resolved + stats.binding_resolved + stats.unresolved
    scip_pct = (100 * stats.scip_direct_resolved / total_processed) if total_processed else 0
    unresolved_pct = (100 * stats.unresolved / total_processed) if total_processed else 0

    lines: List[str] = []
    w = lines.append  # shorthand

    # ── Helper: map SCIP path → repo-relative ──────────────────────
    scip_to_repo: Dict[str, str] = {}
    for fp in all_files:
        if 'src/' in fp:
            idx = fp.index('src/')
            scip_to_repo[fp[idx:]] = fp
        scip_to_repo[fp] = fp

    def _repo_path(fp: str) -> str:
        return scip_to_repo.get(fp, fp)

    # ── Helper: short filename ─────────────────────────────────────
    def _short(fp: str) -> str:
        return os.path.basename(fp)

    # ── Helper: files in package (including children) ──────────────
    files_by_pkg: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        files_by_pkg[pkg].append(fp)

    children_of: Dict[Optional[str], List[str]] = defaultdict(list)
    for pid, info in pkg_info.items():
        children_of[info.parent_package_id].append(pid)
    for k in children_of:
        children_of[k].sort()
    top_pkgs = sorted(children_of.get(None, []))

    def _pkg_file_count(pkg_id: str) -> int:
        n = len(files_by_pkg.get(pkg_id, []))
        for child in children_of.get(pkg_id, []):
            n += _pkg_file_count(child)
        return n

    def _pkg_def_count(pkg_id: str) -> int:
        n = sum(len(all_display_defs.get(fp, [])) for fp in files_by_pkg.get(pkg_id, []))
        for child in children_of.get(pkg_id, []):
            n += _pkg_def_count(child)
        return n

    # ── Helper: compute per-file in-degree and out-degree ──────────
    file_in_degree: Dict[str, int] = defaultdict(int)
    file_out_degree: Dict[str, int] = defaultdict(int)
    for (src, tgt), et_counts in cross_file_edges.items():
        total = sum(et_counts.values())
        file_out_degree[src] += total
        file_in_degree[tgt] += total

    # ── Helper: package-level edge aggregation ─────────────────────
    pkg_edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (src, tgt), et_counts in cross_file_edges.items():
        sp = get_package_for_file(src, file_to_pkg)
        tp = get_package_for_file(tgt, file_to_pkg)
        if sp != tp:
            for et, count in et_counts.items():
                pkg_edges[(sp, tp)][et] += count

    # ── Helper: detect circular deps at file level ─────────────────
    circular_pairs: List[Tuple[str, str, int, int]] = []
    edge_pairs = set(cross_file_edges.keys())
    seen_circular: Set[Tuple[str, str]] = set()
    for (src, tgt) in edge_pairs:
        if (tgt, src) in edge_pairs:
            canon = (min(src, tgt), max(src, tgt))
            if canon not in seen_circular:
                seen_circular.add(canon)
                fwd = sum(cross_file_edges[(src, tgt)].values())
                rev = sum(cross_file_edges[(tgt, src)].values())
                circular_pairs.append((src, tgt, fwd, rev))
    circular_pairs.sort(key=lambda x: -(x[2] + x[3]))

    # ── Helper: build package description from file defs ───────────
    def _pkg_description(pkg_id: str) -> str:
        """Infer a short description from classes/functions in the package."""
        all_pkg_files = files_by_pkg.get(pkg_id, [])
        class_names = []
        func_names = []
        for fp in all_pkg_files:
            for d in all_display_defs.get(fp, []):
                if d['kind'] == 'class':
                    class_names.append(d['name'])
                elif d['kind'] == 'function' and not d.get('parent'):
                    func_names.append(d['name'])

        parts = []
        if class_names:
            shown = class_names[:4]
            s = ', '.join(shown)
            if len(class_names) > 4:
                s += f', +{len(class_names) - 4}'
            parts.append(s)
        if func_names and not class_names:
            shown = func_names[:3]
            s = ', '.join(f'{n}()' for n in shown)
            if len(func_names) > 3:
                s += f', +{len(func_names) - 3}'
            parts.append(s)
        return ' — '.join(parts) if parts else ''

    # ── Helper: count tools per server file ────────────────────────
    def _count_tools(fp: str) -> int:
        """Count @tool-decorated functions in a server file."""
        defs = all_display_defs.get(fp, [])
        return sum(1 for d in defs if d['kind'] == 'function' and not d.get('parent'))

    # ══════════════════════════════════════════════════════════════════
    # HEADER
    # ══════════════════════════════════════════════════════════════════
    w('ARCHITECTURE.md — Auto-Generated Codebase Architecture Reference')
    w('')
    w('FORMAT SPECIFICATION:')
    w('This file is auto-generated by _gen_full_ontological_graph.py from the same')
    w('SCIP index, definitions, and edges that produce the SVG visualization.')
    w('It is NEVER hand-written. Re-run the generator to update.')
    w('')
    w('PURPOSE: Provide Claude Code (or any coding LLM) with accurate, structured')
    w('knowledge of how the codebase is organized, what depends on what, and where')
    w('the architectural boundaries are — so it can make staff-engineer-level')
    w('decisions about where to place new code and what existing code to reuse.')
    w('')
    w('WHY NOT JSON: JSON wastes ~40% of tokens on syntax characters ({, }, quotes,')
    w('commas, whitespace). A compact text format conveys the same information in')
    w('roughly half the tokens. LLMs parse structured text just as reliably as JSON.')
    w('')
    w('WHY NOT SVG: SVG is visual markup (Bézier curves and pixel coordinates). An LLM')
    w('cannot extract semantic relationships from visual layout markup.')
    w('')
    w(f'GENERATION: python _gen_full_ontological_graph.py --output-format arch-md')
    w('')
    w('=' * 76)
    w('')

    # ══════════════════════════════════════════════════════════════════
    # CODEBASE SUMMARY
    # ══════════════════════════════════════════════════════════════════
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    # Detect languages
    lang_counts: Dict[str, int] = defaultdict(int)
    for fp in all_files:
        if fp.endswith('.py'):
            lang_counts['python'] += 1
        elif fp.endswith(('.ts', '.tsx')):
            lang_counts['typescript'] += 1
        elif fp.endswith(('.js', '.jsx')):
            lang_counts['javascript'] += 1

    lang_str = ', '.join(f'{lang} ({count} files)' for lang, count in
                         sorted(lang_counts.items(), key=lambda x: -x[1]))

    w('Codebase Summary')
    w('')
    w(f'Generated: {now}')
    w(f'Languages: {lang_str}')
    w(f'Packages: {len(pkg_info)}')
    w(f'Definitions: {total_defs:,}')
    w(f'Cross-file edges: {total_cross:,}')
    w(f'Resolution: {scip_pct:.1f}% SCIP direct, {unresolved_pct:.1f}% unresolved')
    w('')

    # ══════════════════════════════════════════════════════════════════
    # PACKAGE STRUCTURE
    # ══════════════════════════════════════════════════════════════════
    w('Package Structure')
    w('')

    def _render_pkg_tree(pkg_id: str, indent: int = 0):
        info = pkg_info.get(pkg_id)
        nf = _pkg_file_count(pkg_id)
        domain = info.domain if info else 'source'
        desc = _pkg_description(pkg_id)

        # Compute tool counts for server files
        server_files = files_by_pkg.get(pkg_id, [])
        tool_counts = []
        for fp in server_files:
            if 'server/' in fp or 'server\\' in fp:
                tc = _count_tools(fp)
                if tc > 0:
                    tool_counts.append(tc)

        prefix = '  ' * indent
        line = f'{prefix}{pkg_id.split(".")[-1]}/'
        parts = [f'{nf} files']
        if tool_counts:
            parts.append(f'{"+".join(str(t) for t in tool_counts)} tools')
        meta = f'({", ".join(parts)})'
        if desc:
            line += f'  # {meta} — {desc}'
        else:
            line += f'  # {meta}'

        # Mark domain if test or infrastructure
        if domain != 'source':
            line += f' [{domain}]'

        w(line)
        for child in children_of.get(pkg_id, []):
            _render_pkg_tree(child, indent + 1)

    w('src/')
    for pkg in top_pkgs:
        _render_pkg_tree(pkg, indent=1)
    w('')

    # ══════════════════════════════════════════════════════════════════
    # MODULE DEPENDENCY MAP
    # ══════════════════════════════════════════════════════════════════
    w('Module Dependency Map')
    w('')
    w('Each entry: file → [files it depends on] with edge counts and types.')
    w('Only cross-file edges shown. Files with no cross-file deps omitted.')
    w('')

    # Group files by top-level package for sectioned output
    def _get_top_pkg(fp: str) -> str:
        pkg = get_package_for_file(fp, file_to_pkg)
        parts = pkg.split('.')
        # Return first two levels if available (e.g., services.temporal)
        return '.'.join(parts[:2]) if len(parts) >= 2 else parts[0]

    # Build outgoing edges per file
    outgoing: Dict[str, Dict[str, Dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for (src, tgt), et_counts in cross_file_edges.items():
        for et, count in et_counts.items():
            outgoing[src][tgt][et] += count

    # Build incoming edges per file
    incoming: Dict[str, Dict[str, Dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for (src, tgt), et_counts in cross_file_edges.items():
        for et, count in et_counts.items():
            incoming[tgt][src][et] += count

    # Section by top-level package
    sections: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        if file_out_degree.get(fp, 0) > 0 or file_in_degree.get(fp, 0) > 0:
            sections[_get_top_pkg(fp)].append(fp)

    for section_pkg in sorted(sections.keys()):
        # Section header with description
        info = pkg_info.get(section_pkg)
        section_desc = ''
        if info:
            section_desc = _pkg_description(section_pkg)

        header = f'{section_pkg}/'
        if section_desc:
            header += f' ({section_desc})'
        w(header)
        w('')

        section_files = sections[section_pkg]
        # Sort by out-degree descending
        section_files.sort(key=lambda fp: -file_out_degree.get(fp, 0))

        for fp in section_files:
            out_total = file_out_degree.get(fp, 0)
            in_total = file_in_degree.get(fp, 0)
            if out_total == 0 and in_total == 0:
                continue

            fname = _short(fp)

            # Annotations
            annotations = []
            if out_total > 0:
                annotations.append(f'{out_total} edges out')
            if in_total > 0:
                annotations.append(f'{in_total} edges in')

            # Mark hotspots
            # Compute mean + 1.5*std for in-degree
            all_in = [v for v in file_in_degree.values() if v > 0]
            if all_in:
                mean_in = sum(all_in) / len(all_in)
                std_in = math.sqrt(sum((v - mean_in) ** 2 for v in all_in) / len(all_in))
                threshold = mean_in + 1.5 * std_in
                if in_total > threshold:
                    annotations.append('ARCHITECTURAL HOTSPOT')

            # Mark highest coupling
            all_out = [v for v in file_out_degree.values() if v > 0]
            if all_out:
                max_out = max(all_out)
                if out_total == max_out and out_total > 50:
                    annotations.append('HIGHEST COUPLING IN CODEBASE')

            ann_str = ''
            if annotations:
                special = [a for a in annotations if a in ('ARCHITECTURAL HOTSPOT', 'HIGHEST COUPLING IN CODEBASE')]
                normal = [a for a in annotations if a not in special]
                ann_str = f' ({", ".join(normal)})'
                if special:
                    ann_str += f'  ← {", ".join(special)}'

            w(f'{fname}{ann_str}')

            # Outgoing edges
            if fp in outgoing:
                targets = sorted(outgoing[fp].items(), key=lambda x: -sum(x[1].values()))
                for tgt, et_counts in targets:
                    total = sum(et_counts.values())
                    tgt_name = _short(tgt)
                    type_parts = []
                    for et, count in sorted(et_counts.items(), key=lambda x: -x[1]):
                        type_parts.append(f'{count} {et}')
                    type_str = ', '.join(type_parts)

                    # Check if cross-package
                    src_pkg = get_package_for_file(fp, file_to_pkg)
                    tgt_pkg = get_package_for_file(tgt, file_to_pkg)

                    notes = []
                    # Check for circularity
                    if (tgt, fp) in edge_pairs:
                        notes.append('CIRCULAR')

                    note_str = ''
                    if notes:
                        note_str = f'  ← {", ".join(notes)}'

                    w(f'  → {tgt_name:35s}: {type_str}{note_str}')

            # If this file is primarily a target (hotspot), show incoming
            if in_total > 0 and out_total == 0:
                sources = sorted(incoming[fp].items(), key=lambda x: -sum(x[1].values()))
                for src, et_counts in sources:
                    total = sum(et_counts.values())
                    src_name = _short(src)
                    w(f'  ← {src_name:35s}: {total}')

            w('')

    # ══════════════════════════════════════════════════════════════════
    # ARCHITECTURAL BOUNDARIES
    # ══════════════════════════════════════════════════════════════════
    w('Architectural Boundaries')
    w('')
    w('Cross-package edge summary (package A → package B : total edges)')
    w('')

    for (sp, tp), et_counts in sorted(pkg_edges.items(), key=lambda x: -sum(x[1].values())):
        total = sum(et_counts.values())
        w(f'{sp:35s} → {tp:35s}: {total:4d}')

    # Detect violations: circular cross-package deps
    w('')
    w('Violations / Watch Items:')
    pkg_pair_set = set(pkg_edges.keys())
    violation_found = False
    for (sp, tp) in sorted(pkg_pair_set):
        if (tp, sp) in pkg_pair_set:
            canon = (min(sp, tp), max(sp, tp))
            if canon[0] == sp:  # Only report once per pair
                fwd = sum(pkg_edges[(sp, tp)].values())
                rev = sum(pkg_edges[(tp, sp)].values())
                # Find the files responsible
                responsible_files = []
                for (src, tgt), et_counts in cross_file_edges.items():
                    src_p = get_package_for_file(src, file_to_pkg)
                    tgt_p = get_package_for_file(tgt, file_to_pkg)
                    if (src_p, tgt_p) == (tp, sp):
                        responsible_files.append((_short(src), _short(tgt)))
                files_desc = ', '.join(f'{s} ↔ {t}' for s, t in responsible_files[:3])
                w(f'* {tp} → {sp} ({rev} edges): Circular dependency via {files_desc}.')
                violation_found = True
    if not violation_found:
        w('* None detected.')
    w('')

    # ══════════════════════════════════════════════════════════════════
    # HOTSPOTS
    # ══════════════════════════════════════════════════════════════════
    w('Hotspots (High In-Degree Nodes)')
    w('')
    w('Files with in-degree > mean + 1.5 * std_dev:')
    w('')

    all_in = [v for v in file_in_degree.values() if v > 0]
    if all_in:
        mean_in = sum(all_in) / len(all_in)
        std_in = math.sqrt(sum((v - mean_in) ** 2 for v in all_in) / len(all_in))
        threshold = mean_in + 1.5 * std_in

        hotspots = [(fp, deg) for fp, deg in file_in_degree.items() if deg > threshold]
        hotspots.sort(key=lambda x: -x[1])

        for fp, deg in hotspots:
            fname = _short(fp)
            out_deg = file_out_degree.get(fp, 0)
            note = f'(but {out_deg} OUTGOING — orchestrator)' if out_deg > deg else ''
            w(f'{fname:40s}: {deg:4d} incoming edges {note}')
    w('')

    # ══════════════════════════════════════════════════════════════════
    # CIRCULAR DEPENDENCIES
    # ══════════════════════════════════════════════════════════════════
    w('Circular Dependencies')
    w('')

    if circular_pairs:
        for i, (a, b, fwd, rev) in enumerate(circular_pairs[:10], 1):
            a_name = _short(a)
            b_name = _short(b)
            w(f'{i}. {a_name} ↔ {b_name}')
            w(f'   Forward ({a_name} → {b_name}): {fwd} edges')
            w(f'   Reverse ({b_name} → {a_name}): {rev} edges')

            # Check if both are in same package (low severity) or cross-package (high)
            a_pkg = get_package_for_file(a, file_to_pkg)
            b_pkg = get_package_for_file(b, file_to_pkg)
            if a_pkg == b_pkg:
                w(f'   Severity: LOW (same package: {a_pkg})')
            else:
                w(f'   Severity: HIGH (cross-package: {a_pkg} ↔ {b_pkg})')
            w('')
    else:
        w('None detected.')
        w('')

    # ══════════════════════════════════════════════════════════════════
    # KEY INTERFACES
    # ══════════════════════════════════════════════════════════════════
    w('Key Interfaces for CLI Integration')
    w('')
    w('Public classes with highest in-degree (entry points verified against source):')
    w('')

    # Find classes with the most incoming edges (referenced most by other files)
    class_in_degree: Dict[str, int] = defaultdict(int)
    class_file: Dict[str, str] = {}
    for sym_id, defn in definitions.items():
        if defn.kind == 'class':
            class_file[defn.display_name] = defn.file_path

    for edge in edges:
        tgt_def = definitions.get(edge.target_id)
        if tgt_def and tgt_def.kind in ('class', 'method'):
            # Count toward the class
            if tgt_def.kind == 'class':
                class_in_degree[tgt_def.display_name] += 1
            elif tgt_def.kind == 'method':
                # Find parent class from SCIP ID structure (ClassName#method)
                parts = tgt_def.symbol_id.split('#')
                if len(parts) >= 2:
                    class_part = parts[-2].rstrip('(').rstrip(')')
                    # Extract class name from backtick section
                    class_name = class_part.split('`')[-1].rstrip('/').split('/')[-1]
                    if class_name:
                        class_in_degree[class_name] += 1

    top_classes = sorted(class_in_degree.items(), key=lambda x: -x[1])[:10]
    for cls_name, deg in top_classes:
        fp = class_file.get(cls_name, '?')
        # Find methods
        methods = []
        for sym_id, defn in definitions.items():
            if defn.kind == 'method' and defn.file_path == fp:
                if f'#{cls_name}#' in sym_id or f'{cls_name}#' in sym_id:
                    methods.append(defn.display_name)

        # Short file path
        short_fp = fp
        if 'src/' in fp:
            idx = fp.index('src/')
            short_fp = fp[idx:]

        w(f'{cls_name}')
        w(f'  Location: {short_fp}')
        w(f'  In-degree: {deg} (cross-file references)')
        if methods:
            shown = methods[:8]
            w(f'  Methods: {", ".join(shown)}{"..." if len(methods) > 8 else ""}')
        w('')

    w('NOTE: Method names above are verified from SCIP index. Do NOT trust line')
    w('numbers — use grep -n "def method_name" <file> to find current locations.')
    w('')

    # ══════════════════════════════════════════════════════════════════
    # EDGE TYPE REFERENCE
    # ══════════════════════════════════════════════════════════════════
    w('Edge Type Reference')
    w('')

    total_edges = sum(edge_type_counts.values())
    for et, count in sorted(edge_type_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / total_edges if total_edges else 0
        desc = {
            'call': 'function/method invocation',
            'argument': 'passed as function argument',
            'attribute_access': 'property/field read',
            'import': 'import statement',
            'instantiation': 'class construction',
            'return_type': 'return type annotation',
            'assignment': 'variable assignment',
            'parameter_type': 'parameter type annotation',
            'type_reference': 'type annotation reference',
            'reference': 'generic reference',
            'inheritance': 'class inheritance',
            'implementation': 'interface implementation',
            'unknown': 'unclassified',
        }.get(et, et)
        w(f'{et:20s}: {count:5,d} ({pct:4.1f}%)  — {desc}')

    w('')

    # ── Write to file ──────────────────────────────────────────────
    output_path = os.path.join(_SCRIPT_DIR, 'ARCHITECTURE.md')
    content = '\n'.join(lines)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)

    size_kb = len(content.encode('utf-8')) / 1024
    print(f'\n{"=" * 120}')
    print(f' ARCHITECTURE.md written to: {output_path}')
    print(f' Size: {size_kb:.1f} KB ({len(lines)} lines)')
    print(f'{"=" * 120}')


# ── SVG rendering ────────────────────────────────────────────────
def _render_svg(
    all_files: List[str],
    all_display_defs: Dict[str, List[Dict[str, Any]]],
    all_content: Dict[str, str],
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]],
    edge_type_counts: Dict[str, int],
    pkg_info: Dict[str, PackageInfo],
    file_to_pkg: Dict[str, str],
    total_refs: int,
    total_defs: int,
):
    total_cross = sum(
        sum(v for v in et.values())
        for et in cross_file_edges.values()
    )

    dot = graphviz.Digraph(
        'full_ontological_graph',
        format='svg',
        engine='dot',
        graph_attr={
            'rankdir':  'LR',
            'bgcolor':  '#fafafa',
            'fontname': 'Helvetica,sans-Serif',
            'fontsize': '12',
            'label':    (
                'Portcullis AI — Full Ontological Relationship Graph (historepo_ai/src)\\n'
                f'{len(all_files)} files  |  '
                f'{total_defs} SCIP definitions  |  '
                f'{total_refs} references  |  '
                f'{total_cross} cross-file edges  |  '
                f'{len(edge_type_counts)} edge types  |  '
                f'{len(pkg_info)} packages'
            ),
            'labelloc': 't',
            'labeljust': 'c',
            'pad':      '1.0',
            'nodesep':  '0.25',
            'ranksep':  '2.5',
            'splines':  'true',
            'compound': 'true',
            'concentrate': 'true',
        },
    )

    # ── Group files by package ────────────────────────────────────
    files_by_pkg: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        files_by_pkg[pkg].append(fp)

    # Build package hierarchy
    children_of: Dict[Optional[str], List[str]] = defaultdict(list)
    for pkg_id, info in pkg_info.items():
        children_of[info.parent_package_id].append(pkg_id)
    for k in children_of:
        children_of[k].sort()

    top_pkgs = sorted(children_of.get(None, []))
    pkg_color_map: Dict[str, Tuple[str, str, str]] = {}
    for i, pkg in enumerate(top_pkgs):
        color = PACKAGE_COLORS[i % len(PACKAGE_COLORS)]
        pkg_color_map[pkg] = color
        for child in children_of.get(pkg, []):
            pkg_color_map[child] = color
            for grandchild in children_of.get(child, []):
                pkg_color_map[grandchild] = color

    def file_node_id(fp: str) -> str:
        return fp.replace('/', '_').replace('.', '_')

    def _build_file_node(c, fp: str):
        fname = os.path.basename(fp)
        defs = all_display_defs.get(fp, [])
        lines_count = len(all_content.get(fp, '').split('\n'))
        classes = [d for d in defs if d['kind'] == 'class']
        standalone_funcs = [d for d in defs if d['kind'] == 'function' and not d.get('parent')]

        label_lines = [fname]
        label_lines.append(f'{len(defs)} defs | {lines_count} LOC')

        if classes:
            shown = [d['name'] for d in classes[:4]]
            cls_str = ', '.join(shown)
            if len(classes) > 4:
                cls_str += f', +{len(classes) - 4}'
            label_lines.append(f'C: {cls_str}')

        if standalone_funcs:
            shown = [f['name'] for f in standalone_funcs[:3]]
            fn_str = ', '.join(f'{n}()' for n in shown)
            if len(standalone_funcs) > 3:
                fn_str += f', +{len(standalone_funcs) - 3}'
            label_lines.append(f'F: {fn_str}')

        for d in classes:
            if d.get('bases'):
                label_lines.append(f'{d["name"]} extends {", ".join(d["bases"])}')

        label = '\\n'.join(label_lines)

        if classes:
            fill, border, text = '#dbeafe', '#2563eb', '#1e3a8a'
        else:
            fill, border, text = '#dcfce7', '#22c55e', '#166534'

        nid = file_node_id(fp)
        c.node(
            nid, label=label,
            shape='record', style='rounded,filled',
            fillcolor=fill, color=border, fontcolor=text,
            fontname='Helvetica,sans-Serif', fontsize='7',
            penwidth='1.2',
        )

    def _pkg_stats(pkg_id: str) -> Tuple[int, int]:
        files = files_by_pkg.get(pkg_id, [])
        n_files = len(files)
        n_defs = sum(len(all_display_defs.get(fp, [])) for fp in files)
        for child in children_of.get(pkg_id, []):
            cf, cd = _pkg_stats(child)
            n_files += cf
            n_defs += cd
        return n_files, n_defs

    rendered_pkgs: Set[str] = set()

    def _render_package(parent_graph, pkg_id: str, depth: int = 0):
        if pkg_id in rendered_pkgs:
            return
        rendered_pkgs.add(pkg_id)

        fc = pkg_color_map.get(pkg_id, PACKAGE_COLORS[0])
        nf, nd = _pkg_stats(pkg_id)
        child_pkgs = children_of.get(pkg_id, [])

        alpha = max(0x30, 0x60 - depth * 0x10)
        fill_alpha = f'{alpha:02x}'

        with parent_graph.subgraph(name=f'cluster_{pkg_id.replace(".", "_")}') as c:
            c.attr(
                label=f'{pkg_id}\\n({nf} files, {nd} defs)',
                style='rounded,filled',
                fillcolor=fc[0] + fill_alpha,
                color=fc[1],
                fontname='Helvetica,sans-Serif',
                fontsize=str(max(8, 10 - depth)),
                fontcolor=fc[1],
                penwidth=str(max(1.0, 2.0 - depth * 0.3)),
            )
            for fp in files_by_pkg.get(pkg_id, []):
                _build_file_node(c, fp)
            for child_id in child_pkgs:
                _render_package(c, child_id, depth + 1)

    for pkg_id in top_pkgs:
        _render_package(dot, pkg_id)

    # Handle orphan files
    orphan_files = []
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        if pkg not in rendered_pkgs and pkg not in pkg_info:
            orphan_files.append(fp)

    if orphan_files:
        with dot.subgraph(name='cluster_root') as c:
            c.attr(
                label=f'root\\n({len(orphan_files)} files)',
                style='rounded,filled',
                fillcolor='#f1f5f960',
                color='#64748b',
                fontname='Helvetica,sans-Serif',
                fontsize='10',
                fontcolor='#64748b',
                penwidth='1.5',
            )
            for fp in orphan_files:
                _build_file_node(c, fp)

    # ── Render cross-file edges ───────────────────────────────────
    rendered_edges: Set[Tuple[str, str]] = set()

    for (src, tgt), et_counts in sorted(
        cross_file_edges.items(),
        key=lambda x: -sum(x[1].values())
    ):
        total_weight = sum(et_counts.values())
        if total_weight < 2:
            continue

        src_nid = file_node_id(src)
        tgt_nid = file_node_id(tgt)
        if src_nid == tgt_nid:
            continue

        edge_key = (src_nid, tgt_nid)
        if edge_key in rendered_edges:
            continue
        rendered_edges.add(edge_key)

        dominant_et = max(et_counts, key=et_counts.get)
        color = EDGE_COLORS.get(dominant_et, '#94a3b8')
        style = EDGE_STYLES.get(dominant_et, 'solid')

        type_parts = []
        for et, count in sorted(et_counts.items(), key=lambda x: -x[1]):
            abbrev = EDGE_ABBREV.get(et, et[:3])
            type_parts.append(f'{abbrev}:{count}')

        label = f' {total_weight} [{", ".join(type_parts)}] '

        if total_weight >= 20:
            pw = '3.0'
        elif total_weight >= 10:
            pw = '2.0'
        elif total_weight >= 5:
            pw = '1.5'
        else:
            pw = '1.0'

        src_pkg = get_package_for_file(src, file_to_pkg)
        tgt_pkg = get_package_for_file(tgt, file_to_pkg)
        is_cross_pkg = src_pkg != tgt_pkg

        dot.edge(
            src_nid, tgt_nid,
            label=label,
            color=color + ('dd' if is_cross_pkg else '99'),
            fontcolor=color,
            fontname='Helvetica,sans-Serif', fontsize='6',
            penwidth=pw, arrowsize='0.5',
            style=style,
        )

    # ── Legend ─────────────────────────────────────────────────────
    with dot.subgraph(name='cluster_legend') as leg:
        leg.attr(
            label='Edge Type Legend',
            style='rounded,filled', fillcolor='#ffffff',
            color='#94a3b8', fontname='Helvetica,sans-Serif', fontsize='9',
        )
        legend_items = [
            (EdgeType.CALL,             'C = Call'),
            (EdgeType.INSTANTIATION,    'I = Instantiation'),
            (EdgeType.INHERITANCE,      'Inh = Inheritance'),
            (EdgeType.TYPE_REFERENCE,   'TR = Type Reference'),
            (EdgeType.PARAMETER_TYPE,   'PT = Parameter Type'),
            (EdgeType.RETURN_TYPE,      'RT = Return Type'),
            (EdgeType.ATTRIBUTE_ACCESS, 'AA = Attribute Access'),
            (EdgeType.IMPORT,           'Imp = Import'),
            (EdgeType.ARGUMENT,         'Ar = Argument'),
            (EdgeType.ASSIGNMENT,       'As = Assignment'),
            (EdgeType.REFERENCE,        'Ref = Reference'),
        ]
        prev = None
        for et, desc in legend_items:
            nid = f'leg_{et}'
            color = EDGE_COLORS.get(et, '#94a3b8')
            leg.node(nid, label=desc, shape='plaintext', fontsize='7',
                     fontname='Helvetica,sans-Serif', fontcolor=color)
            if prev:
                leg.edge(prev, nid, style='invis')
            prev = nid

    output_path = os.path.join(_REPO_ROOT, 'full_ontological_graph')

    dot_source = output_path
    dot.save(dot_source)
    result = subprocess.run(
        ['dot', '-Tsvg', '-o', output_path + '.svg', dot_source],
        capture_output=True, text=True,
    )
    if os.path.exists(dot_source):
        os.remove(dot_source)

    if result.returncode != 0:
        if os.path.exists(output_path + '.svg') and os.path.getsize(output_path + '.svg') > 0:
            warnings = result.stderr.count('Error:')
            print(f'\n  (graphviz emitted {warnings} routing warnings but SVG was produced)')
        else:
            print(f'\n  ERROR: graphviz failed: {result.stderr[:500]}')
            return

    print(f'\n{"=" * 120}')
    print(f' SVG written to: {output_path}.svg')
    svg_size = os.path.getsize(output_path + '.svg')
    print(f' Size: {svg_size / 1024:.1f} KB')
    print(f'{"=" * 120}')


# ── Main ─────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description='Generate SCIP-primary ontological graph')
    parser.add_argument('--dry-run', action='store_true',
                        help='Stop after Phase 3 (binding tables + module index)')
    parser.add_argument('--force-reindex', action='store_true',
                        help='Ignore cached SCIP index and regenerate')
    parser.add_argument('--output-format', choices=['svg', 'arch-md'], default='svg',
                        help='Output format: svg (default) or arch-md (ARCHITECTURE.md)')
    args = parser.parse_args()

    print('=' * 120)
    print(' FULL ONTOLOGICAL GRAPH GENERATOR — SCIP-Primary Architecture')
    print('=' * 120)
    print()

    # ── Phase 0: Discover files and packages ──────────────────────
    t0 = time.time()
    all_files = discover_files(SRC_ROOT)
    print(f'  Discovered {len(all_files)} Python files in {time.time()-t0:.2f}s')

    t1 = time.time()
    pkg_info, file_to_pkg = discover_package_hierarchy(all_files)
    print(f'  Discovered {len(pkg_info)} packages in {time.time()-t1:.2f}s')

    # Print package tree
    children_of: Dict[Optional[str], List[str]] = defaultdict(list)
    for pid, info in pkg_info.items():
        children_of[info.parent_package_id].append(pid)
    top_pkgs = sorted(children_of.get(None, []))

    def _print_tree(pkg_id, indent=4):
        info = pkg_info.get(pkg_id)
        domain = info.domain if info else '?'
        print(f'{" " * indent}{pkg_id} [{domain}]')
        for child in sorted(children_of.get(pkg_id, [])):
            _print_tree(child, indent + 2)

    for pkg in top_pkgs:
        _print_tree(pkg)
    print()

    # ── Phase 1: SCIP Index + Definitions ─────────────────────────
    print('=' * 120)
    print(' PHASE 1: SCIP INDEX + DEFINITIONS')
    print('=' * 120)

    t2 = time.time()
    scip_index = generate_scip_index(_REPO_ROOT, force=args.force_reindex)
    docs = scip_index.get('documents', [])
    total_occs = sum(len(d.get('occurrences', [])) for d in docs)
    print(f'  SCIP index: {len(docs)} documents, {total_occs} occurrences in {time.time()-t2:.2f}s')

    # Determine repo_root for file reading (SCIP paths are relative to project dir)
    project_root = os.path.join(_REPO_ROOT, 'historepo_ai')

    t3 = time.time()
    definitions, definitions_by_file = extract_definitions_from_scip(
        scip_index, project_root,
    )
    print(f'  Extracted {len(definitions)} definitions from SCIP in {time.time()-t3:.2f}s')

    # Filtering sanity check
    kind_counts: Dict[str, int] = defaultdict(int)
    for defn in definitions.values():
        kind_counts[defn.kind] += 1
    print(f'  Definition kinds: {dict(sorted(kind_counts.items(), key=lambda x: -x[1]))}')

    # ── Phase 2: Binding Tables + Module Index ────────────────────
    print()
    print('=' * 120)
    print(' PHASE 2: BINDING TABLES + MODULE SYMBOL INDEX')
    print('=' * 120)

    # Get all file paths from SCIP documents
    scip_file_paths = [d.get("relative_path", "") for d in docs if d.get("relative_path")]

    t4 = time.time()
    binding_tables = build_binding_tables(scip_file_paths, project_root)
    total_bindings = sum(len(b) for b in binding_tables.values())
    print(f'  SymbolTableExtractor: {total_bindings} bindings from '
          f'{len(binding_tables)} files in {time.time()-t4:.2f}s')

    t5 = time.time()
    source_roots = detect_source_roots(scip_index)
    print(f'  Source roots detected: {source_roots}')

    module_symbol_index = build_module_symbol_index(definitions, source_roots)
    total_index_entries = sum(len(v) for v in module_symbol_index.values())
    print(f'  Module symbol index: {len(module_symbol_index)} modules, '
          f'{total_index_entries} entries in {time.time()-t5:.2f}s')

    # ── Validation Gate: SymbolCategory ───────────────────────────
    print()
    print('  --- Validation Gate: SymbolCategory ---')
    # Find a file that imports SymbolCategory
    test_file = None
    for fp, bindings in binding_tables.items():
        if 'SymbolCategory' in bindings:
            test_file = fp
            break

    if test_file:
        binding = binding_tables[test_file]['SymbolCategory']
        print(f'  File: {test_file}')
        print(f'  Binding: SymbolCategory -> module={binding.module_path}, '
              f'original={binding.original_name}')

        resolved = resolve_binding_to_definition(
            binding, 'SymbolCategory', module_symbol_index,
            importing_file_path=test_file,
            source_roots=source_roots,
        )
        if resolved:
            print(f'  Resolved to: {resolved.file_path} (kind={resolved.kind})')
            if 'symbol_name_resolver' in resolved.file_path:
                print(f'  PASS: SymbolCategory correctly resolves to symbol_name_resolver.py')
            else:
                print(f'  WARNING: SymbolCategory resolves to {resolved.file_path} '
                      f'(expected symbol_name_resolver)')
        else:
            print(f'  FAIL: Could not resolve SymbolCategory binding')
    else:
        print(f'  SKIP: No file imports SymbolCategory')

    if args.dry_run:
        print()
        print('  --dry-run: Stopping after Phase 2')
        return

    # ── Phase 3: Reference Resolution ─────────────────────────────
    print()
    print('=' * 120)
    print(' PHASE 3: SCIP REFERENCE RESOLUTION')
    print('=' * 120)

    stats = ResolutionStats()
    t6 = time.time()
    edges = build_edges(
        scip_index, definitions, definitions_by_file,
        binding_tables, module_symbol_index,
        source_roots, project_root, stats,
    )

    # Add import edges from binding tables
    import_edges = extract_import_edges_from_bindings(
        binding_tables, definitions, module_symbol_index, source_roots,
    )
    edges.extend(import_edges)
    stats.edges_created += len(import_edges)

    print(f'  Resolution complete in {time.time()-t6:.2f}s')

    # ── Resolution Summary ────────────────────────────────────────
    print()
    print('=' * 120)
    print(' SCIP RESOLUTION SUMMARY')
    print('=' * 120)

    total_processed = (stats.scip_direct_resolved + stats.binding_resolved +
                       stats.unresolved)
    print(f'  SCIP direct resolved:      {stats.scip_direct_resolved:6d}', end='')
    if total_processed > 0:
        print(f' ({100 * stats.scip_direct_resolved / total_processed:.1f}%)')
    else:
        print()
    print(f'  Binding table resolved:    {stats.binding_resolved:6d}', end='')
    if total_processed > 0:
        print(f' ({100 * stats.binding_resolved / total_processed:.1f}%)')
    else:
        print()
    print(f'  Unresolved (logged):       {stats.unresolved:6d}', end='')
    if total_processed > 0:
        print(f' ({100 * stats.unresolved / total_processed:.1f}%)')
    else:
        print()
    print(f'  Local vars skipped:        {stats.local_skipped:6d}')
    print(f'  Parameter refs skipped:    {stats.parameter_skipped:6d}')
    print(f'  External symbols skipped:  {stats.external_skipped:6d}')
    print(f'  Self-edges skipped:        {stats.self_edges_skipped:6d}')
    print(f'  Non-architectural source:  {stats.non_architectural_source:6d}')
    print(f'  Fallback to module source: {stats.fallback_to_module:6d}')
    print(f'  Duplicate edges skipped:   {stats.duplicate_edges:6d}')
    print(f'  Total edges created:       {stats.edges_created:6d}')

    # Top unresolved symbols
    if stats.unresolved_details:
        unresolved_pct = (100 * stats.unresolved / total_processed
                          if total_processed > 0 else 0)
        if unresolved_pct > 5:
            print()
            print(f'  WARNING: Unresolved rate {unresolved_pct:.1f}% exceeds 5% threshold')
        print()
        print('  Top 15 unresolved symbols:')
        for name, count in sorted(
            stats.unresolved_details.items(), key=lambda x: -x[1]
        )[:15]:
            print(f'    {name:30s}: {count:5d}')

    # ── Phase 4: Classify and Aggregate ───────────────────────────
    # Read file contents for SVG display
    all_content: Dict[str, str] = {}
    all_display_defs: Dict[str, List[Dict[str, Any]]] = {}
    for fp in all_files:
        abs_path = os.path.join(_REPO_ROOT, fp)
        try:
            with open(abs_path, 'r') as f:
                content = f.read()
        except (FileNotFoundError, PermissionError):
            continue
        all_content[fp] = content
        all_display_defs[fp] = extract_display_definitions(fp, content)

    # Aggregate edges by file pair and edge type
    edge_type_counts: Dict[str, int] = defaultdict(int)
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]] = \
        defaultdict(lambda: defaultdict(int))
    intra_file_count = 0

    # Map SCIP paths to repo-relative paths for matching
    scip_to_repo: Dict[str, str] = {}
    for fp in all_files:
        if 'src/' in fp:
            idx = fp.index('src/')
            scip_path = fp[idx:]
            scip_to_repo[scip_path] = fp
        scip_to_repo[fp] = fp

    for edge in edges:
        edge_type_counts[edge.edge_type] += 1

        src_repo = scip_to_repo.get(edge.source_file, edge.source_file)
        tgt_repo = scip_to_repo.get(edge.target_file, edge.target_file)

        if src_repo != tgt_repo:
            cross_file_edges[(src_repo, tgt_repo)][edge.edge_type] += 1
        else:
            intra_file_count += 1

    total_cross = sum(sum(v for v in et.values()) for et in cross_file_edges.values())

    # ── Console report ────────────────────────────────────────────
    print()
    print('=' * 120)
    print(' GLOBAL ONTOLOGICAL STATISTICS')
    print('=' * 120)
    print(f'  Total files:          {len(all_files)}')
    print(f'  Total packages:       {len(pkg_info)}')
    print(f'  SCIP definitions:     {len(definitions)}')
    print(f'  Total edges:          {stats.edges_created}')
    print(f'  Cross-file edges:     {total_cross}')
    print(f'  Intra-file edges:     {intra_file_count}')
    print()
    print('  Edge type distribution:')
    total_edges = sum(edge_type_counts.values())
    for et, count in sorted(edge_type_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / total_edges if total_edges else 0
        bar = '#' * int(pct / 2)
        print(f'    {et:20s}  {count:5d}  ({pct:5.1f}%)  {bar}')

    # Top cross-file edges
    print()
    print('=' * 120)
    print(' TOP 50 CROSS-FILE ONTOLOGICAL EDGES (by reference count)')
    print('=' * 120)
    sorted_cross = sorted(
        cross_file_edges.items(),
        key=lambda x: sum(x[1].values()),
        reverse=True,
    )
    for (src, tgt), et_counts in sorted_cross[:50]:
        total = sum(et_counts.values())
        sf = os.path.basename(src)
        tf = os.path.basename(tgt)
        type_summary = '  '.join(
            f'{t}={v}'
            for t, v in sorted(et_counts.items(), key=lambda x: -x[1])
        )
        print(f'  {sf:45s} -> {tf:45s}  ({total:3d} refs)  {type_summary}')

    # Cross-package edges
    print()
    print('=' * 120)
    print(' CROSS-PACKAGE ONTOLOGICAL EDGES (aggregated)')
    print('=' * 120)
    pkg_edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (src, tgt), et_counts in cross_file_edges.items():
        sp = get_package_for_file(src, file_to_pkg)
        tp = get_package_for_file(tgt, file_to_pkg)
        if sp != tp:
            for et, count in et_counts.items():
                pkg_edges[(sp, tp)][et] += count

    for (sp, tp), et_counts in sorted(pkg_edges.items(), key=lambda x: -sum(x[1].values())):
        total = sum(et_counts.values())
        type_summary = '  '.join(
            f'{t}={c}' for t, c in sorted(et_counts.items(), key=lambda x: -x[1])
        )
        print(f'  {sp:35s} -> {tp:35s}  ({total:4d} refs)  {type_summary}')

    # ── Phase 5: Render Output ────────────────────────────────────
    print()
    if args.output_format == 'arch-md':
        print('Rendering ARCHITECTURE.md...')
        _render_arch_md(
            all_files, definitions, edges,
            cross_file_edges, edge_type_counts,
            pkg_info, file_to_pkg,
            all_display_defs, stats,
            total_defs=len(definitions),
        )
    else:
        print('Rendering SVG...')
        _render_svg(
            all_files, all_display_defs, all_content,
            cross_file_edges, edge_type_counts,
            pkg_info, file_to_pkg,
            total_refs=stats.edges_created,
            total_defs=len(definitions),
        )

    # ── Regression Validation ─────────────────────────────────────
    print()
    print('=' * 120)
    print(' REGRESSION VALIDATION')
    print('=' * 120)

    regression_pairs = [
        ('temporal_scip_service.py', 'temporal_schemas.py'),
        ('temporal_scip_service.py', 'dependency_graph.py'),
        ('risk_engine.py', 'dependency_graph.py'),
        ('sentinel_service.py', 'sentinel_schemas.py'),
        ('mcp_server.py', 'collector.py'),
        ('mcp_server.py', 'sentinel_store.py'),
        ('sentinel_service.py', 'dependency_graph.py'),
    ]

    for src_base, tgt_base in regression_pairs:
        count = 0
        for (src, tgt), et_counts in cross_file_edges.items():
            if os.path.basename(src) == src_base and os.path.basename(tgt) == tgt_base:
                count = sum(et_counts.values())
                break
        status = 'PASS' if count > 0 else 'FAIL'
        print(f'  [{status}] {src_base:40s} -> {tgt_base:30s}: {count:3d} edges')


if __name__ == '__main__':
    main()
