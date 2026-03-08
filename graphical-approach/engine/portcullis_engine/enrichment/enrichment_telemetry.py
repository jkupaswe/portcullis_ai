"""
Enrichment Telemetry — Metrics for Tree-sitter edge classification.

Accumulates metrics during a single graph construction pass.
Create one per _build_graph_from_index() call. Log the summary at completion.
Each concurrent worker gets its own instance — do NOT share across workers.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from collections import Counter

logger = logging.getLogger(__name__)


@dataclass
class EnrichmentTelemetry:
    """
    Accumulates metrics during a single graph construction pass.

    Create one per _build_graph_from_index() call. Discard after.
    Each concurrent worker gets its own instance — do NOT share across workers.
    """

    # ── Edge classification counters ─────────────────────────────────────
    edges_total: int = 0
    edges_tree_sitter_classified: int = 0
    edges_heuristic_fallback: int = 0
    edges_by_type: Counter = field(default_factory=Counter)

    # ── Soft retry counters ──────────────────────────────────────────────
    soft_retry_attempts: int = 0
    soft_retry_successes: int = 0

    # ── AST cache performance ────────────────────────────────────────────
    cache_hits: int = 0
    cache_misses: int = 0
    cache_evictions: int = 0

    # ── Parse timing ─────────────────────────────────────────────────────
    files_parsed: int = 0
    total_parse_time_ms: float = 0.0

    # ── Error tracking ───────────────────────────────────────────────────
    files_unreadable: int = 0
    files_unsupported_language: int = 0
    files_parse_errors: int = 0
    tsx_fallback_used: int = 0

    def record_classification(self, edge_type: str, source: str):
        """Record a single edge classification."""
        self.edges_total += 1
        self.edges_by_type[edge_type] += 1
        if source == "tree_sitter":
            self.edges_tree_sitter_classified += 1
        else:
            self.edges_heuristic_fallback += 1

    def record_parse(self, elapsed_ms: float):
        """Record a file parse operation."""
        self.files_parsed += 1
        self.total_parse_time_ms += elapsed_ms

    def record_cache_hit(self):
        self.cache_hits += 1

    def record_cache_miss(self):
        self.cache_misses += 1

    def record_cache_eviction(self):
        self.cache_evictions += 1

    def record_soft_retry(self, succeeded: bool):
        self.soft_retry_attempts += 1
        if succeeded:
            self.soft_retry_successes += 1

    @property
    def tree_sitter_coverage_pct(self) -> float:
        """Percentage of edges classified by Tree-sitter vs heuristic."""
        if self.edges_total == 0:
            return 0.0
        return (self.edges_tree_sitter_classified / self.edges_total) * 100

    @property
    def cache_hit_rate_pct(self) -> float:
        """Cache hit rate as percentage."""
        total_lookups = self.cache_hits + self.cache_misses
        if total_lookups == 0:
            return 0.0
        return (self.cache_hits / total_lookups) * 100

    @property
    def avg_parse_time_ms(self) -> float:
        """Average parse time per file in milliseconds."""
        if self.files_parsed == 0:
            return 0.0
        return self.total_parse_time_ms / self.files_parsed

    def log_summary(self, log: logging.Logger, repo_root: str = ""):
        """Log the complete telemetry summary at graph build completion."""
        log.info(
            f"[Enrichment Telemetry] repo={repo_root} "
            f"edges_total={self.edges_total} "
            f"tree_sitter={self.edges_tree_sitter_classified} "
            f"heuristic={self.edges_heuristic_fallback} "
            f"coverage={self.tree_sitter_coverage_pct:.1f}%"
        )
        log.info(
            f"[Enrichment Telemetry] edge_types={dict(self.edges_by_type)}"
        )
        log.info(
            f"[Enrichment Telemetry] "
            f"files_parsed={self.files_parsed} "
            f"avg_parse_ms={self.avg_parse_time_ms:.1f} "
            f"cache_hit_rate={self.cache_hit_rate_pct:.1f}% "
            f"cache_evictions={self.cache_evictions}"
        )
        if self.soft_retry_attempts > 0:
            log.info(
                f"[Enrichment Telemetry] "
                f"soft_retries={self.soft_retry_attempts} "
                f"retry_successes={self.soft_retry_successes}"
            )
        if self.files_unreadable > 0 or self.files_unsupported_language > 0:
            log.warning(
                f"[Enrichment Telemetry] "
                f"files_unreadable={self.files_unreadable} "
                f"unsupported_language={self.files_unsupported_language} "
                f"parse_errors={self.files_parse_errors} "
                f"tsx_fallback={self.tsx_fallback_used}"
            )

        # Alert on low coverage
        if self.edges_total > 0 and self.tree_sitter_coverage_pct < 80:
            log.warning(
                f"[Enrichment Telemetry] LOW COVERAGE: Only "
                f"{self.tree_sitter_coverage_pct:.1f}% of edges classified by "
                f"Tree-sitter. Expected >90%. Check for missing column data, "
                f"unsupported languages, or grammar changes."
            )
