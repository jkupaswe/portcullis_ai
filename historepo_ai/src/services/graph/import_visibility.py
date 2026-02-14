"""
Import Visibility Check — Cross-File Edge Filter

Architectural rule: do not create any cross-file edge (call, instantiation,
attribute_access, type_reference, parameter_type, return_type, reference,
assignment) unless an import edge already exists between the source file
and the target file in the graph.

This eliminates false positive edges from common symbol names (get, set,
path, items, etc.) that collide across files without an import relationship.

Design principle: silence is better than stupidity. A false positive
("this breaks architecture" when it doesn't) destroys user trust.
A false negative (silence on a real issue) means the tool didn't catch
everything yet.
"""
import logging
import os
import pathlib
from collections import defaultdict
from typing import Dict, Optional, Set, Tuple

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

    Args:
        file_paths: Set of relative file paths (as stored in SCIP index).
        repo_root: Absolute path to the repository root.

    Returns:
        Dict mapping relative file path -> relative path of package entry
        point, or None if the file has no containing package.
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


def build_import_file_pairs(
    index: Dict,
    graph,
    is_definition_fn,
    canonicalize_fn,
) -> Set[Tuple[str, str]]:
    """
    Pre-scan all documents to build the set of (source_file, target_file)
    pairs where an import edge exists.

    This runs as Pass 2a — before any non-import edges are created —
    ensuring the visibility set is complete when Pass 2b starts.

    Uses the SCIP ROLE_IMPORT bit (bit 1) as the authoritative signal.
    Tree-sitter-classified imports are added during Pass 2b as they're
    discovered.

    Args:
        index: The SCIP index data dict.
        graph: The dependency graph (nodes already populated from Pass 1).
        is_definition_fn: Function to check if symbol_roles indicates a
            definition occurrence.
        canonicalize_fn: Function to canonicalize SCIP symbol IDs.

    Returns:
        Set of (source_file, target_file) tuples where an import edge
        should exist.
    """
    ROLE_IMPORT = 2  # SCIP bit 1
    import_pairs: Set[Tuple[str, str]] = set()

    for doc in index.get("documents", []):
        source_file = doc.get("relative_path", "")
        if not source_file:
            continue

        for occ in doc.get("occurrences", []):
            symbol_roles = occ.get("symbol_roles", 0)

            # Skip definitions
            if is_definition_fn(symbol_roles):
                continue

            # Only import-role occurrences
            if not (symbol_roles & ROLE_IMPORT):
                continue

            target_symbol = canonicalize_fn(occ.get("symbol", ""))
            if not target_symbol:
                continue

            # Look up the target symbol's file from the graph
            target_data = graph.get_symbol(target_symbol)
            if not target_data:
                continue

            target_file = target_data.get("file_path", "")
            if target_file and source_file != target_file:
                import_pairs.add((source_file, target_file))

    return import_pairs


def has_import_visibility(
    source_file: str,
    target_file: str,
    import_file_pairs: Set[Tuple[str, str]],
    file_to_package_map: Dict[str, Optional[str]],
) -> bool:
    """
    Check if source_file has an import relationship to target_file.

    Returns True if:
    - source_file == target_file (intra-file references always valid)
    - A direct import edge exists from source_file to target_file
    - An import edge exists from source_file to target_file's package
      entry point (__init__.py or index.ts/tsx/js), and the package
      entry is not None

    Returns False otherwise — the cross-file reference edge should
    NOT be created.
    """
    # Intra-file: always valid
    if source_file == target_file:
        return True

    # Direct import check
    if (source_file, target_file) in import_file_pairs:
        return True

    # Package-level import check
    package_entry = file_to_package_map.get(target_file)
    if package_entry is not None:
        if (source_file, package_entry) in import_file_pairs:
            return True

    return False


class ImportVisibilityFilter:
    """
    Tracks import visibility state and diagnostics during Pass 2.

    Collects dropped edge statistics for the Tier 1 summary log and
    per-edge debug log (Tier 2, enabled via PORTCULLIS_DEBUG_RESOLUTION=1).
    """

    def __init__(
        self,
        import_file_pairs: Set[Tuple[str, str]],
        file_to_package_map: Dict[str, Optional[str]],
    ):
        self._import_file_pairs = import_file_pairs
        self._file_to_package_map = file_to_package_map

        # Tier 1 aggregate counters
        self.total_candidates = 0
        self.total_accepted = 0
        self.total_dropped = 0
        self.dropped_no_package_entry = 0

        # Per-edge-type counters: {edge_type: {"total": N, "dropped": N}}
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
            self._import_file_pairs,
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
            direct = (source_file, target_file) in self._import_file_pairs
            pkg_entry = self._file_to_package_map.get(target_file)
            pkg_import = (
                (source_file, pkg_entry) in self._import_file_pairs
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
