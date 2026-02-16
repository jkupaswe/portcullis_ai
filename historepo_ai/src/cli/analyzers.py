"""
All 7 finding type detectors + suppression engine.

NO imports of SentinelService, RevertDetector, or OscillationTracker.
NO LLM calls. All finding types are deterministic.
"""
import os
import re
import logging
from dataclasses import dataclass
from typing import List, Dict, Optional, Set, Tuple
from collections import defaultdict

from cli.formatters import Finding
from cli.diff_parser import FileDiff
from cli.symbol_mapper import SymbolMapping, MappedSymbol, detect_language

logger = logging.getLogger(__name__)

# Active edge types that indicate real usage (for Chesterton's fence)
ACTIVE_EDGE_TYPES = {"call", "import", "argument", "instantiation", "inheritance"}

# Symbol kinds considered architectural (useful as dependent names)
_ARCHITECTURAL_KINDS = {"class", "function", "method", "module"}


def _resolve_dependent_names(graph, symbol_ids: List[str], limit: int = 5) -> List[str]:
    """Resolve dependent symbol IDs to unique, human-useful display names.

    Prefers architectural symbols (functions, classes, methods) over variables.
    Qualifies names with the file stem when needed for context.
    Deduplicates and filters out raw SCIP fragments that aren't human-readable.
    """
    seen: Set[str] = set()
    result: List[str] = []

    # Sort: architectural symbols first, then by display name
    def _sort_key(sid: str):
        data = graph.get_symbol(sid)
        kind = data.get("kind", "unknown") if data else "unknown"
        is_arch = kind in _ARCHITECTURAL_KINDS
        return (0 if is_arch else 1, graph.get_display_name(sid))

    sorted_ids = sorted(symbol_ids, key=_sort_key)

    for sid in sorted_ids:
        if len(result) >= limit:
            break

        data = graph.get_symbol(sid)
        name = graph.get_display_name(sid)
        if not name or name == sid:
            continue

        # Skip names that are raw SCIP fragments (contain backticks or /)
        if '`' in name or '/' in name:
            continue

        # Qualify with file stem for context
        file_path = data.get("file_path", "") if data else ""
        if file_path:
            stem = os.path.splitext(os.path.basename(file_path))[0]
            qualified = f"`{stem}.{name}`"
        else:
            qualified = f"`{name}`"

        if qualified in seen:
            continue
        seen.add(qualified)
        result.append(qualified)

    return result

# Suppressible finding types
SUPPRESSIBLE_TYPES = {
    "circular_dependency", "hotspot", "revert",
    "chesterton", "breaking", "boundary_violation",
}

# Regex for portcullis:ignore comments (Python # and TS // styles)
IGNORE_PATTERN = re.compile(
    r'(?:#|//)\s*portcullis:ignore'
    r'(?:\s+(\w+))?'
    r'(?:\s*[-\u2014]+\s*(.+))?$'
)


# ============================================================
# Finding Type 1: CIRCULAR DEPENDENCY
# ============================================================

def detect_circular_deps(
    graph,
    symbol_mapping: SymbolMapping,
) -> List[Finding]:
    """Detect cycles that involve symbols touched by this diff."""
    if graph is None:
        return []

    findings = []

    try:
        cycle_edges = graph.find_circular_dependencies(limit=100)
    except Exception as e:
        logger.warning("Cycle detection failed: %s", e)
        return []

    if not cycle_edges:
        return []

    # Collect symbol_ids from the diff
    diff_symbol_ids: Set[str] = set()
    for sym in symbol_mapping.symbols:
        if sym.symbol_id:
            diff_symbol_ids.add(sym.symbol_id)

    if not diff_symbol_ids:
        return []

    # Filter cycle edges to those involving diff symbols
    relevant_edges = []
    for src, tgt in cycle_edges:
        if src in diff_symbol_ids or tgt in diff_symbol_ids:
            relevant_edges.append((src, tgt))

    if not relevant_edges:
        return []

    # Group by source to create coherent findings
    seen_pairs: Set[Tuple[str, str]] = set()
    for src, tgt in relevant_edges:
        pair = (src, tgt)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)

        src_name = graph.get_display_name(src)
        tgt_name = graph.get_display_name(tgt)

        src_data = graph.get_symbol(src)
        src_file = src_data.get('file_path', '') if src_data else ''

        findings.append(Finding(
            finding_type="circular_dependency",
            severity="high",
            title=f"Circular dependency: {src_name} <-> {tgt_name}",
            description=(
                f"This change participates in a circular dependency.\n"
                f"{src_name} -> {tgt_name} forms part of a cycle in the "
                f"dependency graph."
            ),
            file_path=src_file,
            symbol_name=src_name,
            symbol_id=src,
            evidence={"cycle_edge": [src_name, tgt_name]},
        ))

        # Cap at 10 circular dep findings
        if len(findings) >= 10:
            break

    return findings


# ============================================================
# Finding Type 2: HOTSPOT MODIFICATION
# ============================================================

def detect_hotspot_mods(
    graph,
    symbol_mapping: SymbolMapping,
) -> List[Finding]:
    """Flag when diff modifies a high-in-degree symbol."""
    if graph is None:
        return []

    findings = []

    try:
        hotspot_ids = graph.find_hotspots(threshold_std=1.5)
    except Exception as e:
        logger.warning("Hotspot detection failed: %s", e)
        return []

    hotspot_set = set(hotspot_ids)

    for sym in symbol_mapping.symbols:
        if sym.symbol_id and sym.symbol_id in hotspot_set:
            try:
                impact = graph.analyze_impact(sym.symbol_id)
            except Exception:
                continue

            # Severity from impact risk_level
            risk_level = impact.risk_level
            if risk_level in ("critical", "high"):
                severity = "high"
            elif risk_level == "medium":
                severity = "medium"
            else:
                severity = "low"

            # Get dependent names (deduplicated, architectural-first)
            dependents = graph.get_dependents(sym.symbol_id)
            dep_names = _resolve_dependent_names(graph, dependents, limit=5)

            findings.append(Finding(
                finding_type="hotspot",
                severity=severity,
                title=f"Hotspot modified: {sym.display_name}",
                description=(
                    f"You modified {sym.display_name}, which has "
                    f"{impact.direct_dependents} direct dependents and "
                    f"{impact.transitive_dependents} transitive dependents.\n"
                    f"Blast radius: {len(impact.affected_files)} files.\n"
                    f"Top dependents: {', '.join(dep_names)}"
                ),
                file_path=sym.file_path,
                line_number=sym.lines_affected[0] if sym.lines_affected else None,
                symbol_name=sym.display_name,
                symbol_id=sym.symbol_id,
                evidence={
                    "in_degree": impact.direct_dependents,
                    "transitive_dependents": impact.transitive_dependents,
                    "affected_files": impact.affected_files[:10],
                    "risk_level": risk_level,
                },
            ))

    return findings


# ============================================================
# Finding Type 3: REVERTED PATTERN DETECTED — REIMPLEMENTED
# ============================================================

_REVERT_HASH_PATTERN = re.compile(r'This reverts commit ([a-f0-9]{7,40})')

# Regex for extracting function/class names from diffs
_PY_DEF_PATTERN = re.compile(r'^[-+]\s*(?:def|class|async def)\s+(\w+)')
_TS_DEF_PATTERN = re.compile(
    r'^[-+]\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?'
    r'(?:function|class|interface|type|const|let)\s+(\w+)'
)


def detect_reverted_patterns(
    git_service,
    symbol_mapping: SymbolMapping,
    file_diffs: List[FileDiff],
    max_days: int = 90,
) -> List[Finding]:
    """
    Detect when the PR modifies symbols that were involved in a recent revert.

    Reimplemented from scratch. Uses explicit revert patterns only.
    """
    findings = []

    # Step 1: Scan git log for explicit reverts
    try:
        log_out = git_service.repo.git.log(
            '--all', f'--since={max_days}.days',
            '--grep=This reverts commit',
            '--format=%H|%s|%ai'
        )
    except Exception as e:
        logger.warning("Revert scan failed: %s", e)
        return []

    if not log_out.strip():
        return []

    revert_info: List[Dict] = []  # [{revert_hash, reverted_hash, message, date, affected_names, affected_files}]

    for line in log_out.strip().split('\n'):
        parts = line.split('|', 2)
        if len(parts) < 3:
            continue

        revert_hash = parts[0]
        message = parts[1]
        date_str = parts[2]

        m = _REVERT_HASH_PATTERN.search(message)
        if not m:
            continue

        reverted_hash = m.group(1)

        # Step 2: Get the diff of the reverted commit
        try:
            stat_out = git_service.repo.git.show(reverted_hash, '--stat', '--format=')
        except Exception:
            continue

        affected_files: Set[str] = set()
        for stat_line in stat_out.strip().split('\n'):
            if '|' in stat_line:
                fname = stat_line.split('|')[0].strip()
                if fname:
                    affected_files.add(fname)

        # Get function names from the diff
        try:
            diff_out = git_service.repo.git.show(reverted_hash, '-p', '--format=')
        except Exception:
            continue

        affected_names: Set[str] = set()
        for diff_line in diff_out.split('\n'):
            # Detect language from context (check what files are being diffed)
            pm = _PY_DEF_PATTERN.match(diff_line)
            if pm:
                affected_names.add(pm.group(1))
            tm = _TS_DEF_PATTERN.match(diff_line)
            if tm:
                affected_names.add(tm.group(1))

        revert_info.append({
            'revert_hash': revert_hash,
            'reverted_hash': reverted_hash,
            'message': message,
            'date': date_str,
            'affected_names': affected_names,
            'affected_files': affected_files,
        })

    if not revert_info:
        return []

    # Step 3: Match against PR symbols by name AND file
    diff_files = set()
    for fd in file_diffs:
        if fd.effective_path:
            diff_files.add(fd.effective_path)

    for sym in symbol_mapping.symbols:
        # Extract base name (strip class prefix)
        base_name = sym.display_name.split('.')[-1] if '.' in sym.display_name else sym.display_name

        for rev in revert_info:
            name_match = base_name in rev['affected_names']
            file_match = sym.file_path in rev['affected_files']

            if name_match and file_match:
                # Calculate days since revert
                days_ago = None
                try:
                    rev_date_str = rev['date'].strip().split(' ')[0]
                    from datetime import datetime
                    rev_date = datetime.strptime(rev_date_str, '%Y-%m-%d')
                    days_ago = (datetime.now() - rev_date).days
                except (ValueError, TypeError):
                    pass

                severity = "high" if (days_ago is not None and days_ago <= 30) else "medium"

                findings.append(Finding(
                    finding_type="revert",
                    severity=severity,
                    title=f"Previously reverted: {sym.display_name}",
                    description=(
                        f"Symbol {sym.display_name} was involved in a revert "
                        f"{days_ago or '?'} days ago.\n"
                        f"Revert: {rev['revert_hash'][:8]} ({rev['message']})\n"
                        f"Original: {rev['reverted_hash'][:8]}\n"
                        f"Exercise caution when modifying recently reverted code."
                    ),
                    file_path=sym.file_path,
                    line_number=sym.lines_affected[0] if sym.lines_affected else None,
                    symbol_name=sym.display_name,
                    symbol_id=sym.symbol_id,
                    evidence={
                        "revert_hash": rev['revert_hash'],
                        "reverted_hash": rev['reverted_hash'],
                        "days_ago": days_ago,
                    },
                ))

    return findings


# ============================================================
# Finding Type 4: CHESTERTON'S FENCE — Signal C Only
# ============================================================

def detect_chesterton_fences(
    graph,
    symbol_mapping: SymbolMapping,
    file_diffs: List[FileDiff],
) -> List[Finding]:
    """
    Flag when the PR deletes code that other code depends on.

    Signal C only: graph dependents on deleted symbols.
    """
    if graph is None:
        return []

    findings = []
    reported_ids: Set[str] = set()

    for sym in symbol_mapping.symbols:
        if sym.change_type != "deleted":
            continue
        if not sym.symbol_id:
            continue
        if sym.symbol_id in reported_ids:
            continue

        # Get active dependents (filter by edge type)
        active_dependents: List[str] = []
        active_edge_counts: Dict[str, int] = defaultdict(int)

        try:
            for source, target, data in graph.iter_dependencies():
                if target == sym.symbol_id:
                    dep_type = data.get('dependency_type', 'reference')
                    if dep_type in ACTIVE_EDGE_TYPES:
                        active_dependents.append(source)
                        active_edge_counts[dep_type] += 1
        except Exception as e:
            logger.warning("Dependency iteration failed for %s: %s", sym.symbol_id, e)
            continue

        if not active_dependents:
            continue

        reported_ids.add(sym.symbol_id)

        dep_names = _resolve_dependent_names(graph, active_dependents, limit=10)
        count = len(active_dependents)

        severity = "critical" if count > 5 else "high"

        # Build edge type summary
        edge_summary = ', '.join(
            f"{k}: {v}" for k, v in sorted(active_edge_counts.items(), key=lambda x: -x[1])
        )

        findings.append(Finding(
            finding_type="chesterton",
            severity=severity,
            title=f"Deleted symbol has {count} active dependent(s): {sym.display_name}",
            description=(
                f"You deleted {sym.display_name}, but {count} symbol(s) still depend on it.\n"
                f"Dependents: {', '.join(dep_names)}\n"
                f"Edge types: {edge_summary}"
            ),
            file_path=sym.file_path,
            line_number=sym.lines_affected[0] if sym.lines_affected else None,
            symbol_name=sym.display_name,
            symbol_id=sym.symbol_id,
            evidence={
                "active_dependent_count": count,
                "dependent_names": dep_names,
                "edge_types": dict(active_edge_counts),
            },
        ))

    return findings


# ============================================================
# Finding Type 5: BREAKING CHANGE / SIGNATURE MODIFICATION
# ============================================================

def detect_breaking_changes(
    graph,
    symbol_mapping: SymbolMapping,
    scip_index,
    chesterton_ids: Set[str],
) -> List[Finding]:
    """
    Detect when modified symbols have dependents that may break.

    chesterton_ids: symbol IDs already reported as Chesterton findings (de-dup).
    """
    if graph is None:
        return []

    findings = []

    for sym in symbol_mapping.symbols:
        if not sym.symbol_id:
            continue

        # A) Deleted symbols with dependents — skip if already in Chesterton
        if sym.change_type == "deleted" and sym.symbol_id in chesterton_ids:
            continue

        # B) Modified symbols with many dependents
        if sym.change_type == "modified":
            dependents = graph.get_dependents(sym.symbol_id)
            dep_count = len(dependents)

            if dep_count > 3:
                if dep_count > 10:
                    severity = "medium"
                else:
                    severity = "low"

                dep_names = _resolve_dependent_names(graph, dependents, limit=5)

                findings.append(Finding(
                    finding_type="breaking",
                    severity=severity,
                    title=f"Modified symbol with {dep_count} caller(s): {sym.display_name}",
                    description=(
                        f"You modified {sym.display_name}, which has {dep_count} callers.\n"
                        f"Verify call sites: {', '.join(dep_names)}"
                    ),
                    file_path=sym.file_path,
                    line_number=sym.lines_affected[0] if sym.lines_affected else None,
                    symbol_name=sym.display_name,
                    symbol_id=sym.symbol_id,
                    evidence={
                        "dependent_count": dep_count,
                        "dependent_names": dep_names,
                    },
                ))

    return findings


# ============================================================
# Finding Type 6: DRIFT METRIC
# ============================================================

def calculate_drift(
    graph,
    symbol_mapping: SymbolMapping,
    file_diffs: List[FileDiff],
) -> Dict:
    """Summary metric of structural change introduced by this diff."""
    modified = 0
    added = 0
    deleted = 0

    for sym in symbol_mapping.symbols:
        if sym.change_type == "modified":
            modified += 1
        elif sym.change_type == "added":
            added += 1
        elif sym.change_type == "deleted":
            deleted += 1

    cross_file_edges = 0
    packages_affected: Set[str] = set()

    if graph is not None:
        for sym in symbol_mapping.symbols:
            if not sym.symbol_id:
                continue

            # Count cross-file edges
            deps = graph.get_dependencies(sym.symbol_id)
            dependents = graph.get_dependents(sym.symbol_id)

            sym_data = graph.get_symbol(sym.symbol_id)
            sym_file = sym_data.get('file_path', '') if sym_data else ''

            for dep_id in deps + dependents:
                dep_data = graph.get_symbol(dep_id)
                if dep_data and dep_data.get('file_path', '') != sym_file:
                    cross_file_edges += 1

            # Track packages
            pkg = _get_package_for_file(sym.file_path)
            if pkg:
                packages_affected.add(pkg)

    return {
        "symbols_modified": modified,
        "symbols_added": added,
        "symbols_deleted": deleted,
        "cross_file_edges_touched": cross_file_edges,
        "packages_affected": sorted(packages_affected),
        "coupling_delta_summary": f"Net change: {modified} modified, {added} added, {deleted} deleted symbols",
    }


# ============================================================
# Finding Type 7: BOUNDARY VIOLATION
# ============================================================

# Python import pattern
_PY_IMPORT_RE = re.compile(r'^(?:from\s+(\S+)\s+import|import\s+(\S+))')

# TypeScript import patterns
_TS_IMPORT_RE = re.compile(r'''import\s+.*\s+from\s+['"]([^'"]+)['"]''')
_TS_REQUIRE_RE = re.compile(r'''require\s*\(\s*['"]([^'"]+)['"]\s*\)''')
_TS_TYPE_IMPORT_RE = re.compile(r'^\s*import\s+type\s+')


def _get_package_for_file(file_path: str) -> str:
    """Determine a file's package from its path.

    Strips common source prefixes to produce clean package names.
    Handles repo-rooted paths like ``historepo_ai/src/cli/foo.py`` →
    ``cli`` and direct ``src/cli/foo.py`` → ``cli``.
    Also handles ``historepo_ai/tests/test_foo.py`` → ``tests``.
    """
    path = file_path

    # Well-known source/test directory names that should NOT be treated as
    # a repo-name prefix.  If parts[0] is one of these, we strip it and stop.
    _SOURCE_DIRS = {"src", "lib", "web", "tests", "test", "scripts"}

    parts = path.split("/")

    if len(parts) >= 2 and parts[0] in _SOURCE_DIRS:
        # "src/cli/foo.py" → "cli/foo.py"
        # "tests/unit/test_foo.py" → "unit/test_foo.py"  (but we keep "tests" — see below)
        if parts[0] == "src":
            path = "/".join(parts[1:])
        else:
            # For tests/, keep the directory itself as the package root
            path = "/".join(parts)
    elif len(parts) >= 3 and '.' not in parts[0]:
        # First component looks like a repo/project name (e.g. "historepo_ai").
        # Strip it, then strip "src" if it follows.
        if parts[1] == "src":
            # "historepo_ai/src/cli/foo.py" → "cli/foo.py"
            path = "/".join(parts[2:])
        else:
            # "historepo_ai/tests/test_foo.py" → "tests/test_foo.py"
            path = "/".join(parts[1:])
    else:
        # Fallback: try well-known prefixes
        for prefix in ("src/", "web/src/", "lib/"):
            if path.startswith(prefix):
                path = path[len(prefix):]
                break

    parts = path.split("/")
    if len(parts) <= 1:
        return "root"
    return ".".join(parts[:-1])


def _resolve_python_import(import_str: str) -> Optional[str]:
    """Convert Python import to a file path hint (best effort)."""
    # "services.sentinel.revert_detector" → "src/services/sentinel/revert_detector.py"
    parts = import_str.split('.')
    return "src/" + "/".join(parts) + ".py"


def detect_boundary_violations(
    graph,
    symbol_mapping: SymbolMapping,
    file_diffs: List[FileDiff],
    scip_index,
) -> List[Finding]:
    """
    Detect when the PR introduces new cross-package dependencies.

    Boundaries are learned from the existing graph's edge matrix.
    """
    if graph is None:
        return []

    findings = []

    # Build cross-package edge matrix from the graph, representing the BASE state.
    # Exclude edges originating from files that are NEW in this diff, so the matrix
    # reflects only pre-existing boundaries (greenfield detection depends on this).
    edge_matrix: Dict[Tuple[str, str], int] = defaultdict(int)
    diff_packages: Set[str] = set()

    new_files: Set[str] = set()
    for fd in file_diffs:
        pkg = _get_package_for_file(fd.effective_path)
        diff_packages.add(pkg)
        if fd.status == "added":
            new_files.add(fd.effective_path)

    for source, target, data in graph.iter_dependencies():
        source_data = graph.get_symbol(source)
        target_data = graph.get_symbol(target)

        if not source_data or not target_data:
            continue

        source_file = source_data.get('file_path', '')
        target_file = target_data.get('file_path', '')

        # Skip edges from files added in this diff — they don't exist in the base
        if source_file in new_files:
            continue

        source_pkg = _get_package_for_file(source_file)
        target_pkg = _get_package_for_file(target_file)

        if source_pkg != target_pkg:
            edge_matrix[(source_pkg, target_pkg)] += 1

    # Scan added lines in diff for new imports.
    # Track (source_pkg, target_pkg) pairs per sub-detection to avoid duplicate
    # findings when multiple import lines in the same file target the same package.
    seen_boundaries: Set[Tuple[str, str]] = set()

    for fd in file_diffs:
        if fd.is_deletion:
            continue

        source_file = fd.effective_path
        source_pkg = _get_package_for_file(source_file)
        language = detect_language(source_file)

        for hunk in fd.hunks:
            for line_num, content in hunk.added_lines:
                target_pkg = None

                if language == 'python':
                    m = _PY_IMPORT_RE.match(content.strip())
                    if m:
                        import_module = m.group(1) or m.group(2) or ''
                        if import_module:
                            resolved = _resolve_python_import(import_module)
                            if resolved:
                                target_pkg = _get_package_for_file(resolved)

                elif language == 'typescript':
                    # Skip type-only imports
                    if _TS_TYPE_IMPORT_RE.match(content):
                        continue

                    m = _TS_IMPORT_RE.search(content.strip())
                    if not m:
                        m = _TS_REQUIRE_RE.search(content.strip())

                    if m:
                        import_path = m.group(1)
                        # Skip external packages
                        if import_path.startswith('.') or import_path.startswith('/'):
                            # Resolve relative to source file
                            source_dir = os.path.dirname(source_file)
                            resolved = os.path.normpath(os.path.join(source_dir, import_path))
                            target_pkg = _get_package_for_file(resolved)
                        elif not import_path.startswith('@') and '/' not in import_path:
                            # Likely a node_modules package, skip
                            continue
                        else:
                            # Scoped package or alias — skip (can't resolve)
                            continue

                if target_pkg and target_pkg != source_pkg and target_pkg != "root":
                    # Deduplicate: only one finding per (source, target) pair
                    boundary_key = (source_pkg, target_pkg)
                    if boundary_key in seen_boundaries:
                        continue
                    seen_boundaries.add(boundary_key)

                    forward = edge_matrix.get((source_pkg, target_pkg), 0)
                    reverse = edge_matrix.get((target_pkg, source_pkg), 0)

                    # Sub-detection A: New boundary crossing (0 prior edges)
                    if forward == 0 and reverse == 0:
                        findings.append(Finding(
                            finding_type="boundary_violation",
                            severity="medium",
                            title=f"New cross-package dependency: {source_pkg} -> {target_pkg}",
                            description=(
                                f"New cross-package dependency: {source_pkg} now depends "
                                f"on {target_pkg}. This boundary had 0 edges previously."
                            ),
                            file_path=source_file,
                            line_number=line_num,
                            evidence={
                                "source_package": source_pkg,
                                "target_package": target_pkg,
                                "forward_edges": forward,
                                "reverse_edges": reverse,
                                "import_line": content.strip(),
                            },
                        ))

                    # Sub-detection B: Reverse direction (A->B exists, adding B->A)
                    elif reverse > 0 and forward == 0:
                        findings.append(Finding(
                            finding_type="boundary_violation",
                            severity="high",
                            title=f"Reverse dependency: {source_pkg} -> {target_pkg}",
                            description=(
                                f"Reverse dependency: {source_pkg} now depends on "
                                f"{target_pkg}, reversing the established "
                                f"{target_pkg}->{source_pkg} pattern "
                                f"({reverse} existing edges). "
                                f"This creates a circular package dependency."
                            ),
                            file_path=source_file,
                            line_number=line_num,
                            evidence={
                                "source_package": source_pkg,
                                "target_package": target_pkg,
                                "forward_edges": forward,
                                "reverse_edges": reverse,
                            },
                        ))

                    # Sub-detection C: Against-the-grain (heavily skewed)
                    elif forward > 0 and reverse > 0 and reverse > 10 * forward:
                        findings.append(Finding(
                            finding_type="boundary_violation",
                            severity="low",
                            title=f"Against-the-grain: {source_pkg} -> {target_pkg}",
                            description=(
                                f"Against-the-grain dependency: {source_pkg}->{target_pkg} "
                                f"has {forward + 1} edges vs {reverse} in the dominant "
                                f"direction. Consider whether this dependency should be inverted."
                            ),
                            file_path=source_file,
                            line_number=line_num,
                            evidence={
                                "source_package": source_pkg,
                                "target_package": target_pkg,
                                "forward_edges": forward,
                                "reverse_edges": reverse,
                            },
                        ))

    # Post-process: collapse greenfield noise and filter established-to-established
    renamed_packages = _build_rename_map(file_diffs)
    greenfield_packages = _identify_greenfield_packages(findings, edge_matrix, renamed_packages)
    findings = collapse_greenfield_boundaries(findings, edge_matrix, renamed_packages)
    findings = filter_established_package_boundaries(findings, edge_matrix, greenfield_packages)

    return findings


# ============================================================
# GREENFIELD PACKAGE COLLAPSE
# ============================================================

def _build_rename_map(file_diffs: List[FileDiff]) -> Dict[str, str]:
    """Build new_package -> old_package map from renamed files in the diff."""
    renamed_packages: Dict[str, str] = {}
    for fd in file_diffs:
        if fd.status == "renamed" and fd.old_path and fd.new_path:
            old_pkg = _get_package_for_file(fd.old_path)
            new_pkg = _get_package_for_file(fd.new_path)
            if old_pkg != new_pkg:
                renamed_packages[new_pkg] = old_pkg
    return renamed_packages


def _identify_greenfield_packages(
    findings: List[Finding],
    edge_matrix: Dict[Tuple[str, str], int],
    renamed_packages: Optional[Dict[str, str]] = None,
) -> Set[str]:
    """Return the set of source packages that are greenfield (zero outgoing edges in base)."""
    renamed_packages = renamed_packages or {}
    greenfield: Set[str] = set()

    # Collect all source packages from boundary findings
    source_packages: Set[str] = set()
    for f in findings:
        if f.finding_type == "boundary_violation":
            src_pkg = f.evidence.get("source_package", "")
            if src_pkg:
                source_packages.add(src_pkg)

    for pkg in source_packages:
        lookup_pkg = renamed_packages.get(pkg, pkg)
        has_outgoing = any(
            count > 0
            for (src, _tgt), count in edge_matrix.items()
            if src == lookup_pkg
        )
        if not has_outgoing:
            greenfield.add(pkg)

    return greenfield


def collapse_greenfield_boundaries(
    findings: List[Finding],
    edge_matrix: Dict[Tuple[str, str], int],
    renamed_packages: Optional[Dict[str, str]] = None,
) -> List[Finding]:
    """
    Collapse boundary findings from greenfield packages into single summary findings.

    A greenfield package has ZERO outgoing edges in the base edge matrix.
    HIGH severity findings are never collapsed.
    """
    renamed_packages = renamed_packages or {}

    # Identify greenfield source packages
    greenfield = _identify_greenfield_packages(findings, edge_matrix, renamed_packages)

    if not greenfield:
        return findings

    # Separate: high-sev pass through, greenfield mediums get grouped, rest pass through
    result: List[Finding] = []
    greenfield_groups: Dict[str, List[Finding]] = defaultdict(list)

    for f in findings:
        if f.finding_type != "boundary_violation":
            result.append(f)
            continue

        src_pkg = f.evidence.get("source_package", "")

        # HIGH severity never collapses
        if f.severity == "high":
            result.append(f)
            continue

        if src_pkg in greenfield:
            greenfield_groups[src_pkg].append(f)
        else:
            result.append(f)

    # Create one summary finding per greenfield package
    for pkg, group in greenfield_groups.items():
        target_counts: Dict[str, int] = defaultdict(int)
        collapsed_findings = []
        for f in group:
            tgt = f.evidence.get("target_package", "unknown")
            target_counts[tgt] += 1
            collapsed_findings.append({
                "file": f.file_path,
                "line": f.line_number,
                "import": f.evidence.get("import_line", ""),
                "target_package": tgt,
            })

        total_imports = len(group)
        target_count = len(target_counts)

        # Sort targets by count descending
        sorted_targets = sorted(target_counts.items(), key=lambda x: -x[1])
        target_summary = ", ".join(f"{t} ({c})" for t, c in sorted_targets)

        result.append(Finding(
            finding_type="boundary_violation",
            severity="info",
            title=f"New package `{pkg}` established {total_imports} cross-package dependencies",
            description=(
                f"across {target_count} target package{'s' if target_count != 1 else ''}: "
                f"{target_summary}"
            ),
            file_path=None,
            evidence={
                "greenfield_collapse": True,
                "source_package": pkg,
                "total_imports": total_imports,
                "target_packages": dict(target_counts),
                "collapsed_findings": collapsed_findings,
            },
        ))

    return result


def filter_established_package_boundaries(
    findings: List[Finding],
    edge_matrix: Dict[Tuple[str, str], int],
    greenfield_packages: Set[str],
) -> List[Finding]:
    """
    For boundary findings from established packages:
    - If target is also established AND edges already exist between them: drop
    - If target is greenfield: keep at MEDIUM
    - HIGH severity always passes through
    """
    result: List[Finding] = []

    for f in findings:
        if f.finding_type != "boundary_violation":
            result.append(f)
            continue

        # Already-collapsed greenfield summaries pass through
        if f.evidence.get("greenfield_collapse"):
            result.append(f)
            continue

        # HIGH always passes
        if f.severity == "high":
            result.append(f)
            continue

        src_pkg = f.evidence.get("source_package", "")
        tgt_pkg = f.evidence.get("target_package", "")

        # Source is greenfield — already handled by collapse, but just in case
        if src_pkg in greenfield_packages:
            result.append(f)
            continue

        # Source is established
        if tgt_pkg in greenfield_packages:
            # Established importing from greenfield — real risk signal, keep MEDIUM
            result.append(f)
        else:
            # Established importing from established — check if edges exist
            existing = edge_matrix.get((src_pkg, tgt_pkg), 0) + edge_matrix.get((tgt_pkg, src_pkg), 0)
            if existing > 0:
                # Adding to an existing relationship — not a new boundary, drop
                pass
            else:
                # Genuinely new boundary between two established packages — keep
                result.append(f)

    return result


# ============================================================
# SUPPRESSION ENGINE — portcullis:ignore inline comments
# ============================================================

@dataclass
class IgnoreDirective:
    file_path: str
    line_number: int
    finding_type: Optional[str]    # None = suppress ALL types
    reason: Optional[str]


def extract_ignore_directives(file_diffs: List[FileDiff], repo_path: str = ".") -> List[IgnoreDirective]:
    """
    Scan current file content (not just diff lines) for portcullis:ignore comments.
    """
    directives: List[IgnoreDirective] = []
    seen_files: Set[str] = set()

    for fd in file_diffs:
        path = fd.effective_path
        if not path or path in seen_files:
            continue
        seen_files.add(path)

        full_path = os.path.join(repo_path, path)
        try:
            with open(full_path, 'r', errors='replace') as f:
                lines = f.readlines()
        except (FileNotFoundError, PermissionError):
            continue

        for i, line in enumerate(lines, 1):
            m = IGNORE_PATTERN.search(line)
            if m:
                finding_type = m.group(1)
                reason = m.group(2)

                # Validate finding type
                if finding_type and finding_type not in SUPPRESSIBLE_TYPES:
                    logger.warning(
                        "Unknown finding type '%s' in portcullis:ignore at %s:%d. "
                        "Valid types: %s",
                        finding_type, path, i, SUPPRESSIBLE_TYPES
                    )
                    continue

                directives.append(IgnoreDirective(
                    file_path=path,
                    line_number=i,
                    finding_type=finding_type,
                    reason=reason.strip() if reason else None,
                ))

    return directives


def extract_ignore_directives_from_content(
    file_path: str,
    content: str,
) -> List[IgnoreDirective]:
    """Extract directives from file content string (for testing)."""
    directives: List[IgnoreDirective] = []

    for i, line in enumerate(content.split('\n'), 1):
        m = IGNORE_PATTERN.search(line)
        if m:
            finding_type = m.group(1)
            reason = m.group(2)

            if finding_type and finding_type not in SUPPRESSIBLE_TYPES:
                continue

            directives.append(IgnoreDirective(
                file_path=file_path,
                line_number=i,
                finding_type=finding_type,
                reason=reason.strip() if reason else None,
            ))

    return directives


def apply_suppressions(
    findings: List[Finding],
    directives: List[IgnoreDirective],
) -> Tuple[List[Finding], List[Finding]]:
    """
    Match findings against ignore directives. Split into active and suppressed.

    Returns (active_findings, suppressed_findings).
    """
    if not directives:
        return findings, []

    active: List[Finding] = []
    suppressed: List[Finding] = []
    matched_directives: Set[int] = set()  # indices of directives that matched

    for f in findings:
        was_suppressed = False

        for idx, d in enumerate(directives):
            # Check file path match
            if f.file_path != d.file_path:
                continue

            # Check line match: same line, or next line
            line_match = False
            if f.line_number is not None:
                if f.line_number == d.line_number:
                    line_match = True
                elif f.line_number == d.line_number + 1:
                    line_match = True
            # Also check if the finding's symbol is defined on the directive line
            # (for findings without specific line numbers)
            if not line_match and f.line_number is None:
                # Can't match line-less findings to directives
                continue

            if not line_match:
                continue

            # Check finding type match
            if d.finding_type is not None and d.finding_type != f.finding_type:
                continue

            # Match found — suppress
            f.suppressed = True
            f.suppression_reason = d.reason or "(no reason given)"
            suppressed.append(f)
            matched_directives.add(idx)
            was_suppressed = True
            break

        if not was_suppressed:
            active.append(f)

    # Warn about stale directives
    for idx, d in enumerate(directives):
        if idx not in matched_directives:
            logger.info(
                "portcullis:ignore at %s:%d did not match any findings -- "
                "consider removing the stale suppression.",
                d.file_path, d.line_number,
            )

    return active, suppressed
