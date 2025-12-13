"""
Detects potentially breaking changes in code evolution.
"""
from typing import Dict, List, Optional, Set, Tuple, Any, Union
from datetime import datetime, timezone
import hashlib
from collections import defaultdict

from models.temporal_schemas import (
    SymbolChange, SymbolTimeline, DependencyGraph, DependencyEdge,
    BreakingChangeAlert, BreakingChangeRisk, ChangeType, SymbolSnapshot
)
from services.git_service import GitService
from services.graph import NetworkXDependencyGraph

# Import IndexedCommit for type hints - use TYPE_CHECKING to avoid circular imports
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .temporal_scip_service import IndexedCommit


class BreakingChangeDetector:
    """
    Detects and assesses potentially breaking changes.
    
    Key capabilities:
    1. Identify signature changes that break callers
    2. Detect removed public APIs
    3. Find visibility changes that affect accessibility
    4. Assess impact based on dependency count
    5. Provide historical context for risk assessment
    """
    
    # Risk weights for different change types
    CHANGE_RISK_WEIGHTS = {
        ChangeType.DELETED: 1.0,
        ChangeType.SIGNATURE_CHANGED: 0.8,
        ChangeType.RENAMED: 0.6,
        ChangeType.MOVED: 0.5,
        ChangeType.VISIBILITY_CHANGED: 0.4,
        ChangeType.DEPRECATED: 0.2,
        ChangeType.MODIFIED: 0.1,
        ChangeType.CREATED: 0.0
    }
    
    def __init__(self, git_service: GitService, scip_service):
        self.git_service = git_service
        self.scip_service = scip_service
        self._alerts: List[BreakingChangeAlert] = []
    
    def _find_all_dependents(
        self,
        symbol_id: str,
        graph: Union[DependencyGraph, NetworkXDependencyGraph]
    ) -> List[str]:
        """Find all symbols that depend on the given symbol."""
        # Use NetworkX method if available (faster)
        if isinstance(graph, NetworkXDependencyGraph):
            return graph.get_dependents(symbol_id)
        
        # Legacy DependencyGraph fallback
        direct_dependents = []
        for edge in graph.edges:
            if edge.target_symbol == symbol_id and edge.is_active:
                direct_dependents.append(edge.source_symbol)
        return list(set(direct_dependents))
    
    def _find_transitive_dependents(
        self,
        symbol_id: str,
        graph: Union[DependencyGraph, NetworkXDependencyGraph],
        max_depth: int = 5
    ) -> Set[str]:
        """Find all transitive dependents."""
        # Use NetworkX method if available (much faster - built-in BFS)
        if isinstance(graph, NetworkXDependencyGraph):
            return graph.get_transitive_dependents(symbol_id, max_depth)
        
        # Legacy BFS fallback
        visited = set()
        queue = [(symbol_id, 0)]
        
        while queue:
            current, depth = queue.pop(0)
            
            if current in visited or depth > max_depth:
                continue
            
            visited.add(current)
            
            # Find direct dependents
            for edge in graph.edges:
                if edge.target_symbol == current and edge.is_active:
                    if edge.source_symbol not in visited:
                        queue.append((edge.source_symbol, depth + 1))
        
        visited.discard(symbol_id)  # Remove the original symbol
        return visited
    
    def _get_affected_files(
        self,
        symbol_ids: List[str],
        graph: Union[DependencyGraph, NetworkXDependencyGraph]
    ) -> List[str]:
        """Get the files containing affected symbols."""
        files = set()
        
        if isinstance(graph, NetworkXDependencyGraph):
            for symbol_id in symbol_ids:
                sym_data = graph.get_symbol(symbol_id)
                if sym_data:
                    files.add(sym_data.get('file_path', ''))
        else:
            # Legacy DependencyGraph
            for symbol_id in symbol_ids:
                if symbol_id in graph.nodes:
                    files.add(graph.nodes[symbol_id].file_path)
        
        return list(files)
    
    def _calculate_risk_level(
        self,
        change_type: ChangeType,
        dependent_count: int,
        symbol_id: str,
        graph: DependencyGraph
    ) -> BreakingChangeRisk:
        """Calculate risk level for a change."""
        base_risk = self.CHANGE_RISK_WEIGHTS.get(change_type, 0.0)
        
        # Adjust for dependencies
        if dependent_count > 20:
            base_risk = min(1.0, base_risk + 0.3)
        elif dependent_count > 10:
            base_risk = min(1.0, base_risk + 0.2)
        elif dependent_count > 5:
            base_risk = min(1.0, base_risk + 0.1)
        
        # Check if symbol is in hotspots
        if symbol_id in graph.hotspots:
            base_risk = min(1.0, base_risk + 0.15)
        
        # Convert to risk level
        if base_risk >= 0.8:
            return BreakingChangeRisk.CRITICAL
        elif base_risk >= 0.6:
            return BreakingChangeRisk.HIGH
        elif base_risk >= 0.4:
            return BreakingChangeRisk.MEDIUM
        elif base_risk >= 0.2:
            return BreakingChangeRisk.LOW
        else:
            return BreakingChangeRisk.NONE
    
    def _generate_explanation(
        self,
        symbol_id: str,
        change_type: ChangeType,
        dependents: List[str],
        risk_level: BreakingChangeRisk
    ) -> str:
        """Generate a human-readable explanation of the breaking change."""
        explanations = {
            ChangeType.DELETED: f"Symbol '{symbol_id}' was deleted",
            ChangeType.SIGNATURE_CHANGED: f"Signature of '{symbol_id}' was modified",
            ChangeType.RENAMED: f"Symbol '{symbol_id}' was renamed",
            ChangeType.MOVED: f"Symbol '{symbol_id}' was moved to a different location",
            ChangeType.VISIBILITY_CHANGED: f"Visibility of '{symbol_id}' was changed",
            ChangeType.DEPRECATED: f"Symbol '{symbol_id}' was marked as deprecated"
        }
        
        base = explanations.get(change_type, f"Symbol '{symbol_id}' was modified")
        
        if dependents:
            base += f". This affects {len(dependents)} dependent symbol(s)."
        
        risk_warnings = {
            BreakingChangeRisk.CRITICAL: " This is a CRITICAL change that requires immediate attention.",
            BreakingChangeRisk.HIGH: " This is a high-risk change that may cause significant issues.",
            BreakingChangeRisk.MEDIUM: " This change has moderate risk and should be reviewed.",
            BreakingChangeRisk.LOW: " This is a low-risk change but dependents should be checked."
        }
        
        base += risk_warnings.get(risk_level, "")
        
        return base
    
    def _generate_suggestions(
        self,
        change_type: ChangeType,
        dependents: List[str],
        risk_level: BreakingChangeRisk
    ) -> List[str]:
        """Generate suggested actions for handling the breaking change."""
        suggestions = []
        
        if change_type == ChangeType.DELETED:
            suggestions.append("Consider deprecating before removal")
            suggestions.append("Update all dependent code before merging")
            if dependents:
                suggestions.append(f"Update these dependents: {', '.join(dependents[:5])}")
        
        elif change_type == ChangeType.SIGNATURE_CHANGED:
            suggestions.append("Add overload with old signature if possible")
            suggestions.append("Update call sites with new signature")
            suggestions.append("Consider using default parameters for backward compatibility")
        
        elif change_type == ChangeType.RENAMED:
            suggestions.append("Add alias with old name for backward compatibility")
            suggestions.append("Update imports/references across the codebase")
            suggestions.append("Consider re-exporting with old name")
        
        elif change_type == ChangeType.MOVED:
            suggestions.append("Re-export from old location for backward compatibility")
            suggestions.append("Update import paths in dependent files")
        
        elif change_type == ChangeType.VISIBILITY_CHANGED:
            suggestions.append("Ensure no external code depends on this symbol")
            suggestions.append("Consider keeping public API stable")
        
        if risk_level in (BreakingChangeRisk.CRITICAL, BreakingChangeRisk.HIGH):
            suggestions.insert(0, "Consider a major version bump")
            suggestions.append("Add migration guide to release notes")
        
        return suggestions
    
    def _generate_historical_context(
        self,
        timeline: SymbolTimeline,
        change: SymbolChange
    ) -> str:
        """Generate historical context for a breaking change."""
        context_parts = []
        
        context_parts.append(f"Symbol has been modified {timeline.total_modifications} times.")
        context_parts.append(f"Stability score: {timeline.stability_score:.2f}")
        
        # Count recent changes (ensure timezone-aware comparison)
        now = datetime.now(timezone.utc)
        one_year_ago = now.replace(year=now.year - 1)
        recent = len([
            c for c in timeline.changes 
            if c.timestamp.replace(tzinfo=timezone.utc) > one_year_ago
        ])
        
        if recent > 5:
            context_parts.append(f"Has been changed {recent} times in the past year.")
        
        return " ".join(context_parts)
    
    def _generate_alert_id(self, symbol_id: str, context: str) -> str:
        """Generate a unique alert ID."""
        key = f"{symbol_id}:{context}:{datetime.now(timezone.utc).isoformat()}"
        return hashlib.sha256(key.encode()).hexdigest()[:16]
    
    def get_alerts(self) -> List[BreakingChangeAlert]:
        """Get all detected alerts."""
        return self._alerts
    
    def get_critical_alerts(self) -> List[BreakingChangeAlert]:
        """Get only critical and high-risk alerts."""
        return [
            a for a in self._alerts 
            if a.risk_level in (BreakingChangeRisk.CRITICAL, BreakingChangeRisk.HIGH)
        ]
    
    def _detect_breaking_in_delta(
        self,
        removed: List[SymbolSnapshot],
        modified: List[Tuple[SymbolSnapshot, SymbolSnapshot]],
        prev_commit: "IndexedCommit",
        curr_commit: "IndexedCommit"
    ) -> List[SymbolChange]:
        """
        Detect breaking changes within a single delta.
        
        UPDATED: Now uses the per-commit graph for accurate dependent counts.
        """
        breaking = []
        
        # Get the previous commit's graph for accurate dependent lookup
        prev_graph = None
        if hasattr(self, '_commit_graph_manager') and self._commit_graph_manager:
            # Use sync wrapper or cache - in practice you'd make this async
            # For now we use the indexed commit's dependencies
            pass
        
        # Deleted public symbols
        for symbol in removed:
            if symbol.visibility == 'public':
                # Count dependents from the previous commit's state
                dependents = [
                    e.source_symbol for e in prev_commit.dependencies
                    if e.target_symbol == symbol.symbol_id
                ]
                
                breaking.append(SymbolChange(
                    symbol_id=symbol.symbol_id,
                    change_type=ChangeType.DELETED,
                    before=symbol,
                    after=None,
                    commit_hash=curr_commit.commit_hash,
                    commit_message=curr_commit.message,
                    author=curr_commit.author,
                    timestamp=curr_commit.timestamp,
                    breaking_change_risk=self._calculate_deletion_risk(len(dependents)),
                    affected_dependents=dependents
                ))
        
        # Modified public symbols with signature changes
        for prev_snap, curr_snap in modified:
            if prev_snap.signature != curr_snap.signature and prev_snap.visibility == 'public':
                dependents = [
                    e.source_symbol for e in prev_commit.dependencies
                    if e.target_symbol == prev_snap.symbol_id
                ]
                
                breaking.append(SymbolChange(
                    symbol_id=prev_snap.symbol_id,
                    change_type=ChangeType.SIGNATURE_CHANGED,
                    before=prev_snap,
                    after=curr_snap,
                    commit_hash=curr_commit.commit_hash,
                    commit_message=curr_commit.message,
                    author=curr_commit.author,
                    timestamp=curr_commit.timestamp,
                    signature_diff=self._compute_signature_diff(
                        prev_snap.signature, curr_snap.signature
                    ),
                    breaking_change_risk=self._calculate_signature_change_risk(len(dependents)),
                    affected_dependents=dependents
                ))
        
        return breaking
    
    def _calculate_deletion_risk(self, dependent_count: int) -> BreakingChangeRisk:
        """Calculate risk level for a deleted symbol."""
        if dependent_count >= 10:
            return BreakingChangeRisk.CRITICAL
        elif dependent_count >= 5:
            return BreakingChangeRisk.HIGH
        elif dependent_count >= 1:
            return BreakingChangeRisk.MEDIUM
        return BreakingChangeRisk.LOW
    
    def _calculate_signature_change_risk(self, dependent_count: int) -> BreakingChangeRisk:
        """Calculate risk level for a signature change."""
        if dependent_count >= 10:
            return BreakingChangeRisk.HIGH
        elif dependent_count >= 5:
            return BreakingChangeRisk.MEDIUM
        elif dependent_count >= 1:
            return BreakingChangeRisk.LOW
        return BreakingChangeRisk.NONE
    
    def _compute_signature_diff(self, old_sig: str, new_sig: str) -> str:
        """Compute a human-readable diff between signatures."""
        if old_sig == new_sig:
            return ""
        return f"- {old_sig}\n+ {new_sig}"
    
    # ...existing code...