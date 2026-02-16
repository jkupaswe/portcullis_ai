"""Deep history temporal analysis pipeline."""
from .sampler import CommitInfo, SamplingConfig, sample_commits
from .snapshot import (
    EdgeProvenance,
    GraphSnapshot,
    ProjectConfig,
    SnapshotMetrics,
    compute_edge_provenance,
    extract_metrics,
)
from .runner import DeepHistoryConfig, run_snapshot_pipeline, auto_detect_projects

__all__ = [
    "CommitInfo",
    "SamplingConfig",
    "sample_commits",
    "EdgeProvenance",
    "GraphSnapshot",
    "ProjectConfig",
    "SnapshotMetrics",
    "compute_edge_provenance",
    "extract_metrics",
    "DeepHistoryConfig",
    "run_snapshot_pipeline",
    "auto_detect_projects",
]
