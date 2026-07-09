#!/usr/bin/env python3
"""Generate a Mermaid diagram of the full-directory ontological relationship graph
for a TypeScript codebase (historepo-vscode).

SCIP-primary architecture: uses scip-typescript as the authoritative source
for symbol definitions and references, with SymbolTableExtractor for
per-file import bindings and tree-sitter for edge type classification.

Resolution pipeline (same as _gen_full_ontological_graph.py, adapted for TypeScript):
  Phase 0: File discovery + directory-based package detection
  Phase 1: scip-typescript index -> definitions (ROLE_DEFINITION occurrences)
  Phase 2: SymbolTableExtractor -> per-file import binding tables
  Phase 3: Module symbol index (source-root-normalized, barrel-aware)
  Phase 4: Reference resolution (SCIP ID -> binding table -> skip)
  Phase 5: Tree-sitter edge type classification + Mermaid rendering

Usage:
    python _gen_full_ontological_graph_ts_mermaid.py [--dry-run] [--force-reindex]
"""
import sys, os, re, time, json, gzip, logging, subprocess, argparse
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Set, Any

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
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

# ── Configuration ─────────────────────────────────────────────────
# Target: historepo-vscode TypeScript codebase
TS_PROJECT_DIR = os.path.join(_REPO_ROOT, 'historepo-vscode')
TS_SRC_ROOT = os.path.join(TS_PROJECT_DIR, 'src')

EXCLUDE_DIRS = {'node_modules', 'dist', 'out', '.vscode-test', 'bundled', '.git'}
TS_EXTENSIONS = {'.ts', '.tsx'}

# SCIP symbol role bit flags (from SCIP protocol)
ROLE_DEFINITION = 1
ROLE_IMPORT = 2
ROLE_WRITE_ACCESS = 4
ROLE_READ_ACCESS = 8


# ── Data structures ──────────────────────────────────────────────

@dataclass
class SCIPDefinition:
    """A symbol definition extracted from the SCIP index."""
    symbol_id: str
    file_path: str
    display_name: str
    kind: str
    language: str
    line_start: int
    line_end: int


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
    language: str = "typescript"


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
    unresolved_details: Dict[str, int] = field(default_factory=lambda: defaultdict(int))


# ── SCIP Symbol Utilities ────────────────────────────────────────

def is_local_project_symbol(symbol_id: str) -> bool:
    """Check if symbol is from the local project (not external/stdlib)."""
    if symbol_id.startswith("local "):
        return True

    # TypeScript local project symbols: scip-typescript npm portcullis-vscode ...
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
    """Broader filter for ontological graph — includes properties/constants."""
    if symbol_id.startswith("local "):
        return False
    if "().(" in symbol_id:
        return False  # Skip function parameters
    if not is_local_project_symbol(symbol_id):
        return False
    return True


def should_include_as_source(kind: str) -> bool:
    """Stricter filter for edge sources — architectural only."""
    return kind in {'module', 'class', 'function', 'method'}


def classify_symbol_kind(symbol_id: str) -> str:
    """Determine symbol kind from SCIP symbol ID structure."""
    sym_type = determine_symbol_type(symbol_id)
    return sym_type.value


def canonicalize_scip_id(symbol_id: str) -> str:
    """Canonicalize a SCIP symbol ID to prevent node splitting."""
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
    """Create a SCIP-style module symbol ID from TypeScript file path."""
    # Strip .ts extension and create the same format as scip-typescript
    return f"scip-typescript npm portcullis-vscode 0.1.91 {file_path}/"


# ── SCIP Index Loading ───────────────────────────────────────────

def generate_scip_index(force: bool = False) -> Dict[str, Any]:
    """Generate or load a SCIP index for the TypeScript codebase."""
    cache_path = os.path.join(_REPO_ROOT, 'historepo_vscode_scip_index.json.gz')
    scip_output = '/tmp/historepo_vscode_index.scip'

    if not force and os.path.isfile(cache_path):
        print(f'  Loading cached SCIP index from {cache_path}')
        with gzip.open(cache_path, 'rt', encoding='utf-8') as f:
            return json.load(f)

    print('  Running scip-typescript index...')
    result = subprocess.run(
        ['scip-typescript', 'index', '--output', scip_output, 'tsconfig.json'],
        cwd=TS_PROJECT_DIR,
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f'  WARNING: scip-typescript exited with code {result.returncode}')
        if result.stderr:
            print(f'  {result.stderr[:500]}')
    if result.stdout:
        print(f'  {result.stdout.strip()}')

    if not os.path.isfile(scip_output):
        raise RuntimeError(f"scip-typescript did not produce output at {scip_output}")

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
) -> Tuple[Dict[str, SCIPDefinition], Dict[str, List[Dict[str, Any]]]]:
    """Extract symbol definitions from SCIP index."""
    definitions: Dict[str, SCIPDefinition] = {}
    definitions_by_file: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    ast_cache = FileASTCache(max_size=8)

    for doc in scip_index.get("documents", []):
        file_path = doc.get("relative_path", "")
        if not file_path:
            continue

        for occ in doc.get("occurrences", []):
            symbol_id = occ.get("symbol", "")
            symbol_roles = occ.get("symbol_roles", 0)

            symbol_id = canonicalize_scip_id(symbol_id)
            if not symbol_id:
                continue

            if not (symbol_roles & ROLE_DEFINITION):
                continue

            if not should_include_definition(symbol_id):
                continue

            kind = classify_symbol_kind(symbol_id)
            display = extract_display_name(symbol_id)
            range_data = occ.get("range", [0, 0, 0])
            line_start = range_data[0] if isinstance(range_data, list) else 0

            # Hydrate end line from range or tree-sitter
            if len(range_data) == 4:
                line_end = range_data[2]
            else:
                line_end = None

            if line_end is None:
                parsed_file = ast_cache.get_or_parse(file_path, TS_PROJECT_DIR)
                if parsed_file is not None:
                    lang_key = parsed_file.language_key
                    container_types = CONTAINER_NODE_TYPES.get(lang_key, set())
                    if container_types:
                        col = range_data[1] if len(range_data) > 1 else 0
                        point = (line_start, col)
                        node = parsed_file.tree.root_node.descendant_for_point_range(
                            point, point
                        )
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
                line_end = line_start + 200

            defn = SCIPDefinition(
                symbol_id=symbol_id,
                file_path=file_path,
                display_name=display,
                kind=kind,
                language="typescript",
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

    for file_path in definitions_by_file:
        definitions_by_file[file_path].sort(key=lambda d: d["line"])

    ast_cache.clear()
    return definitions, definitions_by_file


# ── Phase 2: Build Per-File Binding Tables ───────────────────────

def build_binding_tables(
    all_file_paths: List[str],
) -> Dict[str, Dict[str, ImportBinding]]:
    """Build per-file import binding tables using SymbolTableExtractor."""
    extractor = SymbolTableExtractor()
    binding_tables: Dict[str, Dict[str, ImportBinding]] = {}

    for fp in all_file_paths:
        bindings = extractor.extract_bindings_for_file(fp, source_root=TS_PROJECT_DIR)
        if bindings:
            binding_tables[fp] = bindings

    return binding_tables


# ── Phase 3: Build Module Symbol Index ───────────────────────────

def detect_source_roots(scip_index: Dict[str, Any]) -> List[str]:
    """Detect TypeScript source roots from SCIP document paths.

    TypeScript uses tsconfig.json rootDir (typically 'src/') rather than
    Python's __init__.py boundaries.
    """
    roots = set()
    for doc in scip_index.get("documents", []):
        fp = doc.get("relative_path", "")
        if fp.startswith("src/"):
            roots.add("src")
            break

    return sorted(roots) if roots else [""]


def build_module_symbol_index(
    definitions: Dict[str, SCIPDefinition],
    source_roots: List[str],
) -> Dict[str, Dict[str, SCIPDefinition]]:
    """Build the module-keyed symbol index for O(1) resolution.

    For TypeScript, module paths use '/' separators in backtick sections.
    """
    module_index: Dict[str, Dict[str, SCIPDefinition]] = defaultdict(dict)

    for sym_id, defn in definitions.items():
        backtick_match = re.search(r'`([^`]+)`', sym_id)
        if not backtick_match:
            continue

        raw_module = backtick_match.group(1)
        # Strip .ts/.tsx extension for module path
        for ext in ('.ts', '.tsx', '.js', '.jsx'):
            if raw_module.endswith(ext):
                raw_module = raw_module[:-len(ext)]
                break

        # Extract symbol name from after the backtick section
        after_backtick = sym_id[backtick_match.end():]
        name_part = after_backtick.lstrip("/").rstrip("().#")
        if "#" in name_part:
            name_part = name_part.split("#")[-1]
        if not name_part:
            continue

        # Source root normalization
        logical_paths = {raw_module}
        for root in source_roots:
            if raw_module.startswith(root + "/"):
                logical_paths.add(raw_module[len(root) + 1:])
            elif raw_module == root:
                logical_paths.add("")

        # Also add dotted variant
        for lp in list(logical_paths):
            dotted = lp.replace("/", ".")
            if dotted != lp:
                logical_paths.add(dotted)

        for logical_module in logical_paths:
            if not logical_module:
                continue
            module_index[logical_module][name_part] = defn

            # Ancestor package indexing for barrel files (index.ts re-exports)
            parts = logical_module.split("/")
            for depth in range(len(parts) - 1, 0, -1):
                ancestor = "/".join(parts[:depth])
                if name_part not in module_index[ancestor]:
                    module_index[ancestor][name_part] = defn
                # Also dotted variant
                dotted_ancestor = ancestor.replace("/", ".")
                if dotted_ancestor != ancestor and name_part not in module_index[dotted_ancestor]:
                    module_index[dotted_ancestor][name_part] = defn

    return dict(module_index)


# ── Phase 4: Reference Resolution ────────────────────────────────

def resolve_binding_to_definition(
    binding: ImportBinding,
    bare_name: str,
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    importing_file_path: str = "",
    source_roots: Optional[List[str]] = None,
) -> Optional[SCIPDefinition]:
    """Resolve an import binding to a SCIPDefinition.

    Handles TypeScript relative imports (./foo, ../bar).
    """
    module = binding.module_path
    name = binding.original_name or bare_name

    # Handle relative imports (./foo, ../bar)
    if module.startswith("."):
        module = resolve_ts_relative_import(
            module, importing_file_path, source_roots or [],
        )

    # Direct lookup
    if module in module_symbol_index and name in module_symbol_index[module]:
        return module_symbol_index[module][name]

    # Try slash <-> dot variants
    slash_module = module.replace(".", "/")
    dotted_module = module.replace("/", ".")
    for variant in (slash_module, dotted_module):
        if variant != module and variant in module_symbol_index:
            if name in module_symbol_index[variant]:
                return module_symbol_index[variant][name]

    # Try with /index appended (TypeScript barrel files)
    for variant in (module, slash_module):
        index_variant = variant + "/index"
        if index_variant in module_symbol_index and name in module_symbol_index[index_variant]:
            return module_symbol_index[index_variant][name]

    return None


def resolve_ts_relative_import(
    module: str,
    importing_file_path: str,
    source_roots: List[str],
) -> str:
    """Resolve TypeScript relative import to absolute logical module path.

    Examples:
        './protocol' from 'src/mcp/client.ts' -> 'src/mcp/protocol'
        '../utils/config' from 'src/mcp/client.ts' -> 'src/utils/config'
    """
    if not importing_file_path:
        return module

    # Get directory of importing file
    parts = importing_file_path.replace("\\", "/").split("/")
    dir_parts = parts[:-1]  # Remove filename

    # Parse the relative path
    rel_parts = module.split("/")
    i = 0
    while i < len(rel_parts):
        if rel_parts[i] == '.':
            i += 1
        elif rel_parts[i] == '..':
            if dir_parts:
                dir_parts.pop()
            i += 1
        else:
            break

    result_parts = dir_parts + rel_parts[i:]
    return "/".join(result_parts)


def resolve_reference(
    symbol_id: str,
    source_file: str,
    definitions: Dict[str, SCIPDefinition],
    binding_tables: Dict[str, Dict[str, ImportBinding]],
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    source_roots: List[str],
    stats: ResolutionStats,
) -> Optional[SCIPDefinition]:
    """Resolve a SCIP reference to its target definition."""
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
    """Find the enclosing definition for a line number."""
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
    stats: ResolutionStats,
) -> List[OntologicalEdge]:
    """Build edges from SCIP reference occurrences."""
    edges: List[OntologicalEdge] = []
    seen_edges: Set[Tuple[str, str, str]] = set()

    # Build SCIP definition line map for AST scope resolver join
    scip_def_line_map: Dict[str, Dict[int, str]] = defaultdict(dict)
    for fp, defs in definitions_by_file.items():
        for defn in defs:
            scip_def_line_map[fp][defn["line"]] = defn["symbol_id"]

    ast_cache = FileASTCache(max_size=8)
    scope_hits = 0
    scope_misses = 0
    ts_classifications = 0

    previous_file_path = None

    for doc in scip_index.get("documents", []):
        file_path = doc.get("relative_path", "")
        if not file_path:
            continue

        if previous_file_path and previous_file_path != file_path:
            ast_cache.evict(previous_file_path)
        previous_file_path = file_path

        for occ in doc.get("occurrences", []):
            symbol_id = occ.get("symbol", "")
            symbol_roles = occ.get("symbol_roles", 0)

            if symbol_roles & ROLE_DEFINITION:
                continue

            target_symbol = canonicalize_scip_id(symbol_id)
            if not target_symbol:
                continue

            if target_symbol.startswith("local "):
                stats.local_skipped += 1
                continue

            if not is_local_project_symbol(target_symbol):
                stats.external_skipped += 1
                continue

            if '().(' in target_symbol:
                stats.parameter_skipped += 1
                continue

            # Skip bare unqualified references
            if '`' not in target_symbol:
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

            range_data = occ.get("range", [0, 0, 0])
            ref_line = range_data[0] if isinstance(range_data, list) else 0
            ref_column = range_data[1] if isinstance(range_data, list) and len(range_data) > 1 else 0

            # Find enclosing source symbol via AST scope resolution
            source_symbol = None
            parsed_file = ast_cache.get_or_parse(file_path, TS_PROJECT_DIR)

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

            if source_symbol == target_def.symbol_id:
                stats.self_edges_skipped += 1
                continue

            # Classify edge type using tree-sitter
            if parsed_file is not None:
                syntactic_ctx = classify_syntactic_context(
                    parsed_file, ref_line, ref_column
                )
                edge_type = resolve_edge_type(syntactic_ctx, target_def.symbol_id, symbol_roles)
                ts_classifications += 1
            else:
                sym_type = determine_symbol_type(target_def.symbol_id)
                if symbol_roles & ROLE_IMPORT:
                    edge_type = EdgeType.IMPORT
                elif sym_type == SymbolType.CLASS:
                    edge_type = EdgeType.INSTANTIATION
                elif sym_type in (SymbolType.FUNCTION, SymbolType.METHOD):
                    edge_type = EdgeType.CALL
                else:
                    edge_type = EdgeType.REFERENCE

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
                language="typescript",
            ))
            stats.edges_created += 1

    ast_cache.clear()

    total_scope = scope_hits + scope_misses
    if total_scope > 0:
        print(f'  [Scope Resolver] AST hits={scope_hits} '
              f'({scope_hits / total_scope * 100:.1f}%) '
              f'misses={scope_misses}')
    print(f'  [Tree-sitter] Edge type classifications: {ts_classifications}')

    return edges


def extract_import_edges_from_bindings(
    binding_tables: Dict[str, Dict[str, ImportBinding]],
    definitions: Dict[str, SCIPDefinition],
    module_symbol_index: Dict[str, Dict[str, SCIPDefinition]],
    source_roots: List[str],
) -> List[OntologicalEdge]:
    """Create import edges from SymbolTableExtractor binding tables."""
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
                source_display=os.path.basename(file_path).replace('.ts', ''),
                target_display=target.display_name,
                line=binding.line,
                language="typescript",
            ))

    return import_edges


# ── File discovery ───────────────────────────────────────────────

def discover_files() -> List[str]:
    """Walk src/ tree and return repo-relative paths for all TypeScript files."""
    files = []
    for dirpath, dirnames, filenames in os.walk(TS_SRC_ROOT):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1]
            if ext not in TS_EXTENSIONS:
                continue
            abs_path = os.path.join(dirpath, fn)
            rel = os.path.relpath(abs_path, TS_PROJECT_DIR)
            files.append(rel)
    return sorted(files)


# ── TypeScript display definitions (regex, display-only) ─────────

def extract_display_definitions(filepath: str, content: str) -> List[Dict[str, Any]]:
    """Extract definitions for Mermaid file node display.

    Handles TypeScript: classes, interfaces, functions, types, enums.
    """
    defs = []
    lines = content.split('\n')
    current_class = None
    current_class_indent = -1

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        # Class declarations
        cls_match = re.match(
            r'(?:export\s+)?(?:abstract\s+)?class\s+(\w+)(?:\s+extends\s+(\w+))?(?:\s+implements\s+([\w,\s]+))?',
            stripped
        )
        if cls_match:
            name = cls_match.group(1)
            bases = []
            if cls_match.group(2):
                bases.append(cls_match.group(2).strip())
            if cls_match.group(3):
                bases.extend([b.strip() for b in cls_match.group(3).split(',')])
            end = _find_block_end(lines, i, indent)
            defs.append({
                'name': name, 'kind': 'class', 'file': filepath,
                'line': i, 'end_line': end, 'bases': bases, 'parent': None,
            })
            current_class = name
            current_class_indent = indent
            continue

        # Interface declarations
        iface_match = re.match(
            r'(?:export\s+)?interface\s+(\w+)(?:\s+extends\s+([\w,\s]+))?',
            stripped
        )
        if iface_match:
            name = iface_match.group(1)
            bases = []
            if iface_match.group(2):
                bases.extend([b.strip() for b in iface_match.group(2).split(',')])
            end = _find_block_end(lines, i, indent)
            defs.append({
                'name': name, 'kind': 'class', 'file': filepath,
                'line': i, 'end_line': end, 'bases': bases, 'parent': None,
            })
            continue

        # Type alias declarations
        type_match = re.match(r'(?:export\s+)?type\s+(\w+)', stripped)
        if type_match:
            name = type_match.group(1)
            defs.append({
                'name': name, 'kind': 'class', 'file': filepath,
                'line': i, 'end_line': i + 1, 'bases': [], 'parent': None,
            })
            continue

        # Enum declarations
        enum_match = re.match(r'(?:export\s+)?(?:const\s+)?enum\s+(\w+)', stripped)
        if enum_match:
            name = enum_match.group(1)
            end = _find_block_end(lines, i, indent)
            defs.append({
                'name': name, 'kind': 'class', 'file': filepath,
                'line': i, 'end_line': end, 'bases': [], 'parent': None,
            })
            continue

        # Function declarations (standalone + exported)
        func_match = re.match(
            r'(?:export\s+)?(?:async\s+)?function\s+(\w+)',
            stripped
        )
        if func_match:
            name = func_match.group(1)
            parent = current_class if indent > current_class_indent and current_class else None
            kind = 'method' if parent else 'function'
            end = _find_block_end(lines, i, indent)
            defs.append({
                'name': name, 'kind': kind, 'file': filepath,
                'line': i, 'end_line': end, 'parent': parent, 'bases': [],
            })
            continue

        # Arrow function constants (exported)
        arrow_match = re.match(
            r'(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::\s*\S+\s*)?=\s*(?:async\s+)?\(',
            stripped
        )
        if arrow_match:
            name = arrow_match.group(1)
            kind = 'function'
            end = _find_block_end(lines, i, indent)
            defs.append({
                'name': name, 'kind': kind, 'file': filepath,
                'line': i, 'end_line': end, 'parent': None, 'bases': [],
            })
            continue

        # Track class scope
        if indent <= current_class_indent and stripped and not stripped.startswith('//'):
            if not any(stripped.startswith(kw) for kw in ('class ', 'export class ', 'abstract class ')):
                if not stripped.startswith('@'):
                    current_class = None
                    current_class_indent = -1

    return defs


def _find_block_end(lines: List[str], start: int, base_indent: int) -> int:
    """Find the end of a block starting at the given line."""
    end = start + 1
    for j in range(start + 1, len(lines)):
        stripped = lines[j].strip()
        if not stripped:
            end = j + 1
            continue
        cur_indent = len(lines[j]) - len(stripped)
        if cur_indent <= base_indent and stripped not in ('}', '};'):
            break
        end = j + 1
    return end


# ── Package discovery (directory-based for TypeScript) ────────────

@dataclass
class PackageInfo:
    """Simplified package info for TypeScript directory packages."""
    package_id: str
    display_name: str
    parent_package_id: Optional[str]
    domain: str = "unknown"


def discover_package_hierarchy(
    all_files: List[str],
) -> Tuple[Dict[str, PackageInfo], Dict[str, str]]:
    """Discover directory-based packages from TypeScript file paths.

    In TypeScript, directories serve as packages (no __init__.py).
    src/mcp/ -> mcp package, src/utils/ -> utils package, etc.
    """
    packages: Dict[str, PackageInfo] = {}
    file_to_pkg: Dict[str, str] = {}

    # Collect all directories containing source files
    all_dirs: Set[str] = set()
    for fp in all_files:
        # fp is like 'src/mcp/client.ts'
        parts = fp.split('/')
        if len(parts) > 2 and parts[0] == 'src':
            # Directory-based: src/mcp -> mcp
            pkg_dir = parts[1]
            all_dirs.add(pkg_dir)
            file_to_pkg[fp] = pkg_dir
        elif len(parts) == 2 and parts[0] == 'src':
            # Root-level file in src/
            file_to_pkg[fp] = 'root'

    # Domain classification based on directory names
    DOMAIN_MAP = {
        'mcp': 'protocol',
        'commands': 'commands',
        'chat': 'chat',
        'jobs': 'jobs',
        'python': 'runtime',
        'statusBar': 'ui',
        'telemetry': 'telemetry',
        'tracking': 'tracking',
        'utils': 'utilities',
        'views': 'views',
    }

    for dir_name in sorted(all_dirs):
        domain = DOMAIN_MAP.get(dir_name, 'unknown')
        packages[dir_name] = PackageInfo(
            package_id=dir_name,
            display_name=dir_name,
            parent_package_id=None,
            domain=domain,
        )

    # Add root package for top-level files
    root_files = [fp for fp in all_files if file_to_pkg.get(fp) == 'root']
    if root_files:
        packages['root'] = PackageInfo(
            package_id='root',
            display_name='root',
            parent_package_id=None,
            domain='core',
        )

    return packages, file_to_pkg


def get_package_for_file(filepath: str, file_to_pkg: Dict[str, str]) -> str:
    """Map a repo-relative filepath to its package ID."""
    if filepath in file_to_pkg:
        return file_to_pkg[filepath]

    parts = filepath.split('/')
    if len(parts) > 2 and parts[0] == 'src':
        return parts[1]
    return 'root'


# ── Mermaid Rendering ────────────────────────────────────────────

EDGE_ABBREV = {
    'call': 'C', 'instantiation': 'I', 'inheritance': 'Inh',
    'import': 'Imp', 'type_reference': 'TR', 'parameter_type': 'PT',
    'return_type': 'RT', 'attribute_access': 'AA', 'assignment': 'As',
    'argument': 'Ar', 'reference': 'Ref', 'implementation': 'Im',
    'unknown': '?',
}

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

PACKAGE_COLORS = [
    ('#dbeafe', '#2563eb', '#1e3a8a'),
    ('#fef9c3', '#eab308', '#854d0e'),
    ('#ede9fe', '#8b5cf6', '#5b21b6'),
    ('#ccfbf1', '#14b8a6', '#115e59'),
    ('#fce7f3', '#db2777', '#831843'),
    ('#f3e8ff', '#a855f7', '#7e22ce'),
    ('#dcfce7', '#22c55e', '#166534'),
    ('#fef3c7', '#d97706', '#92400e'),
    ('#e0e7ff', '#6366f1', '#3730a3'),
    ('#fff7ed', '#ea580c', '#9a3412'),
]


def sanitize_id(s: str) -> str:
    """Convert arbitrary string to a valid Mermaid node ID."""
    return re.sub(r'[^a-zA-Z0-9_]', '_', s)


def escape_label(s: str) -> str:
    """Escape label text for Mermaid (inside quotes)."""
    return s.replace('"', '#quot;').replace('<', '&lt;').replace('>', '&gt;')


def render_mermaid(
    all_files: List[str],
    all_display_defs: Dict[str, List[Dict[str, Any]]],
    all_content: Dict[str, str],
    cross_file_edges: Dict[Tuple[str, str], Dict[str, int]],
    edge_type_counts: Dict[str, int],
    pkg_info: Dict[str, PackageInfo],
    file_to_pkg: Dict[str, str],
    total_refs: int,
    total_defs: int,
    stats: ResolutionStats,
) -> str:
    """Render the ontological graph as a Mermaid flowchart."""

    total_cross = sum(
        sum(v for v in et.values())
        for et in cross_file_edges.values()
    )

    lines = []
    lines.append('flowchart LR')
    lines.append('')

    # Title as comment with SCIP stats
    lines.append(f'    %% Portcullis AI - Full Ontological Relationship Graph (historepo-vscode/src)')
    lines.append(f'    %% Generated deterministically via SCIP-TypeScript + Tree-sitter enrichment')
    lines.append(f'    %% {len(all_files)} files | {total_defs} SCIP definitions | {total_refs} references | {total_cross} cross-file edges | {len(edge_type_counts)} edge types | {len(pkg_info)} packages')
    lines.append(f'    %% Resolution: SCIP direct={stats.scip_direct_resolved} | binding={stats.binding_resolved} | unresolved={stats.unresolved} | external_skipped={stats.external_skipped}')
    lines.append('')

    # Group files by package
    files_by_pkg: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        files_by_pkg[pkg].append(fp)

    def file_node_id(fp: str) -> str:
        return sanitize_id(fp)

    def _build_file_node_label(fp: str) -> str:
        fname = os.path.basename(fp)
        defs = all_display_defs.get(fp, [])
        lines_count = len(all_content.get(fp, '').split('\n'))
        classes = [d for d in defs if d['kind'] == 'class']
        standalone_funcs = [d for d in defs if d['kind'] == 'function' and not d.get('parent')]

        label_parts = [fname, f'{len(defs)} defs | {lines_count} LOC']

        if classes:
            shown = [d['name'] for d in classes[:4]]
            cls_str = ', '.join(shown)
            if len(classes) > 4:
                cls_str += f', +{len(classes) - 4}'
            label_parts.append(f'C: {cls_str}')

        if standalone_funcs:
            shown = [f['name'] for f in standalone_funcs[:3]]
            fn_str = ', '.join(f'{n}()' for n in shown)
            if len(standalone_funcs) > 3:
                fn_str += f', +{len(standalone_funcs) - 3}'
            label_parts.append(f'F: {fn_str}')

        for d in classes:
            if d.get('bases'):
                label_parts.append(f'{d["name"]} extends {", ".join(d["bases"])}')

        return '<br/>'.join(label_parts)

    def _pkg_stats(pkg_id: str) -> Tuple[int, int]:
        files = files_by_pkg.get(pkg_id, [])
        n_files = len(files)
        n_defs = sum(len(all_display_defs.get(fp, [])) for fp in files)
        return n_files, n_defs

    # Assign colors
    pkg_color_map: Dict[str, Tuple[str, str, str]] = {}
    sorted_pkgs = sorted(pkg_info.keys())
    for i, pkg in enumerate(sorted_pkgs):
        pkg_color_map[pkg] = PACKAGE_COLORS[i % len(PACKAGE_COLORS)]

    # Render package subgraphs
    for pkg_id in sorted_pkgs:
        nf, nd = _pkg_stats(pkg_id)
        sg_id = sanitize_id(pkg_id)
        lines.append(f'    subgraph sg_{sg_id} ["{escape_label(pkg_id)} ({nf} files, {nd} defs)"]')

        for fp in sorted(files_by_pkg.get(pkg_id, [])):
            nid = file_node_id(fp)
            label = _build_file_node_label(fp)
            lines.append(f'        {nid}["{escape_label(label)}"]')

        lines.append(f'    end')
        lines.append('')

    # Render cross-file edges
    edge_idx = 0
    edge_styles = []
    rendered_edges: Set[Tuple[str, str]] = set()

    for (src, tgt), et_counts in sorted(
        cross_file_edges.items(),
        key=lambda x: -sum(x[1].values())
    ):
        total_weight = sum(et_counts.values())
        if total_weight < 1:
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

        type_parts = []
        for et, count in sorted(et_counts.items(), key=lambda x: -x[1]):
            abbrev = EDGE_ABBREV.get(et, et[:3])
            type_parts.append(f'{abbrev}:{count}')
        label = f'{total_weight} [{", ".join(type_parts)}]'

        src_pkg = get_package_for_file(src, file_to_pkg)
        tgt_pkg = get_package_for_file(tgt, file_to_pkg)

        if total_weight >= 10:
            lines.append(f'    {src_nid} ==>|"{escape_label(label)}"| {tgt_nid}')
            pw = 3
        elif total_weight >= 5:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            pw = 2
        else:
            lines.append(f'    {src_nid} -->|"{escape_label(label)}"| {tgt_nid}')
            pw = 1

        edge_styles.append(f'    linkStyle {edge_idx} stroke:{color},stroke-width:{pw}px')
        edge_idx += 1

    lines.append('')

    # Node styles
    for fp in all_files:
        nid = file_node_id(fp)
        defs = all_display_defs.get(fp, [])
        classes = [d for d in defs if d['kind'] == 'class']

        if classes:
            fill, border, text = '#dbeafe', '#2563eb', '#1e3a8a'
        else:
            fill, border, text = '#dcfce7', '#22c55e', '#166534'

        lines.append(f'    style {nid} fill:{fill},stroke:{border},color:{text}')

    lines.append('')

    # Edge styles
    for style_line in edge_styles:
        lines.append(style_line)

    return '\n'.join(lines)


# ── Main ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='Generate SCIP-primary ontological graph for TypeScript as Mermaid'
    )
    parser.add_argument('--dry-run', action='store_true',
                        help='Stop after Phase 3 (binding tables + module index)')
    parser.add_argument('--force-reindex', action='store_true',
                        help='Ignore cached SCIP index and regenerate')
    args = parser.parse_args()

    print('=' * 120)
    print(' FULL ONTOLOGICAL GRAPH GENERATOR (MERMAID) - TypeScript SCIP-Primary Architecture')
    print('=' * 120)
    print()

    # ── Phase 0: Discover files and packages ──────────────────────
    t0 = time.time()
    all_files = discover_files()
    print(f'  Discovered {len(all_files)} TypeScript files in {time.time()-t0:.2f}s')

    t1 = time.time()
    pkg_info, file_to_pkg = discover_package_hierarchy(all_files)
    print(f'  Discovered {len(pkg_info)} packages in {time.time()-t1:.2f}s')

    for pkg_id, info in sorted(pkg_info.items()):
        files_in = [f for f in all_files if get_package_for_file(f, file_to_pkg) == pkg_id]
        print(f'    {pkg_id} [{info.domain}] ({len(files_in)} files)')
    print()

    # ── Phase 1: SCIP Index + Definitions ─────────────────────────
    print('=' * 120)
    print(' PHASE 1: SCIP INDEX + DEFINITIONS')
    print('=' * 120)

    t2 = time.time()
    scip_index = generate_scip_index(force=args.force_reindex)
    docs = scip_index.get('documents', [])
    total_occs = sum(len(d.get('occurrences', [])) for d in docs)
    print(f'  SCIP index: {len(docs)} documents, {total_occs} occurrences in {time.time()-t2:.2f}s')

    t3 = time.time()
    definitions, definitions_by_file = extract_definitions_from_scip(scip_index)
    print(f'  Extracted {len(definitions)} definitions from SCIP in {time.time()-t3:.2f}s')

    kind_counts: Dict[str, int] = defaultdict(int)
    for defn in definitions.values():
        kind_counts[defn.kind] += 1
    print(f'  Definition kinds: {dict(sorted(kind_counts.items(), key=lambda x: -x[1]))}')

    # ── Phase 2: Binding Tables + Module Index ────────────────────
    print()
    print('=' * 120)
    print(' PHASE 2: BINDING TABLES + MODULE SYMBOL INDEX')
    print('=' * 120)

    scip_file_paths = [d.get("relative_path", "") for d in docs if d.get("relative_path")]

    t4 = time.time()
    binding_tables = build_binding_tables(scip_file_paths)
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

    if args.dry_run:
        print()
        print('  --dry-run: Stopping after Phase 2')
        # Print some diagnostics
        print()
        print('  Module index keys:')
        for k in sorted(module_symbol_index.keys()):
            syms = list(module_symbol_index[k].keys())
            print(f'    {k}: {syms[:5]}{"..." if len(syms) > 5 else ""}')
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
        source_roots, stats,
    )

    import_edges = extract_import_edges_from_bindings(
        binding_tables, definitions, module_symbol_index, source_roots,
    )
    edges.extend(import_edges)
    stats.edges_created += len(import_edges)

    print(f'  Resolution complete in {time.time()-t6:.2f}s')

    total_processed = (stats.scip_direct_resolved + stats.binding_resolved +
                       stats.unresolved)
    print(f'  Total references processed: {total_processed}')
    print(f'    SCIP direct resolved:   {stats.scip_direct_resolved}')
    print(f'    Binding resolved:        {stats.binding_resolved}')
    print(f'    Unresolved:              {stats.unresolved}')
    print(f'    Local skipped:           {stats.local_skipped}')
    print(f'    External skipped:        {stats.external_skipped}')
    print(f'    Parameter skipped:       {stats.parameter_skipped}')
    print(f'    Self-edges skipped:      {stats.self_edges_skipped}')
    print(f'    Non-architectural src:   {stats.non_architectural_source}')
    print(f'    Fallback to module:      {stats.fallback_to_module}')
    print(f'    Duplicate edges:         {stats.duplicate_edges}')
    print(f'  Total edges created:       {stats.edges_created}')

    if stats.unresolved_details:
        print()
        print('  Top 20 unresolved symbols:')
        for sym, count in sorted(stats.unresolved_details.items(), key=lambda x: -x[1])[:20]:
            print(f'    {sym}: {count}')

    # ── Phase 4: Classify and Aggregate ───────────────────────────
    all_content: Dict[str, str] = {}
    all_display_defs: Dict[str, List[Dict[str, Any]]] = {}
    for fp in all_files:
        abs_path = os.path.join(TS_PROJECT_DIR, fp)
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

    for edge in edges:
        edge_type_counts[edge.edge_type] += 1
        if edge.source_file != edge.target_file:
            cross_file_edges[(edge.source_file, edge.target_file)][edge.edge_type] += 1

    print()
    print(f'  Edge type breakdown:')
    for et, count in sorted(edge_type_counts.items(), key=lambda x: -x[1]):
        print(f'    {et}: {count}')

    total_cross = sum(sum(v.values()) for v in cross_file_edges.values())
    print(f'  Cross-file edges: {total_cross} across {len(cross_file_edges)} file pairs')

    # ── Phase 5: Render Mermaid ───────────────────────────────────
    print()
    print('=' * 120)
    print(' PHASE 5: RENDER MERMAID')
    print('=' * 120)

    mermaid_content = render_mermaid(
        all_files, all_display_defs, all_content,
        cross_file_edges, edge_type_counts,
        pkg_info, file_to_pkg,
        total_refs=stats.edges_created,
        total_defs=len(definitions),
        stats=stats,
    )

    output_path = os.path.join(_REPO_ROOT, 'historepo_vscode_full_ontological_graph.mmd')
    with open(output_path, 'w') as f:
        f.write(mermaid_content)

    print(f'\n{"=" * 120}')
    print(f' Mermaid diagram written to: {output_path}')
    size = os.path.getsize(output_path)
    print(f' Size: {size / 1024:.1f} KB | {len(mermaid_content.splitlines())} lines')
    print(f'{"=" * 120}')


if __name__ == '__main__':
    main()
