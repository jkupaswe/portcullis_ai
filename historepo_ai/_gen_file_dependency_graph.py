#!/usr/bin/env python3
"""Generate a file-level dependency graph across the last N commits.

Reuses the same tree-sitter import extraction and graph infrastructure as
the package graph generator, but outputs results at file granularity:
  - File nodes (each source file is a node)
  - File edges (file A imports/references file B)
  - Intra-file relationships (symbols defined within each file)
  - Cross-boundary edges (files in different packages referencing each other)

Output is printed to console for analysis.
"""
import sys, os, json, subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple, Any, Optional

# Resolve paths
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_SCRIPT_DIR)
sys.path.insert(0, os.path.join(_SCRIPT_DIR, 'src'))

from services.graph.dependency_graph import create_dependency_graph
from services.graph.package_discovery import (
    discover_repo_source_files,
    extract_import_module_paths,
    discover_python_packages,
    discover_typescript_packages,
    build_file_to_package_map,
    PackageInfo,
)

BT = chr(96)  # backtick

# ── Configuration ──────────────────────────────────────────────────
MAX_COMMITS = 10


# ── Data Structures ────────────────────────────────────────────────
@dataclass
class FileNode:
    """A single source file as a graph node."""
    rel_path: str           # repo-relative path
    language: str           # python | typescript
    project: str            # top-level project name
    package_id: str         # package this file belongs to
    symbol_count: int = 0   # symbols defined in this file
    symbols: list = field(default_factory=list)  # list of (name, kind)


@dataclass
class FileEdge:
    """A directed dependency from one file to another."""
    source: str             # source rel_path
    target: str             # target rel_path
    edge_type: str          # "import"
    weight: int = 1         # number of import references


@dataclass
class CommitFileGraph:
    """File-level dependency graph for a single commit."""
    commit_hash: str
    commit_message: str
    nodes: Dict[str, FileNode] = field(default_factory=dict)
    edges: Dict[Tuple[str, str], FileEdge] = field(default_factory=dict)

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.edges)


# ── Helper: resolve TS relative imports ────────────────────────────
def _resolve_ts_import(importing_file: str, import_path: str, repo_root: str) -> str:
    """Resolve a relative TS import to a repo-relative file path."""
    base_dir = os.path.dirname(importing_file)
    resolved = os.path.normpath(os.path.join(base_dir, import_path))
    for js_ext in ('.js', '.jsx'):
        if resolved.endswith(js_ext):
            resolved = resolved[:-len(js_ext)]
            break
    for ext in ('.ts', '.tsx', '/index.ts', '/index.tsx'):
        candidate = resolved + ext
        if os.path.isfile(os.path.join(repo_root, candidate)):
            return candidate
    return resolved + '.ts'


def _py_module_to_filepath(mod: str) -> str:
    """Convert a Python module path to its source file path."""
    return mod.replace('.', '/') + '.py'


# ── Build file graph for one commit ────────────────────────────────
def build_file_graph_for_commit(
    commit_hash: str,
    commit_message: str,
    repo_root: str,
) -> CommitFileGraph:
    """Build a complete file-level dependency graph at a given commit."""
    fg = CommitFileGraph(commit_hash=commit_hash, commit_message=commit_message)

    # 1. Discover all source files
    file_entries, total_files = discover_repo_source_files(repo_root)

    # 2. Group by project
    projects_found = {}
    for rel_path, language, project in file_entries:
        projects_found.setdefault(project, {'language': language, 'count': 0})
        projects_found[project]['count'] += 1

    py_projects = [p for p in projects_found if projects_found[p]['language'] == 'python']
    ts_projects = [p for p in projects_found if projects_found[p]['language'] == 'typescript']

    # 3. Discover packages for file-to-package mapping
    all_packages = {}
    all_file_to_pkg = {}

    for proj in py_projects:
        src_dir = None
        for sd in ('src', 'lib', 'app'):
            candidate = os.path.join(repo_root, proj, sd)
            if os.path.isdir(candidate):
                src_dir = candidate
                break
        if not src_dir:
            src_dir = os.path.join(repo_root, proj)

        py_file_paths = set()
        for rel_path, lang, p in file_entries:
            if p == proj and lang == 'python':
                parts = rel_path.split('/')
                if 'src' in parts:
                    src_idx = parts.index('src')
                    py_rel = '/'.join(parts[src_idx + 1:])
                else:
                    py_rel = '/'.join(parts[1:])
                py_file_paths.add(py_rel)

        py_packages = discover_python_packages(py_file_paths, src_dir)
        all_packages.update(py_packages)
        py_mapping = build_file_to_package_map(py_file_paths, py_packages, 'python')
        all_file_to_pkg.update(py_mapping)

    for proj in ts_projects:
        ts_file_paths = set()
        for rel_path, lang, p in file_entries:
            if p == proj and lang == 'typescript':
                ts_file_paths.add(rel_path)

        ts_packages = discover_typescript_packages(ts_file_paths, repo_root)
        all_packages.update(ts_packages)
        ts_mapping = build_file_to_package_map(ts_file_paths, ts_packages, 'typescript')
        all_file_to_pkg.update(ts_mapping)

    # 4. Build graph with symbols + extract file-level import edges
    graph = create_dependency_graph(commit_hash[:8])

    # Map from Python module paths -> rel_path for resolution
    py_mod_to_relpath = {}

    for rel_path, language, project in file_entries:
        abs_path = os.path.join(repo_root, rel_path)

        if language == 'python':
            parts = rel_path.split('/')
            if 'src' in parts:
                src_idx = parts.index('src')
                mod_parts = parts[src_idx + 1:]
            else:
                mod_parts = parts
            mod_path = '/'.join(mod_parts).replace('/', '.').replace('.py', '')
            file_path = '/'.join(mod_parts)
            sym_id = f'scip-python python . 1.0.0 {BT}{mod_path}{BT}/'

            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=file_path, module_path=mod_path, category='module',
            )
            py_mod_to_relpath[mod_path] = rel_path

            if mod_path.endswith('.__init__'):
                pkg_mod = mod_path[:-len('.__init__')]
                pkg_sym = f'scip-python python . 1.0.0 {BT}{pkg_mod}{BT}/'
                graph.add_symbol(
                    symbol_id=pkg_sym, name=pkg_mod.split('.')[-1],
                    kind='module', file_path=file_path, module_path=pkg_mod, category='module',
                )
                py_mod_to_relpath[pkg_mod] = rel_path
        else:
            mod_path = rel_path.replace('/', '.').replace('.ts', '').replace('.tsx', '')
            sym_id = f'scip-typescript npm {project} 1.0.0 {BT}{mod_path}{BT}/'
            graph.add_symbol(
                symbol_id=sym_id, name=mod_path.split('.')[-1],
                kind='module', file_path=rel_path, module_path=mod_path, category='module',
            )

    # 5. Parse each file's tree-sitter AST to extract symbols and imports
    for rel_path, language, project in file_entries:
        abs_path = os.path.join(repo_root, rel_path)
        try:
            with open(abs_path, 'r', errors='ignore') as f:
                content = f.read()
        except (IOError, OSError):
            continue

        # Determine the package for this file
        if language == 'python':
            parts = rel_path.split('/')
            if 'src' in parts:
                src_idx = parts.index('src')
                file_key = '/'.join(parts[src_idx + 1:])
            else:
                file_key = '/'.join(parts[1:])
        else:
            file_key = rel_path

        pkg_id = all_file_to_pkg.get(file_key, '(unmapped)')

        # Count symbols defined in this file (rough: count top-level defs)
        sym_defs = []
        for line in content.split('\n'):
            stripped = line.strip()
            if language == 'python':
                if stripped.startswith('def ') or stripped.startswith('class ') or stripped.startswith('async def '):
                    name_part = stripped.split('(')[0].split(':')[0]
                    kind = 'function' if 'def ' in name_part else 'class'
                    name = name_part.replace('def ', '').replace('async ', '').replace('class ', '').strip()
                    sym_defs.append((name, kind))
            else:
                if stripped.startswith('export function ') or stripped.startswith('export class ') or \
                   stripped.startswith('export interface ') or stripped.startswith('export type ') or \
                   stripped.startswith('export const ') or stripped.startswith('export async function '):
                    parts_tok = stripped.split()
                    kind = parts_tok[1] if len(parts_tok) > 1 else 'unknown'
                    name = parts_tok[2].split('(')[0].split('<')[0].split(':')[0].split('=')[0] if len(parts_tok) > 2 else '?'
                    sym_defs.append((name, kind))

        # Create file node
        fg.nodes[rel_path] = FileNode(
            rel_path=rel_path,
            language=language,
            project=project,
            package_id=pkg_id,
            symbol_count=len(sym_defs),
            symbols=sym_defs,
        )

        # Extract import edges
        module_paths = extract_import_module_paths(content, language, rel_path)

        if language == 'python':
            parts = rel_path.split('/')
            if 'src' in parts:
                src_idx = parts.index('src')
                src_mod = '/'.join(parts[src_idx + 1:]).replace('/', '.').replace('.py', '')
            else:
                src_mod = '/'.join(parts[1:]).replace('/', '.').replace('.py', '')

            for imported in module_paths:
                if not imported or imported.startswith('.'):
                    continue
                # Resolve to a file path
                target_rel = py_mod_to_relpath.get(imported)
                if not target_rel:
                    # Try stripping last segment (import specific symbol from module)
                    parent_mod = '.'.join(imported.split('.')[:-1])
                    target_rel = py_mod_to_relpath.get(parent_mod)
                if target_rel and target_rel != rel_path:
                    key = (rel_path, target_rel)
                    if key in fg.edges:
                        fg.edges[key].weight += 1
                    else:
                        fg.edges[key] = FileEdge(
                            source=rel_path, target=target_rel,
                            edge_type='import', weight=1,
                        )
        else:
            for import_path in module_paths:
                if not import_path or not import_path.startswith('.'):
                    continue
                resolved = _resolve_ts_import(rel_path, import_path, repo_root)
                if resolved != rel_path and os.path.isfile(os.path.join(repo_root, resolved)):
                    key = (rel_path, resolved)
                    if key in fg.edges:
                        fg.edges[key].weight += 1
                    else:
                        fg.edges[key] = FileEdge(
                            source=rel_path, target=resolved,
                            edge_type='import', weight=1,
                        )

    return fg


# ── Main: iterate commits and build graphs ─────────────────────────
def main():
    # Get last N commits
    result = subprocess.run(
        ['git', '-C', _REPO_ROOT, 'log', f'--max-count={MAX_COMMITS}',
         '--format=%H|%s', '--reverse'],
        capture_output=True, text=True
    )
    commits = []
    for line in result.stdout.strip().split('\n'):
        if '|' in line:
            h, msg = line.split('|', 1)
            commits.append((h.strip(), msg.strip()))

    if not commits:
        print("ERROR: No commits found", file=sys.stderr)
        sys.exit(1)

    print(f"{'='*100}")
    print(f" FILE-LEVEL DEPENDENCY GRAPH — Last {len(commits)} commits")
    print(f"{'='*100}")
    print()

    all_commit_graphs = []

    for idx, (commit_hash, commit_msg) in enumerate(commits, 1):
        print(f"{'─'*100}")
        print(f" COMMIT {idx}/{len(commits)}: {commit_hash[:8]} — {commit_msg[:80]}")
        print(f"{'─'*100}")

        fg = build_file_graph_for_commit(commit_hash, commit_msg, _REPO_ROOT)
        all_commit_graphs.append(fg)

        # ── File Nodes ──
        print(f"\n  FILES: {fg.node_count}  |  EDGES: {fg.edge_count}")
        print()

        # Group files by project/package
        by_package = defaultdict(list)
        for node in fg.nodes.values():
            by_package[node.package_id].append(node)

        for pkg_id in sorted(by_package.keys()):
            nodes = sorted(by_package[pkg_id], key=lambda n: n.rel_path)
            print(f"  [{pkg_id}] ({len(nodes)} files)")
            for node in nodes:
                sym_summary = ''
                if node.symbols:
                    top_syms = [f"{name}({kind[0]})" for name, kind in node.symbols[:5]]
                    sym_summary = f"  defs: {', '.join(top_syms)}"
                    if len(node.symbols) > 5:
                        sym_summary += f"  (+{len(node.symbols)-5} more)"
                fname = os.path.basename(node.rel_path)
                print(f"    {fname:45s}  syms={node.symbol_count:3d}{sym_summary}")

        # ── File Edges (cross-file imports) ──
        print(f"\n  CROSS-FILE EDGES ({fg.edge_count} total):")

        # Group edges by source package -> target package
        cross_pkg_edges = defaultdict(list)
        intra_pkg_edges = defaultdict(list)

        for edge in sorted(fg.edges.values(), key=lambda e: -e.weight):
            src_node = fg.nodes.get(edge.source)
            tgt_node = fg.nodes.get(edge.target)
            src_pkg = src_node.package_id if src_node else '?'
            tgt_pkg = tgt_node.package_id if tgt_node else '?'

            if src_pkg == tgt_pkg:
                intra_pkg_edges[src_pkg].append(edge)
            else:
                cross_pkg_edges[(src_pkg, tgt_pkg)].append(edge)

        # Cross-package file edges (most interesting)
        if cross_pkg_edges:
            print(f"\n    CROSS-PACKAGE file edges ({sum(len(v) for v in cross_pkg_edges.values())} edges):")
            for (sp, tp) in sorted(cross_pkg_edges.keys()):
                edges_list = cross_pkg_edges[(sp, tp)]
                total_w = sum(e.weight for e in edges_list)
                print(f"      {sp} --> {tp}  ({len(edges_list)} file pairs, {total_w} refs)")
                for edge in sorted(edges_list, key=lambda e: -e.weight)[:8]:
                    sf = os.path.basename(edge.source)
                    tf = os.path.basename(edge.target)
                    print(f"        {sf:40s} -> {tf:40s}  w={edge.weight}")
                if len(edges_list) > 8:
                    print(f"        ... +{len(edges_list)-8} more")

        # Intra-package file edges
        if intra_pkg_edges:
            total_intra = sum(len(v) for v in intra_pkg_edges.values())
            print(f"\n    INTRA-PACKAGE file edges ({total_intra} edges):")
            for pkg_id in sorted(intra_pkg_edges.keys()):
                edges_list = intra_pkg_edges[pkg_id]
                total_w = sum(e.weight for e in edges_list)
                print(f"      [{pkg_id}] ({len(edges_list)} internal edges, {total_w} refs)")
                for edge in sorted(edges_list, key=lambda e: -e.weight)[:5]:
                    sf = os.path.basename(edge.source)
                    tf = os.path.basename(edge.target)
                    print(f"        {sf:40s} -> {tf:40s}  w={edge.weight}")
                if len(edges_list) > 5:
                    print(f"        ... +{len(edges_list)-5} more")

        # ── Intra-file relationships (symbols per file) ──
        print(f"\n  INTRA-FILE SYMBOL SUMMARY (top 15 by symbol count):")
        top_files = sorted(fg.nodes.values(), key=lambda n: -n.symbol_count)[:15]
        for node in top_files:
            if node.symbol_count == 0:
                continue
            fname = node.rel_path
            classes = sum(1 for _, k in node.symbols if k == 'class')
            funcs = sum(1 for _, k in node.symbols if k in ('function', 'async'))
            print(f"    {fname:70s}  {node.symbol_count:3d} syms  ({classes}C {funcs}F)")

        print()

    # ── Evolution summary ──────────────────────────────────────────
    print(f"\n{'='*100}")
    print(f" EVOLUTION SUMMARY")
    print(f"{'='*100}")
    print(f"  {'Commit':10s} {'Files':>6s} {'Edges':>6s} {'XPkg':>6s} {'IntraPkg':>8s}  Message")
    print(f"  {'─'*10} {'─'*6} {'─'*6} {'─'*6} {'─'*8}  {'─'*50}")

    for fg in all_commit_graphs:
        # Count cross vs intra
        xpkg = 0
        intra = 0
        for edge in fg.edges.values():
            src = fg.nodes.get(edge.source)
            tgt = fg.nodes.get(edge.target)
            if src and tgt and src.package_id != tgt.package_id:
                xpkg += 1
            else:
                intra += 1
        print(f"  {fg.commit_hash[:8]:10s} {fg.node_count:6d} {fg.edge_count:6d} {xpkg:6d} {intra:8d}  {fg.commit_message[:50]}")

    # ── Aggregate: most-connected files across all commits ─────────
    print(f"\n{'='*100}")
    print(f" AGGREGATE: HIGHEST-FANOUT FILES (latest commit)")
    print(f"{'='*100}")
    latest = all_commit_graphs[-1]

    # Compute fan-out and fan-in
    fan_out = defaultdict(int)
    fan_in = defaultdict(int)
    for edge in latest.edges.values():
        fan_out[edge.source] += edge.weight
        fan_in[edge.target] += edge.weight

    print(f"\n  TOP 20 FAN-OUT (files that import the most):")
    for fp, count in sorted(fan_out.items(), key=lambda x: -x[1])[:20]:
        node = latest.nodes.get(fp)
        pkg = node.package_id if node else '?'
        fname = fp
        print(f"    {fname:70s}  out={count:3d}  [{pkg}]")

    print(f"\n  TOP 20 FAN-IN (most imported files):")
    for fp, count in sorted(fan_in.items(), key=lambda x: -x[1])[:20]:
        node = latest.nodes.get(fp)
        pkg = node.package_id if node else '?'
        fname = fp
        print(f"    {fname:70s}  in={count:3d}  [{pkg}]")

    # ── Cross-boundary hotspots ────────────────────────────────────
    print(f"\n{'='*100}")
    print(f" CROSS-BOUNDARY HOTSPOTS (files with most cross-package dependencies)")
    print(f"{'='*100}")

    xpkg_out = defaultdict(lambda: defaultdict(int))
    xpkg_in = defaultdict(lambda: defaultdict(int))

    for edge in latest.edges.values():
        src = latest.nodes.get(edge.source)
        tgt = latest.nodes.get(edge.target)
        if src and tgt and src.package_id != tgt.package_id:
            xpkg_out[edge.source][tgt.package_id] += edge.weight
            xpkg_in[edge.target][src.package_id] += edge.weight

    print(f"\n  TOP 20 CROSS-PKG IMPORTERS (fan-out across package boundaries):")
    ranked_out = sorted(xpkg_out.items(), key=lambda x: -sum(x[1].values()))[:20]
    for fp, pkg_counts in ranked_out:
        node = latest.nodes.get(fp)
        own_pkg = node.package_id if node else '?'
        total = sum(pkg_counts.values())
        targets = ', '.join(f'{p}({c})' for p, c in sorted(pkg_counts.items(), key=lambda x: -x[1])[:4])
        print(f"    {fp:70s}  xout={total:3d}  [{own_pkg}] -> {targets}")

    print(f"\n  TOP 20 CROSS-PKG IMPORTED (fan-in from other packages):")
    ranked_in = sorted(xpkg_in.items(), key=lambda x: -sum(x[1].values()))[:20]
    for fp, pkg_counts in ranked_in:
        node = latest.nodes.get(fp)
        own_pkg = node.package_id if node else '?'
        total = sum(pkg_counts.values())
        sources = ', '.join(f'{p}({c})' for p, c in sorted(pkg_counts.items(), key=lambda x: -x[1])[:4])
        print(f"    {fp:70s}  xin={total:3d}  [{own_pkg}] <- {sources}")

    print(f"\n{'='*100}")
    print(f" DONE — {len(all_commit_graphs)} commits analyzed")
    print(f"{'='*100}")


if __name__ == '__main__':
    main()
