"""
Batch Risk Analyzer for MRI.

Computes global centrality via Rustworkx (single pass, Rust-executed),
merges with temporal signals to produce composite risk scores, then
runs detailed BFS only on top-N symbols for dependency chain visualization.

Revised per CTO review (v1.1): replaces O(V*(V+E)) iterative BFS with
O(V*E) Rustworkx centrality + O(N*(V+E)) top-N detailed BFS.
"""
import sys
import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple, Any
from collections import defaultdict

from services.mri.models import (
    MRIFinding,
    Evidence,
    BlastRadiusDetail,
    TemporalContext,
    FindingCategory,
    ChestertonFenceSummary,
    FenceSignalType,
    DeduplicatedSymbol,
    format_fence_title,
)


# Try rustworkx for native Rust centrality
try:
    import rustworkx as rx
    HAS_RUSTWORKX = True
except ImportError:
    HAS_RUSTWORKX = False
    rx = None


# Fence detection keywords
FENCE_COMMIT_KEYWORDS = frozenset({
    "fix", "bug", "crash", "hotfix",
    "workaround", "do not remove", "backwards compat",
    "compatibility", "legacy",
})

FENCE_COMMENT_KEYWORDS = frozenset({
    "workaround", "do not remove", "backwards compat",
    "hack", "kludge", "fixme", "xxx",
    "don't delete", "do not delete", "keep this",
})


def deduplicate_findings_by_file(findings: List[MRIFinding]) -> List[MRIFinding]:
    """
    Collapse multiple findings on the same file into the highest-scored finding.
    Appends deduplicated symbol info as 'also_affects' metadata on the survivor.
    Preserves risk category from each secondary finding to avoid information loss.
    Re-numbers findings sequentially.
    """
    if not findings:
        return findings

    # Group by file path
    file_groups: Dict[str, List[MRIFinding]] = defaultdict(list)
    for f in findings:
        file_groups[f.file_path].append(f)

    deduped: List[MRIFinding] = []
    for fp, group in file_groups.items():
        if len(group) == 1:
            deduped.append(group[0])
            continue

        # Sort by risk_score desc, then by transitive_dependents desc for tiebreak
        group.sort(key=lambda f: (-f.risk_score, -f.blast_radius.transitive_dependents))
        survivor = group[0]

        # Build also_affects from secondary findings (top 3)
        also_affects: List[DeduplicatedSymbol] = []
        line_numbers = []

        # Try to get line number for the primary symbol
        primary_line = _extract_line_number(survivor)
        if primary_line is not None:
            line_numbers.append(primary_line)

        for secondary in group[1:4]:  # Cap at top 3 secondaries
            display_name = secondary.title.split(" — ")[0] if " — " in secondary.title else secondary.symbol_id
            sec_line = _extract_line_number(secondary)
            if sec_line is not None:
                line_numbers.append(sec_line)

            also_affects.append(DeduplicatedSymbol(
                symbol_name=display_name,
                line_number=sec_line,
                risk_category=secondary.category.value,
                risk_score=secondary.risk_score,
                transitive_dependents=secondary.blast_radius.transitive_dependents,
                reverts=secondary.temporal_context.revert_count,
            ))

        survivor.also_affects = also_affects
        if len(line_numbers) >= 2:
            survivor.line_range = (min(line_numbers), max(line_numbers))

        # Note if more than 3 secondaries were dropped
        remaining = len(group) - 4
        if remaining > 0:
            also_affects.append(DeduplicatedSymbol(
                symbol_name=f"...and {remaining} more symbols",
                line_number=None,
                risk_category="",
                risk_score=0.0,
                transitive_dependents=0,
                reverts=0,
            ))

        deduped.append(survivor)

    # Re-rank by score and re-number
    deduped.sort(key=lambda f: -f.risk_score)
    for i, f in enumerate(deduped, 1):
        f.finding_id = f"F{i:03d}"

    return deduped


def _extract_line_number(finding: MRIFinding) -> Optional[int]:
    """Try to extract a line number from a finding's evidence."""
    for e in finding.evidence:
        if e.line_number is not None:
            return e.line_number
    return None


def generate_recommendation(
    category: FindingCategory,
    blast: BlastRadiusDetail,
    temporal: TemporalContext,
) -> str:
    """
    Generate an actionable recommendation from the specific combination of signals.
    Every recommendation references concrete data — no generic advice.
    """
    has_reverts = temporal.revert_count > 0
    has_oscillation = temporal.oscillation_index > 0.3
    is_zombie = temporal.is_zombie
    is_high_centrality = blast.transitive_dependents >= 5
    is_deep_chain = blast.max_chain_depth >= 2
    domain_count = len(blast.affected_domains)
    domains_str = ", ".join(f"`{d}`" for d in blast.affected_domains[:5])
    stability = temporal.stability_score

    # Zombie — highest narrative priority
    if is_zombie:
        return (
            f"This code reintroduces previously reverted logic and has "
            f"{blast.transitive_dependents} transitive dependents. Verify that the "
            f"original revert reason no longer applies. The revert history suggests "
            f"architectural indecision about this component — stabilize the design "
            f"before expanding its dependents."
        )

    # Oscillation
    if has_oscillation:
        return (
            f"This symbol has oscillation index {temporal.oscillation_index:.2f}, "
            f"indicating frequent conflicting changes. This pattern suggests "
            f"unclear requirements or contested ownership. Establish clear ownership "
            f"and require explicit approval before further modifications. "
            f"Dependents affected: {blast.transitive_dependents}."
        )

    # Revert + high centrality — highest compound risk
    if has_reverts and is_high_centrality:
        rec = (
            f"This symbol has been reverted {temporal.revert_count} time(s) and has "
            f"{blast.transitive_dependents} transitive dependents"
        )
        if domain_count > 1:
            rec += f" across {domain_count} domains ({domains_str})"
        rec += (
            ". The combination of instability and wide blast radius makes this the "
            "highest-priority stabilization target. Pin its interface and add contract "
            "tests before further modification."
        )
        return rec

    # Revert + low centrality
    if has_reverts and not is_high_centrality:
        return (
            f"This symbol has been reverted {temporal.revert_count} time(s) but has "
            f"limited blast radius ({blast.transitive_dependents} dependents). "
            f"Investigate the root cause of instability — it may indicate unclear "
            f"requirements or flaky behavior rather than architectural risk."
        )

    # Deep chain + high centrality
    if is_deep_chain and is_high_centrality:
        rec = (
            f"This symbol is both a deep dependency chain root (depth "
            f"{blast.max_chain_depth}) and a structural hub "
            f"({blast.transitive_dependents} dependents"
        )
        if domain_count > 1:
            rec += f" across {domains_str}"
        rec += (
            "). Treat its interface as frozen — any signature change cascades "
            f"through {blast.max_chain_depth} layers. Document the interface "
            "contract explicitly."
        )
        return rec

    # Deep chain + low centrality
    if is_deep_chain and not is_high_centrality:
        return (
            f"This symbol anchors a {blast.max_chain_depth}-level dependency chain "
            f"but has few direct consumers ({blast.transitive_dependents} dependents). "
            f"The risk is cascade depth, not breadth. Ensure downstream consumers "
            f"are tested when this changes."
        )

    # Pure centrality, stable — core infrastructure (positive signal)
    if is_high_centrality and stability >= 0.8 and not has_reverts:
        rec = (
            f"Core infrastructure. This symbol is highly central "
            f"({blast.transitive_dependents} transitive dependents"
        )
        if domain_count > 1:
            rec += f" across {domains_str}"
        rec += (
            f") and has been stable (stability: {stability:.2f}). "
            "No action recommended — this is a healthy, load-bearing component. "
            "Monitor if churn increases."
        )
        return rec

    # High centrality, lower stability
    if is_high_centrality:
        rec = (
            f"This symbol has {blast.transitive_dependents} transitive dependents"
        )
        if domain_count > 1:
            rec += f" spanning {domains_str}"
        rec += (
            f". Stability is {stability:.2f}. Changes here have wide blast "
            f"radius — map affected domains before refactoring."
        )
        return rec

    # Null case — flagged by ranking but no concerning signals
    return (
        "This symbol was flagged due to relative ranking but shows no "
        "concerning signals. No action recommended."
    )


class BatchRiskAnalyzer:
    """
    Batch risk analyzer for repo-wide MRI assessment.

    Algorithm (5 steps per v1.1 spec):
    1. Global centrality computation (Rust, single pass)
    2. Temporal signal merge (Python, O(V))
    3. Composite scoring (Python, O(V))
    4. Ranking and selection with diversity constraints (Python, O(V log V))
    5. Detailed BFS on top-N only (Python, O(N*(V+E)))
    """

    def __init__(
        self,
        graph: Any,  # RustworkxDependencyGraph
        temporal_data: Optional[Dict[str, Any]] = None,
        revert_events: Optional[List[Any]] = None,
        oscillation_metrics: Optional[Dict[str, Any]] = None,
        zombie_matches: Optional[Dict[str, Any]] = None,
        domain_map: Optional[Dict[str, List[str]]] = None,
        git_service: Optional[Any] = None,
        top_n: int = 10,
        structural_weight: float = 0.4,
        temporal_weight: float = 0.6,
    ):
        self._graph = graph
        self._temporal_data = temporal_data or {}
        self._revert_events = revert_events or []
        self._oscillation_metrics = oscillation_metrics or {}
        self._zombie_matches = zombie_matches or {}
        self._domain_map = domain_map or {}
        self._git_service = git_service
        self._top_n = top_n
        self._structural_weight = structural_weight
        self._temporal_weight = temporal_weight

        # Build reverse domain map
        self._symbol_to_domain: Dict[str, str] = {}
        for domain, symbols in self._domain_map.items():
            for sid in symbols:
                self._symbol_to_domain[sid] = domain

        # Results
        self.findings: List[MRIFinding] = []
        self.fences: List[ChestertonFenceSummary] = []
        self.centrality_scores: Dict[str, float] = {}
        self.composite_scores: Dict[str, float] = {}

    def analyze(self) -> "BatchRiskAnalyzer":
        """Run the full 5-step batch analysis."""
        print("[MRI:BatchRisk] Step 1: Computing global centrality...", file=sys.stderr)
        betweenness, in_degree = self._compute_global_centrality()

        print("[MRI:BatchRisk] Step 2: Merging temporal signals...", file=sys.stderr)
        temporal_scores = self._merge_temporal_signals()

        print("[MRI:BatchRisk] Step 3: Computing composite scores...", file=sys.stderr)
        self._compute_composite_scores(betweenness, in_degree, temporal_scores)

        print("[MRI:BatchRisk] Step 4: Ranking and selecting top-N...", file=sys.stderr)
        candidates = self._rank_and_select()

        print(f"[MRI:BatchRisk] Step 5: Detailed BFS on top-{len(candidates)}...", file=sys.stderr)
        self._build_findings(candidates, betweenness, in_degree, temporal_scores)

        print("[MRI:BatchRisk] Step 6: Deduplicating findings by file...", file=sys.stderr)
        self.findings = deduplicate_findings_by_file(self.findings)

        print("[MRI:BatchRisk] Detecting Chesterton's Fences...", file=sys.stderr)
        self._detect_fences()

        print(f"[MRI:BatchRisk] Complete: {len(self.findings)} findings, "
              f"{len(self.fences)} fences", file=sys.stderr)
        return self

    # ─── Step 1: Global Centrality (Rust) ────────────────────────────

    def _compute_global_centrality(self) -> Tuple[Dict[str, float], Dict[str, float]]:
        """
        Compute betweenness_centrality and in_degree_centrality via Rustworkx.
        Both execute in Rust with GIL released.
        """
        betweenness: Dict[str, float] = {}
        in_degree: Dict[str, float] = {}

        if HAS_RUSTWORKX and hasattr(self._graph, '_graph') and isinstance(self._graph._graph, rx.PyDiGraph):
            raw_graph = self._graph._graph
            idx_to_symbol = self._graph._idx_to_symbol

            # Betweenness centrality - O(V*E) in Rust
            try:
                raw_betweenness = rx.betweenness_centrality(raw_graph)
                for idx, score in raw_betweenness.items():
                    sid = idx_to_symbol.get(idx)
                    if sid:
                        betweenness[sid] = score
            except Exception as e:
                print(f"[MRI:BatchRisk] Betweenness centrality failed: {e}", file=sys.stderr)

            # In-degree centrality
            num_nodes = raw_graph.num_nodes()
            for idx in raw_graph.node_indices():
                sid = idx_to_symbol.get(idx)
                if sid:
                    deg = raw_graph.in_degree(idx)
                    in_degree[sid] = deg / (num_nodes - 1) if num_nodes > 1 else 0.0
        else:
            # Fallback: use graph API
            print("[MRI:BatchRisk] Rustworkx not available, using fallback centrality", file=sys.stderr)
            for symbol_id, _ in self._graph.iter_symbols():
                dependents = self._graph.get_dependents(symbol_id)
                in_degree[symbol_id] = len(dependents) / max(self._graph.total_nodes - 1, 1)
                betweenness[symbol_id] = 0.0  # Cannot compute without rustworkx

        return betweenness, in_degree

    # ─── Step 2: Temporal Signal Merge ───────────────────────────────

    def _merge_temporal_signals(self) -> Dict[str, float]:
        """
        Look up temporal signals for each symbol: revert_risk, oscillation_index,
        zombie_status, stability_score. Returns temporal risk score per symbol.
        """
        temporal_scores: Dict[str, float] = {}

        # Build revert lookup: file -> revert count
        file_revert_count: Dict[str, int] = defaultdict(int)
        for event in self._revert_events:
            for f in getattr(event, 'affected_files', []):
                file_revert_count[f] += 1

        # Build oscillation lookup
        oscillation_lookup: Dict[str, float] = {}
        if isinstance(self._oscillation_metrics, dict):
            for key, metrics in self._oscillation_metrics.items():
                if hasattr(metrics, 'oscillation_index'):
                    oscillation_lookup[key] = metrics.oscillation_index
                elif isinstance(metrics, dict):
                    oscillation_lookup[key] = metrics.get('oscillation_index', 0.0)

        # Build zombie lookup
        zombie_files: Set[str] = set()
        if isinstance(self._zombie_matches, dict):
            for key, match in self._zombie_matches.items():
                zombie_files.add(key)

        for symbol_id, data in self._graph.iter_symbols():
            fp = data.get("file_path", "")

            # Revert risk (0.35 weight)
            revert_risk = min(file_revert_count.get(fp, 0) / 3.0, 1.0)

            # Oscillation (0.25 weight)
            osc = oscillation_lookup.get(symbol_id, 0.0)
            osc_risk = min(osc / 0.7, 1.0)  # Normalize to threshold

            # Zombie (0.20 weight)
            zombie_risk = 1.0 if fp in zombie_files or symbol_id in zombie_files else 0.0

            # Stability from temporal data (0.20 weight -> graph proxy)
            stability = self._temporal_data.get(symbol_id, {}).get('stability_score', 0.7) \
                if isinstance(self._temporal_data.get(symbol_id), dict) else 0.7
            graph_risk = 1.0 - stability

            # Composite temporal: revert 0.35, oscillation 0.25, zombie 0.20, graph 0.20
            temporal_score = (
                revert_risk * 0.35 +
                osc_risk * 0.25 +
                zombie_risk * 0.20 +
                graph_risk * 0.20
            )
            temporal_scores[symbol_id] = temporal_score

        return temporal_scores

    # ─── Step 3: Composite Scoring ───────────────────────────────────

    def _compute_composite_scores(
        self,
        betweenness: Dict[str, float],
        in_degree: Dict[str, float],
        temporal_scores: Dict[str, float],
    ) -> None:
        """
        Compute composite risk score per symbol:
        structural_score * 0.4 + temporal_score * 0.6

        Structural: betweenness(0.6) + in_degree(0.4)
        """
        # Normalize betweenness to [0, 1]
        max_btwn = max(betweenness.values()) if betweenness else 1.0
        max_btwn = max_btwn if max_btwn > 0 else 1.0

        max_in = max(in_degree.values()) if in_degree else 1.0
        max_in = max_in if max_in > 0 else 1.0

        for symbol_id, _ in self._graph.iter_symbols():
            btwn_norm = betweenness.get(symbol_id, 0.0) / max_btwn
            in_norm = in_degree.get(symbol_id, 0.0) / max_in

            structural = btwn_norm * 0.6 + in_norm * 0.4
            temporal = temporal_scores.get(symbol_id, 0.0)

            composite = structural * self._structural_weight + temporal * self._temporal_weight
            self.composite_scores[symbol_id] = composite

        self.centrality_scores = {
            sid: betweenness.get(sid, 0.0) for sid in self.composite_scores
        }

    # ─── Step 4: Ranking & Selection ─────────────────────────────────

    def _rank_and_select(self) -> List[str]:
        """
        Sort by composite score, apply diversity constraints:
        - no more than 3 findings from same domain
        - no more than 2 findings of same category
        """
        ranked = sorted(self.composite_scores.items(), key=lambda x: -x[1])

        selected: List[str] = []
        domain_counts: Dict[str, int] = defaultdict(int)
        max_per_domain = 3

        for symbol_id, score in ranked:
            if len(selected) >= self._top_n + 5:  # Extra buffer for BFS
                break

            domain = self._symbol_to_domain.get(symbol_id, "(root)")
            if domain_counts[domain] >= max_per_domain:
                continue

            domain_counts[domain] += 1
            selected.append(symbol_id)

        return selected

    # ─── Step 5: Detailed BFS + Finding Construction ─────────────────

    def _build_findings(
        self,
        candidates: List[str],
        betweenness: Dict[str, float],
        in_degree: Dict[str, float],
        temporal_scores: Dict[str, float],
    ) -> None:
        """Run detailed BFS on top-N and construct MRIFinding objects."""
        category_counts: Dict[FindingCategory, int] = defaultdict(int)
        finding_num = 0

        for symbol_id in candidates:
            if finding_num >= self._top_n:
                break

            # Determine category
            category = self._categorize_finding(symbol_id, temporal_scores)
            if category_counts[category] >= 2:
                # Try alternate category or skip
                alt = self._alternate_category(symbol_id, temporal_scores, category)
                if alt and category_counts[alt] < 2:
                    category = alt
                else:
                    continue

            finding_num += 1
            category_counts[category] += 1

            # BFS with parent pointers for chain reconstruction
            chain, depth = self._bfs_with_path(symbol_id)

            # Build finding
            data = self._graph.get_symbol(symbol_id)
            display_name = self._graph.get_display_name(symbol_id)
            fp = data.get("file_path", "") if data else ""
            domain = self._symbol_to_domain.get(symbol_id, "(root)")

            direct_deps = self._graph.get_dependents(symbol_id)
            transitive_deps = self._graph.get_transitive_dependents(symbol_id)
            affected_files = set()
            affected_domains = set()
            for dep in transitive_deps:
                dep_data = self._graph.get_symbol(dep)
                if dep_data:
                    if dep_data.get("file_path"):
                        affected_files.add(dep_data["file_path"])
                    dep_domain = self._symbol_to_domain.get(dep, "(root)")
                    affected_domains.add(dep_domain)

            score = self.composite_scores.get(symbol_id, 0.0)
            risk_level = self._score_to_risk_level(score)

            # Build evidence
            evidence = self._build_evidence(symbol_id, betweenness, in_degree)

            # Temporal context
            temp_score = temporal_scores.get(symbol_id, 0.0)
            revert_count = sum(
                1 for e in self._revert_events
                if fp in getattr(e, 'affected_files', [])
            )
            osc_val = 0.0
            if symbol_id in self._oscillation_metrics:
                m = self._oscillation_metrics[symbol_id]
                osc_val = m.oscillation_index if hasattr(m, 'oscillation_index') else m.get('oscillation_index', 0.0)

            is_zombie = symbol_id in self._zombie_matches or fp in self._zombie_matches

            temporal_ctx = TemporalContext(
                stability_score=1.0 - temp_score,
                revert_count=revert_count,
                oscillation_index=osc_val,
                is_zombie=is_zombie,
            )

            blast = BlastRadiusDetail(
                direct_dependents=len(direct_deps),
                transitive_dependents=len(transitive_deps),
                affected_files=sorted(affected_files)[:20],
                affected_domains=sorted(affected_domains),
                max_chain_depth=depth,
                dependency_chain=chain[:10],
            )

            # Build title
            title = self._build_title(display_name, blast, temporal_ctx, category)

            # Build recommendation
            recommendation = self._build_recommendation(category, blast, temporal_ctx)

            self.findings.append(MRIFinding(
                finding_id=f"F{finding_num:03d}",
                title=title,
                risk_level=risk_level,
                risk_score=score,
                symbol_id=symbol_id,
                file_path=fp,
                domain=domain,
                evidence=evidence,
                blast_radius=blast,
                temporal_context=temporal_ctx,
                recommendation=recommendation,
                category=category,
            ))

    def _bfs_with_path(self, symbol_id: str) -> Tuple[List[str], int]:
        """BFS with parent pointers for dependency chain reconstruction."""
        visited: Set[str] = set()
        parent: Dict[str, Optional[str]] = {symbol_id: None}
        queue = [(symbol_id, 0)]
        max_depth = 0

        while queue:
            current, depth = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            max_depth = max(max_depth, depth)

            if depth >= 10:
                continue

            for dep in self._graph.get_dependents(current):
                if dep not in visited:
                    parent[dep] = current
                    queue.append((dep, depth + 1))

        # Reconstruct longest chain
        if not visited:
            return [], 0

        # Find the deepest node
        deepest = symbol_id
        deepest_depth = 0
        queue2 = [(symbol_id, 0)]
        visited2: Set[str] = set()
        while queue2:
            current, depth = queue2.pop(0)
            if current in visited2:
                continue
            visited2.add(current)
            if depth > deepest_depth:
                deepest_depth = depth
                deepest = current
            if depth < 10:
                for dep in self._graph.get_dependents(current):
                    if dep not in visited2:
                        queue2.append((dep, depth + 1))

        # Reconstruct path from deepest back to root
        chain = []
        current = deepest
        while current is not None and len(chain) < 15:
            chain.append(self._graph.get_display_name(current))
            current = parent.get(current)
        chain.reverse()

        return chain, max_depth

    def _categorize_finding(
        self, symbol_id: str, temporal_scores: Dict[str, float]
    ) -> FindingCategory:
        """Determine the primary category for a finding."""
        data = self._graph.get_symbol(symbol_id)
        fp = data.get("file_path", "") if data else ""

        # Check zombie
        if symbol_id in self._zombie_matches or fp in self._zombie_matches:
            return FindingCategory.ZOMBIE

        # Check revert
        revert_count = sum(
            1 for e in self._revert_events
            if fp in getattr(e, 'affected_files', [])
        )
        if revert_count >= 2:
            return FindingCategory.REVERT_RISK

        # Check oscillation
        if symbol_id in self._oscillation_metrics:
            m = self._oscillation_metrics[symbol_id]
            is_flapping = m.is_flapping if hasattr(m, 'is_flapping') else m.get('is_flapping', False)
            if is_flapping:
                return FindingCategory.OSCILLATION

        # Check boundary violations
        for v in getattr(self, '_boundary_violations', []):
            if v.source_symbol == symbol_id or v.target_symbol == symbol_id:
                return FindingCategory.BOUNDARY_VIOLATION

        return FindingCategory.HIGH_CENTRALITY

    def _alternate_category(
        self, symbol_id: str, temporal_scores: Dict[str, float],
        exclude: FindingCategory
    ) -> Optional[FindingCategory]:
        """Find an alternate category if primary is at capacity."""
        if exclude != FindingCategory.HIGH_CENTRALITY:
            return FindingCategory.HIGH_CENTRALITY
        return FindingCategory.DEEP_CHAIN

    def _score_to_risk_level(self, score: float) -> str:
        """Convert composite score to risk level string."""
        if score >= 0.7:
            return "CRITICAL"
        elif score >= 0.4:
            return "HIGH"
        else:
            return "MEDIUM"

    def _build_evidence(
        self, symbol_id: str,
        betweenness: Dict[str, float],
        in_degree: Dict[str, float],
    ) -> List[Evidence]:
        """Build evidence list for a finding."""
        evidence = []
        data = self._graph.get_symbol(symbol_id)
        fp = data.get("file_path", "") if data else ""

        # Structural evidence
        btwn = betweenness.get(symbol_id, 0.0)
        if btwn > 0:
            evidence.append(Evidence(
                evidence_type="risk_score",
                description=f"Betweenness centrality: {btwn:.4f} (structural bottleneck score)",
                score=btwn,
            ))

        in_deg = in_degree.get(symbol_id, 0.0)
        dependents = self._graph.get_dependents(symbol_id)
        evidence.append(Evidence(
            evidence_type="graph_edge",
            description=f"{len(dependents)} direct dependents (in-degree centrality: {in_deg:.4f})",
            score=in_deg,
            file_path=fp,
        ))

        # Temporal evidence
        for event in self._revert_events:
            if fp in getattr(event, 'affected_files', []):
                evidence.append(Evidence(
                    evidence_type="commit",
                    description=f"Affected by revert: {getattr(event, 'reason', 'unknown')}",
                    commit_hash=getattr(event, 'revert_commit', None),
                    file_path=fp,
                ))

        return evidence

    def _build_title(
        self, name: str, blast: BlastRadiusDetail,
        temporal: TemporalContext, category: FindingCategory
    ) -> str:
        """Build a one-line finding title."""
        parts = [name]

        if blast.transitive_dependents > 0:
            parts.append(f"has {blast.transitive_dependents} downstream dependents")

        if temporal.revert_count > 0:
            parts.append(f"was reverted {temporal.revert_count} time(s)")

        if temporal.is_zombie:
            parts.append("reintroduces previously reverted code")

        if temporal.oscillation_index > 0.7:
            parts.append(f"oscillation index {temporal.oscillation_index:.2f}")

        return " — ".join(parts[:3])

    def _build_recommendation(
        self, category: FindingCategory,
        blast: BlastRadiusDetail,
        temporal: TemporalContext,
    ) -> str:
        """Build a signal-driven recommendation specific to this finding's data."""
        return generate_recommendation(category, blast, temporal)

    # ─── Chesterton's Fence Detection ────────────────────────────────

    def _detect_fences(self) -> None:
        """
        Detect Chesterton's Fences: load-bearing legacy code.

        Three signals:
        1. Commit message keyword expansion
        2. Ancient load-bearing files (>5yr untouched, >10 dependents)
        3. Deletion-attempted-and-reverted files
        """
        file_info = self._collect_file_info()
        raw_fences: List[ChestertonFenceSummary] = []

        # Signal 3: Deletion-reverted (highest priority)
        deletion_reverted_files = self._find_deletion_reverted_files()

        # Signal 2: Ancient load-bearing (cross-signal join)
        ancient_load_bearing = self._find_ancient_load_bearing(file_info)

        # Signal 1: Keyword matches
        keyword_matches = self._find_keyword_fences(file_info)

        # Merge signals (priority: deletion > ancient > keyword)
        seen_files: Set[str] = set()

        for fp, commit in deletion_reverted_files.items():
            info = file_info.get(fp, {})
            age = info.get("age_years", 0.0)
            deps = info.get("dependent_count", 0)
            if deps < 1:
                continue
            score = ChestertonFenceSummary.compute_fence_score(
                age, deps, FenceSignalType.DELETION_REVERTED
            )
            raw_fences.append(ChestertonFenceSummary(
                file_path=fp,
                age_years=age,
                last_modified=info.get("last_modified", datetime.now(timezone.utc)),
                dependent_count=deps,
                signal_type=FenceSignalType.DELETION_REVERTED,
                fence_score=score,
                deletion_commit=commit,
                deletion_reverted=True,
                introducing_commit=info.get("first_commit"),
                introducing_message=info.get("first_message"),
                affected_domains=info.get("domains", []),
            ))
            seen_files.add(fp)

        for fp, info in ancient_load_bearing.items():
            if fp in seen_files:
                continue
            age = info.get("age_years", 0.0)
            deps = info.get("dependent_count", 0)
            score = ChestertonFenceSummary.compute_fence_score(
                age, deps, FenceSignalType.ANCIENT_LOAD_BEARING
            )
            raw_fences.append(ChestertonFenceSummary(
                file_path=fp,
                age_years=age,
                last_modified=info.get("last_modified", datetime.now(timezone.utc)),
                dependent_count=deps,
                signal_type=FenceSignalType.ANCIENT_LOAD_BEARING,
                fence_score=score,
                introducing_commit=info.get("first_commit"),
                introducing_message=info.get("first_message"),
                keyword_match=info.get("keyword"),
                affected_domains=info.get("domains", []),
            ))
            seen_files.add(fp)

        for fp, info in keyword_matches.items():
            if fp in seen_files:
                continue
            age = info.get("age_years", 0.0)
            deps = info.get("dependent_count", 0)
            if deps < 1:
                continue
            score = ChestertonFenceSummary.compute_fence_score(
                age, deps, FenceSignalType.KEYWORD_MATCH
            )
            raw_fences.append(ChestertonFenceSummary(
                file_path=fp,
                age_years=age,
                last_modified=info.get("last_modified", datetime.now(timezone.utc)),
                dependent_count=deps,
                signal_type=FenceSignalType.KEYWORD_MATCH,
                fence_score=score,
                introducing_commit=info.get("first_commit"),
                introducing_message=info.get("first_message"),
                keyword_match=info.get("keyword"),
                affected_domains=info.get("domains", []),
            ))
            seen_files.add(fp)

        # Top-5 by fence_score (v1.4 curation rule)
        raw_fences.sort(key=lambda f: -f.fence_score)
        self.fences = raw_fences[:5]

    def _collect_file_info(self) -> Dict[str, Dict[str, Any]]:
        """Collect file-level info from graph and git."""
        file_info: Dict[str, Dict[str, Any]] = {}

        # Collect dependent counts per file from graph
        file_dependents: Dict[str, int] = defaultdict(int)
        file_domains: Dict[str, Set[str]] = defaultdict(set)

        for symbol_id, data in self._graph.iter_symbols():
            fp = data.get("file_path", "")
            if not fp:
                continue
            deps = self._graph.get_dependents(symbol_id)
            file_dependents[fp] += len(deps)
            domain = self._symbol_to_domain.get(symbol_id, "(root)")
            file_domains[fp].add(domain)

        # Get file ages from git if available
        now = datetime.now(timezone.utc)
        for fp in file_dependents:
            info: Dict[str, Any] = {
                "dependent_count": file_dependents[fp],
                "domains": sorted(file_domains.get(fp, set())),
                "age_years": 0.0,
                "last_modified": now,
            }

            if self._git_service:
                try:
                    commits = self._git_service.get_file_commits(fp, limit=1)
                    if commits:
                        last_commit = commits[0]
                        last_dt = last_commit.committed_datetime
                        if last_dt.tzinfo is None:
                            last_dt = last_dt.replace(tzinfo=timezone.utc)
                        info["last_modified"] = last_dt
                        info["age_years"] = (now - last_dt).days / 365.25

                    # Get first commit for this file
                    all_commits = self._git_service.get_file_commits(fp, limit=500)
                    if all_commits:
                        first = all_commits[-1]
                        info["first_commit"] = first.hexsha
                        info["first_message"] = first.message.split("\n")[0][:100]
                except Exception:
                    pass

            file_info[fp] = info

        return file_info

    def _find_deletion_reverted_files(self) -> Dict[str, str]:
        """Find files whose deletion was attempted and then reverted.

        In a revert commit, the diff is the INVERSE of the original commit:
        - A file DELETED by the original appears as 'A' (re-added) in the revert
        - A file ADDED by the original appears as 'D' (removed) in the revert

        We want "deletion-attempted-and-reverted": files that were deleted in
        the original commit and restored by the revert.  Those show up as 'A'
        in the revert commit's ``affected_file_changes``.
        """
        deletion_reverted: Dict[str, str] = {}

        for event in self._revert_events:
            changes = getattr(event, 'affected_file_changes', None)
            if changes and isinstance(changes, dict):
                for fp, change_type in changes.items():
                    # 'A' in the revert = file was deleted by the original
                    # and restored by the revert → deletion attempted & reverted
                    if change_type in ('A', 'ADD', 'added'):
                        deletion_reverted[fp] = getattr(event, 'revert_commit', '')

        return deletion_reverted

    def _find_ancient_load_bearing(
        self, file_info: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Dict[str, Any]]:
        """Find files untouched >5 years with >10 dependents."""
        results: Dict[str, Dict[str, Any]] = {}
        for fp, info in file_info.items():
            if info.get("age_years", 0) >= 5 and info.get("dependent_count", 0) >= 10:
                results[fp] = info
        return results

    def _find_keyword_fences(
        self, file_info: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Dict[str, Any]]:
        """Find files with fence-indicating keywords in commit messages.

        Uses word-boundary matching to avoid false positives like
        "debug" matching the keyword "bug".
        """
        import re
        # Pre-compile word-boundary patterns for each keyword
        keyword_patterns = {
            kw: re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE)
            for kw in FENCE_COMMIT_KEYWORDS
        }

        results: Dict[str, Dict[str, Any]] = {}
        for fp, info in file_info.items():
            msg = info.get("first_message") or ""
            for kw, pattern in keyword_patterns.items():
                if pattern.search(msg):
                    info["keyword"] = kw
                    results[fp] = info
                    break
        return results
