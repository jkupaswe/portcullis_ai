"""
Living Legend Risk Assessor.

The core risk assessment engine that combines:
- Revert detection
- Oscillation tracking  
- Semantic diff analysis
- Graph-based dependency context
- LLM-powered insights
"""
import sys
import re
from typing import Dict, List, Optional, Set, Any, Tuple
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass

from models.sentinel_schemas import (
    RiskLevel, RiskAssessment, RevertEvent, RevertType,
    OscillationMetrics, SymbolEvent, ChangeClassification,
    StructuralSignature, compute_structural_hash
)
from services.git_service import GitService
from services.llm_service import LLMService
from services.graph import NetworkXDependencyGraph, RustworkxDependencyGraph
from .revert_detector import RevertDetector
from .oscillation_tracker import OscillationTracker


@dataclass
class PatchAnalysis:
    """Analysis of a proposed patch."""
    file_path: str
    affected_symbols: List[str]
    structural_hashes: Dict[str, str]  # symbol -> hash
    added_lines: List[str]
    removed_lines: List[str]
    change_classifications: Dict[str, ChangeClassification]


class LivingLegendAssessor:
    """
    The Living Legend - Temporal Risk Assessment Engine.
    
    Combines multiple signals to assess the risk of proposed changes:
    1. Historical reverts (explicit and implicit)
    2. Oscillation patterns (flapping code)
    3. Semantic similarity to rejected changes (zombies)
    4. Graph centrality (hotspots and dependencies)
    5. LLM-powered contextual insights
    """
    
    # Risk weights
    REVERT_WEIGHT = 0.35
    OSCILLATION_WEIGHT = 0.25
    ZOMBIE_WEIGHT = 0.20
    GRAPH_WEIGHT = 0.20
    
    def __init__(
        self,
        git_service: GitService,
        revert_detector: RevertDetector,
        oscillation_tracker: OscillationTracker,
        llm_service: Optional[LLMService] = None,
        dependency_graph: Optional[RustworkxDependencyGraph] = None
    ):
        self.git_service = git_service
        self.revert_detector = revert_detector
        self.oscillation_tracker = oscillation_tracker
        self.llm_service = llm_service
        self.dependency_graph = dependency_graph
        
        # Cache of structural signatures from reverted commits
        self._reverted_signatures: Dict[str, StructuralSignature] = {}
    
    async def analyze_patch_risk(
        self,
        file_path: str,
        diff_content: str,
        include_llm_insight: bool = True
    ) -> RiskAssessment:
        """
        Analyze the risk of a proposed patch.
        
        Args:
            file_path: Path to the file being modified
            diff_content: Unified diff content
            include_llm_insight: Whether to generate LLM insight
            
        Returns:
            Complete RiskAssessment with warnings and recommendations
        """
        print(f"[LivingLegend] Analyzing risk for {file_path}", file=sys.stderr)
        
        # Parse the patch
        patch = self._parse_patch(file_path, diff_content)
        
        # Calculate component risks
        revert_risk, matching_reverts = await self._assess_revert_risk(patch)
        oscillation_risk, oscillation_metrics = self._assess_oscillation_risk(patch)
        zombie_risk, is_zombie = await self._detect_zombie_pattern(patch)
        graph_risk, dependent_count, is_hotspot = self._assess_graph_risk(patch)
        
        # Combine into overall risk score
        risk_score = (
            revert_risk * self.REVERT_WEIGHT +
            oscillation_risk * self.OSCILLATION_WEIGHT +
            zombie_risk * self.ZOMBIE_WEIGHT +
            graph_risk * self.GRAPH_WEIGHT
        )
        
        # Determine risk level
        risk_level = self._score_to_level(risk_score, matching_reverts, is_zombie)
        
        # Generate warnings and recommendations
        warnings, recommendations = self._generate_guidance(
            risk_level, matching_reverts, oscillation_metrics, 
            is_zombie, is_hotspot, dependent_count
        )
        
        # Generate LLM insight if available
        insight = ""
        if include_llm_insight and self.llm_service:
            insight = await self._generate_llm_insight(
                patch, matching_reverts, oscillation_metrics, risk_level
            )
        
        return RiskAssessment(
            risk_level=risk_level,
            risk_score=risk_score,
            oscillation_risk=oscillation_risk,
            revert_risk=revert_risk,
            churn_risk=oscillation_metrics.friction_churn if oscillation_metrics else 0.0,
            graph_centrality_risk=graph_risk,
            matching_reverts=matching_reverts,
            oscillation_metrics=oscillation_metrics,
            zombie_pattern=is_zombie,
            warnings=warnings,
            recommendations=recommendations,
            dependent_count=dependent_count,
            is_hotspot=is_hotspot,
            insight=insight
        )
    
    def _parse_patch(self, file_path: str, diff_content: str) -> PatchAnalysis:
        """Parse a unified diff into structured analysis."""
        added_lines = []
        removed_lines = []
        
        for line in diff_content.split('\n'):
            if line.startswith('+') and not line.startswith('+++'):
                added_lines.append(line[1:])
            elif line.startswith('-') and not line.startswith('---'):
                removed_lines.append(line[1:])
        
        # Extract affected symbols (simplified - real impl uses Tree-sitter)
        affected_symbols = self._extract_affected_symbols(
            file_path, added_lines, removed_lines
        )
        
        # Compute structural hashes
        structural_hashes = {}
        for symbol in affected_symbols:
            # Hash the added content relevant to this symbol
            content = '\n'.join(added_lines)
            structural_hashes[symbol] = compute_structural_hash(content)
        
        # Classify changes
        classifications = self._classify_changes(added_lines, removed_lines)
        
        return PatchAnalysis(
            file_path=file_path,
            affected_symbols=affected_symbols,
            structural_hashes=structural_hashes,
            added_lines=added_lines,
            removed_lines=removed_lines,
            change_classifications=classifications
        )
    
    def _extract_affected_symbols(
        self,
        file_path: str,
        added_lines: List[str],
        removed_lines: List[str]
    ) -> List[str]:
        """Extract symbol names from diff lines."""
        symbols = set()
        
        # Python function/class patterns
        func_pattern = re.compile(r'^\s*def\s+(\w+)')
        class_pattern = re.compile(r'^\s*class\s+(\w+)')
        
        all_lines = added_lines + removed_lines
        for line in all_lines:
            func_match = func_pattern.match(line)
            if func_match:
                symbols.add(func_match.group(1))
            
            class_match = class_pattern.match(line)
            if class_match:
                symbols.add(class_match.group(1))
        
        # Also add file-level symbol
        module_name = file_path.replace('/', '.').replace('.py', '')
        symbols.add(module_name)
        
        return list(symbols)
    
    def _classify_changes(
        self,
        added: List[str],
        removed: List[str]
    ) -> Dict[str, ChangeClassification]:
        """Classify the type of changes in the patch."""
        classifications = {}
        
        # Simple heuristics
        if added and not removed:
            classifications["overall"] = ChangeClassification.ADD
        elif removed and not added:
            classifications["overall"] = ChangeClassification.DELETE
        else:
            # Check for whitespace-only changes
            added_stripped = [l.strip() for l in added if l.strip()]
            removed_stripped = [l.strip() for l in removed if l.strip()]
            
            if set(added_stripped) == set(removed_stripped):
                classifications["overall"] = ChangeClassification.WHITESPACE
            # Check for comment-only changes
            elif all(l.strip().startswith('#') for l in added + removed if l.strip()):
                classifications["overall"] = ChangeClassification.DOCUMENTATION
            else:
                classifications["overall"] = ChangeClassification.MODIFY
        
        return classifications
    
    async def _assess_revert_risk(
        self,
        patch: PatchAnalysis
    ) -> Tuple[float, List[RevertEvent]]:
        """Assess risk based on historical reverts."""
        matching_reverts = []
        
        # Get reverts affecting this file
        file_reverts = self.revert_detector.get_reverts_for_file(patch.file_path)
        matching_reverts.extend(file_reverts)
        
        # Get reverts affecting these symbols
        for symbol in patch.affected_symbols:
            symbol_reverts = self.revert_detector.get_reverts_for_symbol(symbol)
            for rev in symbol_reverts:
                if rev not in matching_reverts:
                    matching_reverts.append(rev)
        
        if not matching_reverts:
            return 0.0, []
        
        # Calculate risk based on revert recency and count
        now = datetime.now(timezone.utc)
        risk = 0.0
        
        for revert in matching_reverts:
            days_ago = (now - revert.timestamp).days
            
            # More recent reverts = higher risk
            recency_factor = 1.0 / (1.0 + days_ago / 30)
            
            # Explicit reverts are more significant
            type_factor = 1.0 if revert.revert_type == RevertType.EXPLICIT else 0.7
            
            # Revert-of-revert means code is contentious but maybe OK
            if revert.revert_type == RevertType.REVERT_OF_REVERT:
                type_factor = 0.5
            
            risk += recency_factor * type_factor
        
        # Normalize to 0-1
        risk = min(1.0, risk / 2)
        
        return risk, matching_reverts
    
    def _assess_oscillation_risk(
        self,
        patch: PatchAnalysis
    ) -> Tuple[float, Optional[OscillationMetrics]]:
        """Assess risk based on code oscillation."""
        if not patch.affected_symbols:
            return 0.0, None
        
        # Get oscillation for most volatile affected symbol
        worst_metrics = None
        highest_oscillation = 0.0
        
        for symbol in patch.affected_symbols:
            metrics = self.oscillation_tracker.calculate_oscillation(symbol)
            if metrics.oscillation_index > highest_oscillation:
                highest_oscillation = metrics.oscillation_index
                worst_metrics = metrics
        
        # Convert oscillation index to risk (already 0-1ish)
        risk = min(1.0, highest_oscillation)
        
        return risk, worst_metrics
    
    async def _detect_zombie_pattern(
        self,
        patch: PatchAnalysis
    ) -> Tuple[float, bool]:
        """
        Detect if this patch re-introduces previously reverted logic.
        
        A "zombie" is code that was killed (reverted) but keeps coming back.
        """
        if not patch.structural_hashes:
            return 0.0, False
        
        # Check each structural hash against reverted signatures
        for symbol, current_hash in patch.structural_hashes.items():
            if current_hash in self._reverted_signatures:
                sig = self._reverted_signatures[current_hash]
                print(f"[LivingLegend] ZOMBIE DETECTED: {symbol} matches "
                      f"reverted commit {sig.commit_hash[:8]}", file=sys.stderr)
                return 1.0, True
        
        return 0.0, False
    
    def _assess_graph_risk(
        self,
        patch: PatchAnalysis
    ) -> Tuple[float, int, bool]:
        """Assess risk based on dependency graph position."""
        if not self.dependency_graph:
            return 0.0, 0, False
        
        total_dependents = 0
        is_hotspot = False
        
        for symbol in patch.affected_symbols:
            # Try to find symbol in graph
            dependents = self.dependency_graph.get_dependents(symbol)
            total_dependents += len(dependents)
            
            # Check if it's a hotspot
            hotspots = self.dependency_graph.find_hotspots()
            if symbol in hotspots:
                is_hotspot = True
        
        # Calculate risk based on dependent count
        if total_dependents == 0:
            risk = 0.0
        elif total_dependents < 5:
            risk = 0.2
        elif total_dependents < 10:
            risk = 0.4
        elif total_dependents < 20:
            risk = 0.6
        else:
            risk = 0.8
        
        # Boost for hotspots
        if is_hotspot:
            risk = min(1.0, risk + 0.2)
        
        return risk, total_dependents, is_hotspot
    
    def _score_to_level(
        self,
        score: float,
        matching_reverts: List[RevertEvent],
        is_zombie: bool
    ) -> RiskLevel:
        """Convert risk score to risk level."""
        # Zombie pattern is always critical
        if is_zombie:
            return RiskLevel.CRITICAL
        
        # Recent explicit revert is critical
        now = datetime.now(timezone.utc)
        for revert in matching_reverts:
            if revert.revert_type == RevertType.EXPLICIT:
                days_ago = (now - revert.timestamp).days
                if days_ago < 30:
                    return RiskLevel.CRITICAL
        
        # Score-based levels
        if score >= 0.8:
            return RiskLevel.CRITICAL
        elif score >= 0.6:
            return RiskLevel.HIGH
        elif score >= 0.4:
            return RiskLevel.MEDIUM
        elif score >= 0.2:
            return RiskLevel.LOW
        else:
            return RiskLevel.NONE
    
    def _generate_guidance(
        self,
        risk_level: RiskLevel,
        matching_reverts: List[RevertEvent],
        oscillation: Optional[OscillationMetrics],
        is_zombie: bool,
        is_hotspot: bool,
        dependent_count: int
    ) -> Tuple[List[str], List[str]]:
        """Generate warnings and recommendations."""
        warnings = []
        recommendations = []
        
        # Zombie warning
        if is_zombie:
            warnings.append(
                "⚠️ ZOMBIE PATTERN DETECTED: This change re-introduces logic that "
                "was previously reverted. You are repeating history."
            )
            recommendations.append(
                "Review the original revert reason before proceeding. "
                "Ensure the root cause has been addressed."
            )
        
        # Revert warnings
        for revert in matching_reverts[:3]:  # Limit to top 3
            warnings.append(
                f"📛 Historical revert: Commit {revert.target_commit[:8]} was "
                f"reverted on {revert.timestamp.strftime('%Y-%m-%d')}. "
                f"Reason: {revert.reason}"
            )
        
        if matching_reverts:
            recommendations.append(
                "Check the issue tracker for related bugs before modifying this code."
            )
        
        # Oscillation warnings
        if oscillation and oscillation.is_flapping:
            warnings.append(
                f"🔄 HIGH OSCILLATION: This symbol has been modified "
                f"{oscillation.change_count} times in the last "
                f"{oscillation.window_days} days (index: {oscillation.oscillation_index:.2f})."
            )
            recommendations.append(
                "This code is unstable. Consider adding comprehensive tests "
                "before making changes."
            )
        
        if oscillation and oscillation.is_contentious:
            warnings.append(
                f"👥 CONTENTIOUS CODE: {oscillation.distinct_authors} different "
                f"authors have modified this code recently."
            )
            recommendations.append(
                "Coordinate with recent authors before making changes to avoid conflicts."
            )
        
        # Graph warnings
        if is_hotspot:
            warnings.append(
                f"🔥 HOTSPOT: This symbol is a critical node with {dependent_count} dependents."
            )
            recommendations.append(
                "Changes to hotspots can have cascading effects. "
                "Consider impact analysis before proceeding."
            )
        
        # Risk-level specific recommendations
        if risk_level == RiskLevel.CRITICAL:
            recommendations.append(
                "🛑 CRITICAL: Do not proceed without explicit approval and "
                "understanding of historical failure modes."
            )
        elif risk_level == RiskLevel.HIGH:
            recommendations.append(
                "⚠️ HIGH RISK: Ensure thorough testing and code review. "
                "Consider feature flags for gradual rollout."
            )
        
        return warnings, recommendations
    
    async def _generate_llm_insight(
        self,
        patch: PatchAnalysis,
        reverts: List[RevertEvent],
        oscillation: Optional[OscillationMetrics],
        risk_level: RiskLevel
    ) -> str:
        """Generate LLM-powered contextual insight."""
        if not self.llm_service:
            return ""
        
        # Build context for LLM
        context_parts = [
            f"File: {patch.file_path}",
            f"Risk Level: {risk_level.value}",
            f"Affected symbols: {', '.join(patch.affected_symbols)}"
        ]
        
        if reverts:
            context_parts.append("\nHistorical Reverts:")
            for rev in reverts[:3]:
                context_parts.append(
                    f"- {rev.target_commit[:8]}: {rev.reason}"
                )
        
        if oscillation and oscillation.oscillation_index > 0.5:
            context_parts.append(
                f"\nOscillation: {oscillation.change_count} changes in "
                f"{oscillation.window_days} days by {oscillation.distinct_authors} authors"
            )
        
        context_parts.append("\nProposed changes (sample):")
        context_parts.append("Added:")
        for line in patch.added_lines[:5]:
            context_parts.append(f"  + {line}")
        context_parts.append("Removed:")
        for line in patch.removed_lines[:5]:
            context_parts.append(f"  - {line}")
        
        context = '\n'.join(context_parts)
        
        prompt = f"""You are a senior code reviewer with access to git history.
Analyze this proposed change and provide a brief (2-3 sentence) insight about
the historical context and potential risks.

{context}

Focus on:
1. Why previous attempts may have failed
2. What the current author should be aware of
3. Any patterns suggesting the root cause wasn't addressed

Insight:"""
        
        try:
            insight = await self.llm_service._provider.generate(prompt, max_tokens=200)
            return insight.strip()
        except Exception as e:
            print(f"[LivingLegend] LLM insight failed: {e}", file=sys.stderr)
            return ""
    
    def register_reverted_signature(self, signature: StructuralSignature):
        """Register a structural signature from a reverted commit for zombie detection."""
        self._reverted_signatures[signature.structural_hash] = signature
    
    async def build_revert_index(self, max_commits: int = 500):
        """Build the index of reverted structural signatures."""
        print("[LivingLegend] Building revert signature index...", file=sys.stderr)
        
        reverts = await self.revert_detector.scan_history(max_commits)
        
        for revert in reverts:
            if revert.revert_type in (RevertType.EXPLICIT, RevertType.IMPLICIT):
                try:
                    # Get the content of the reverted commit
                    target_commit = self.git_service.repo.commit(revert.target_commit)
                    
                    for file_path in revert.affected_files:
                        try:
                            content = self.git_service.repo.git.show(
                                f"{revert.target_commit}:{file_path}"
                            )
                            
                            signature = StructuralSignature(
                                structural_hash=compute_structural_hash(content),
                                symbol_id=file_path,
                                file_path=file_path,
                                commit_hash=revert.target_commit,
                                timestamp=target_commit.committed_datetime.replace(
                                    tzinfo=timezone.utc
                                ),
                                normalized_content=content[:1000]  # Keep snippet
                            )
                            
                            self.register_reverted_signature(signature)
                        except Exception:
                            pass
                except Exception as e:
                    print(f"[LivingLegend] Error indexing revert: {e}", file=sys.stderr)
        
        print(f"[LivingLegend] Indexed {len(self._reverted_signatures)} reverted signatures",
              file=sys.stderr)