"""
Import Visibility Check — Cross-File Edge Filter

Architectural rule: do not create any cross-file edge (call, instantiation,
attribute_access, type_reference, parameter_type, return_type, reference,
assignment) unless SCIP confirms a cross-file symbol reference between the
source file and the target file.

This eliminates false positive edges from common symbol names (get, set,
path, items, etc.) that collide across files without a verified reference.

Design principle: silence is better than stupidity. A false positive
("this breaks architecture" when it doesn't) destroys user trust.
A false negative (silence on a real issue) means the tool didn't catch
everything yet.
"""
from __future__ import annotations

import logging
import os
import pathlib
from collections import defaultdict
from typing import TYPE_CHECKING, Dict, List, Optional, Set, Tuple

if TYPE_CHECKING:
    from portcullis_engine.tree_sitter_parser import ImportNode

logger = logging.getLogger(__name__)

# Edge types that the visibility check applies to (everything except import)
FILTERED_EDGE_TYPES = frozenset({
    "call", "instantiation", "inheritance", "type_reference",
    "parameter_type", "return_type", "attribute_access",
    "reference", "assignment", "argument", "implementation",
})

# Automatic warning thresholds: if drop rate exceeds these, emit a warning
EDGE_TYPE_WARNING_THRESHOLDS = {
    "inheritance": 0.05,
    "parameter_type": 0.15,
    "return_type": 0.15,
    "type_reference": 0.20,
}


def build_file_to_package_map(
    file_paths: Set[str],
    repo_root: str,
) -> Dict[str, Optional[str]]:
    """
    Build a mapping from each file path to its containing package's
    entry point (__init__.py for Python, index.ts/tsx/js for TypeScript).
    """
    result: Dict[str, Optional[str]] = {}

    for fp in file_paths:
        abs_path = pathlib.Path(repo_root, fp).resolve()
        parent_dir = abs_path.parent

        # Python: check for __init__.py in the immediate parent directory
        init_py = parent_dir / "__init__.py"
        if init_py.exists():
            try:
                rel_init = os.path.relpath(str(init_py.resolve()), repo_root)
                result[fp] = rel_init
                continue
            except ValueError:
                pass

        # TypeScript: check in priority order index.ts > index.tsx > index.js
        found_ts = False
        for ts_name in ("index.ts", "index.tsx", "index.js"):
            index_file = parent_dir / ts_name
            if index_file.exists():
                try:
                    rel_index = os.path.relpath(
                        str(index_file.resolve()), repo_root
                    )
                    result[fp] = rel_index
                    found_ts = True
                    break
                except ValueError:
                    pass

        if not found_ts:
            result[fp] = None

    return result


# ---------------------------------------------------------------------------
# AST-derived import path pairs (for barrel re-export detection)
# ---------------------------------------------------------------------------


def _file_language(file_path: str) -> str:
    """Infer language identifier from file extension."""
    if file_path.endswith(".py"):
        return "python"
    for ext in (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs"):
        if file_path.endswith(ext):
            return "typescript"
    return "unknown"


def _path_to_module(file_path: str) -> str:
    """Convert a file path to a dotted module path.

    ``proj/src/services/scip/__init__.py`` → ``proj.src.services.scip``
    ``proj/src/utils.py``                  → ``proj.src.utils``
    ``src/utils/logger.ts``                → ``src.utils.logger``
    ``src/components/index.tsx``            → ``src.components``
    """
    mod = file_path.replace("/", ".")
    # Python
    if mod.endswith(".py"):
        mod = mod[:-3]
    if mod.endswith(".__init__"):
        mod = mod[: -len(".__init__")]
    # TypeScript / JavaScript
    for ext in (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs"):
        if mod.endswith(ext):
            mod = mod[: -len(ext)]
            break
    if mod.endswith(".index"):
        mod = mod[: -len(".index")]
    return mod


def _resolve_relative_import(
    source_file: str,
    module: str,
    all_file_paths: Set[str],
) -> Optional[str]:
    """Resolve a relative import (leading dots) to a file path.

    For ``from ..utils import X`` in ``pkg/sub/mod.py``:
    - 2 dots → go up 1 directory from source dir → ``pkg/``
    - Append remainder ``utils`` → ``pkg/utils``
    - Check ``pkg/utils/__init__.py`` then ``pkg/utils.py``
    """
    dots = 0
    for ch in module:
        if ch == ".":
            dots += 1
        else:
            break
    if dots == 0:
        return None

    remainder = module[dots:]  # e.g. "utils" or "" (for `from . import X`)

    # Navigate up from the source file's directory
    parts = source_file.replace("\\", "/").split("/")
    # Remove filename to get directory parts
    dir_parts = parts[:-1]

    # Go up (dots - 1) directories — one dot means current package
    levels_up = dots - 1
    if levels_up > len(dir_parts):
        return None  # Can't go above root — skip
    if levels_up > 0:
        dir_parts = dir_parts[:-levels_up]

    # Build candidate base path
    if remainder:
        candidate_base = "/".join(dir_parts + remainder.split("."))
    else:
        candidate_base = "/".join(dir_parts)

    # Check __init__.py first (package), then .py (module)
    init_candidate = candidate_base + "/__init__.py"
    if init_candidate in all_file_paths:
        return init_candidate

    py_candidate = candidate_base + ".py"
    if py_candidate in all_file_paths:
        return py_candidate

    return None


def _resolve_ts_relative_import(
    source_file: str,
    module: str,
    all_file_paths: Set[str],
) -> Optional[str]:
    """Resolve a TypeScript relative import to a file path.

    For ``import { X } from './utils/helpers'`` in ``src/services/api.ts``:
    - Strip leading ``./`` or ``../``
    - Try extensions: ``.ts``, ``.tsx``, ``.js``, ``.jsx``
    - Try index files: ``{path}/index.ts``, ``{path}/index.tsx``, etc.

    Returns the resolved file path or None if not found.
    """
    if not module.startswith("."):
        return None

    # Normalize: convert ./foo or ../bar to filesystem-relative path
    source_dir = source_file.replace("\\", "/").rsplit("/", 1)[0] if "/" in source_file else ""
    parts = module.split("/")

    # Navigate relative path
    dir_parts = source_dir.split("/") if source_dir else []
    for part in parts:
        if part == ".":
            continue
        elif part == "..":
            if dir_parts:
                dir_parts.pop()
        else:
            dir_parts.append(part)

    candidate_base = "/".join(dir_parts)

    # Try direct file with extensions
    for ext in (".ts", ".tsx", ".js", ".jsx"):
        candidate = candidate_base + ext
        if candidate in all_file_paths:
            return candidate

    # Try index files (barrel imports)
    for ext in (".ts", ".tsx", ".js"):
        candidate = candidate_base + "/index" + ext
        if candidate in all_file_paths:
            return candidate

    return None


def _pick_best_candidate(
    source_file: str,
    candidates: List[str],
) -> Optional[str]:
    """Pick the candidate sharing the longest common path prefix with source."""
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    source_parts = source_file.split("/")
    best = candidates[0]
    best_len = 0
    for cand in candidates:
        cand_parts = cand.split("/")
        common = 0
        for s, c in zip(source_parts, cand_parts):
            if s == c:
                common += 1
            else:
                break
        if common > best_len:
            best_len = common
            best = cand
    return best


def build_import_path_pairs(
    import_nodes: List[ImportNode],
    all_file_paths: Set[str],
) -> Set[Tuple[str, str]]:
    """Build ``{(source_file, resolved_module_file)}`` from AST import statements.

    For ``from services import Foo`` in ``app/handler.py``, this produces
    ``(app/handler.py, services/__init__.py)`` — the literal import path the
    developer wrote, which SCIP cannot provide (SCIP resolves through barrel
    files to definitions).

    Uses a suffix index per top-level directory to match import module paths
    against known file paths without needing to detect Python source roots.
    """
    # Build suffix index: top_level_dir → {module_suffix → [file_paths]}
    suffix_index: Dict[str, Dict[str, List[str]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for fp in all_file_paths:
        parts = fp.split("/")
        top_level = parts[0] if parts else ""
        mod = _path_to_module(fp)
        # Generate all suffixes of the module path
        mod_parts = mod.split(".")
        for i in range(len(mod_parts)):
            suffix = ".".join(mod_parts[i:])
            suffix_index[top_level][suffix].append(fp)

    # Resolve each ImportNode
    pairs: Set[Tuple[str, str]] = set()
    for imp in import_nodes:
        source = imp.file_path
        module = imp.module
        if not module:
            continue

        lang = imp.language

        # Relative imports — leading dots (Python) or ./ ../ (TypeScript)
        if module.startswith("."):
            if lang == "typescript":
                resolved = _resolve_ts_relative_import(source, module, all_file_paths)
            else:
                resolved = _resolve_relative_import(source, module, all_file_paths)
            if resolved and _file_language(resolved) == lang:
                pairs.add((source, resolved))
            continue

        # Absolute imports — lookup in suffix index
        source_parts = source.split("/")
        top_level = source_parts[0] if source_parts else ""
        raw_candidates = suffix_index.get(top_level, {}).get(module, [])

        # Language-scoped: only match files of the same language
        candidates = [c for c in raw_candidates if _file_language(c) == lang]

        if len(candidates) == 1:
            pairs.add((source, candidates[0]))
        elif len(candidates) > 1:
            best = _pick_best_candidate(source, candidates)
            if best:
                pairs.add((source, best))
        # 0 candidates → external/stdlib, skip

    return pairs


def has_import_visibility(
    source_file: str,
    target_file: str,
    scip_cross_file_pairs: Set[Tuple[str, str]],
    file_to_package_map: Dict[str, Optional[str]],
) -> bool:
    """
    Check if source_file has an import relationship to target_file.
    """
    # Intra-file: always valid
    if source_file == target_file:
        return True

    # Direct import check
    if (source_file, target_file) in scip_cross_file_pairs:
        return True

    # Package-level import check
    package_entry = file_to_package_map.get(target_file)
    if package_entry is not None:
        if (source_file, package_entry) in scip_cross_file_pairs:
            return True

    return False


def resolve_import_visible_file(
    source_file: str,
    target_def_file: str,
    scip_cross_file_pairs: Set[Tuple[str, str]],
    file_to_package_map: Dict[str, Optional[str]],
    import_path_pairs: Optional[Set[Tuple[str, str]]] = None,
) -> Optional[str]:
    """Return the package entry point if the developer imported via re-export.

    When a symbol is defined in ``target_def_file`` but re-exported through
    a package ``__init__.py``, SCIP resolves the edge target to the
    definition file.  This function detects when the *developer* actually
    imported from the package entry point and returns that path so governance
    rules can use the developer's import intent for layer classification.

    Returns ``None`` when:
    - the target file has no parent package entry point,
    - the source imports the definition file directly, or
    - the source doesn't import the package entry point at all.

    Fails open: returning ``None`` means "use the definition file as-is".
    """
    package_init = file_to_package_map.get(target_def_file)
    if not package_init:
        return None

    imports_package = (source_file, package_init) in scip_cross_file_pairs
    if not imports_package and import_path_pairs is not None:
        imports_package = (source_file, package_init) in import_path_pairs
    imports_direct = (source_file, target_def_file) in scip_cross_file_pairs

    if imports_package and not imports_direct:
        return package_init

    return None


class ImportVisibilityFilter:
    """
    Tracks import visibility state and diagnostics during Pass 2.
    """

    def __init__(
        self,
        scip_cross_file_pairs: Set[Tuple[str, str]],
        file_to_package_map: Dict[str, Optional[str]],
    ):
        self._scip_cross_file_pairs = scip_cross_file_pairs
        self._file_to_package_map = file_to_package_map

        # Tier 1 aggregate counters
        self.total_candidates = 0
        self.total_accepted = 0
        self.total_dropped = 0
        self.dropped_no_package_entry = 0

        # Per-edge-type counters
        self._by_type: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {"total": 0, "dropped": 0}
        )

        # Top dropped symbol names
        self._dropped_symbols: Dict[str, int] = defaultdict(int)

        # Debug mode
        self._debug = os.environ.get("PORTCULLIS_DEBUG_RESOLUTION", "") == "1"

    def check(
        self,
        source_file: str,
        target_file: str,
        edge_type: str,
        symbol_name: str = "",
    ) -> bool:
        """
        Check whether a cross-file edge should be created.

        Returns True if the edge passes the visibility check.
        Returns False if the edge should be dropped.
        """
        self.total_candidates += 1
        self._by_type[edge_type]["total"] += 1

        if has_import_visibility(
            source_file,
            target_file,
            self._scip_cross_file_pairs,
            self._file_to_package_map,
        ):
            self.total_accepted += 1
            return True

        # Edge is dropped
        self.total_dropped += 1
        self._by_type[edge_type]["dropped"] += 1

        if symbol_name:
            self._dropped_symbols[symbol_name] += 1

        # Check if no package entry exists for the target
        pkg = self._file_to_package_map.get(target_file)
        if pkg is None:
            self.dropped_no_package_entry += 1

        # Tier 2 debug logging
        if self._debug:
            direct = (source_file, target_file) in self._scip_cross_file_pairs
            pkg_entry = self._file_to_package_map.get(target_file)
            pkg_import = (
                (source_file, pkg_entry) in self._scip_cross_file_pairs
                if pkg_entry
                else False
            )
            logger.debug(
                f"[IMPORT_FILTER] Dropped edge: {edge_type} from "
                f"{os.path.basename(source_file)} -> "
                f"{os.path.basename(target_file)}::{symbol_name}  "
                f"Reason: No import edge from {os.path.basename(source_file)} "
                f"to {os.path.basename(target_file)}  "
                f"(direct: {direct}, package: {pkg_import}, "
                f"package_entry: {pkg_entry or 'None'})"
            )

        return False

    def log_summary(self, log: logging.Logger) -> None:
        """Emit the Tier 1 aggregate summary."""
        if self.total_candidates == 0:
            return

        drop_pct = (
            100 * self.total_dropped / self.total_candidates
            if self.total_candidates
            else 0
        )

        lines = [
            "[IMPORT_FILTER] Summary:",
            f"    Total candidate cross-file edges evaluated: {self.total_candidates}",
            f"    Edges accepted (import visibility confirmed): {self.total_accepted}",
            f"    Edges dropped (no import visibility): {self.total_dropped}",
            f"    Drop rate: {drop_pct:.1f}%",
            "",
            "    Drop rate by edge type:",
        ]

        for edge_type in sorted(self._by_type.keys()):
            stats = self._by_type[edge_type]
            total = stats["total"]
            dropped = stats["dropped"]
            rate = 100 * dropped / total if total else 0
            lines.append(
                f"      {edge_type:20s}: {dropped:>5d} / {total:>5d} dropped ({rate:.1f}%)"
            )

        lines.append("")
        lines.append(
            f"    Dropped due to no package map entry: {self.dropped_no_package_entry}"
        )
        lines.append("")
        lines.append("    Top 10 dropped symbol names:")

        top_symbols = sorted(
            self._dropped_symbols.items(), key=lambda x: -x[1]
        )[:10]
        for name, count in top_symbols:
            lines.append(f"      {name} - {count} dropped references")

        log.info("\n".join(lines))

        # Warning threshold checks
        for edge_type, threshold in EDGE_TYPE_WARNING_THRESHOLDS.items():
            stats = self._by_type.get(edge_type)
            if not stats or stats["total"] == 0:
                continue
            rate = stats["dropped"] / stats["total"]
            if rate > threshold:
                log.warning(
                    f"[IMPORT_FILTER] WARNING: {edge_type} drop rate "
                    f"{rate * 100:.1f}% exceeds threshold {threshold * 100:.1f}%\n"
                    f"    These are contract surface edges critical for governance.\n"
                    f"    Likely cause: import resolution gaps "
                    f"(relative imports, barrel re-exports).\n"
                    f"    Action: Inspect dropped {edge_type} edges in debug log."
                )
