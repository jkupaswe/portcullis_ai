"""
Detects potentially breaking changes in code evolution.
"""
from typing import Dict, List, Optional, Set, Tuple, Any, Union
from datetime import datetime, timezone
import hashlib
import sys
from collections import defaultdict

from models.temporal_schemas import (
    SymbolChange, SymbolTimeline, DependencyGraph, DependencyEdge,
    BreakingChangeAlert, BreakingChangeRisk, ChangeType, SymbolSnapshot
)
from services.git_service import GitService
from services.graph import NetworkXDependencyGraph
from services.temporal.dependency_tracker import ARCHITECTURAL_CATEGORIES, is_architectural_symbol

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
        Detect breaking changes from a delta between commits.
        
        Args:
            removed: Symbols that were removed
            modified: Pairs of (before, after) for modified symbols
            prev_commit: The previous commit's indexed data
            curr_commit: The current commit's indexed data
            
        Returns:
            List of SymbolChange objects representing breaking changes
        """
        breaking_changes: List[SymbolChange] = []
        
        # Check removed symbols (deletions are potentially breaking)
        for sym in removed:
            # Skip non-architectural symbols
            if not self._is_architectural_symbol(sym):
                continue
            
            # Count dependents to assess risk
            dependent_count = self._count_dependents(sym.symbol_id, prev_commit)
            
            if dependent_count > 0:
                risk_level = self._calculate_deletion_risk(dependent_count, sym.symbol_id)
                
                change = SymbolChange(
                    symbol_id=sym.symbol_id,
                    name=sym.name,
                    kind=sym.kind,
                    change_type=ChangeType.DELETED,
                    file_path=sym.file_path,
                    old_line=sym.line_number,
                    new_line=None,
                    old_signature=sym.signature,
                    new_signature=None,
                    old_visibility=sym.visibility,
                    new_visibility=None,
                    commit_hash=curr_commit.commit_hash,
                    risk_level=risk_level.value if hasattr(risk_level, 'value') else str(risk_level),
                    signature_diff=None,
                    before=sym,
                    after=None,
                    commit_message=getattr(curr_commit, 'message', ''),
                    author=getattr(curr_commit, 'author', ''),
                    timestamp=getattr(curr_commit, 'timestamp', None),
                    dependent_count=dependent_count,
                )
                breaking_changes.append(change)
        
        # Check modified symbols for signature changes
        for before, after in modified:
            # Skip non-architectural symbols
            if not self._is_architectural_symbol(before):
                continue
            
            # Check for signature changes
            old_sig = before.signature or ""
            new_sig = after.signature or ""
            
            if old_sig != new_sig and self._is_breaking_signature_change(old_sig, new_sig):
                dependent_count = self._count_dependents(before.symbol_id, prev_commit)
                risk_level = self._calculate_signature_change_risk(dependent_count, before.symbol_id, "signature")
                signature_diff = self._compute_signature_diff(old_sig, new_sig)
                
                change = SymbolChange(
                    symbol_id=before.symbol_id,
                    name=before.name,
                    kind=before.kind,
                    change_type=ChangeType.SIGNATURE_CHANGED,
                    file_path=after.file_path,
                    old_line=before.line_number,
                    new_line=after.line_number,
                    old_signature=old_sig,
                    new_signature=new_sig,
                    old_visibility=before.visibility,
                    new_visibility=after.visibility,
                    commit_hash=curr_commit.commit_hash,
                    risk_level=risk_level.value if hasattr(risk_level, 'value') else str(risk_level),
                    signature_diff=signature_diff,
                    before=before,
                    after=after,
                    commit_message=getattr(curr_commit, 'message', ''),
                    author=getattr(curr_commit, 'author', ''),
                    timestamp=getattr(curr_commit, 'timestamp', None),
                    dependent_count=dependent_count,
                )
                breaking_changes.append(change)
            
            # Check for visibility changes (public -> private is breaking)
            old_vis = before.visibility or "public"
            new_vis = after.visibility or "public"
            
            if old_vis == "public" and new_vis in ("private", "protected"):
                dependent_count = self._count_dependents(before.symbol_id, prev_commit)
                
                if dependent_count > 0:
                    risk_level = self._calculate_signature_change_risk(dependent_count, before.symbol_id, "visibility")
                    
                    change = SymbolChange(
                        symbol_id=before.symbol_id,
                        name=before.name,
                        kind=before.kind,
                        change_type=ChangeType.VISIBILITY_CHANGED,
                        file_path=after.file_path,
                        old_line=before.line_number,
                        new_line=after.line_number,
                        old_signature=before.signature,
                        new_signature=after.signature,
                        old_visibility=old_vis,
                        new_visibility=new_vis,
                        commit_hash=curr_commit.commit_hash,
                        risk_level=risk_level.value if hasattr(risk_level, 'value') else str(risk_level),
                        signature_diff=None,
                        before=before,
                        after=after,
                        commit_message=getattr(curr_commit, 'message', ''),
                        author=getattr(curr_commit, 'author', ''),
                        timestamp=getattr(curr_commit, 'timestamp', None),
                        dependent_count=dependent_count,
                    )
                    breaking_changes.append(change)
        
        return breaking_changes

    def _is_architectural_symbol(self, sym: SymbolSnapshot) -> bool:
        """Check if a symbol is architectural (class, function, method, module)."""
        return sym.kind in ARCHITECTURAL_CATEGORIES

    def _is_breaking_signature_change(self, old_sig: str, new_sig: str) -> bool:
        """
        Determine if a signature change is breaking.
        
        Breaking changes include:
        - Removing parameters
        - Changing parameter types
        - Changing return type
        - Removing default values
        """
        if not old_sig or not new_sig:
            return False
        
        old_params = self._extract_params(old_sig)
        new_params = self._extract_params(new_sig)
        
        # Removing parameters is breaking
        if len(new_params) < len(old_params):
            return True
        
        # Changing existing parameter names/types could be breaking
        for i, old_param in enumerate(old_params):
            if i >= len(new_params):
                return True
            if old_param != new_params[i]:
                # Parameter changed - could be breaking
                return True
        
        return False

    def _extract_params(self, signature: str) -> List[str]:
        """Extract parameter list from a signature string."""
        import re
        # Match content inside parentheses
        match = re.search(r'\(([^)]*)\)', signature)
        if not match:
            return []
        
        params_str = match.group(1).strip()
        if not params_str:
            return []
        
        # Split by comma, handling nested types
        params = []
        depth = 0
        current = []
        for char in params_str:
            if char in '([{<':
                depth += 1
                current.append(char)
            elif char in ')]}>':
                depth -= 1
                current.append(char)
            elif char == ',' and depth == 0:
                params.append(''.join(current).strip())
                current = []
            else:
                current.append(char)
        
        if current:
            params.append(''.join(current).strip())
        
        return params

    def _count_dependents(self, symbol_id: str, commit: "IndexedCommit") -> int:
        """Count how many symbols depend on this one."""
        count = 0
        for dep in commit.dependencies:
            if dep.target_symbol == symbol_id:
                count += 1
        return count
    
    def _calculate_deletion_risk(self, dependent_count: int, symbol_id: str = "") -> BreakingChangeRisk:
        """Calculate risk level for a deleted symbol."""
        if dependent_count > 10:
            risk = BreakingChangeRisk.CRITICAL
        elif dependent_count > 5:
            risk = BreakingChangeRisk.HIGH
        elif dependent_count > 0:
            risk = BreakingChangeRisk.MEDIUM
        else:
            risk = BreakingChangeRisk.LOW
        
        print(f"[RiskCalc] DELETION: {symbol_id[:60] if symbol_id else 'unknown'}"
              f" | dependents={dependent_count} | risk={risk.value}", file=sys.stderr)
        return risk
    
    def _calculate_signature_change_risk(self, dependent_count: int, symbol_id: str = "", change_type: str = "signature") -> BreakingChangeRisk:
        """Calculate risk level for a signature change."""
        if dependent_count > 20:
            risk = BreakingChangeRisk.HIGH
        elif dependent_count > 5:
            risk = BreakingChangeRisk.MEDIUM
        elif dependent_count > 0:
            risk = BreakingChangeRisk.LOW
        else:
            risk = BreakingChangeRisk.NONE
        
        print(f"[RiskCalc] {change_type.upper()}: {symbol_id[:60] if symbol_id else 'unknown'}"
              f" | dependents={dependent_count} | risk={risk.value}", file=sys.stderr)
        return risk
    
    def _compute_signature_diff(self, old_sig: str, new_sig: str) -> str:
        """Compute a human-readable diff between two signatures."""
        if not old_sig and not new_sig:
            return ""
        if not old_sig:
            return f"Added: {new_sig}"
        if not new_sig:
            return f"Removed: {old_sig}"
        
        # Extract parameters for comparison
        old_params = self._extract_params(old_sig)
        new_params = self._extract_params(new_sig)
        
        changes = []
        
        # Check for removed parameters
        for i, param in enumerate(old_params):
            if i >= len(new_params):
                changes.append(f"Removed param: {param}")
            elif param != new_params[i]:
                changes.append(f"Changed param {i}: {param} -> {new_params[i]}")
        
        # Check for added parameters
        for i in range(len(old_params), len(new_params)):
            changes.append(f"Added param: {new_params[i]}")
        
        if changes:
            return "; ".join(changes)
        
        return f"{old_sig} -> {new_sig}"
