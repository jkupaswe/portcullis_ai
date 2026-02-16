"""Deep history temporal analysis functions (Step 2)."""
from .hotspot_velocity import compute_hotspot_velocity, HotspotTrajectory, HotspotVelocityResult
from .coupling_drift import compute_coupling_drift, PackagePairDrift, CouplingDriftResult
from .cycle_evolution import compute_cycle_evolution, CycleState, CycleEvolutionResult
from .structural_reverts import compute_structural_reverts, StructuralRevert, StructuralRevertResult
from .boundary_stability import compute_boundary_stability, BoundaryAge, BoundaryStabilityResult
from .coupling_concentration import compute_coupling_concentration, GodObjectCandidate, CouplingConcentrationResult
from .inheritance_impact import compute_inheritance_impact_drift, InheritanceChainMetrics, InheritanceImpactResult
from .symbol_stability import compute_symbol_stability, SymbolStabilityProfile, SymbolStabilityResult
from .report import generate_report, format_report_text, DeepHistoryReport

__all__ = [
    "compute_hotspot_velocity", "HotspotTrajectory", "HotspotVelocityResult",
    "compute_coupling_drift", "PackagePairDrift", "CouplingDriftResult",
    "compute_cycle_evolution", "CycleState", "CycleEvolutionResult",
    "compute_structural_reverts", "StructuralRevert", "StructuralRevertResult",
    "compute_boundary_stability", "BoundaryAge", "BoundaryStabilityResult",
    "compute_coupling_concentration", "GodObjectCandidate", "CouplingConcentrationResult",
    "compute_inheritance_impact_drift", "InheritanceChainMetrics", "InheritanceImpactResult",
    "compute_symbol_stability", "SymbolStabilityProfile", "SymbolStabilityResult",
    "generate_report", "format_report_text", "DeepHistoryReport",
]
