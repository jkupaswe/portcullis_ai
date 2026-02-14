#!/usr/bin/env python3
"""Generate a full-directory ontological relationship graph for historepo_ai.

Auto-discovers ALL Python source files under historepo_ai/src/, extracts
symbol definitions and cross-file references via tree-sitter AST analysis,
and leverages the package_discovery module for __init__.py-based package
boundary detection.

Now includes **import visibility filtering**: cross-file edges are only
created when an import relationship exists between the source and target
files.  This eliminates false-positive edges from common method names
(get, set, path, items, etc.) that collide across files.

Also includes **name collision resolution**: when multiple files define
the same symbol name (e.g. SymbolType, DependencyEdge), the resolver
narrows candidates to those in files the source actually imports, rather
than blindly picking the first definition.

Renders an SVG with:
- Nested package clusters (matching the package graph's boundary detection)
- File-level nodes showing class/function summaries
- Aggregated cross-file edges with edge-type breakdowns (filtered)
- Cross-package edges highlighted with coupling strength
- Import visibility stats in the title bar

Usage:
    python _gen_full_ontological_graph.py
"""
import sys, os, re, ast, time, pathlib, logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Set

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
    ParsedFile,
)
from services.graph.package_discovery import (
    PackageInfo,
    discover_python_packages,
    build_file_to_package_map,
    classify_domain,
)
from services.graph.import_visibility import (
    has_import_visibility as _has_import_visibility,
    build_file_to_package_map as build_visibility_pkg_map,
)
from models.edge_types import EdgeType

import graphviz

# ── Configuration ─────────────────────────────────────────────────
SRC_ROOT = os.path.join(_SCRIPT_DIR, 'src')

EXCLUDE_FILES = {'scip_pb2.py'}


# ── Data structures ──────────────────────────────────────────────
@dataclass
class SymbolDef:
    name: str
    kind: str         # class, function, method
    file: str         # repo-relative path
    line: int
    end_line: int
    parent: Optional[str] = None
    bases: List[str] = field(default_factory=list)


@dataclass
class SymbolRef:
    name: str
    file: str
    line: int
    column: int
    context: str
    edge_type: str
    enclosing_symbol: Optional[str] = None
    target_file: Optional[str] = None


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


# ── Extract definitions ──────────────────────────────────────────
def extract_definitions(filepath: str, content: str) -> List[SymbolDef]:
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
                defs.append(SymbolDef(
                    name=name, kind='class', file=filepath,
                    line=i, end_line=end, bases=bases,
                ))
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
                defs.append(SymbolDef(
                    name=name, kind=kind, file=filepath,
                    line=i, end_line=end, parent=parent,
                ))

        if indent <= current_class_indent and stripped and not stripped.startswith('class ') and not stripped.startswith('#'):
            if not stripped.startswith('def ') and not stripped.startswith('async def ') and not stripped.startswith('@'):
                current_class = None
                current_class_indent = -1

    return defs


# ── Name collision resolution statistics ─────────────────────────
_DEBUG_RESOLUTION = os.environ.get('PORTCULLIS_DEBUG_RESOLUTION', '') == '1'

AMBIGUITY_WARNING_THRESHOLD = 0.10  # >10% ambiguous is suspicious

@dataclass
class CollisionStats:
    total_multi_def: int = 0
    resolved_unambiguous: int = 0
    resolved_ambiguous: int = 0
    dropped_no_visible: int = 0
    redirected: int = 0
    ambiguous_details: List[Tuple[str, str, List[str], str]] = field(
        default_factory=list)  # (name, source, visible_files, picked)
    dropped_details: List[Tuple[str, str, List[str]]] = field(
        default_factory=list)  # (name, source, candidate_files)


# ── Extract references via tree-sitter ───────────────────────────
def extract_references(
    filepath: str,
    content: str,
    all_defs: Dict[str, List[SymbolDef]],
    import_file_pairs: Optional[Set[Tuple[str, str]]] = None,
    vis_pkg_map: Optional[Dict[str, Optional[str]]] = None,
    collision_stats: Optional[CollisionStats] = None,
) -> List[SymbolRef]:
    ext = filepath.rsplit('.', 1)[-1]
    lang = LANGUAGE_REGISTRY.get(ext)
    if not lang:
        return []

    parser = Parser()
    parser.language = lang
    source_bytes = content.encode('utf-8')
    tree = parser.parse(source_bytes)
    parsed = ParsedFile(tree=tree, source_bytes=source_bytes, language_key=ext)

    known_names: Dict[str, List[SymbolDef]] = {}
    for file_defs in all_defs.values():
        for d in file_defs:
            known_names.setdefault(d.name, []).append(d)

    _have_visibility = import_file_pairs is not None and vis_pkg_map is not None

    refs: List[SymbolRef] = []

    def _walk(node: Node, depth: int = 0):
        if node.type == 'identifier' and node.text:
            name = node.text.decode('utf-8')
            if name in known_names and len(name) > 1:
                line = node.start_point[0]
                col = node.start_point[1]

                parent = node.parent
                if parent and parent.type in (
                    'function_definition', 'class_definition',
                    'function_declaration', 'class_declaration',
                ):
                    if parent.child_by_field_name('name') == node:
                        for child in node.children:
                            _walk(child, depth + 1)
                        return

                ctx = classify_syntactic_context(parsed, line, col)
                target_defs = known_names[name]

                # ── Visibility-aware target resolution ───────────
                if len(target_defs) == 1:
                    # Only one definition — no collision. Fast path.
                    target = target_defs[0]
                elif _have_visibility:
                    if collision_stats is not None:
                        collision_stats.total_multi_def += 1
                    old_target = target_defs[0]

                    visible_targets = [
                        t for t in target_defs
                        if t.file == filepath or _has_import_visibility(
                            filepath, t.file,
                            import_file_pairs, vis_pkg_map,
                        )
                    ]

                    if len(visible_targets) == 1:
                        target = visible_targets[0]
                        if collision_stats is not None:
                            collision_stats.resolved_unambiguous += 1
                            if target.file != old_target.file:
                                collision_stats.redirected += 1
                        if _DEBUG_RESOLUTION:
                            print(
                                f'  [NAME_COLLISION] {name} in '
                                f'{os.path.basename(filepath)}\n'
                                f'    Candidates: {[os.path.basename(t.file) for t in target_defs]}\n'
                                f'    Visible: [{os.path.basename(target.file)}] '
                                f'(1 of {len(target_defs)})\n'
                                f'    Resolution: UNAMBIGUOUS -> '
                                f'{os.path.basename(target.file)}'
                                + (f'\n    Note: REDIRECTED (old target was '
                                   f'{os.path.basename(old_target.file)})'
                                   if target.file != old_target.file else ''),
                            )
                    elif len(visible_targets) > 1:
                        visible_targets.sort(key=lambda t: t.file)
                        target = visible_targets[0]
                        if collision_stats is not None:
                            collision_stats.resolved_ambiguous += 1
                            if target.file != old_target.file:
                                collision_stats.redirected += 1
                            collision_stats.ambiguous_details.append((
                                name, filepath,
                                [t.file for t in visible_targets],
                                target.file,
                            ))
                        if _DEBUG_RESOLUTION:
                            print(
                                f'  [NAME_COLLISION] {name} in '
                                f'{os.path.basename(filepath)}\n'
                                f'    Candidates: {[os.path.basename(t.file) for t in target_defs]}\n'
                                f'    Visible: {[os.path.basename(t.file) for t in visible_targets]} '
                                f'({len(visible_targets)} of {len(target_defs)})\n'
                                f'    Resolution: AMBIGUOUS -> '
                                f'{os.path.basename(target.file)} (picked sorted first)',
                            )
                    else:
                        # No visible definition — drop the edge
                        if collision_stats is not None:
                            collision_stats.dropped_no_visible += 1
                            collision_stats.dropped_details.append((
                                name, filepath,
                                [t.file for t in target_defs],
                            ))
                        if _DEBUG_RESOLUTION:
                            print(
                                f'  [NAME_COLLISION] {name} in '
                                f'{os.path.basename(filepath)}\n'
                                f'    Candidates: {[os.path.basename(t.file) for t in target_defs]}\n'
                                f'    Visible: [] (0 of {len(target_defs)})\n'
                                f'    Resolution: DROPPED (no visible definition)',
                            )
                        for child in node.children:
                            _walk(child, depth + 1)
                        return
                else:
                    # No visibility data — fall back to first definition
                    target = target_defs[0]

                if target.kind == 'class':
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`#'
                elif target.kind in ('function', 'method'):
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`().'
                else:
                    pseudo_scip = f'scip-python python . 1.0.0 `{name}`.'

                edge_type = resolve_edge_type(ctx, pseudo_scip, 0)

                enclosing = None
                my_defs = all_defs.get(filepath, [])
                for d in my_defs:
                    if d.line <= line < d.end_line:
                        enclosing = f'{d.parent}.{d.name}' if d.parent else d.name

                target_file = target.file if target.file != filepath else None

                refs.append(SymbolRef(
                    name=name, file=filepath, line=line, column=col,
                    context=ctx.value, edge_type=edge_type,
                    enclosing_symbol=enclosing,
                    target_file=target_file,
                ))

        for child in node.children:
            _walk(child, depth + 1)

    _walk(tree.root_node)
    return refs


def _print_collision_summary(stats: CollisionStats):
    """Print the name collision resolution summary."""
    total = stats.total_multi_def
    if total == 0:
        return

    unambig_pct = 100 * stats.resolved_unambiguous / total
    ambig_pct = 100 * stats.resolved_ambiguous / total
    dropped_pct = 100 * stats.dropped_no_visible / total
    redirect_pct = 100 * stats.redirected / total

    print('=' * 120)
    print(' NAME COLLISION RESOLUTION')
    print('=' * 120)
    print(f'  Total multi-definition symbols encountered: {total}')
    print(f'  Resolved unambiguously (1 visible candidate): '
          f'{stats.resolved_unambiguous} ({unambig_pct:.1f}%)')
    print(f'  Resolved ambiguously (2+ visible candidates): '
          f'{stats.resolved_ambiguous} ({ambig_pct:.1f}%)')
    print(f'  Dropped (0 visible candidates): '
          f'{stats.dropped_no_visible} ({dropped_pct:.1f}%)')
    print(f'  Redirected (target changed from old logic): '
          f'{stats.redirected} ({redirect_pct:.1f}%)')
    print(f'  Ambiguity rate: {ambig_pct:.1f}%')
    print()

    ambig_by_name: Dict[str, List[Tuple[str, List[str], str]]] = defaultdict(list)
    if stats.ambiguous_details:
        # Deduplicate by (name, picked) for summary
        for name, src, visible, picked in stats.ambiguous_details:
            ambig_by_name[name].append((src, visible, picked))

        print('  Ambiguous symbols:')
        for name in sorted(ambig_by_name.keys()):
            entries = ambig_by_name[name]
            sources = sorted(set(os.path.basename(e[0]) for e in entries))
            visible_set = sorted(set(
                os.path.basename(f)
                for e in entries for f in e[1]
            ))
            picked = os.path.basename(entries[0][2])
            print(f'    {name} - {len(entries)} ambiguous resolutions '
                  f'across {len(sources)} source files')
            print(f'      Visible: {visible_set}')
            print(f'      Picked: {picked} (sorted first)')
        print()

    if stats.dropped_details:
        dropped_by_name: Dict[str, int] = defaultdict(int)
        for name, _, _ in stats.dropped_details:
            dropped_by_name[name] += 1

        print('  Top dropped symbols (0 visible candidates):')
        for name, count in sorted(dropped_by_name.items(), key=lambda x: -x[1])[:10]:
            candidates = set()
            for n, _, cands in stats.dropped_details:
                if n == name:
                    for c in cands:
                        candidates.add(os.path.basename(c))
            print(f'    {name} - {count} references, '
                  f'defined in {sorted(candidates)}')
        print()

    # Warning threshold
    if ambig_pct / 100 > AMBIGUITY_WARNING_THRESHOLD:
        top_ambig = sorted(
            ((name, len(entries))
             for name, entries in ambig_by_name.items()),
            key=lambda x: -x[1],
        )[:5]
        print(f'  WARNING: Ambiguity rate {ambig_pct:.1f}% exceeds '
              f'threshold {AMBIGUITY_WARNING_THRESHOLD * 100:.0f}%')
        print(f'    {stats.resolved_ambiguous} of {total} '
              f'multi-definition resolutions had 2+ visible candidates.')
        if top_ambig:
            print('    Top 5 ambiguous symbols:')
            for name, count in top_ambig:
                print(f'      {name} - {count} ambiguous resolutions')
        print()


# ── Package boundary detection ───────────────────────────────────
def discover_package_hierarchy(all_files: List[str]) -> Tuple[
    Dict[str, PackageInfo],
    Dict[str, str],
]:
    """Use the package_discovery module to detect __init__.py-based boundaries.

    Returns (packages, file_to_package) mapping.
    """
    # Build file paths relative to src/ (what package_discovery expects)
    py_file_paths: Set[str] = set()
    for fp in all_files:
        # historepo_ai/src/models/schemas.py -> models/schemas.py
        if 'src/' in fp:
            idx = fp.index('src/') + len('src/')
            py_file_paths.add(fp[idx:])
        else:
            # Files directly under historepo_ai/ (like index_head.py)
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

    # Fallback: derive from directory structure
    parts = rel.split('/')
    if len(parts) == 1:
        return 'root'
    return '.'.join(parts[:-1])


# ── Import extraction (for visibility filter) ────────────────────
_import_logger = logging.getLogger(__name__ + '.import_extraction')


@dataclass
class ImportExtractionStats:
    """Track import extraction metrics for the summary log."""
    total_files: int = 0
    parse_failures: int = 0
    absolute_imports: int = 0
    relative_imports: int = 0
    plain_imports: int = 0
    total_pairs: int = 0
    unresolved: List[Tuple[str, int, Optional[str], str]] = field(
        default_factory=list)  # (filepath, level, module, reason)


def _resolve_relative_import(
    source_file: str,
    module: Optional[str],
    level: int,
    repo_root: str,
) -> Optional[str]:
    """Resolve a relative import to a repo-relative target file path.

    Args:
        source_file: Repo-relative path of the importing file.
        module: The module path after the dots (None for ``from . import X``).
        level: Number of leading dots (1 = current package, 2 = parent, …).
        repo_root: Absolute path to the repository root.

    Returns:
        Repo-relative path to the resolved target file, or None if
        resolution fails (target does not exist on disk).
    """
    source_abs = Path(repo_root).resolve() / source_file
    source_dir = source_abs.parent

    # Go up (level - 1) directories from source_dir.
    # level=1 → same directory (current package).
    # level=2 → one directory up (parent package).  etc.
    base_dir = source_dir
    for _ in range(level - 1):
        base_dir = base_dir.parent

    if module:
        module_path = module.replace('.', os.sep)
        target_path = base_dir / module_path
    else:
        target_path = base_dir

    repo_root_resolved = Path(repo_root).resolve()

    # Candidates: direct .py file or package __init__.py
    candidates = [
        target_path.with_suffix('.py'),
        target_path / '__init__.py',
    ]
    if module is None:
        # ``from . import X`` → current package __init__.py
        candidates.append(base_dir / '__init__.py')

    for candidate in candidates:
        if candidate.exists():
            try:
                return str(candidate.relative_to(repo_root_resolved))
            except ValueError:
                continue

    return None


def extract_import_targets(
    filepath: str,
    content: str,
    all_files: List[str],
    stats: Optional[ImportExtractionStats] = None,
    repo_root: Optional[str] = None,
) -> Set[str]:
    """Extract import targets from a Python file using ``ast.parse``.

    Handles absolute imports, relative imports (any level), multi-line
    imports, parenthesised import groups, and ``import X`` statements.
    Returns a set of repo-relative target file paths that *filepath* imports.

    Args:
        repo_root: Override for _REPO_ROOT (used by tests). If None, uses
            the module-level _REPO_ROOT.
    """
    _effective_root = repo_root if repo_root is not None else _REPO_ROOT
    targets: Set[str] = set()

    # Parse the AST — gracefully handle syntax errors / encoding issues.
    try:
        tree = ast.parse(content, filename=filepath)
    except (SyntaxError, ValueError, UnicodeDecodeError) as exc:
        _import_logger.warning(
            'Failed to parse %s for import extraction: %s', filepath, exc,
        )
        if stats is not None:
            stats.parse_failures += 1
        return targets

    # Build reverse lookup: module_stem → repo-relative file paths.
    # e.g. "services.graph.dependency_graph"
    #   → "historepo_ai/src/services/graph/dependency_graph.py"
    _module_to_files: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        if 'src/' in fp:
            idx = fp.index('src/') + len('src/')
            rel = fp[idx:]
        else:
            parts = fp.split('/')
            rel = '/'.join(parts[1:]) if len(parts) > 1 else parts[0]
        mod = rel.replace('/', '.').replace('.py', '')
        if mod.endswith('.__init__'):
            mod = mod[:-len('.__init__')]
        _module_to_files[mod].append(fp)

    for node in ast.walk(tree):
        # ── from X import Y  /  from .X import Y ──────────────
        if isinstance(node, ast.ImportFrom):
            level = node.level or 0
            module = node.module  # str or None

            if level > 0:
                # ── Relative import ────────────────────────────
                if stats is not None:
                    stats.relative_imports += 1
                resolved = _resolve_relative_import(
                    filepath, module, level, _effective_root,
                )
                if resolved:
                    targets.add(resolved)
                else:
                    if stats is not None:
                        stats.unresolved.append((
                            filepath, level, module,
                            f'relative import not found on disk',
                        ))
                    if _DEBUG_RESOLUTION:
                        _import_logger.debug(
                            '[IMPORT_EXTRACTION] %s: UNRESOLVED relative '
                            'from %s%s import … (level=%d, module=%s)',
                            filepath,
                            '.' * level, module or '',
                            level, module,
                        )
            else:
                # ── Absolute import ────────────────────────────
                if module is None:
                    continue
                if stats is not None:
                    stats.absolute_imports += 1

                # Exact match
                if module in _module_to_files:
                    targets.update(_module_to_files[module])
                # Prefix match (e.g. ``from services.graph import X``
                # matches ``services.graph.__init__`` and sub-modules)
                for mod_path, fps in _module_to_files.items():
                    if mod_path.startswith(module + '.') or mod_path == module:
                        targets.update(fps)

            if _DEBUG_RESOLUTION:
                kind = 'RELATIVE' if level > 0 else 'ABSOLUTE'
                dots = '.' * level if level else ''
                mod_display = module or ''
                matched = [
                    t for t in targets
                    if os.path.basename(filepath) not in t
                ]
                _import_logger.debug(
                    '[IMPORT_EXTRACTION] %s\n    %s (level=%d): '
                    'from %s%s import …\n      -> %s',
                    filepath, kind, level, dots, mod_display,
                    matched[-1] if matched else '<unresolved>',
                )

        # ── import X  /  import X as Y ────────────────────────
        elif isinstance(node, ast.Import):
            for alias in node.names:
                module_name = alias.name
                if stats is not None:
                    stats.plain_imports += 1
                if module_name in _module_to_files:
                    targets.update(_module_to_files[module_name])
                for mod_path, fps in _module_to_files.items():
                    if (mod_path.startswith(module_name + '.')
                            or mod_path == module_name):
                        targets.update(fps)

    # Remove self-imports
    targets.discard(filepath)
    return targets


def build_import_file_pairs_from_ast(
    all_files: List[str],
    all_content: Dict[str, str],
    repo_root: Optional[str] = None,
) -> Tuple[Set[Tuple[str, str]], ImportExtractionStats]:
    """Build (source_file, target_file) pairs via ``ast``-based import analysis.

    Returns the pairs set **and** extraction statistics for logging.
    """
    stats = ImportExtractionStats()
    pairs: Set[Tuple[str, str]] = set()
    for fp in all_files:
        content = all_content.get(fp, '')
        if not content:
            continue
        stats.total_files += 1
        file_targets = extract_import_targets(
            fp, content, all_files, stats, repo_root=repo_root,
        )
        for tgt in file_targets:
            pairs.add((fp, tgt))
    stats.total_pairs = len(pairs)
    return pairs, stats


def _print_import_extraction_summary(stats: ImportExtractionStats,
                                      old_pair_count: Optional[int] = None):
    """Print the always-on import extraction summary."""
    total_stmts = (stats.absolute_imports + stats.relative_imports
                   + stats.plain_imports)
    print('=' * 120)
    print(' IMPORT EXTRACTION (ast-based)')
    print('=' * 120)
    print(f'  Total files parsed: {stats.total_files}')
    print(f'  Parse failures: {stats.parse_failures}')
    print(f'  Total import statements found: {total_stmts}')
    if total_stmts:
        abs_pct = 100 * stats.absolute_imports / total_stmts
        rel_pct = 100 * stats.relative_imports / total_stmts
        plain_pct = 100 * stats.plain_imports / total_stmts
        print(f'    Absolute (from X import Y):   {stats.absolute_imports:4d} ({abs_pct:.1f}%)')
        print(f'    Relative (from .X import Y):  {stats.relative_imports:4d} ({rel_pct:.1f}%)')
        print(f'    Plain import (import X):      {stats.plain_imports:4d} ({plain_pct:.1f}%)')
    print()
    print(f'  Import file pairs created: {stats.total_pairs}')
    if old_pair_count is not None:
        delta = stats.total_pairs - old_pair_count
        print(f'    (was {old_pair_count} with regex — delta +{delta})')
    print(f'  Relative imports recovered: {stats.relative_imports}')
    print()
    if stats.unresolved:
        print(f'  Unresolved imports: {len(stats.unresolved)}')
        for fp, level, module, reason in stats.unresolved[:20]:
            dots = '.' * level
            print(f'    from {dots}{module or ""} import … '
                  f'in {os.path.basename(fp)} '
                  f'(level={level}, module={module})')
        if len(stats.unresolved) > 20:
            print(f'    … and {len(stats.unresolved) - 20} more')
        print()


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


# ── SVG rendering ────────────────────────────────────────────────
def _render_svg(
    all_files: List[str],
    all_defs: Dict[str, List[SymbolDef]],
    all_refs: Dict[str, List[SymbolRef]],
    all_content: Dict[str, str],
    cross_file_edges: Dict[Tuple[str, str], Dict[str, List[SymbolRef]]],
    edge_type_counts: Dict[str, int],
    pkg_info: Dict[str, PackageInfo],
    file_to_pkg: Dict[str, str],
    dropped_edges: int = 0,
):
    total_defs = sum(len(d) for d in all_defs.values())
    total_refs = sum(len(r) for r in all_refs.values())
    total_cross = sum(
        sum(len(v) for v in et.values())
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
                f'{total_defs} symbols  |  '
                f'{total_refs} references  |  '
                f'{total_cross} cross-file edges  |  '
                f'{len(edge_type_counts)} edge types  |  '
                f'{len(pkg_info)} packages'
                + (f'  |  {dropped_edges} false positives filtered' if dropped_edges else '')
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

    # Build package hierarchy: parent -> children
    children_of: Dict[Optional[str], List[str]] = defaultdict(list)
    for pkg_id, info in pkg_info.items():
        children_of[info.parent_package_id].append(pkg_id)

    # Sort everything deterministically
    for k in children_of:
        children_of[k].sort()

    # Assign colours to top-level packages
    top_pkgs = sorted(children_of.get(None, []))
    pkg_color_map: Dict[str, Tuple[str, str, str]] = {}
    for i, pkg in enumerate(top_pkgs):
        color = PACKAGE_COLORS[i % len(PACKAGE_COLORS)]
        pkg_color_map[pkg] = color
        # Children inherit parent colour
        for child in children_of.get(pkg, []):
            pkg_color_map[child] = color
            for grandchild in children_of.get(child, []):
                pkg_color_map[grandchild] = color

    def file_node_id(fp: str) -> str:
        return fp.replace('/', '_').replace('.', '_')

    def _build_file_node(c, fp: str):
        """Add a file-level node to a graphviz subgraph."""
        fname = os.path.basename(fp)
        defs = all_defs.get(fp, [])
        refs = all_refs.get(fp, [])
        classes = [d for d in defs if d.kind == 'class']
        standalone_funcs = [d for d in defs if d.kind == 'function' and not d.parent]
        lines_count = len(all_content.get(fp, '').split('\n'))

        label_lines = [fname]
        label_lines.append(f'{len(defs)} defs | {len(refs)} refs | {lines_count} LOC')

        if classes:
            shown = [d.name for d in classes[:4]]
            cls_str = ', '.join(shown)
            if len(classes) > 4:
                cls_str += f', +{len(classes) - 4}'
            label_lines.append(f'C: {cls_str}')

        if standalone_funcs:
            shown = [f.name for f in standalone_funcs[:3]]
            fn_str = ', '.join(f'{n}()' for n in shown)
            if len(standalone_funcs) > 3:
                fn_str += f', +{len(standalone_funcs) - 3}'
            label_lines.append(f'F: {fn_str}')

        for d in classes:
            if d.bases:
                label_lines.append(f'{d.name} extends {", ".join(d.bases)}')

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

    def _pkg_stats(pkg_id: str) -> Tuple[int, int, int]:
        """Return (file_count, def_count, ref_count) for a package and its children."""
        files = files_by_pkg.get(pkg_id, [])
        n_files = len(files)
        n_defs = sum(len(all_defs.get(fp, [])) for fp in files)
        n_refs = sum(len(all_refs.get(fp, [])) for fp in files)
        # Include child packages
        for child in children_of.get(pkg_id, []):
            cf, cd, cr = _pkg_stats(child)
            n_files += cf
            n_defs += cd
            n_refs += cr
        return n_files, n_defs, n_refs

    # ── Render nested package clusters ────────────────────────────
    rendered_pkgs: Set[str] = set()

    def _render_package(parent_graph, pkg_id: str, depth: int = 0):
        """Recursively render a package as a nested graphviz cluster."""
        if pkg_id in rendered_pkgs:
            return
        rendered_pkgs.add(pkg_id)

        fc = pkg_color_map.get(pkg_id, PACKAGE_COLORS[0])
        nf, nd, nr = _pkg_stats(pkg_id)
        child_pkgs = children_of.get(pkg_id, [])

        # Lighten fill for deeper nesting
        alpha = max(0x30, 0x60 - depth * 0x10)
        fill_alpha = f'{alpha:02x}'

        with parent_graph.subgraph(name=f'cluster_{pkg_id.replace(".", "_")}') as c:
            c.attr(
                label=f'{pkg_id}\\n({nf} files, {nd} defs, {nr} refs)',
                style='rounded,filled',
                fillcolor=fc[0] + fill_alpha,
                color=fc[1],
                fontname='Helvetica,sans-Serif',
                fontsize=str(max(8, 10 - depth)),
                fontcolor=fc[1],
                penwidth=str(max(1.0, 2.0 - depth * 0.3)),
            )

            # Render files directly in this package
            for fp in files_by_pkg.get(pkg_id, []):
                _build_file_node(c, fp)

            # Render child packages recursively
            for child_id in child_pkgs:
                _render_package(c, child_id, depth + 1)

    # Start with top-level packages
    for pkg_id in top_pkgs:
        _render_package(dot, pkg_id)

    # Handle files in packages not discovered by package_discovery (orphans)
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

    # ── Aggregate and render cross-file edges ─────────────────────
    file_level_edges: Dict[Tuple[str, str], Dict[str, int]] = \
        defaultdict(lambda: defaultdict(int))
    for (src_file, tgt_file), type_refs in cross_file_edges.items():
        for et, ref_list in type_refs.items():
            file_level_edges[(src_file, tgt_file)][et] += len(ref_list)

    rendered_edges: Set[Tuple[str, str]] = set()

    for (src, tgt), et_counts in sorted(
        file_level_edges.items(),
        key=lambda x: -sum(x[1].values())
    ):
        total_weight = sum(et_counts.values())
        # Filter low-weight edges to reduce visual clutter at scale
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

        # Cross-package edges get emphasized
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

    # ── Explicit inheritance edges ────────────────────────────────
    for fp in all_files:
        for d in all_defs.get(fp, []):
            if d.kind == 'class' and d.bases:
                for base in d.bases:
                    for fp2 in all_files:
                        if fp2 == fp:
                            continue
                        for td in all_defs.get(fp2, []):
                            if td.name == base and td.kind == 'class':
                                src_nid = file_node_id(fp)
                                tgt_nid = file_node_id(fp2)
                                ekey = (src_nid, tgt_nid)
                                if ekey not in rendered_edges:
                                    rendered_edges.add(ekey)
                                    dot.edge(
                                        src_nid, tgt_nid,
                                        label=f' {d.name} extends {base} ',
                                        color=EDGE_COLORS[EdgeType.INHERITANCE],
                                        fontcolor=EDGE_COLORS[EdgeType.INHERITANCE],
                                        fontname='Helvetica,sans-Serif',
                                        fontsize='6',
                                        penwidth='2.5', arrowsize='0.7',
                                        style='bold',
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

    # Write the DOT source, then invoke graphviz directly with error tolerance.
    # The dot engine emits "trouble in init_rank" warnings on complex clustered
    # graphs but still produces a valid SVG — the Python binding wrongly raises.
    import subprocess
    dot_source = output_path
    dot.save(dot_source)
    result = subprocess.run(
        ['dot', '-Tsvg', '-o', output_path + '.svg', dot_source],
        capture_output=True, text=True,
    )
    # Clean up the .gv source file
    if os.path.exists(dot_source):
        os.remove(dot_source)

    if result.returncode != 0:
        # Check if SVG was still produced (graphviz often succeeds despite exit code 1)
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
    print('=' * 120)
    print(' FULL ONTOLOGICAL GRAPH GENERATOR — historepo_ai/src/')
    print('=' * 120)
    print()

    # Phase 1: Discover files
    t0 = time.time()
    all_files = discover_files(SRC_ROOT)
    print(f'  Discovered {len(all_files)} Python files in {time.time()-t0:.2f}s')

    # Phase 2: Discover package boundaries (via __init__.py detection)
    t1 = time.time()
    pkg_info, file_to_pkg = discover_package_hierarchy(all_files)
    print(f'  Discovered {len(pkg_info)} packages in {time.time()-t1:.2f}s')

    # Build parent -> children for reporting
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

    # Phase 3: Extract definitions from all files
    t2 = time.time()
    all_defs: Dict[str, List[SymbolDef]] = {}
    all_content: Dict[str, str] = {}

    for fp in all_files:
        abs_path = os.path.join(_REPO_ROOT, fp)
        try:
            with open(abs_path, 'r') as f:
                content = f.read()
        except (FileNotFoundError, PermissionError) as e:
            print(f'  SKIP {fp}: {e}')
            continue
        all_content[fp] = content
        defs = extract_definitions(fp, content)
        all_defs[fp] = defs

    total_defs = sum(len(d) for d in all_defs.values())
    print(f'  Extracted {total_defs} definitions from {len(all_defs)} files in {time.time()-t2:.2f}s')

    # Phase 3.5: Build import visibility set (ast-based)
    t25 = time.time()
    import_file_pairs, import_stats = build_import_file_pairs_from_ast(
        all_files, all_content,
    )

    # Build file-to-package map for visibility check (package-level imports)
    # _REPO_ROOT is the parent of historepo_ai — joining with repo-relative
    # paths like "historepo_ai/src/..." gives the correct absolute path for
    # __init__.py discovery.
    vis_pkg_map = build_visibility_pkg_map(
        set(all_files),
        _REPO_ROOT,
    )
    _vis_pkg_map_full = vis_pkg_map

    print(f'  Built import visibility set: {len(import_file_pairs)} import pairs, '
          f'{sum(1 for v in _vis_pkg_map_full.values() if v is not None)} package entries '
          f'in {time.time()-t25:.2f}s')

    # Print import extraction summary
    _print_import_extraction_summary(import_stats)

    # Phase 4: Extract references (with visibility-aware name collision resolution)
    t3 = time.time()
    all_refs: Dict[str, List[SymbolRef]] = {}
    processed = 0
    coll_stats = CollisionStats()

    for fp in all_files:
        if fp not in all_content:
            continue
        refs = extract_references(
            fp, all_content[fp], all_defs,
            import_file_pairs=import_file_pairs,
            vis_pkg_map=_vis_pkg_map_full,
            collision_stats=coll_stats,
        )
        all_refs[fp] = refs
        processed += 1
        if processed % 20 == 0:
            print(f'    ... processed {processed}/{len(all_files)} files')

    total_refs = sum(len(r) for r in all_refs.values())
    print(f'  Extracted {total_refs} references from {processed} files in {time.time()-t3:.2f}s')
    print()

    # Report name collision resolution
    _print_collision_summary(coll_stats)

    # Phase 5: Classify edges (with import visibility filtering)
    edge_type_counts: Dict[str, int] = defaultdict(int)
    cross_file_edges: Dict[Tuple[str, str], Dict[str, List[SymbolRef]]] = \
        defaultdict(lambda: defaultdict(list))
    intra_file_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    dropped_count = 0
    dropped_by_type: Dict[str, int] = defaultdict(int)
    dropped_names: Dict[str, int] = defaultdict(int)

    for fp in all_files:
        for r in all_refs.get(fp, []):
            if r.target_file:
                # ── Import Visibility Check ──────────────────────────
                if not _has_import_visibility(
                    fp, r.target_file,
                    import_file_pairs, _vis_pkg_map_full,
                ):
                    dropped_count += 1
                    dropped_by_type[r.edge_type] += 1
                    dropped_names[r.name] += 1
                    continue

                edge_type_counts[r.edge_type] += 1
                cross_file_edges[(fp, r.target_file)][r.edge_type].append(r)
            else:
                edge_type_counts[r.edge_type] += 1
                intra_file_counts[fp][r.edge_type] += 1

    total_cross = sum(
        sum(len(v) for v in et.values())
        for et in cross_file_edges.values()
    )
    total_intra = sum(
        sum(v for v in et.values())
        for et in intra_file_counts.values()
    )

    # Report filter stats
    if dropped_count:
        print('=' * 120)
        print(' IMPORT VISIBILITY FILTER')
        print('=' * 120)
        print(f'  Dropped {dropped_count} false-positive cross-file edges')
        print(f'  Accepted {total_cross} cross-file edges')
        drop_pct = 100 * dropped_count / (total_cross + dropped_count)
        print(f'  Drop rate: {drop_pct:.1f}%')
        print()
        print('  Drops by edge type:')
        for et, c in sorted(dropped_by_type.items(), key=lambda x: -x[1]):
            print(f'    {et:20s}: {c:5d}')
        print()
        print('  Top 10 dropped symbol names:')
        for name, c in sorted(dropped_names.items(), key=lambda x: -x[1])[:10]:
            print(f'    {name:30s}: {c:5d}')
        print()

    # ── Console report ───────────────────────────────────────────
    print('=' * 120)
    print(' PER-PACKAGE FILE SUMMARY')
    print('=' * 120)

    files_by_pkg: Dict[str, List[str]] = defaultdict(list)
    for fp in all_files:
        pkg = get_package_for_file(fp, file_to_pkg)
        files_by_pkg[pkg].append(fp)

    for pkg in sorted(files_by_pkg.keys()):
        files = files_by_pkg[pkg]
        pkg_defs = sum(len(all_defs.get(fp, [])) for fp in files)
        pkg_refs = sum(len(all_refs.get(fp, [])) for fp in files)
        print(f'\n  [{pkg}]  ({len(files)} files, {pkg_defs} defs, {pkg_refs} refs)')
        for fp in files:
            fname = os.path.basename(fp)
            defs = all_defs.get(fp, [])
            refs = all_refs.get(fp, [])
            classes = [d for d in defs if d.kind == 'class']
            funcs = [d for d in defs if d.kind in ('function', 'method')]
            print(f'    {fname:50s}  {len(defs):3d} defs ({len(classes)}C {len(funcs)}F)  {len(refs):4d} refs')

            by_type = defaultdict(int)
            for r in refs:
                by_type[r.edge_type] += 1
            if by_type:
                parts = '  '.join(f'{t}={c}' for t, c in sorted(by_type.items(), key=lambda x: -x[1]))
                print(f'      {parts}')

            for d in classes:
                if d.bases:
                    print(f'      INHERITS: {d.name} -> {", ".join(d.bases)}')

    # Global stats
    print()
    print('=' * 120)
    print(' GLOBAL ONTOLOGICAL STATISTICS')
    print('=' * 120)
    print(f'  Total files:        {len(all_files)}')
    print(f'  Total packages:     {len(pkg_info)}')
    print(f'  Total definitions:  {total_defs}')
    print(f'  Total references:   {total_refs}')
    print(f'  Cross-file edges:   {total_cross}')
    print(f'  Intra-file edges:   {total_intra}')
    print()
    print('  Edge type distribution:')
    for et, count in sorted(edge_type_counts.items(), key=lambda x: -x[1]):
        pct = 100 * count / total_refs if total_refs else 0
        bar = '#' * int(pct / 2)
        print(f'    {et:20s}  {count:5d}  ({pct:5.1f}%)  {bar}')

    # Top cross-file edges
    print()
    print('=' * 120)
    print(' TOP 50 CROSS-FILE ONTOLOGICAL EDGES (by reference count)')
    print('=' * 120)
    sorted_cross = sorted(
        cross_file_edges.items(),
        key=lambda x: sum(len(v) for v in x[1].values()),
        reverse=True,
    )
    for (src, tgt), edge_types in sorted_cross[:50]:
        total = sum(len(v) for v in edge_types.values())
        sf = os.path.basename(src)
        tf = os.path.basename(tgt)
        type_summary = '  '.join(
            f'{t}={len(v)}'
            for t, v in sorted(edge_types.items(), key=lambda x: -len(x[1]))
        )
        print(f'  {sf:45s} -> {tf:45s}  ({total:3d} refs)  {type_summary}')

    # Cross-package edges
    print()
    print('=' * 120)
    print(' CROSS-PACKAGE ONTOLOGICAL EDGES (aggregated)')
    print('=' * 120)
    pkg_edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for (src, tgt), type_refs in cross_file_edges.items():
        sp = get_package_for_file(src, file_to_pkg)
        tp = get_package_for_file(tgt, file_to_pkg)
        if sp != tp:
            for et, ref_list in type_refs.items():
                pkg_edges[(sp, tp)][et] += len(ref_list)

    for (sp, tp), et_counts in sorted(pkg_edges.items(), key=lambda x: -sum(x[1].values())):
        total = sum(et_counts.values())
        type_summary = '  '.join(
            f'{t}={c}' for t, c in sorted(et_counts.items(), key=lambda x: -x[1])
        )
        print(f'  {sp:35s} -> {tp:35s}  ({total:4d} refs)  {type_summary}')

    # Phase 6: Render SVG
    print()
    print('Rendering SVG...')
    _render_svg(
        all_files, all_defs, all_refs, all_content,
        cross_file_edges, edge_type_counts,
        pkg_info, file_to_pkg,
        dropped_edges=dropped_count,
    )


if __name__ == '__main__':
    main()
