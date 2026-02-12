"""
Breaking Change Risk Engine - Multi-Signal Risk Assessment.

Formula: Risk = log₁₀(dependents+1) × InteractionMult × HistoryMult

No magic numbers - clear, justifiable multipliers.
"""
import math
from typing import Dict, List, Optional, Any, Set, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

from models.temporal_schemas import ChangeType
from services.graph import RustworkxDependencyGraph
from .zombie_detector import ZombieDetector, ZombieMatch
from .schemas import RiskLevel, BreakingChangeAssessment


class BreakingChangeRiskEngine:
    """
    Multi-signal risk assessment engine.
    
    Formula:
        Risk = BaseImpact × InteractionMultiplier × HistoryMultiplier
    
    Where:
        BaseImpact = log₁₀(total_dependents + 1)
            - 0 deps → 0
            - 10 deps → 1
            - 100 deps → 2
        
        InteractionMultiplier:
            - has_subclasses → 2.0 (inheritance breaks cascade)
            - call_sites only → 1.0 (standard)
            - only_imports → 0.5 (often just re-exports)
        
        HistoryMultiplier:
            - is_zombie → ∞ (CRITICAL block)
            - stability < 0.3 → 1.5 (volatile code)
            - recent_revert → 1.3 (trouble in last 90 days)
    """
    
    # Interaction multipliers (justified, not magic)
    SUBCLASS_MULTIPLIER = 2.0      # Breaking base class cascades to all children
    CONTRACT_SURFACE_MULTIPLIER = 1.8  # Parameter/return type changes often break callers
    CALL_MULTIPLIER = 1.0          # Standard call-site breakage
    IMPORT_ONLY_MULTIPLIER = 0.5   # Imports often just re-export
    TYPE_REF_MULTIPLIER = 0.3      # Type annotations rarely break runtime
    
    # History multipliers
    VOLATILE_MULTIPLIER = 1.5      # stability < 0.3 = risky
    RECENT_REVERT_MULTIPLIER = 1.3 # reverted in last 90 days
    
    # Risk level thresholds (adjusted for realistic scenarios)
    CRITICAL_THRESHOLD = 3.0       # 1000+ deps or major inheritance
    HIGH_THRESHOLD = 1.5           # 30+ deps or subclasses present
    MEDIUM_THRESHOLD = 0.7         # 5+ deps
    LOW_THRESHOLD = 0.3            # 1-4 deps
    
    def __init__(
        self,
        graph: RustworkxDependencyGraph,
        zombie_detector: Optional[ZombieDetector] = None,
        sentinel_service=None
    ):
        self.graph = graph
        self.zombie_detector = zombie_detector or ZombieDetector()
        self.sentinel = sentinel_service
    
    async def assess_change(
        self,
        symbol_id: str,
        change_type: ChangeType,
        symbol_content: Optional[str] = None
    ) -> BreakingChangeAssessment:
        """
        Assess risk of changing a symbol.
        
        Args:
            symbol_id: SCIP symbol ID
            change_type: Type of change (DELETED, SIGNATURE_CHANGED, etc.)
            symbol_content: Optional content for zombie detection
            
        Returns:
            BreakingChangeAssessment with full risk analysis (JSON-ready)
        """
        # === Step 1: Gather dependency data ===
        direct_deps = self.graph.get_dependents(symbol_id)
        transitive_deps = self._get_transitive_dependents(symbol_id)
        subclasses = self.graph.get_subclasses(symbol_id)
        
        # Count by edge type
        edge_counts = self._count_edges_by_type(symbol_id)
        
        # === Step 2: Calculate Base Impact ===
        # CRITICAL FIX: Subclasses ARE dependents - they depend on the base class
        # Include them in the total for proper impact calculation
        total_dependents = len(transitive_deps) + len(subclasses)
        base_impact = math.log10(total_dependents + 1)
        
        # === Step 3: Calculate Interaction Multiplier ===
        # Aggregate edge types into broader categories for risk calculation:
        # call-like = call + instantiation + argument
        # contract-surface = parameter_type + return_type (breaks callers)
        # type-ref-like = type_reference + implementation (body-internal)
        call_like_count = (
            edge_counts.get("call", 0)
            + edge_counts.get("instantiation", 0)
            + edge_counts.get("argument", 0)
        )
        contract_surface_count = (
            edge_counts.get("parameter_type", 0)
            + edge_counts.get("return_type", 0)
        )
        type_ref_like_count = (
            edge_counts.get("type_reference", 0)
            + edge_counts.get("implementation", 0)
        )
        interaction_mult = self._calculate_interaction_multiplier(
            subclass_count=len(subclasses),
            call_count=call_like_count,
            import_count=edge_counts.get("import", 0),
            type_ref_count=type_ref_like_count,
            contract_surface_count=contract_surface_count,
            change_type=change_type
        )
        
        # === Step 4: Zombie Detection ===
        zombie_match = None
        is_zombie = False
        if symbol_content:
            match = self.zombie_detector.check_zombie(symbol_content)
            if match:
                is_zombie = True
                zombie_match = {
                    "revert_commit": match.original_revert_commit,
                    "reason": match.revert_reason,
                    "similarity": match.similarity
                }
        
        # === Step 5: Calculate History Multiplier ===
        history_mult, stability_score = await self._calculate_history_multiplier(
            symbol_id, is_zombie
        )
        
        # === Step 6: Compute Final Score ===
        if is_zombie:
            risk_score = float('inf')
            risk_level = RiskLevel.CRITICAL
            breaking_reason = (
                f"⚠️ ZOMBIE CODE: This matches code reverted in commit "
                f"{zombie_match['revert_commit'][:8]}. "
                f"Reason: {zombie_match['reason']}"
            )
        else:
            risk_score = base_impact * interaction_mult * history_mult
            risk_level = self._score_to_level(risk_score, len(subclasses))
            breaking_reason = self._generate_reason(
                symbol_id, change_type, len(subclasses), 
                len(direct_deps), total_dependents
            )
        
        # === Step 7: Get Critical Paths (Top 5 affected files) ===
        critical_paths = self._get_affected_files(transitive_deps, limit=5)
        
        return BreakingChangeAssessment(
            symbol_id=symbol_id,
            display_name=self.graph.get_display_name(symbol_id),
            change_type=change_type.value if hasattr(change_type, 'value') else str(change_type),
            risk_level=risk_level.value,
            risk_score=risk_score if risk_score != float('inf') else 999.0,
            breaking_reason=breaking_reason,
            direct_dependents_count=len(direct_deps),
            transitive_dependents_count=total_dependents,
            subclass_count=len(subclasses),
            is_zombie=is_zombie,
            zombie_match=zombie_match,
            stability_score=stability_score,
            critical_paths=critical_paths,
            signals={
                "base_impact": round(base_impact, 3),
                "interaction_multiplier": interaction_mult,
                "history_multiplier": history_mult,
                "edge_counts": edge_counts,
                "subclasses_sample": subclasses[:3]
            }
        )
    
    def _calculate_interaction_multiplier(
        self,
        subclass_count: int,
        call_count: int,
        import_count: int,
        type_ref_count: int,
        contract_surface_count: int = 0,
        change_type: ChangeType = ChangeType.MODIFIED,
    ) -> float:
        """
        Calculate severity multiplier based on HOW the symbol is used.

        Contract surface edges (parameter_type + return_type) are weighted
        higher than body-internal type references because parameter/return
        type changes break downstream callers.
        """
        # Subclasses are the most severe - breaking cascades
        if subclass_count > 0:
            return self.SUBCLASS_MULTIPLIER

        # Change type affects base severity
        if change_type == ChangeType.DELETED:
            base = 1.5
        elif change_type == ChangeType.SIGNATURE_CHANGED:
            base = 1.2
        else:
            base = 1.0

        # Call sites = functional dependency (includes instantiation)
        if call_count > 0:
            return base * self.CALL_MULTIPLIER

        # Contract surface edges (parameter_type, return_type) — higher risk
        # than body-internal type refs. A parameter type change breaks every
        # caller; a return type change breaks every consumer.
        if contract_surface_count > 0:
            return base * self.CONTRACT_SURFACE_MULTIPLIER

        # Import-only is less severe
        if import_count > 0 and call_count == 0:
            return base * self.IMPORT_ONLY_MULTIPLIER

        # Body-internal type references only
        if type_ref_count > 0:
            return base * self.TYPE_REF_MULTIPLIER

        return base
    
    async def _calculate_history_multiplier(
        self,
        symbol_id: str,
        is_zombie: bool
    ) -> Tuple[float, float]:
        """
        Calculate temporal signals from Sentinel.
        
        Returns:
            (multiplier, stability_score)
        """
        if is_zombie:
            return float('inf'), 0.0
        
        stability_score = 1.0
        multiplier = 1.0
        
        if not self.sentinel:
            return multiplier, stability_score
        
        try:
            # Get oscillation metrics
            if hasattr(self.sentinel, 'oscillation_tracker'):
                osc = self.sentinel.oscillation_tracker.calculate_oscillation(symbol_id)
                stability_score = 1.0 - min(osc.oscillation_index, 1.0)
                
                if stability_score < 0.3:
                    multiplier = self.VOLATILE_MULTIPLIER
            
            # Check recent reverts
            if hasattr(self.sentinel, 'get_revert_history'):
                reverts = await self.sentinel.get_revert_history(
                    symbol_name=symbol_id, limit=5
                )
                if reverts:
                    days_since = (datetime.now(timezone.utc) - reverts[0].timestamp).days
                    if days_since < 90:
                        multiplier = max(multiplier, self.RECENT_REVERT_MULTIPLIER)
        except Exception:
            pass
        
        return multiplier, stability_score
    
    def _score_to_level(self, score: float, subclass_count: int) -> RiskLevel:
        """
        Map numeric score to risk level.
        
        IMPORTANT: Subclasses provide a MINIMUM risk floor.
        A class with subclasses is inherently risky regardless of score.
        """
        # Subclasses provide a minimum risk floor
        # Even with 0 other dependents, having subclasses means HIGH risk
        if subclass_count > 0:
            # Apply boost to score
            score = score * 1.5
            
            # Enforce minimum based on subclass count
            # 1+ subclasses = at least HIGH
            # This is the key fix: subclasses alone warrant HIGH risk
            if subclass_count >= 5:
                return RiskLevel.CRITICAL
            elif subclass_count >= 1:
                # With subclasses, minimum is HIGH unless score pushes to CRITICAL
                if score >= self.CRITICAL_THRESHOLD:
                    return RiskLevel.CRITICAL
                return RiskLevel.HIGH
        
        # Standard threshold mapping for non-inheritance cases
        if score >= self.CRITICAL_THRESHOLD:
            return RiskLevel.CRITICAL
        elif score >= self.HIGH_THRESHOLD:
            return RiskLevel.HIGH
        elif score >= self.MEDIUM_THRESHOLD:
            return RiskLevel.MEDIUM
        elif score >= self.LOW_THRESHOLD:
            return RiskLevel.LOW
        else:
            return RiskLevel.NONE
    
    def _generate_reason(
        self,
        symbol_id: str,
        change_type: ChangeType,
        subclass_count: int,
        direct_count: int,
        transitive_count: int
    ) -> str:
        """Generate human-readable breaking reason."""
        display_name = self.graph.get_display_name(symbol_id)
        
        if subclass_count > 0:
            return f"Modifies base class `{display_name}` with {subclass_count} subclass(es)"
        
        if change_type == ChangeType.DELETED:
            return f"Deletes `{display_name}` used by {direct_count} direct dependent(s)"
        
        if change_type == ChangeType.SIGNATURE_CHANGED:
            return f"Changes signature of `{display_name}` with {transitive_count} transitive dependent(s)"
        
        return f"Modifies `{display_name}` with {transitive_count} transitive dependent(s)"
    
    def _get_transitive_dependents(self, symbol_id: str) -> Set[str]:
        """Get all transitive dependents via BFS."""
        visited = set()
        queue = [symbol_id]
        
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            
            # Stop at external nodes (boundary)
            symbol_data = self.graph.get_symbol(current)
            if symbol_data and symbol_data.get("category") == "external":
                continue
            
            for dep in self.graph.get_dependents(current):
                if dep not in visited:
                    queue.append(dep)
        
        visited.discard(symbol_id)
        return visited
    
    def _count_edges_by_type(self, symbol_id: str) -> Dict[str, int]:
        """Count incoming edges by dependency type."""
        counts: Dict[str, int] = {}

        for source, target, data in self.graph.iter_dependencies():
            if target == symbol_id:
                dep_type = data.get("dependency_type", "reference")
                counts[dep_type] = counts.get(dep_type, 0) + 1

        return counts
    
    def _get_affected_files(self, dependents: Set[str], limit: int = 5) -> List[str]:
        """Get top N affected files."""
        files = set()
        for dep in dependents:
            symbol_data = self.graph.get_symbol(dep)
            if symbol_data and symbol_data.get("file_path"):
                files.add(symbol_data["file_path"])
        
        return sorted(files)[:limit]