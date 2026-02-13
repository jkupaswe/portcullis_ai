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
import tomllib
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

# Known source directories within TS projects (used for sub-package detection)
_TS_SRC_CANDIDATES = ('src', 'lib', 'app')

# Directories that never represent real sub-packages
_TS_SKIP_DIRS = frozenset({
    'node_modules', 'dist', '.git', '__pycache__', '.next',
    'build', 'out', '.cache', 'coverage',
})

# TS/JS file extensions
_TS_FILE_EXTENSIONS = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')


def _parse_ts_scip_package_name(symbol_id: str) -> Optional[str]:
    """
    Extract the npm package name from a TypeScript SCIP symbol ID.

    Format: scip-typescript npm {package_name} {version} {path}/`{file}`/{symbol}

    Scoped packages (@org/name) use a single token with the slash included.

    Returns:
        Package name (e.g., "portcullis-vscode", "@portcullis-ai/codex-cli")
        or None if not a TS/JS SCIP symbol.
    """
    if not symbol_id.startswith(("scip-typescript npm ", "scip-javascript npm ")):
        return None

    # Skip runtime/stdlib symbols — they are external, not project-local
    _RUNTIME_PREFIXES = (
        "scip-typescript npm typescript ",
        "scip-typescript npm @types/",
        "scip-javascript npm typescript ",
    )
    for rt in _RUNTIME_PREFIXES:
        if symbol_id.startswith(rt):
            return None

    # Split: ["scip-typescript", "npm", package_name, version, ...]
    parts = symbol_id.split(" ", 4)
    if len(parts) < 4:
        return None

    return parts[2]


def derive_typescript_packages_from_symbols(
    graph: Any,
) -> Tuple[Dict[str, PackageInfo], Dict[str, str]]:
    """
    Pattern B: Derive TypeScript packages entirely from symbol attributes
    in the graph, without any filesystem access.

    Parses SCIP symbol IDs to extract the npm package name (token 3).
    Groups file_path values by their top-level project directory and the
    first sub-directory under src/lib/app to form sub-packages.

    Returns:
        Tuple of (packages dict, file_to_package mapping)
    """
    packages: Dict[str, PackageInfo] = {}
    file_to_package: Dict[str, str] = {}

    # Phase 1: Collect (package_name, file_path) pairs from all TS symbols
    # pkg_name -> set of file_paths
    pkg_files: Dict[str, Set[str]] = defaultdict(set)
    # pkg_name -> set of top-level project directories
    pkg_project_dirs: Dict[str, Set[str]] = defaultdict(set)

    for symbol_id, data in graph.iter_symbols():
        pkg_name = _parse_ts_scip_package_name(symbol_id)
        if not pkg_name:
            continue

        fp = data.get("file_path", "")
        if not fp or not any(fp.endswith(ext) for ext in _TS_FILE_EXTENSIONS):
            continue

        pkg_files[pkg_name].add(fp)

        # Track the top-level directory (e.g., "historepo-vscode" from
        # "historepo-vscode/src/mcp/protocol.ts")
        parts = fp.split("/")
        if len(parts) > 1:
            pkg_project_dirs[pkg_name].add(parts[0])

    if not pkg_files:
        return packages, file_to_package

    # Phase 2: For each package_name, determine project_dir and create packages
    for pkg_name, files in pkg_files.items():
        # Determine the project directory (most common top-level dir)
        project_dirs = pkg_project_dirs.get(pkg_name, set())
        if len(project_dirs) == 1:
            project_dir = next(iter(project_dirs))
        elif project_dirs:
            # Pick the dir with the most files
            dir_counts = defaultdict(int)
            for fp in files:
                top = fp.split("/")[0]
                dir_counts[top] += 1
            project_dir = max(dir_counts, key=dir_counts.get)
        else:
            project_dir = "."

        # Create root package
        domain = classify_domain(project_dir + "/")
        packages[pkg_name] = PackageInfo(
            package_id=pkg_name,
            package_path=project_dir,
            language="typescript",
            domain=domain,
            parent_package_id=None,
        )

        # Phase 3: Detect sub-packages from directory structure
        # Group files by the first directory under src/lib/app
        sub_dirs: Dict[str, Set[str]] = defaultdict(set)  # sub_dir_name -> files

        for fp in files:
            parts = fp.split("/")
            # Look for src/lib/app directory in the path
            src_idx = None
            for j, part in enumerate(parts):
                if part in _TS_SRC_CANDIDATES:
                    src_idx = j
                    break

            if src_idx is not None and src_idx + 1 < len(parts) - 1:
                # There's a sub-directory after src/ and before the file
                sub_dir = parts[src_idx + 1]
                if sub_dir not in _TS_SKIP_DIRS and not sub_dir.startswith("."):
                    sub_dirs[sub_dir].add(fp)

        # Create sub-packages for directories with TS files
        for sub_dir, sub_files in sorted(sub_dirs.items()):
            sub_pkg_id = f"{pkg_name}/{sub_dir}"

            # Build sub_path: project_dir/src_dir/sub_dir
            # Find the src_dir used by these files
            src_dir_name = "src"  # default
            for fp in sub_files:
                parts = fp.split("/")
                for part in parts:
                    if part in _TS_SRC_CANDIDATES:
                        src_dir_name = part
                        break
                break

            sub_path = (
                f"{project_dir}/{src_dir_name}/{sub_dir}"
                if project_dir != "."
                else f"{src_dir_name}/{sub_dir}"
            )
            sub_domain = classify_domain(f"{sub_dir}/")
            packages[sub_pkg_id] = PackageInfo(
                package_id=sub_pkg_id,
                package_path=sub_path,
                language="typescript",
                domain=sub_domain,
                parent_package_id=pkg_name,
            )

    # Phase 4: Build file-to-package mapping
    # Sort packages by path depth (deepest first) so sub-packages match first
    sorted_pkgs = sorted(
        packages.values(),
        key=lambda p: p.package_path.count("/"),
        reverse=True,
    )
    for pkg_name, files in pkg_files.items():
        for fp in files:
            for pkg in sorted_pkgs:
                pkg_prefix = pkg.package_path
                if pkg_prefix == ".":
                    file_to_package[fp] = pkg.package_id
                    break
                if fp.startswith(pkg_prefix + "/"):
                    file_to_package[fp] = pkg.package_id
                    break

    logger.info(
        f"[PackageDiscovery] TS Pattern B: {len(packages)} packages, "
        f"{len(file_to_package)} files mapped from symbol IDs"
    )

    return packages, file_to_package


def discover_typescript_packages(
    file_paths: Set[str],
    source_root: str
) -> Dict[str, PackageInfo]:
    """
    Discover TypeScript packages by finding package.json files (filesystem).

    This is the legacy filesystem-based approach. For the temporal pipeline
    where worktrees are cleaned up, use derive_typescript_packages_from_symbols()
    instead (Pattern B).

    Args:
        file_paths: Set of repo-relative file paths from graph nodes
        source_root: Absolute path to the repository root

    Returns:
        Dict of package_id -> PackageInfo
    """
    packages: Dict[str, PackageInfo] = {}

    # Collect unique directory paths from TS/JS files
    dir_paths: Set[str] = set()
    for fp in file_paths:
        if any(fp.endswith(ext) for ext in _TS_FILE_EXTENSIONS):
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

    # Create package entries + discover directory-level sub-packages
    for dir_path, pkg_name in pkg_json_dirs:
        domain = classify_domain(dir_path + '/')
        packages[pkg_name] = PackageInfo(
            package_id=pkg_name,
            package_path=dir_path,
            language="typescript",
            domain=domain,
            parent_package_id=None,
        )

        # Discover directory-level sub-packages under each project's src/
        # (e.g., historepo-vscode/src/mcp/ -> "portcullis-vscode/mcp")
        for src_name in _TS_SRC_CANDIDATES:
            abs_src = os.path.join(source_root, dir_path, src_name)
            if not os.path.isdir(abs_src):
                continue
            for entry in sorted(os.listdir(abs_src)):
                entry_abs = os.path.join(abs_src, entry)
                if not os.path.isdir(entry_abs):
                    continue
                if entry in _TS_SKIP_DIRS:
                    continue
                # Check if directory has any TS/JS files (directly or nested)
                has_ts = False
                for _, _, fnames in os.walk(entry_abs):
                    if any(fn.endswith(ext) for fn in fnames for ext in _TS_FILE_EXTENSIONS):
                        has_ts = True
                        break
                if not has_ts:
                    continue

                sub_pkg_id = f'{pkg_name}/{entry}'
                sub_path = f'{dir_path}/{src_name}/{entry}' if dir_path != '.' else f'{src_name}/{entry}'
                sub_domain = classify_domain(f'{entry}/')
                packages[sub_pkg_id] = PackageInfo(
                    package_id=sub_pkg_id,
                    package_path=sub_path,
                    language="typescript",
                    domain=sub_domain,
                    parent_package_id=pkg_name,
                )
            break  # Only use the first matching src candidate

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
        # Sort packages by path depth (deepest first) so sub-packages match before parents
        sorted_pkgs = sorted(
            packages.values(),
            key=lambda p: p.package_path.count('/'),
            reverse=True
        )
        ts_extensions = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')
        for fp in file_paths:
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

    # Edge types that indicate explicit, intentional cross-project dependencies.
    # Inferred edges (call, type_reference, etc.) across project boundaries
    # are almost always namespace collisions from SCIP symbol merging.
    _CROSS_PROJECT_ALLOWED_TYPES = {"import"}

    cross_project_filtered = 0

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

            # Project boundary enforcement: if source and target symbols
            # belong to different sub-projects, only allow explicit imports.
            # This eliminates phantom edges caused by SCIP namespace collisions
            # (e.g., portcullis-vscode/mcp → portcullis/components).
            source_project = source_data.get("project_root", "")
            target_project = target_data.get("project_root", "")
            if (source_project and target_project
                    and source_project != target_project
                    and dep_type not in _CROSS_PROJECT_ALLOWED_TYPES):
                cross_project_filtered += 1
                continue

            cross_edges[(source_pkg, target_pkg)][dep_type] += 1

    if cross_project_filtered:
        logger.info(
            f"[PackageDiscovery] Filtered {cross_project_filtered} "
            f"inferred cross-project edges (kept explicit imports only)"
        )

    # ── Fix 2: Test Direction Rule ──────────────────────────────────────
    # Tests ALWAYS depend on code, never the reverse. If we accumulated
    # edges from code → tests, re-key them as tests → code.
    _TEST_MARKERS = ("test", "tests", "testing", "spec", "__tests__")

    normalized_edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    test_reversals = 0
    for (src_pkg, tgt_pkg), type_counts in cross_edges.items():
        src_is_test = any(m in src_pkg.lower() for m in _TEST_MARKERS)
        tgt_is_test = any(m in tgt_pkg.lower() for m in _TEST_MARKERS)
        if not src_is_test and tgt_is_test:
            # Claimed code → tests. Reverse to tests → code.
            for dep_type, count in type_counts.items():
                normalized_edges[(tgt_pkg, src_pkg)][dep_type] += count
            test_reversals += 1
        else:
            for dep_type, count in type_counts.items():
                normalized_edges[(src_pkg, tgt_pkg)][dep_type] += count

    if test_reversals:
        logger.info(
            f"[PackageDiscovery] Reversed {test_reversals} code→test edges "
            f"to test→code direction"
        )

    # Convert to typed edge metadata with derived fields
    result: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key, type_counts in normalized_edges.items():
        total = sum(type_counts.values())
        result[key] = {
            "edge_types_aggregated": dict(type_counts),
            "cross_boundary_edge_count": total,
            "coupling_strength": min(1.0, total / COUPLING_NORMALIZER),
            "has_inheritance": "inheritance" in type_counts,
        }

    return result


# ==================== Cross-Project Boundary Detection ====================

# File extension -> tree-sitter parser key for string literal extraction
_EXT_TO_PARSER_KEY: Dict[str, str] = {
    '.py': 'python',
    '.js': 'ts', '.mjs': 'ts', '.cjs': 'ts',
    '.ts': 'ts', '.tsx': 'tsx',
}


def _node_text(code_bytes: bytes, node) -> str:
    """Extract text from a tree-sitter node using byte offsets."""
    return code_bytes[node.start_byte:node.end_byte].decode('utf-8', errors='replace')


def extract_string_literals(
    code: str,
    parser_key: str,
) -> Set[str]:
    """
    Parse code with tree-sitter and return all string literal values.

    Used to find '../sibling-project' references in build scripts without
    regex. Only parses languages that have a tree-sitter grammar loaded
    (Python, JS/TS); returns empty set for unsupported languages.

    Args:
        code: Source code content
        parser_key: Tree-sitter parser key ('python', 'ts', 'tsx')

    Returns:
        Set of unquoted string literal values
    """
    parser = _get_import_parser(parser_key)
    if not parser:
        return set()

    code_bytes = code.encode('utf-8')
    try:
        tree = parser.parse(code_bytes)
    except Exception:
        return set()

    # Node types that represent string literals by language
    _STRING_TYPES = {
        'python': {'string'},
        'ts': {'string', 'template_string'},
        'tsx': {'string', 'template_string'},
    }
    target_types = _STRING_TYPES.get(parser_key, set())
    strings: Set[str] = set()

    def _walk(node):
        if node.type in target_types:
            text = _node_text(code_bytes, node)
            if len(text) >= 2 and text[0] in ("'", '"', '`'):
                strings.add(text.strip("'\"`"))
        # For JS/TS template literals, also extract string_fragment children
        elif node.type == 'string_fragment':
            strings.add(_node_text(code_bytes, node))
        for child in node.children:
            _walk(child)

    _walk(tree.root_node)
    return strings


def extract_path_construct_targets(
    code: str,
    parser_key: str,
    candidate_names: FrozenSet[str],
) -> Set[str]:
    """
    Find sibling-project references in path construction calls.

    Detects patterns like:
      path.join(__dirname, '..', '..', 'historepo_ai')
      path.resolve(base, '..', 'sibling_project')
      os.path.join(base, '..', 'sibling_project')

    Walks the AST for call expressions whose function is path.join,
    path.resolve, or os.path.join, extracts the string arguments,
    and checks if any argument after a '..' matches a candidate
    sibling project name.

    Args:
        code: Source code content
        parser_key: Tree-sitter parser key ('python', 'ts', 'tsx')
        candidate_names: Frozenset of sibling project directory names

    Returns:
        Set of matched sibling project directory names
    """
    parser = _get_import_parser(parser_key)
    if not parser:
        return set()

    code_bytes = code.encode('utf-8')
    try:
        tree = parser.parse(code_bytes)
    except Exception:
        return set()

    targets: Set[str] = set()

    # Functions that construct file paths
    _PATH_FNS = {
        'path.join', 'path.resolve',       # JS/TS
        'os.path.join', 'os.path.abspath',  # Python
    }

    def _get_call_fn_name(node) -> str:
        """Extract the dotted function name from a call expression."""
        fn = node.children[0] if node.children else None
        if not fn:
            return ''
        if fn.type == 'member_expression' or fn.type == 'attribute':
            return _node_text(code_bytes, fn)
        if fn.type == 'identifier':
            return _node_text(code_bytes, fn)
        return ''

    def _extract_string_args(node) -> List[str]:
        """Extract string literal values from call arguments."""
        args = []
        for child in node.children:
            if child.type == 'arguments' or child.type == 'argument_list':
                for arg in child.children:
                    if arg.type == 'string':
                        text = _node_text(code_bytes, arg)
                        if len(text) >= 2 and text[0] in ("'", '"'):
                            args.append(text.strip("'\""))
        return args

    def _walk(node):
        if node.type == 'call_expression' or node.type == 'call':
            fn_name = _get_call_fn_name(node)
            if fn_name in _PATH_FNS:
                str_args = _extract_string_args(node)
                # Check if '..' appears and a sibling name follows it
                has_dotdot = False
                for arg in str_args:
                    if arg == '..':
                        has_dotdot = True
                    elif has_dotdot and arg in candidate_names:
                        targets.add(arg)
        for child in node.children:
            _walk(child)

    _walk(tree.root_node)
    return targets


def _parse_package_json(path: str) -> Dict[str, Any]:
    """Parse a package.json file using json.load."""
    try:
        with open(path, 'r') as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {}


def _parse_tsconfig_json(path: str) -> Dict[str, Any]:
    """Parse a tsconfig.json file (JSONC with // comments)."""
    try:
        with open(path, 'r') as f:
            raw = f.read()
        # Standard JSONC sanitization: strip single-line comments
        raw = re.sub(r'//.*', '', raw)
        return json.loads(raw)
    except (json.JSONDecodeError, IOError):
        return {}


def _parse_pyproject_toml(path: str) -> Dict[str, Any]:
    """Parse a pyproject.toml file using tomllib (stdlib)."""
    try:
        with open(path, 'rb') as f:
            return tomllib.load(f)
    except (tomllib.TOMLDecodeError, IOError):
        return {}


def _build_project_to_package_map(
    project_names: Set[str],
    packages: Dict[str, Any],
) -> Dict[str, str]:
    """Map project directory names to their top-level package IDs."""
    proj_to_pkg: Dict[str, str] = {}
    for pkg_id, pkg_info in packages.items():
        pkg_path = pkg_info.package_path if hasattr(pkg_info, 'package_path') else ''
        top_dir = pkg_path.split('/')[0] if '/' in pkg_path else pkg_path
        parent = pkg_info.parent_package_id if hasattr(pkg_info, 'parent_package_id') else None
        if top_dir in project_names and parent is None:
            proj_to_pkg.setdefault(top_dir, pkg_id)

    # Fallback for projects without a matching top-level package
    # (e.g., Python projects whose packages are "services", "models", etc.)
    for proj_name in project_names:
        if proj_name not in proj_to_pkg:
            proj_to_pkg[proj_name] = proj_name

    return proj_to_pkg


def _build_manifest_name_index(
    repo_root: str,
    project_names: Set[str],
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    Build exact manifest-name -> project-directory mappings.

    Reads package.json 'name' fields (via json.load) and pyproject.toml
    'name' fields (via tomllib) to create an index of published package
    names to project directories.

    Returns:
        (npm_name_to_project, pypi_name_to_project) dicts
    """
    npm_names: Dict[str, str] = {}
    pypi_names: Dict[str, str] = {}

    for proj in project_names:
        # npm name from package.json
        pkg_json_path = os.path.join(repo_root, proj, 'package.json')
        if os.path.isfile(pkg_json_path):
            data = _parse_package_json(pkg_json_path)
            name = data.get('name', '')
            if name:
                npm_names[name] = proj

        # PyPI name from pyproject.toml
        pyproject_path = os.path.join(repo_root, proj, 'pyproject.toml')
        if os.path.isfile(pyproject_path):
            data = _parse_pyproject_toml(pyproject_path)
            name = data.get('project', {}).get('name', '')
            if not name:
                # Poetry uses [tool.poetry].name
                name = data.get('tool', {}).get('poetry', {}).get('name', '')
            if name:
                pypi_names[name] = proj

    return npm_names, pypi_names


def detect_cross_project_boundaries(
    repo_root: str,
    file_entries: List[Tuple[str, str, str]],
    project_names: Set[str],
    packages: Dict[str, Any],
) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """
    Deterministic detection of cross-project dependencies.

    Uses only structured, parseable signals -- no fuzzy name matching
    or name variant generation.

    Detection strategies:
      1. Manifest dependency declarations: package.json dependencies that
         use workspace:/file:/link: protocols or whose key exactly matches
         a sibling project's published package name.
      2. TypeScript project references: tsconfig.json 'references' array
         entries that resolve to a sibling project directory.
      3. Resolved relative paths: string literals containing '../' that,
         when resolved relative to the source file, land inside a sibling
         project directory. Also detects path.resolve/join calls with
         '..' and a sibling directory name as separate arguments.

    Args:
        repo_root: Absolute path to the repository root
        file_entries: List of (rel_path, language, project_name) tuples
        project_names: Set of all discovered project directory names
        packages: Dict of package_id -> PackageInfo

    Returns:
        Dict of (source_pkg_id, target_pkg_id) -> edge metadata
    """
    proj_to_pkg = _build_project_to_package_map(project_names, packages)
    npm_names, pypi_names = _build_manifest_name_index(repo_root, project_names)

    edges: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))

    # --- Strategy 1: Manifest dependency declarations ---
    for proj in project_names:
        # Check package.json dependencies
        pkg_json_path = os.path.join(repo_root, proj, 'package.json')
        if os.path.isfile(pkg_json_path):
            data = _parse_package_json(pkg_json_path)

            for dep_section in ('dependencies', 'devDependencies', 'peerDependencies'):
                deps = data.get(dep_section, {})
                if not isinstance(deps, dict):
                    continue
                for dep_name, dep_value in deps.items():
                    target_proj = None

                    # Check workspace:/file:/link: protocols
                    if isinstance(dep_value, str):
                        for protocol in ('workspace:', 'file:', 'link:'):
                            if dep_value.startswith(protocol):
                                path_part = dep_value[len(protocol):]
                                if path_part.startswith('.') or path_part.startswith('/'):
                                    resolved = os.path.normpath(
                                        os.path.join(repo_root, proj, path_part)
                                    )
                                    for other in project_names:
                                        if other == proj:
                                            continue
                                        other_abs = os.path.join(repo_root, other)
                                        if resolved == other_abs or resolved.startswith(other_abs + '/'):
                                            target_proj = other
                                            break
                                break

                    # Check exact npm name match against sibling projects
                    if not target_proj and dep_name in npm_names:
                        other = npm_names[dep_name]
                        if other != proj:
                            target_proj = other

                    if target_proj:
                        src_pkg = proj_to_pkg.get(proj)
                        tgt_pkg = proj_to_pkg.get(target_proj)
                        if src_pkg and tgt_pkg:
                            edges[(src_pkg, tgt_pkg)]['manifest_dependency'] += 1

        # Check pyproject.toml for local path dependencies (via tomllib)
        pyproject_path = os.path.join(repo_root, proj, 'pyproject.toml')
        if os.path.isfile(pyproject_path):
            toml_data = _parse_pyproject_toml(pyproject_path)
            # Walk all dependency tables looking for {path = "../sibling"}
            dep_tables = []
            # PEP 621: [project.dependencies] is a list of strings (no path deps)
            # PEP 621: [project.optional-dependencies] likewise
            # Poetry: [tool.poetry.dependencies] has {path = "..."} entries
            poetry_deps = toml_data.get('tool', {}).get('poetry', {}).get('dependencies', {})
            if isinstance(poetry_deps, dict):
                dep_tables.append(poetry_deps)
            poetry_dev = toml_data.get('tool', {}).get('poetry', {}).get('dev-dependencies', {})
            if isinstance(poetry_dev, dict):
                dep_tables.append(poetry_dev)

            for dep_table in dep_tables:
                for dep_name, dep_spec in dep_table.items():
                    if isinstance(dep_spec, dict) and 'path' in dep_spec:
                        path_val = dep_spec['path']
                        resolved = os.path.normpath(
                            os.path.join(repo_root, proj, path_val)
                        )
                        for other in project_names:
                            if other == proj:
                                continue
                            other_abs = os.path.join(repo_root, other)
                            if resolved == other_abs or resolved.startswith(other_abs + '/'):
                                src_pkg = proj_to_pkg.get(proj)
                                tgt_pkg = proj_to_pkg.get(other)
                                if src_pkg and tgt_pkg:
                                    edges[(src_pkg, tgt_pkg)]['manifest_dependency'] += 1
                                break

    # --- Strategy 2: TypeScript project references ---
    for proj in project_names:
        tsconfig_path = os.path.join(repo_root, proj, 'tsconfig.json')
        if not os.path.isfile(tsconfig_path):
            continue
        data = _parse_tsconfig_json(tsconfig_path)
        if not data:
            continue

        for ref in data.get('references', []):
            ref_path = ref.get('path', '') if isinstance(ref, dict) else ''
            if not ref_path:
                continue
            resolved = os.path.normpath(os.path.join(repo_root, proj, ref_path))
            for other in project_names:
                if other == proj:
                    continue
                other_abs = os.path.join(repo_root, other)
                if resolved == other_abs or resolved.startswith(other_abs + '/'):
                    src_pkg = proj_to_pkg.get(proj)
                    tgt_pkg = proj_to_pkg.get(other)
                    if src_pkg and tgt_pkg:
                        edges[(src_pkg, tgt_pkg)]['project_reference'] += 1
                    break

    # --- Strategy 3: Resolved relative path references (tree-sitter) ---
    # Two sub-strategies:
    #   3a. Single string literals containing '../' that resolve to siblings
    #   3b. path.join/resolve calls with '..' and sibling name as separate args
    _scan_skip = frozenset((
        'node_modules', 'dist', '.git', '__pycache__', '.venv',
        'venv', 'build', 'out', '.next',
    ))

    scan_files: List[Tuple[str, str]] = []  # (abs_path, project_name)

    # Include source entries
    for rel_path, language, source_project in file_entries:
        scan_files.append((os.path.join(repo_root, rel_path), source_project))

    # Also include build/config files from each project's root and scripts/
    for proj in project_names:
        proj_abs = os.path.join(repo_root, proj)
        if os.path.isdir(proj_abs):
            for fn in os.listdir(proj_abs):
                fp = os.path.join(proj_abs, fn)
                if os.path.isfile(fp) and os.path.splitext(fn)[1] in _EXT_TO_PARSER_KEY:
                    scan_files.append((fp, proj))
            scripts_dir = os.path.join(proj_abs, 'scripts')
            if os.path.isdir(scripts_dir):
                for root, dirs, fnames in os.walk(scripts_dir):
                    dirs[:] = [d for d in dirs if d not in _scan_skip]
                    for fn in fnames:
                        if os.path.splitext(fn)[1] in _EXT_TO_PARSER_KEY:
                            scan_files.append((os.path.join(root, fn), proj))

    # Build a frozen set of other project names for path construct detection
    candidate_names = frozenset(project_names)

    for abs_path, source_project in scan_files:
        ext = os.path.splitext(abs_path)[1]
        parser_key = _EXT_TO_PARSER_KEY.get(ext)
        if not parser_key:
            continue

        try:
            with open(abs_path, 'r', errors='ignore') as f:
                content = f.read()
        except (IOError, OSError):
            continue

        file_dir = os.path.dirname(abs_path)
        targets_found: Set[str] = set()

        # 3a. Single string literals containing '../' that resolve to siblings
        strings = extract_string_literals(content, parser_key)
        for s in strings:
            if '../' not in s:
                continue
            resolved = os.path.normpath(os.path.join(file_dir, s))
            for target_proj in project_names:
                if target_proj == source_project:
                    continue
                target_abs = os.path.join(repo_root, target_proj)
                if resolved == target_abs or resolved.startswith(target_abs + '/'):
                    targets_found.add(target_proj)
                    break

        # 3b. path.join/resolve(base, '..', 'sibling_project') calls
        path_targets = extract_path_construct_targets(
            content, parser_key, candidate_names,
        )
        for t in path_targets:
            if t != source_project:
                targets_found.add(t)

        # Record edges for all detected targets
        for target_proj in targets_found:
            src_pkg = proj_to_pkg.get(source_project)
            tgt_pkg = proj_to_pkg.get(target_proj)
            if src_pkg and tgt_pkg:
                edges[(src_pkg, tgt_pkg)]['path_reference'] += 1

    # Convert to edge metadata
    result: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for key, type_counts in edges.items():
        total = sum(type_counts.values())
        result[key] = {
            "edge_types_aggregated": dict(type_counts),
            "cross_boundary_edge_count": total,
            "coupling_strength": min(1.0, total / COUPLING_NORMALIZER),
            "has_inheritance": False,
        }

    return result


# ==================== Tree-Sitter Import Extraction ====================

# Lazy-initialized tree-sitter parsers keyed by language variant
_TS_IMPORT_PARSERS: Dict[str, Any] = {}


def _get_import_parser(parser_key: str):
    """Get a cached tree-sitter parser for import extraction.

    Uses the same version-detection pattern as TreeSitterExtractor.
    """
    if parser_key in _TS_IMPORT_PARSERS:
        return _TS_IMPORT_PARSERS[parser_key]

    try:
        from tree_sitter import Language, Parser

        if parser_key == 'python':
            import tree_sitter_python
            lang_obj = Language(tree_sitter_python.language())
        elif parser_key == 'ts':
            import tree_sitter_typescript
            lang_obj = Language(tree_sitter_typescript.language_typescript())
        elif parser_key == 'tsx':
            import tree_sitter_typescript
            lang_obj = Language(tree_sitter_typescript.language_tsx())
        else:
            _TS_IMPORT_PARSERS[parser_key] = None
            return None

        # Handle tree-sitter API version differences (same as TreeSitterExtractor)
        try:
            parser = Parser(lang_obj)
        except TypeError:
            parser = Parser()
            if hasattr(parser, 'set_language'):
                parser.set_language(lang_obj)
            else:
                parser.language = lang_obj

        _TS_IMPORT_PARSERS[parser_key] = parser
        return parser
    except ImportError:
        _TS_IMPORT_PARSERS[parser_key] = None
        return None


def _extract_python_imports(node, code_bytes: bytes, out: List[str]):
    """Extract module paths from Python import AST nodes.

    Walks the AST and appends the source module path for each import:
      import X.Y.Z         → 'X.Y.Z'
      from X.Y import Z    → 'X.Y'
      import X as alias    → 'X'
      from .foo import bar  → '.foo'  (relative, usually intra-package)
    """
    if node.type == 'import_statement':
        for child in node.children:
            if child.type == 'dotted_name':
                out.append(_node_text(code_bytes, child))
            elif child.type == 'aliased_import':
                for sub in child.children:
                    if sub.type == 'dotted_name':
                        out.append(_node_text(code_bytes, sub))
                        break

    elif node.type == 'import_from_statement':
        for child in node.children:
            if child.type == 'dotted_name':
                out.append(_node_text(code_bytes, child))
                break
            elif child.type == 'relative_import':
                dots = ''
                dotted = None
                for sub in child.children:
                    if sub.type == 'import_prefix':
                        dots = _node_text(code_bytes, sub)
                    elif sub.type == 'dotted_name':
                        dotted = _node_text(code_bytes, sub)
                if dotted:
                    out.append(dots + dotted)
                break

    for child in node.children:
        _extract_python_imports(child, code_bytes, out)


def _extract_typescript_imports(node, code_bytes: bytes, out: List[str]):
    """Extract source paths from TypeScript/JavaScript import AST nodes.

    Walks the AST and appends the source module path for each import:
      import { X } from '../utils/logger'  → '../utils/logger'
      export { Y } from './config'         → './config'   (re-export)
      require('../utils/logger')           → '../utils/logger'
      export * from './module'             → './module'
    """
    if node.type in ('import_statement', 'export_statement'):
        for child in node.children:
            if child.type == 'string':
                text = _node_text(code_bytes, child)
                source = text.strip("'\"")
                if source:
                    out.append(source)
                break

    elif node.type == 'call_expression':
        # Handle require() calls
        fn_node = node.children[0] if node.children else None
        if fn_node and fn_node.type == 'identifier' and \
                _node_text(code_bytes, fn_node) == 'require':
            for child in node.children:
                if child.type == 'arguments':
                    for arg in child.children:
                        if arg.type == 'string':
                            text = _node_text(code_bytes, arg)
                            source = text.strip("'\"")
                            if source:
                                out.append(source)
                            break
                    break

    for child in node.children:
        _extract_typescript_imports(child, code_bytes, out)


def extract_import_module_paths(
    code: str,
    language: str,
    file_path: str = '',
) -> List[str]:
    """
    Extract imported module paths from source code using tree-sitter AST parsing.

    Returns the source module path for each import statement:
      Python:     'from models.edge_types import X' → 'models.edge_types'
                  'import os.path' → 'os.path'
      TypeScript: 'import { X } from "../utils/logger"' → '../utils/logger'
                  'export { Y } from "./config"' → './config'

    Uses tree-sitter for accuracy -- handles multi-line imports, imports
    inside try/except blocks, re-exports, conditional requires, etc.

    Falls back to empty list if tree-sitter is unavailable.

    Args:
        code: Source code content
        language: 'python' or 'typescript'
        file_path: File path (used to select tsx vs ts grammar)

    Returns:
        List of module path strings (one per import statement)
    """
    if language == 'typescript' and file_path.endswith('.tsx'):
        parser_key = 'tsx'
    elif language == 'typescript':
        parser_key = 'ts'
    else:
        parser_key = language

    parser = _get_import_parser(parser_key)
    if not parser:
        return []

    code_bytes = code.encode('utf-8')
    try:
        tree = parser.parse(code_bytes)
    except Exception:
        return []

    module_paths: List[str] = []

    if language == 'python':
        _extract_python_imports(tree.root_node, code_bytes, module_paths)
    else:
        _extract_typescript_imports(tree.root_node, code_bytes, module_paths)

    return module_paths


# ==================== Auto-Discovery from Repo Root ====================

# Directories to skip during repo-root scanning
_SKIP_DIRS = frozenset({
    '.git', 'node_modules', 'dist', '__pycache__', '.venv', 'venv',
    '.tox', '.mypy_cache', '.pytest_cache', '.next', 'build', 'out',
    '.eggs', '*.egg-info',
})

# Known source directories within a project
_SRC_DIR_NAMES = ('src', 'lib', 'app')

# Python file extensions
_PY_EXTENSIONS = ('.py',)

# TypeScript/JavaScript file extensions
_TS_EXTENSIONS = ('.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs')


def discover_repo_source_files(
    repo_root: str,
) -> Tuple[List[Tuple[str, str, str]], int]:
    """
    Auto-discover all source files in a repository by scanning from the root.

    Finds projects by looking for language markers:
      - Python: directories containing __init__.py or .py files under src/
      - TypeScript: directories containing package.json with a 'name' field

    Returns file entries as (repo_relative_path, language, project_name)
    and a total file count.

    Args:
        repo_root: Absolute path to the repository root

    Returns:
        Tuple of (file_entries, total_count)
    """
    files: List[Tuple[str, str, str]] = []  # (rel_path, language, project)

    for entry in sorted(os.listdir(repo_root)):
        entry_abs = os.path.join(repo_root, entry)
        if not os.path.isdir(entry_abs):
            continue
        if entry in _SKIP_DIRS or entry.startswith('.'):
            continue

        # Determine project type by checking for language markers
        has_package_json = os.path.isfile(os.path.join(entry_abs, 'package.json'))
        has_py_src = any(
            os.path.isdir(os.path.join(entry_abs, sd))
            for sd in _SRC_DIR_NAMES
        ) or os.path.isfile(os.path.join(entry_abs, 'setup.py')) or \
            os.path.isfile(os.path.join(entry_abs, 'pyproject.toml'))

        # Find the source directory
        src_dir = None
        for sd in _SRC_DIR_NAMES:
            candidate = os.path.join(entry_abs, sd)
            if os.path.isdir(candidate):
                src_dir = candidate
                break

        if not src_dir:
            # Some projects put source at root level
            src_dir = entry_abs

        # Determine language
        if has_package_json and not has_py_src:
            language = 'typescript'
        elif has_py_src and not has_package_json:
            language = 'python'
        else:
            # Mixed or ambiguous: detect from file extensions
            py_count = 0
            ts_count = 0
            for root, dirs, fnames in os.walk(src_dir):
                dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
                for fn in fnames:
                    if any(fn.endswith(ext) for ext in _PY_EXTENSIONS):
                        py_count += 1
                    elif any(fn.endswith(ext) for ext in _TS_EXTENSIONS):
                        ts_count += 1
            language = 'python' if py_count >= ts_count else 'typescript'

        extensions = _PY_EXTENSIONS if language == 'python' else _TS_EXTENSIONS

        # Walk source directory and collect files
        for root, dirs, fnames in os.walk(src_dir):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            for fn in fnames:
                if any(fn.endswith(ext) for ext in extensions):
                    abs_path = os.path.join(root, fn)
                    rel_path = os.path.relpath(abs_path, repo_root)
                    files.append((rel_path, language, entry))

    return files, len(files)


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
        # Pattern B (primary): derive packages from SCIP symbol IDs in the graph.
        # This works without filesystem access — critical for the temporal
        # pipeline where worktrees are cleaned up after indexing.
        ts_packages, ts_mapping = derive_typescript_packages_from_symbols(graph)

        if not ts_packages:
            # Fallback: filesystem-based detection (only works at HEAD)
            ts_packages = discover_typescript_packages(file_paths, source_root)
            ts_mapping = build_file_to_package_map(file_paths, ts_packages, "typescript")
            logger.info(f"[PackageDiscovery] TypeScript (filesystem fallback): "
                         f"{len(ts_packages)} packages, {len(ts_mapping)} files mapped")
        else:
            logger.info(f"[PackageDiscovery] TypeScript (Pattern B): "
                         f"{len(ts_packages)} packages, {len(ts_mapping)} files mapped")

        all_packages.update(ts_packages)
        file_to_package.update(ts_mapping)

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
