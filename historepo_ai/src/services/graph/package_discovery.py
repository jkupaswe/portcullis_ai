"""
Package & Module Boundary Discovery for the Portcullis Dependency Graph.

This module discovers package boundaries from language-native markers
(__init__.py for Python, package.json for TypeScript) and builds a
file-to-package mapping that drives the package graph construction.

Architecture: Option B -- Separate package graph, following the
_inheritance_graph precedent. Zero modifications to existing
traversal methods.
"""

import os
import re
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Any, FrozenSet
from collections import defaultdict
from dataclasses import dataclass, field

from models.package_schema import COUPLING_NORMALIZER

logger = logging.getLogger(__name__)


# ==================== Data Structures ====================

@dataclass(frozen=True)
class PackageInfo:
    """Represents a discovered package."""
    package_id: str          # e.g., "services.graph" for Python, "@myorg/shared" for TS
    package_path: str        # Repo-relative directory path, e.g., "src/services/graph"
    language: str            # "python" or "typescript"
    domain: str              # "source", "test", or "infrastructure"
    parent_package_id: Optional[str] = None  # e.g., "services" for "services.graph"


@dataclass
class PackageGraphData:
    """Complete package discovery result, ready for graph construction."""
    packages: Dict[str, PackageInfo]                    # package_id -> PackageInfo
    file_to_package: Dict[str, str]                     # file_path -> package_id
    cross_package_edges: Dict[Tuple[str, str], Dict[str, Any]]  # (pkg_a, pkg_b) -> edge metadata
    containment: Dict[str, Set[str]]                    # package_id -> set of symbol_ids


# ==================== Domain Classification ====================

# Path patterns indicating test code
_TEST_PATH_PATTERNS = frozenset({
    'test/', 'tests/', '__tests__/', 'spec/', 'e2e/', 'test_', '_test.',
    '.test.', '.spec.', 'testing/', 'fixtures/', 'conftest.py',
})

# Path patterns indicating infrastructure/tooling
_INFRA_PATH_PATTERNS = frozenset({
    '.github/', 'ci/', 'scripts/', 'tools/', 'infra/', 'docker/',
    'Dockerfile', 'Makefile', '.circleci/', 'deploy/',
})


def classify_domain(file_path: str) -> str:
    """
    Classify a file path as 'source', 'test', or 'infrastructure'.

    Uses path pattern heuristics. Returns 'source' as the default.
    """
    path_lower = file_path.lower()

    for pattern in _TEST_PATH_PATTERNS:
        if pattern in path_lower:
            return "test"

    for pattern in _INFRA_PATH_PATTERNS:
        if pattern in path_lower:
            return "infrastructure"

    return "source"


# ==================== Python Package Discovery ====================

def discover_python_packages(
    file_paths: Set[str],
    source_root: str
) -> Dict[str, PackageInfo]:
    """
    Discover Python packages by walking unique directory paths and
    checking for __init__.py at each level.

    Uses the optimization from the staff review: derive distinct
    directory paths from file_paths, then check only those directories.
    Does NOT walk the entire filesystem.

    Args:
        file_paths: Set of repo-relative file paths from graph nodes
        source_root: Absolute path to the repository root

    Returns:
        Dict of package_id -> PackageInfo
    """
    packages: Dict[str, PackageInfo] = {}

    # Collect unique directory paths from all files
    dir_paths: Set[str] = set()
    for fp in file_paths:
        if fp.endswith('.py'):
            parent = str(Path(fp).parent)
            if parent != '.':
                dir_paths.add(parent)
                # Also add all ancestor directories
                parts = Path(fp).parent.parts
                for i in range(1, len(parts)):
                    dir_paths.add(str(Path(*parts[:i])))

    # Check each directory for __init__.py
    for dir_path in sorted(dir_paths):
        abs_init = os.path.join(source_root, dir_path, '__init__.py')
        if os.path.isfile(abs_init):
            # This directory is a Python package
            package_id = dir_path.replace(os.sep, '.').replace('/', '.')
            domain = classify_domain(dir_path + '/')

            # Determine parent package
            parent_dir = str(Path(dir_path).parent)
            parent_id = None
            if parent_dir != '.' and parent_dir != dir_path:
                candidate_parent = parent_dir.replace(os.sep, '.').replace('/', '.')
                if candidate_parent in packages:
                    parent_id = candidate_parent

            packages[package_id] = PackageInfo(
                package_id=package_id,
                package_path=dir_path,
                language="python",
                domain=domain,
                parent_package_id=parent_id,
            )

    return packages


# ==================== TypeScript Package Discovery ====================

def discover_typescript_packages(
    file_paths: Set[str],
    source_root: str
) -> Dict[str, PackageInfo]:
    """
    Discover TypeScript packages by finding package.json files.

    For single-package repos: one package at the root.
    For monorepos: one package per package.json with a "name" field.

    Args:
        file_paths: Set of repo-relative file paths from graph nodes
        source_root: Absolute path to the repository root

    Returns:
        Dict of package_id -> PackageInfo
    """
    packages: Dict[str, PackageInfo] = {}

    # Collect unique directory paths from TS/JS files
    dir_paths: Set[str] = set()
    ts_extensions = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')
    for fp in file_paths:
        if any(fp.endswith(ext) for ext in ts_extensions):
            parent = str(Path(fp).parent)
            dir_paths.add(parent)
            # Walk up to find package.json
            parts = Path(fp).parent.parts
            for i in range(1, len(parts)):
                dir_paths.add(str(Path(*parts[:i])))

    # Also check repo root
    dir_paths.add('.')

    # Find all package.json files in these directories
    pkg_json_dirs: List[Tuple[str, str]] = []  # (dir_path, package_name)
    for dir_path in sorted(dir_paths):
        abs_pkg_json = os.path.join(source_root, dir_path, 'package.json')
        if os.path.isfile(abs_pkg_json):
            try:
                with open(abs_pkg_json, 'r') as f:
                    pkg_data = json.load(f)
                pkg_name = pkg_data.get('name', '')
                if pkg_name:
                    pkg_json_dirs.append((dir_path, pkg_name))
            except (json.JSONDecodeError, IOError):
                logger.warning(f"Failed to parse {abs_pkg_json}")

    # Create package entries
    for dir_path, pkg_name in pkg_json_dirs:
        domain = classify_domain(dir_path + '/')
        packages[pkg_name] = PackageInfo(
            package_id=pkg_name,
            package_path=dir_path,
            language="typescript",
            domain=domain,
            parent_package_id=None,  # TS monorepo hierarchy is flat
        )

    # If no packages found, treat the entire project as one package
    if not packages and dir_paths:
        packages["(root)"] = PackageInfo(
            package_id="(root)",
            package_path=".",
            language="typescript",
            domain="source",
        )

    return packages


# ==================== File-to-Package Mapping ====================

def build_file_to_package_map(
    file_paths: Set[str],
    packages: Dict[str, PackageInfo],
    language: str
) -> Dict[str, str]:
    """
    Map each file path to its containing package.

    For Python: walk up from file directory, find the deepest directory
    that is a known package.
    For TypeScript: walk up from file directory, find the nearest
    directory with a package.json.

    Args:
        file_paths: Set of repo-relative file paths
        packages: Discovered packages
        language: "python" or "typescript"

    Returns:
        Dict of file_path -> package_id
    """
    file_to_pkg: Dict[str, str] = {}

    if language == "python":
        # Build a set of known package directory paths for fast lookup
        pkg_by_dir: Dict[str, str] = {
            info.package_path: info.package_id
            for info in packages.values()
        }

        for fp in file_paths:
            if not fp.endswith('.py'):
                continue
            # Walk up from file's directory to find deepest matching package
            dir_path = str(Path(fp).parent)
            matched_pkg = None
            while dir_path and dir_path != '.':
                if dir_path in pkg_by_dir:
                    matched_pkg = pkg_by_dir[dir_path]
                    break  # Deepest match = most specific package
                parent = str(Path(dir_path).parent)
                if parent == dir_path:
                    break
                dir_path = parent

            if matched_pkg:
                file_to_pkg[fp] = matched_pkg

    elif language == "typescript":
        # Sort packages by path depth (deepest first) for monorepo support
        sorted_pkgs = sorted(
            packages.values(),
            key=lambda p: p.package_path.count('/'),
            reverse=True
        )
        for fp in file_paths:
            ts_extensions = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')
            if not any(fp.endswith(ext) for ext in ts_extensions):
                continue
            for pkg in sorted_pkgs:
                pkg_prefix = pkg.package_path
                if pkg_prefix == '.' or fp.startswith(pkg_prefix + '/') or fp.startswith(pkg_prefix + os.sep):
                    file_to_pkg[fp] = pkg.package_id
                    break

    return file_to_pkg


# ==================== Module Path Fast-Path ====================

def module_path_to_package_id(module_path: str, packages: Dict[str, PackageInfo]) -> Optional[str]:
    """
    Fast-path: derive package_id from module_path without filesystem access.

    For Python: module_path = "services.graph.dependency_graph"
                package candidates = "services.graph", "services", etc.
                Return the deepest match that exists in packages.

    This is the optimization from the staff review: once module_path
    is populated on nodes (Phase 1), we can skip filesystem walks
    for file-to-package resolution.

    Args:
        module_path: Dot-separated module path from graph node
        packages: Known packages from discovery

    Returns:
        package_id if found, None otherwise
    """
    if not module_path:
        return None

    # Drop the last segment (module = file, package = directory)
    parts = module_path.split('.')
    for i in range(len(parts) - 1, 0, -1):
        candidate = '.'.join(parts[:i])
        if candidate in packages:
            return candidate

    return None


# ==================== Cross-Package Edge Derivation ====================

def derive_cross_package_edges(
    graph: Any,  # RustworkxDependencyGraph -- avoid circular import
    file_to_package: Dict[str, str]
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """
    Derive package-level DEPENDS_ON edges from symbol-level edges.

    Iterates all symbol edges. For each edge where source and target
    are in different packages, accumulates edge type counts.

    Args:
        graph: The fully-built symbol dependency graph
        file_to_package: file_path -> package_id mapping

    Returns:
        Dict of (source_pkg, target_pkg) -> edge metadata dict
    """
    cross_edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for source_id, target_id, edge_data in graph.iter_dependencies():
        source_data = graph.get_symbol(source_id)
        target_data = graph.get_symbol(target_id)

        if not source_data or not target_data:
            continue

        source_file = source_data.get("file_path", "")
        target_file = target_data.get("file_path", "")

        source_pkg = file_to_package.get(source_file)
        target_pkg = file_to_package.get(target_file)

        if source_pkg and target_pkg and source_pkg != target_pkg:
            dep_type = edge_data.get("dependency_type", "unknown")
            cross_edges[(source_pkg, target_pkg)][dep_type] += 1

    # Convert to typed edge metadata with derived fields
    result: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key, type_counts in cross_edges.items():
        total = sum(type_counts.values())
        result[key] = {
            "edge_types_aggregated": dict(type_counts),
            "cross_boundary_edge_count": total,
            "coupling_strength": min(1.0, total / COUPLING_NORMALIZER),
            "has_inheritance": "inheritance" in type_counts,
        }

    return result


# ==================== Orchestrator ====================

def discover_packages_and_build_graph_data(
    graph: Any,  # RustworkxDependencyGraph
    source_root: str,
    languages: Optional[List[str]] = None
) -> PackageGraphData:
    """
    Top-level orchestrator: discover packages, map files, derive edges.

    This is the function called from _build_graph_from_index() after
    all symbol nodes and edges are created.

    Args:
        graph: Fully-built symbol dependency graph
        source_root: Absolute path to repository root
        languages: List of languages to discover for. If None, auto-detect
                   from file extensions in the graph.

    Returns:
        PackageGraphData with all discovery results
    """
    # Collect all file paths and detect languages
    file_paths: Set[str] = set()
    has_python = False
    has_typescript = False

    for symbol_id, data in graph.iter_symbols():
        fp = data.get("file_path", "")
        if fp:
            file_paths.add(fp)
            if fp.endswith('.py'):
                has_python = True
            elif any(fp.endswith(ext) for ext in ('.ts', '.tsx', '.js', '.jsx')):
                has_typescript = True

    if languages:
        has_python = "python" in languages
        has_typescript = "typescript" in languages

    # Discover packages per language
    all_packages: Dict[str, PackageInfo] = {}
    file_to_package: Dict[str, str] = {}

    if has_python:
        py_packages = discover_python_packages(file_paths, source_root)
        all_packages.update(py_packages)
        py_mapping = build_file_to_package_map(file_paths, py_packages, "python")
        file_to_package.update(py_mapping)
        logger.info(f"[PackageDiscovery] Python: {len(py_packages)} packages, "
                     f"{len(py_mapping)} files mapped")

    if has_typescript:
        ts_packages = discover_typescript_packages(file_paths, source_root)
        all_packages.update(ts_packages)
        ts_mapping = build_file_to_package_map(file_paths, ts_packages, "typescript")
        file_to_package.update(ts_mapping)
        logger.info(f"[PackageDiscovery] TypeScript: {len(ts_packages)} packages, "
                     f"{len(ts_mapping)} files mapped")

    # Derive cross-package edges
    cross_edges = derive_cross_package_edges(graph, file_to_package)

    # Build containment mapping
    containment: Dict[str, Set[str]] = defaultdict(set)
    for symbol_id, data in graph.iter_symbols():
        fp = data.get("file_path", "")
        pkg_id = file_to_package.get(fp)
        if pkg_id:
            containment[pkg_id].add(symbol_id)

    logger.info(f"[PackageDiscovery] {len(cross_edges)} cross-package dependency pairs")

    return PackageGraphData(
        packages=all_packages,
        file_to_package=file_to_package,
        cross_package_edges=cross_edges,
        containment=dict(containment),
    )
