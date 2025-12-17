"""
Oscillation Tracker - Detects flapping/churning code.

Calculates the Oscillation Index for symbols to identify
code that is unstable and risky to modify.
"""
import sys
import math
from typing import Dict, List, Optional, Set, Any
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from dataclasses import dataclass

from models.sentinel_schemas import (
    SymbolEvent, OscillationMetrics, ChangeClassification,
    compute_structural_hash
)
from services.git_service import GitService


@dataclass
class ChurnWindow:
    """A time window for churn analysis."""
    start: datetime
    end: datetime
    events: List[SymbolEvent]


class OscillationTracker:
    """
    Tracks code oscillation/churn patterns.
    
    Key metrics:
    - Oscillation Index: Weighted change frequency
    - Friction Churn: Rework on recently written code
    - Contention: Multiple authors modifying same code
    """
    
    # Time decay half-life in days
    DECAY_HALF_LIFE = 14
    
    # Thresholds
    OSCILLATION_THRESHOLD = 0.7  # Above this = flapping
    CONTENTION_THRESHOLD = 3     # Authors in 7 days = contentious
    FRICTION_THRESHOLD = 0.5     # Rework ratio
    
    def __init__(self, git_service: GitService):
        self.git_service = git_service
        self._symbol_events: Dict[str, List[SymbolEvent]] = defaultdict(list)
        self._file_events: Dict[str, List[SymbolEvent]] = defaultdict(list)
    
    def record_event(self, event: SymbolEvent):
        """Record a symbol change event."""
        self._symbol_events[event.symbol_id].append(event)
        
        # Extract file from symbol if possible
        file_path = None
        
        # Handle file-level symbols (from our history scan)
        if event.symbol_id.startswith("file:`") and event.symbol_id.endswith("`"):
            file_path = event.symbol_id[6:-1]  # Extract path from file:`path`
        # Handle SCIP symbol format
        elif '`' in event.symbol_id:
            parts = event.symbol_id.split('`')
            for part in parts:
                if '/' in part and ('.' in part.split('/')[-1]):
                    file_path = part
                    break
        # Simple path extraction
        elif '/' in event.symbol_id:
            # Try to extract file path from symbol ID
            parts = event.symbol_id.split('/')
            for i, part in enumerate(parts):
                if '.' in part and any(part.endswith(ext) for ext in ['.py', '.ts', '.js', '.java', '.go', '.rs']):
                    file_path = '/'.join(parts[:i+1])
                    break
        
        if file_path:
            self._file_events[file_path].append(event)
    
    def calculate_oscillation(
        self,
        symbol_id: str,
        window_days: int = 30,
        reference_time: Optional[datetime] = None
    ) -> OscillationMetrics:
        """
        Calculate oscillation metrics for a symbol.
        
        The Oscillation Index formula:
        O_i(s) = Σ(Impact(c) × Decay(t_c)) / BaseSize(s)
        
        Where:
        - Impact(c) = complexity of change (lines changed + structure change)
        - Decay(t_c) = 2^(-days_old / half_life)
        - BaseSize(s) = estimated symbol size (prevents small symbols from over-triggering)
        """
        if reference_time is None:
            reference_time = datetime.now(timezone.utc)
        
        window_start = reference_time - timedelta(days=window_days)
        
        events = self._symbol_events.get(symbol_id, [])
        window_events = [
            e for e in events
            if e.timestamp >= window_start
        ]
        
        if not window_events:
            return OscillationMetrics(
                symbol_id=symbol_id,
                oscillation_index=0.0,
                change_count=0,
                distinct_authors=0,
                revert_count=0,
                last_change=reference_time,
                window_days=window_days
            )
        
        # Calculate weighted impact sum
        weighted_sum = 0.0
        authors: Set[str] = set()
        revert_count = 0
        structural_hashes: Set[str] = set()
        
        for event in window_events:
            # Time decay factor
            days_old = (reference_time - event.timestamp).days
            decay = math.pow(2, -days_old / self.DECAY_HALF_LIFE)
            
            # Impact score based on change magnitude
            impact = self._calculate_impact(event)
            
            weighted_sum += impact * decay
            authors.add(event.author)
            
            if event.was_reverted:
                revert_count += 1
            
            structural_hashes.add(event.structural_hash)
        
        # Base size estimation (prevents small symbols from over-triggering)
        # Use average lines changed as proxy
        avg_lines = sum(e.lines_added + e.lines_removed for e in window_events) / len(window_events)
        base_size = max(10, avg_lines)  # Minimum base size of 10
        
        oscillation_index = weighted_sum / base_size
        
        # Detect structure oscillation (same hash appearing multiple times)
        hash_counts = defaultdict(int)
        for event in window_events:
            hash_counts[event.structural_hash] += 1
        structure_oscillation = any(c > 1 for c in hash_counts.values())
        
        # Calculate friction churn (rework on recent code)
        friction_churn = self._calculate_friction_churn(window_events)
        
        last_change = max(e.timestamp for e in window_events)
        
        return OscillationMetrics(
            symbol_id=symbol_id,
            oscillation_index=min(oscillation_index, 2.0),  # Cap at 2.0
            change_count=len(window_events),
            distinct_authors=len(authors),
            revert_count=revert_count,
            last_change=last_change,
            window_days=window_days,
            is_flapping=oscillation_index > self.OSCILLATION_THRESHOLD or structure_oscillation,
            is_contentious=len(authors) >= self.CONTENTION_THRESHOLD,
            friction_churn=friction_churn
        )
    
    def _calculate_impact(self, event: SymbolEvent) -> float:
        """Calculate the impact score of a change."""
        # Base impact from lines changed
        line_impact = math.log1p(event.lines_added + event.lines_removed)
        
        # Multipliers for change type
        type_multipliers = {
            ChangeClassification.DELETE: 1.5,  # Deletions are impactful
            ChangeClassification.MODIFY: 1.0,
            ChangeClassification.ADD: 0.8,
            ChangeClassification.RENAME: 0.5,
            ChangeClassification.MOVE: 0.3,
            ChangeClassification.DOCUMENTATION: 0.1,
            ChangeClassification.WHITESPACE: 0.05,
        }
        
        multiplier = type_multipliers.get(event.change_type, 1.0)
        
        # Boost if was reverted
        if event.was_reverted:
            multiplier *= 2.0
        
        return line_impact * multiplier
    
    def _calculate_friction_churn(self, events: List[SymbolEvent]) -> float:
        """
        Calculate friction churn ratio.
        
        Friction churn = modifications to code that was recently added.
        High friction indicates rework/bugs in new code.
        """
        if len(events) < 2:
            return 0.0
        
        # Sort by timestamp
        sorted_events = sorted(events, key=lambda e: e.timestamp)
        
        # Look for modifications to recently added code
        friction_count = 0
        for i, event in enumerate(sorted_events):
            if event.change_type != ChangeClassification.MODIFY:
                continue
            
            # Check if there was an ADD in the previous 14 days
            for j in range(i - 1, -1, -1):
                prev = sorted_events[j]
                days_between = (event.timestamp - prev.timestamp).days
                
                if days_between > 14:
                    break
                
                if prev.change_type == ChangeClassification.ADD:
                    friction_count += 1
                    break
        
        return friction_count / len(events) if events else 0.0
    
    def get_volatile_symbols(
        self,
        threshold: float = 0.7,
        window_days: int = 30
    ) -> List[OscillationMetrics]:
        """Get all symbols with high oscillation."""
        import sys
        
        print(f"[OscillationTracker] get_volatile_symbols called", file=sys.stderr)
        print(f"[OscillationTracker]   threshold={threshold}, window_days={window_days}", file=sys.stderr)
        print(f"[OscillationTracker]   Total symbols tracked: {len(self._symbol_events)}", file=sys.stderr)
        
        volatile = []
        
        for symbol_id in self._symbol_events.keys():
            metrics = self.calculate_oscillation(symbol_id, window_days=window_days)
            
            if metrics.oscillation_index >= threshold:
                volatile.append(metrics)
                if len(volatile) <= 5:  # Log first few
                    print(f"[OscillationTracker]   Found volatile: {symbol_id[:60]}... "
                          f"(index={metrics.oscillation_index:.3f})", file=sys.stderr)
        
        # Sort by oscillation index descending
        volatile.sort(key=lambda m: m.oscillation_index, reverse=True)
        
        print(f"[OscillationTracker]   Total volatile symbols: {len(volatile)}", file=sys.stderr)
        return volatile

    def get_contentious_files(self, window_days: int = 7) -> List[Dict[str, Any]]:
        """Get files with multiple authors fighting over changes."""
        import sys
        from datetime import datetime, timezone, timedelta
        
        print(f"[OscillationTracker] get_contentious_files called", file=sys.stderr)
        print(f"[OscillationTracker]   window_days={window_days}", file=sys.stderr)
        print(f"[OscillationTracker]   Total files tracked: {len(self._file_events)}", file=sys.stderr)
        
        contentious = []
        reference_time = datetime.now(timezone.utc)
        window_start = reference_time - timedelta(days=window_days)
        
        for file_path, events in self._file_events.items():
            # Filter events in window
            window_events = [
                e for e in events
                if e.timestamp >= window_start
            ]
            
            if not window_events:
                continue
            
            # Count distinct authors
            authors = set(e.author for e in window_events)
            
            if len(authors) >= self.CONTENTION_THRESHOLD:
                contentious.append({
                    "file": file_path,
                    "authors": list(authors),
                    "author_count": len(authors),
                    "change_count": len(window_events),
                    "window_days": window_days
                })
                print(f"[OscillationTracker]   Contentious file: {file_path} "
                      f"({len(authors)} authors, {len(window_events)} changes)", file=sys.stderr)
        
        print(f"[OscillationTracker]   Total contentious files: {len(contentious)}", file=sys.stderr)
        return contentious