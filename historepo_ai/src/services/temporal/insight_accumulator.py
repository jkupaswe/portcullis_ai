"""
Insight Accumulator - Accumulates and manages temporal insights.
"""
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import uuid

from models.temporal_schemas import TemporalInsight


class InsightAccumulator:
    """
    Accumulates insights about the codebase over time.
    
    Uses LLM to generate insights from temporal patterns and changes.
    """
    
    def __init__(
        self,
        llm_service: Optional[Any] = None,
        store: Optional[Any] = None,
        repo_id: str = ""
    ):
        """
        Initialize the InsightAccumulator.
        
        Args:
            llm_service: Optional LLM service for generating insights
            store: Optional storage for persisting insights
            repo_id: Repository identifier
        """
        self.llm_service = llm_service
        self.store = store
        self.repo_id = repo_id
        self._insights: Dict[str, TemporalInsight] = {}
        self._pending_evidence: List[Dict[str, Any]] = []
    
    async def add_evidence(
        self,
        category: str,
        evidence: Dict[str, Any],
        related_symbols: Optional[List[str]] = None
    ):
        """Add evidence for potential insight generation."""
        self._pending_evidence.append({
            "category": category,
            "evidence": evidence,
            "related_symbols": related_symbols or [],
            "timestamp": datetime.now(timezone.utc)
        })
    
    async def generate_insights(self) -> List[TemporalInsight]:
        """Generate insights from accumulated evidence."""
        if not self._pending_evidence:
            return []
        
        new_insights = []
        
        # Group evidence by category
        by_category: Dict[str, List[Dict]] = {}
        for ev in self._pending_evidence:
            cat = ev["category"]
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(ev)
        
        # Generate insight for each category with enough evidence
        for category, evidence_list in by_category.items():
            if len(evidence_list) >= 2:  # Need at least 2 pieces of evidence
                insight = await self._generate_insight_for_category(
                    category, evidence_list
                )
                if insight:
                    new_insights.append(insight)
                    self._insights[insight.insight_id] = insight
        
        # Clear pending evidence
        self._pending_evidence = []
        
        # Persist insights if store is available
        if self.store and new_insights:
            for insight in new_insights:
                await self._persist_insight(insight)
        
        return new_insights
    
    async def _generate_insight_for_category(
        self,
        category: str,
        evidence_list: List[Dict]
    ) -> Optional[TemporalInsight]:
        """Generate an insight for a specific category."""
        # Collect all related symbols
        all_symbols = set()
        all_evidence = []
        
        for ev in evidence_list:
            all_symbols.update(ev.get("related_symbols", []))
            all_evidence.append(str(ev.get("evidence", {})))
        
        # Generate title and description
        if self.llm_service:
            try:
                title, description = await self._llm_generate_insight(
                    category, all_evidence
                )
            except Exception:
                title = f"{category.title()} Pattern Detected"
                description = f"Multiple {category} patterns detected across {len(evidence_list)} occurrences."
        else:
            title = f"{category.title()} Pattern Detected"
            description = f"Multiple {category} patterns detected across {len(evidence_list)} occurrences."
        
        return TemporalInsight(
            insight_id=str(uuid.uuid4())[:8],
            category=category,
            title=title,
            description=description,
            evidence=all_evidence[:10],  # Limit evidence
            confidence=min(0.5 + len(evidence_list) * 0.1, 0.95),
            related_symbols=list(all_symbols)[:20]
        )
    
    async def _llm_generate_insight(
        self,
        category: str,
        evidence: List[str]
    ) -> tuple:
        """Use LLM to generate insight title and description."""
        if not self.llm_service:
            return f"{category} Pattern", "Pattern detected."
        
        prompt = f"""Based on the following evidence about {category} patterns in a codebase:

{chr(10).join(evidence[:5])}

Generate a concise title and description for this insight.
Format: TITLE: <title>
DESCRIPTION: <description>"""
        
        try:
            response = await self.llm_service._provider.complete(prompt)
            content = response.content
            
            # Parse response
            title = category.title()
            description = "Pattern detected."
            
            if "TITLE:" in content:
                title = content.split("TITLE:")[1].split("\n")[0].strip()
            if "DESCRIPTION:" in content:
                description = content.split("DESCRIPTION:")[1].strip()
            
            return title, description
        except Exception:
            return f"{category} Pattern", "Pattern detected."
    
    async def _persist_insight(self, insight: TemporalInsight):
        """Persist insight to storage."""
        if self.store:
            try:
                await self.store.save_insight(self.repo_id, insight.to_dict())
            except Exception:
                pass
    
    def get_insights(self, category: Optional[str] = None) -> List[TemporalInsight]:
        """Get accumulated insights, optionally filtered by category."""
        if category:
            return [i for i in self._insights.values() if i.category == category]
        return list(self._insights.values())
    
    def get_high_confidence_insights(self, threshold: float = 0.7) -> List[TemporalInsight]:
        """Get insights with confidence above threshold."""
        return [i for i in self._insights.values() if i.confidence >= threshold]
    
    async def load_insights(self) -> int:
        """Load insights from storage."""
        if not self.store:
            return 0
        
        try:
            stored = await self.store.get_all_insights(self.repo_id)
            for data in stored:
                insight = TemporalInsight.from_dict(data)
                self._insights[insight.insight_id] = insight
            return len(stored)
        except Exception:
            return 0
    
    def get_context_summary(self) -> str:
        """
        Get a text summary of accumulated insights.
        
        Returns:
            Human-readable summary of insights
        """
        if not self._insights:
            return "No temporal analysis has been performed yet. Run `analyze_repository_temporal` first."
        
        lines = ["# Temporal Analysis Insights\n"]
        
        # Group by category
        by_category: Dict[str, List[TemporalInsight]] = {}
        for insight in self._insights.values():
            cat = insight.category
            if cat not in by_category:
                by_category[cat] = []
            by_category[cat].append(insight)
        
        for category, insights in by_category.items():
            lines.append(f"## {category.title()}\n")
            for insight in insights:
                confidence_emoji = "🟢" if insight.confidence >= 0.8 else "🟡" if insight.confidence >= 0.5 else "🔴"
                lines.append(f"- {confidence_emoji} **{insight.title}** (confidence: {insight.confidence:.0%})")
                lines.append(f"  {insight.description}")
                if insight.related_symbols:
                    lines.append(f"  *Related: {', '.join(insight.related_symbols[:5])}*")
                lines.append("")
        
        if not by_category:
            lines.append("No significant patterns detected yet.\n")
        
        return "\n".join(lines)
    
    async def generate_symbol_insight(
        self,
        symbol_id: str,
        timeline: Any,
        dep_graph: Any
    ) -> Optional[TemporalInsight]:
        """
        Generate an insight for a specific symbol based on its timeline and dependencies.
        
        Args:
            symbol_id: The symbol identifier
            timeline: SymbolTimeline object for the symbol
            dep_graph: NetworkXDependencyGraph for dependency context
            
        Returns:
            TemporalInsight if pattern detected, None otherwise
        """
        # Collect evidence about the symbol
        evidence = []
        related_symbols = [symbol_id]
        category = "symbol_evolution"
        
        # Check stability
        if hasattr(timeline, 'stability_score'):
            if timeline.stability_score < 0.3:
                category = "volatility"
                evidence.append(f"Symbol '{timeline.current_name}' has low stability ({timeline.stability_score:.2f})")
            elif timeline.stability_score > 0.9:
                evidence.append(f"Symbol '{timeline.current_name}' is highly stable ({timeline.stability_score:.2f})")
        
        # Check modification count
        if hasattr(timeline, 'total_modifications'):
            if timeline.total_modifications > 10:
                evidence.append(f"Modified {timeline.total_modifications} times - potential hotspot")
                category = "hotspot"
        
        # Check dependencies if graph is available
        if dep_graph and hasattr(dep_graph, 'get_dependents'):
            try:
                dependents = dep_graph.get_dependents(symbol_id)
                if len(dependents) > 5:
                    evidence.append(f"Has {len(dependents)} dependents - high impact symbol")
                    related_symbols.extend(dependents[:10])
                    category = "high_impact"
            except Exception:
                pass
        
        # Only generate insight if we have enough evidence
        if len(evidence) < 1:
            return None
        
        # Add evidence to accumulator for batch processing
        await self.add_evidence(
            category=category,
            evidence={"symbol": symbol_id, "details": evidence},
            related_symbols=related_symbols
        )
        
        # Generate immediate insight for significant symbols
        if len(evidence) >= 2 or category in ("hotspot", "high_impact", "volatility"):
            symbol_name = getattr(timeline, 'current_name', symbol_id) if timeline else symbol_id
            
            title = f"{category.replace('_', ' ').title()}: {symbol_name}"
            description = " | ".join(evidence)
            
            insight = TemporalInsight(
                insight_id=str(uuid.uuid4())[:8],
                category=category,
                title=title,
                description=description,
                evidence=evidence,
                confidence=min(0.5 + len(evidence) * 0.15, 0.95),
                related_symbols=related_symbols[:20]
            )
            
            self._insights[insight.insight_id] = insight
            return insight
        
        return None

    def clear(self):
        """Clear all accumulated insights and evidence."""
        self._insights.clear()
        self._pending_evidence.clear()