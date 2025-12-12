"""
Tracks the evolution of symbols across commits.
"""
import sys
import re
import hashlib
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime, timezone
from collections import defaultdict

from models.temporal_schemas import (
    SymbolSnapshot, SymbolChange, SymbolTimeline,
    ChangeType, BreakingChangeRisk
)
from models.scip_schemas import Document, Occurrence, SymbolInformation, SymbolRole
from services.git_service import GitService


class SymbolTimelineService:
    """
    Builds and maintains timelines for all symbols in the repository.
    
    Key capabilities:
    1. Track when symbols were created, modified, deleted
    2. Detect renames and moves across files
    3. Calculate stability scores
    4. Generate evolution narratives
    """
    
    def __init__(self, git_service: GitService, scip_service):
        self.git_service = git_service
        self.scip_service = scip_service
        self._timelines: Dict[str, SymbolTimeline] = {}
        self._symbol_to_id: Dict[str, str] = {}  # qualified_name -> id
    
    async def build_timelines(
        self,
        commits: List[str],
        languages: Optional[List[str]] = None
    ) -> Dict[str, SymbolTimeline]:
        """
        Build symbol timelines from a list of commits.
        
        Args:
            commits: List of commit hashes (oldest first)
            languages: Languages to analyze (None = all)
            
        Returns:
            Dictionary of symbol_id -> SymbolTimeline
        """
        previous_index = None
        
        for commit in commits:
            print(f"[SymbolTimeline] Analyzing commit {commit[:8]}...", file=sys.stderr)
            
            # Get SCIP index for this commit
            current_index = await self._get_index_for_commit(commit)
            
            if current_index is None:
                continue
            
            if previous_index is not None:
                # Diff the indices
                changes = self._diff_indices(previous_index, current_index, commit)
                self._apply_changes(changes)
            else:
                # First commit - everything is "created"
                self._initialize_from_index(current_index, commit)
            
            previous_index = current_index
        
        # Calculate stability scores
        for timeline in self._timelines.values():
            timeline.stability_score = self._calculate_stability(timeline)
        
        return self._timelines
    
    async def _get_index_for_commit(self, commit: str) -> Optional[Dict]:
        """Get SCIP index for a specific commit."""
        try:
            return await self.scip_service.store.get_index(
                self.scip_service.repo_id,
                commit
            )
        except Exception:
            return None
    
    def _initialize_from_index(self, index: Dict, commit: str):
        """Initialize timelines from the first commit."""
        commit_info = self._get_commit_info(commit)
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            for sym in doc.get("symbols", []):
                snapshot = self._create_snapshot(sym, file_path, commit)
                symbol_id = self._get_or_create_symbol_id(snapshot.qualified_name)
                
                # Create initial change
                change = SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.CREATED,
                    before=None,
                    after=snapshot,
                    commit_hash=commit,
                    commit_message=commit_info.get("message", ""),
                    author=commit_info.get("author", ""),
                    timestamp=commit_info.get("timestamp", datetime.utcnow())
                )
                
                # Create timeline
                self._timelines[symbol_id] = SymbolTimeline(
                    symbol_id=symbol_id,
                    current_name=snapshot.name,
                    first_seen_commit=commit,
                    last_modified_commit=commit,
                    changes=[change],
                    total_modifications=1,
                    stability_score=1.0
                )
    
    def _diff_indices(
        self,
        old_index: Dict,
        new_index: Dict,
        commit: str
    ) -> List[SymbolChange]:
        """
        Compute the differences between two SCIP indices.
        
        Detects:
        - New symbols (CREATED)
        - Removed symbols (DELETED)
        - Modified signatures (SIGNATURE_CHANGED)
        - Renamed symbols (RENAMED)
        - Moved symbols (MOVED)
        """
        changes = []
        commit_info = self._get_commit_info(commit)
        
        old_symbols = self._extract_all_symbols(old_index)
        new_symbols = self._extract_all_symbols(new_index)
        
        old_names = set(old_symbols.keys())
        new_names = set(new_symbols.keys())
        
        # Deleted symbols
        for name in old_names - new_names:
            # Check if it was renamed/moved
            potential_rename = self._find_potential_rename(
                old_symbols[name], new_symbols
            )
            
            if potential_rename:
                # It's a rename
                new_name, new_snapshot = potential_rename
                old_snapshot = old_symbols[name]
                symbol_id = self._symbol_to_id.get(name)
                
                changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.RENAMED,
                    before=old_snapshot,
                    after=new_snapshot,
                    commit_hash=commit,
                    commit_message=commit_info.get("message", ""),
                    author=commit_info.get("author", ""),
                    timestamp=commit_info.get("timestamp", datetime.utcnow()),
                    breaking_change_risk=BreakingChangeRisk.HIGH
                ))
                
                # Update mapping
                self._symbol_to_id[new_name] = symbol_id
                del self._symbol_to_id[name]
            else:
                # Actually deleted
                old_snapshot = old_symbols[name]
                symbol_id = self._symbol_to_id.get(name)
                
                changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.DELETED,
                    before=old_snapshot,
                    after=None,
                    commit_hash=commit,
                    commit_message=commit_info.get("message", ""),
                    author=commit_info.get("author", ""),
                    timestamp=commit_info.get("timestamp", datetime.utcnow()),
                    breaking_change_risk=BreakingChangeRisk.CRITICAL
                ))
        
        # New symbols
        for name in new_names - old_names:
            if name not in [c.after.qualified_name for c in changes 
                           if c.after and c.change_type == ChangeType.RENAMED]:
                new_snapshot = new_symbols[name]
                symbol_id = self._get_or_create_symbol_id(name)
                
                changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=ChangeType.CREATED,
                    before=None,
                    after=new_snapshot,
                    commit_hash=commit,
                    commit_message=commit_info.get("message", ""),
                    author=commit_info.get("author", ""),
                    timestamp=commit_info.get("timestamp", datetime.utcnow())
                ))
        
        # Modified symbols
        for name in old_names & new_names:
            old_snapshot = old_symbols[name]
            new_snapshot = new_symbols[name]
            
            change_type = self._detect_change_type(old_snapshot, new_snapshot)
            if change_type:
                symbol_id = self._symbol_to_id.get(name)
                risk = self._assess_change_risk(old_snapshot, new_snapshot, change_type)
                
                changes.append(SymbolChange(
                    symbol_id=symbol_id,
                    change_type=change_type,
                    before=old_snapshot,
                    after=new_snapshot,
                    commit_hash=commit,
                    commit_message=commit_info.get("message", ""),
                    author=commit_info.get("author", ""),
                    timestamp=commit_info.get("timestamp", datetime.utcnow()),
                    signature_diff=self._compute_signature_diff(
                        old_snapshot.signature, new_snapshot.signature
                    ),
                    breaking_change_risk=risk
                ))
        
        return changes
    
    def _find_potential_rename(
        self,
        old_snapshot: SymbolSnapshot,
        new_symbols: Dict[str, SymbolSnapshot]
    ) -> Optional[Tuple[str, SymbolSnapshot]]:
        """
        Try to find if a deleted symbol was actually renamed.
        
        Heuristics:
        1. Same file, similar signature
        2. Same signature, different file (moved)
        3. Similar name pattern
        """
        for name, new_snapshot in new_symbols.items():
            # Same file, similar signature
            if (old_snapshot.file_path == new_snapshot.file_path and
                self._signatures_similar(old_snapshot.signature, new_snapshot.signature)):
                return (name, new_snapshot)
            
            # Exact signature match (likely moved)
            if old_snapshot.signature == new_snapshot.signature:
                return (name, new_snapshot)
        
        return None
    
    def _signatures_similar(self, sig1: str, sig2: str) -> bool:
        """Check if two signatures are similar (allowing for minor changes)."""
        if not sig1 or not sig2:
            return False
        
        # Normalize and compare
        norm1 = self._normalize_signature(sig1)
        norm2 = self._normalize_signature(sig2)
        
        # Allow for whitespace/formatting differences
        return norm1 == norm2
    
    def _normalize_signature(self, sig: str) -> str:
        """Normalize a signature for comparison."""
        # Remove extra whitespace
        sig = re.sub(r'\s+', ' ', sig.strip())
        # Remove comments
        sig = re.sub(r'//.*$', '', sig, flags=re.MULTILINE)
        sig = re.sub(r'/\*.*?\*/', '', sig, flags=re.DOTALL)
        return sig
    
    def _detect_change_type(
        self,
        old: SymbolSnapshot,
        new: SymbolSnapshot
    ) -> Optional[ChangeType]:
        """Detect what type of change occurred."""
        if old.file_path != new.file_path:
            return ChangeType.MOVED
        
        if old.signature != new.signature:
            return ChangeType.SIGNATURE_CHANGED
        
        if old.visibility != new.visibility:
            return ChangeType.VISIBILITY_CHANGED
        
        if old.documentation != new.documentation:
            return ChangeType.MODIFIED
        
        return None  # No significant change
    
    def _assess_change_risk(
        self,
        old: SymbolSnapshot,
        new: SymbolSnapshot,
        change_type: ChangeType
    ) -> BreakingChangeRisk:
        """Assess the breaking change risk of a modification."""
        # Get number of dependents
        dependent_count = len(old.dependents)
        
        if change_type == ChangeType.SIGNATURE_CHANGED:
            if dependent_count > 10:
                return BreakingChangeRisk.CRITICAL
            elif dependent_count > 5:
                return BreakingChangeRisk.HIGH
            elif dependent_count > 0:
                return BreakingChangeRisk.MEDIUM
            else:
                return BreakingChangeRisk.LOW
        
        if change_type == ChangeType.VISIBILITY_CHANGED:
            if "private" in new.visibility.lower():
                if dependent_count > 0:
                    return BreakingChangeRisk.CRITICAL
            return BreakingChangeRisk.LOW
        
        if change_type == ChangeType.MOVED:
            if dependent_count > 5:
                return BreakingChangeRisk.HIGH
            return BreakingChangeRisk.MEDIUM
        
        return BreakingChangeRisk.NONE
    
    def _calculate_stability(self, timeline: SymbolTimeline) -> float:
        """Calculate a stability score for a symbol."""
        if not timeline.changes:
            return 1.0
        
        score = 1.0
        
        # Penalize for frequent changes
        change_rate = timeline.total_modifications / max(1, len(timeline.changes))
        score -= min(0.3, change_rate * 0.1)
        
        # Penalize for recent changes
        last_change = timeline.changes[-1]
        
        # Handle case where timestamp might be a Mock or invalid
        try:
            timestamp = last_change.timestamp
            if not isinstance(timestamp, datetime):
                # If timestamp is not a datetime (e.g., Mock), use default score
                return max(0.0, min(1.0, score))
            
            # Ensure timezone awareness
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            
            days_since_change = (datetime.now(timezone.utc) - timestamp).days
            if days_since_change < 7:
                score -= 0.2
            elif days_since_change < 30:
                score -= 0.1
        except (TypeError, AttributeError):
            # If any error with timestamp comparison, skip this penalty
            pass
        
        # Penalize for breaking changes
        breaking_changes = sum(
            1 for c in timeline.changes 
            if c.breaking_change_risk in (BreakingChangeRisk.HIGH, BreakingChangeRisk.CRITICAL)
        )
        score -= min(0.2, breaking_changes * 0.05)
        
        return max(0.0, min(1.0, score))
    
    def _apply_changes(self, changes: List[SymbolChange]):
        """Apply changes to the timelines."""
        for change in changes:
            if change.symbol_id not in self._timelines:
                # New symbol
                self._timelines[change.symbol_id] = SymbolTimeline(
                    symbol_id=change.symbol_id,
                    current_name=change.after.name if change.after else "",
                    first_seen_commit=change.commit_hash,
                    last_modified_commit=change.commit_hash,
                    changes=[change],
                    total_modifications=1,
                    stability_score=1.0
                )
            else:
                # Existing symbol
                timeline = self._timelines[change.symbol_id]
                timeline.changes.append(change)
                timeline.total_modifications += 1
                timeline.last_modified_commit = change.commit_hash
                if change.after:
                    timeline.current_name = change.after.name
    
    def _create_snapshot(
        self,
        sym: Dict,
        file_path: str,
        commit: str
    ) -> SymbolSnapshot:
        """Create a symbol snapshot from SCIP symbol data."""
        symbol_str = sym.get("symbol", "")
        display_name = sym.get("display_name", "")
        
        if not display_name:
            # Extract name from symbol string
            parts = symbol_str.split("/")
            if parts:
                display_name = parts[-1].strip("`").rstrip("()#.")
        
        return SymbolSnapshot(
            symbol_id=self._get_or_create_symbol_id(symbol_str),
            name=display_name,
            qualified_name=symbol_str,
            kind=self._determine_kind(sym),
            file_path=file_path,
            line_number=0,
            signature=sym.get("signature_documentation", ""),
            documentation="\n".join(sym.get("documentation", [])),
            visibility=self._determine_visibility(sym),
            commit_hash=commit,
            timestamp=datetime.now(timezone.utc)
        )

    def _extract_all_symbols(self, index: Dict) -> Dict[str, SymbolSnapshot]:
        """Extract all symbols from an index."""
        symbols = {}
        commit = index.get("commit_hash", "")
        
        for doc in index.get("documents", []):
            file_path = doc.get("relative_path", "")
            
            for sym in doc.get("symbols", []):
                snapshot = self._create_snapshot(sym, file_path, commit)
                symbols[snapshot.qualified_name] = snapshot
        
        return symbols
    
    def _get_or_create_symbol_id(self, qualified_name: str) -> str:
        """Get or create a unique ID for a symbol."""
        if qualified_name in self._symbol_to_id:
            return self._symbol_to_id[qualified_name]
        
        import hashlib
        symbol_id = hashlib.sha256(qualified_name.encode()).hexdigest()[:16]
        self._symbol_to_id[qualified_name] = symbol_id
        return symbol_id
    
    def _get_commit_info(self, commit: str) -> Dict:
        """Get commit information."""
        try:
            commit_obj = self.git_service.repo.commit(commit)
            return {
                "hash": commit,
                "message": commit_obj.message.strip() if hasattr(commit_obj.message, 'strip') else str(commit_obj.message),
                "author": commit_obj.author.name if hasattr(commit_obj.author, 'name') else "unknown",
                "timestamp": commit_obj.committed_datetime if isinstance(commit_obj.committed_datetime, datetime) else datetime.now(timezone.utc)
            }
        except Exception:
            return {
                "hash": commit,
                "message": "",
                "author": "unknown",
                "timestamp": datetime.now(timezone.utc)
            }
    
    def _determine_kind(self, sym: Dict) -> str:
        """Determine symbol kind from SCIP data."""
        symbol_str = sym.get("symbol", "")
        
        if "()" in symbol_str:
            return "function"
        if "#" in symbol_str:
            return "class"
        
        return "variable"
    
    def _determine_visibility(self, sym: Dict) -> str:
        """Determine symbol visibility."""
        sig = sym.get("signature_documentation", "")
        
        if "private" in sig.lower():
            return "private"
        if "protected" in sig.lower():
            return "protected"
        if "public" in sig.lower():
            return "public"
        
        # Check naming conventions
        name = sym.get("display_name", "")
        if name.startswith("_"):
            return "private"
        
        return "public"
    
    def _compute_signature_diff(self, old_sig: str, new_sig: str) -> str:
        """Compute a human-readable diff between signatures."""
        if old_sig == new_sig:
            return ""
        
        return f"- {old_sig}\n+ {new_sig}"
    
    def get_timeline(self, symbol_name: str) -> Optional[SymbolTimeline]:
        """Get the timeline for a specific symbol."""
        for timeline in self._timelines.values():
            if timeline.current_name == symbol_name:
                return timeline
        return None
    
    def get_unstable_symbols(self, threshold: float = 0.5) -> List[SymbolTimeline]:
        """Get symbols with stability score below threshold."""
        return [
            t for t in self._timelines.values()
            if t.stability_score < threshold
        ]
    
    def get_recent_changes(self, limit: int = 20) -> List[SymbolChange]:
        """Get the most recent symbol changes."""
        all_changes = []
        for timeline in self._timelines.values():
            all_changes.extend(timeline.changes)
        
        return sorted(
            all_changes,
            key=lambda c: c.timestamp,
            reverse=True
        )[:limit]