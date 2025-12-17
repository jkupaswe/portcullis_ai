"""
Historical Sentinel Service - The Living Legend Orchestrator.

This is the main service that implements the "Living Legend Protocol" for
AI-assisted code review. It provides temporal intelligence to detect:
- Reverted changes (explicit and implicit)
- Oscillating code patterns (flapping)
- Chesterton's Fence violations
- Zombie code reintroduction

Uses local storage and in-memory caching (V1 - no SQLite).
"""
import re
import sys
import hashlib
from datetime import datetime, timezone, timedelta
from typing import Dict, List, Optional, Any, Tuple, Set
from dataclasses import dataclass, field, asdict
from collections import defaultdict
from enum import Enum

from services.git_service import GitService
from services.llm_service import LLMService
from services.graph import (
    RustworkxDependencyGraph,
    create_dependency_graph,
    IncrementalDependencyGraph,
    GraphDelta,
    CommitGraphManager
)
from models.temporal_schemas import SymbolSnapshot, SymbolChange, SymbolTimeline

# Import sentinel schemas from models (NOT from local .models)
from models.sentinel_schemas import (
    RevertEvent, RevertType, OscillationMetrics,
    RiskAssessment, RiskLevel, StructuralSignature,
    SymbolEvent, ChangeClassification, compute_structural_hash
)

# Import sentinel components
from .revert_detector import RevertDetector, DetectionMethod
from .oscillation_tracker import OscillationTracker
from .risk_assessor import LivingLegendAssessor
from storage.sentinel_store import SentinelStore


# Define additional types needed by sentinel_service that aren't in sentinel_schemas
@dataclass
class HistoricalContext:
    """Historical context for a symbol or file."""
    symbol_or_file: str
    reverts: List[RevertEvent] = field(default_factory=list)
    oscillation: Optional[OscillationMetrics] = None
    risk_assessment: Optional[RiskAssessment] = None
    timeline: Optional[SymbolTimeline] = None


class AlertSeverity(Enum):
    """Severity of a sentinel alert."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class SentinelAlert:
    """An alert from the sentinel system."""
    alert_id: str
    severity: AlertSeverity
    title: str
    description: str
    affected_files: List[str] = field(default_factory=list)
    affected_symbols: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class ZombieCodeDetection:
    """Detection of zombie code (reintroduced reverted logic)."""
    file_path: str
    symbol_id: str
    original_revert: RevertEvent
    similarity_score: float
    structural_hash: str
    explanation: str


class AnalysisPhase(Enum):
    """Phases of sentinel analysis."""
    INITIALIZING = "initializing"
    LOADING_HISTORY = "loading_history"
    DETECTING_REVERTS = "detecting_reverts"
    TRACKING_OSCILLATIONS = "tracking_oscillations"
    BUILDING_GRAPHS = "building_graphs"
    ASSESSING_RISKS = "assessing_risks"
    GENERATING_INSIGHTS = "generating_insights"
    COMPLETE = "complete"


@dataclass
class SentinelAnalysisResult:
    """Result of a full sentinel analysis."""
    repo_id: str
    commits_analyzed: int
    reverts_found: int
    oscillating_symbols: int
    high_risk_symbols: int
    phase: AnalysisPhase
    errors: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0


@dataclass
class PatchRiskAnalysis:
    """Result of analyzing a patch for risk."""
    file_path: str
    risk_level: RiskLevel
    risk_score: float
    similar_reverts: List[RevertEvent] = field(default_factory=list)
    oscillating_symbols: List[OscillationMetrics] = field(default_factory=list)
    zombie_patterns: List[ZombieCodeDetection] = field(default_factory=list)
    affected_dependents: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    explanation: str = ""


class HistoricalSentinelService:
    """
    The Living Legend Orchestrator.
    
    This service provides the "sequential knowledge" that AI agents lack.
    It answers the question: "Has this been tried before? What happened?"
    
    Key capabilities:
    1. Detect explicit and implicit reverts
    2. Track code oscillation patterns
    3. Identify zombie code reintroduction
    4. Assess risk based on historical context
    5. Provide graph-aware impact analysis
    6. Generate LLM insights with temporal context
    
    V1 Implementation:
    - Uses local storage (JSON files) instead of SQLite
    - In-memory caching with LRU eviction
    - Rustworkx graph for fast dependency analysis
    """
    
    # Configuration
    DEFAULT_LOOKBACK_COMMITS = 500
    DEFAULT_LOOKBACK_DAYS = 180
    CACHE_MAX_SIZE = 100
    OSCILLATION_WINDOW_DAYS = 30
    HIGH_RISK_THRESHOLD = 0.7
    
    def __init__(
        self,
        git_service: GitService,
        storage: SentinelStore,
        llm_service: Optional[LLMService] = None,
        graph_manager: Optional[CommitGraphManager] = None
    ):
        self.git_service = git_service
        self.storage = storage
        self.llm_service = llm_service
        self.graph_manager = graph_manager
        
        # Initialize components
        self.revert_detector = RevertDetector(git_service, llm_service=llm_service)
        self.oscillation_tracker = OscillationTracker(git_service)
        self.risk_assessor = LivingLegendAssessor(
            git_service=git_service,
            revert_detector=self.revert_detector,
            oscillation_tracker=self.oscillation_tracker,
            llm_service=llm_service
        )
        
        # Compute repo ID
        self.repo_id = self._compute_repo_id()
    
    def _compute_repo_id(self) -> str:
        """Compute a unique ID for the repository."""
        try:
            repo_path = self.git_service.repo.working_dir
            return hashlib.sha256(repo_path.encode()).hexdigest()[:16]
        except Exception:
            return "unknown"
    
    def _compute_added_lines_hash(self, content: str) -> str:
        """
        Compute a structural hash of content.
        
        Args:
            content: Code content (already extracted added lines, or raw code)
            
        Returns:
            32-character hex hash string
        """
        from models.sentinel_schemas import compute_structural_hash
        return compute_structural_hash(content, normalize=True)
    
    # ==================== Core Analysis API ====================
    
    async def analyze_repository(
        self,
        max_commits: int = None,
        lookback_days: int = None,
        force_full: bool = False
    ) -> SentinelAnalysisResult:
        """Analyze repository for historical patterns."""
        max_commits = max_commits or self.DEFAULT_LOOKBACK_COMMITS
        lookback_days = lookback_days or self.DEFAULT_LOOKBACK_DAYS
        
        start_time = datetime.now(timezone.utc)
        errors = []
        
        result = SentinelAnalysisResult(
            repo_id=self.repo_id,
            commits_analyzed=0,
            reverts_found=0,
            oscillating_symbols=0,
            high_risk_symbols=0,
            phase=AnalysisPhase.INITIALIZING
        )
        
        try:
            # Get commits to analyze
            commits = self._get_commits_to_analyze(max_commits, lookback_days, force_full)
            result.commits_analyzed = len(commits)
            
            # Detect reverts
            result.phase = AnalysisPhase.DETECTING_REVERTS
            reverts = await self._detect_all_reverts(commits)
            result.reverts_found = len(reverts)
            
            # Track oscillations
            result.phase = AnalysisPhase.TRACKING_OSCILLATIONS
            oscillations = await self._track_all_oscillations(commits)
            result.oscillating_symbols = len([o for o in oscillations.values() if o.is_flapping])
            
            result.phase = AnalysisPhase.COMPLETE
            
        except Exception as e:
            errors.append(str(e))
        
        result.errors = errors
        result.duration_seconds = (datetime.now(timezone.utc) - start_time).total_seconds()
        
        return result
    
    async def analyze_patch_risk(
        self,
        file_path: str,
        diff_content: str,
        include_llm_insights: bool = True
    ) -> PatchRiskAnalysis:
        """Analyze the risk of a proposed patch."""
        # Parse symbols from diff
        changed_symbols = self._parse_diff_symbols(file_path, diff_content)
        
        # Find similar reverts
        similar_reverts = await self._find_similar_reverts(file_path, diff_content, changed_symbols)
        
        # Get oscillation metrics for affected symbols
        oscillating = []
        for sym in changed_symbols:
            metrics = self.oscillation_tracker.calculate_oscillation(sym)
            if metrics.is_flapping:
                oscillating.append(metrics)
        
        # Detect zombie patterns
        zombies = await self._detect_zombie_patterns(file_path, diff_content, changed_symbols)
        
        # Calculate risk score
        risk_score = self._calculate_patch_risk_score(
            similar_reverts=similar_reverts,
            oscillating_symbols=oscillating,
            zombie_patterns=zombies,
            symbol_risks={},
            affected_dependents=[],
            hotspot_overlap=[]
        )
        
        risk_level = self._score_to_level(risk_score)
        
        # Generate explanation
        explanation = self._generate_basic_explanation(
            similar_reverts, oscillating, zombies, risk_level
        )
        
        return PatchRiskAnalysis(
            file_path=file_path,
            risk_level=risk_level,
            risk_score=risk_score,
            similar_reverts=similar_reverts,
            oscillating_symbols=oscillating,
            zombie_patterns=zombies,
            explanation=explanation
        )
    
    async def get_symbol_history(
        self,
        symbol_name: str,
        file_path: Optional[str] = None
    ) -> HistoricalContext:
        """Get historical context for a symbol."""
        reverts = self.revert_detector.get_reverts_for_symbol(symbol_name)
        oscillation = self.oscillation_tracker.calculate_oscillation(symbol_name)
        
        return HistoricalContext(
            symbol_or_file=symbol_name,
            reverts=reverts,
            oscillation=oscillation
        )
        
    async def get_revert_history(
        self,
        file_path: Optional[str] = None,
        symbol_name: Optional[str] = None,
        limit: int = 50
    ) -> List[RevertEvent]:
        """
        Get revert history for a file or symbol.
        
        Args:
            file_path: Optional file path to filter by
            symbol_name: Optional symbol name to filter by
            limit: Maximum number of reverts to return
            
        Returns:
            List of RevertEvent objects
        """
        # First ensure we have scanned for reverts
        if not self.revert_detector._revert_cache:
            await self.revert_detector.scan_history(
                max_commits=self.DEFAULT_LOOKBACK_COMMITS
            )
        
        reverts: List[RevertEvent] = []
        
        if file_path:
            # Get reverts affecting this file
            reverts = self.revert_detector.get_reverts_for_file(file_path)
        elif symbol_name:
            # Get reverts affecting this symbol
            reverts = self.revert_detector.get_reverts_for_symbol(symbol_name)
        else:
            # Get all reverts
            reverts = list(self.revert_detector._revert_cache.values())
        
        # Sort by timestamp (most recent first) and limit
        reverts = sorted(
            reverts,
            key=lambda r: r.timestamp,
            reverse=True
        )[:limit]
        
        return reverts
    
    async def check_revert_status(
        self,
        commit_hash: str
    ) -> Optional[RevertEvent]:
        """Check if a commit was reverted."""
        reverts = [r for r in self.revert_detector._revert_cache.values() 
                   if r.target_commit == commit_hash]
        return reverts[0] if reverts else None
    
    async def check_zombie_pattern(
        self,
        file_path: str,
        diff_content: str
    ) -> Dict[str, Any]:
        """
        Check if a proposed change reintroduces previously reverted code.
        
        Args:
            file_path: Path to the file being modified
            diff_content: Either a unified diff OR raw code content
            
        Returns:
            Dict with zombie detection results
        """
        import sys
        
        # Ensure we have revert history
        if not self.revert_detector._revert_cache:
            print(f"[Sentinel] No revert cache found, scanning history...", file=sys.stderr)
            reverts = await self.revert_detector.scan_history()
            print(f"[Sentinel] Found {len(reverts)} reverts in history", file=sys.stderr)
        
        # Parse diff to extract affected symbols
        changed_symbols = self._parse_diff_symbols(file_path, diff_content)
        
        # Detect zombie patterns
        zombies = await self._detect_zombie_patterns(file_path, diff_content, changed_symbols)
        
        return {
            "file_path": file_path,
            "zombies_found": len(zombies) > 0,
            "zombie_count": len(zombies),
            "zombies": zombies,
            "reverts_checked": len(self.revert_detector._revert_cache),
            "symbols_analyzed": changed_symbols
        }

    def _extract_content_from_diff_or_raw(self, diff_content: str) -> Tuple[str, bool]:
        """
        Extract content from either a diff or raw code.
        
        Returns:
            Tuple of (content, is_diff)
            - content: The code content to analyze
            - is_diff: True if input was a diff, False if raw code
        """
        import sys
    
        # Check if this looks like a unified diff
        has_diff_markers = any(
            line.startswith(('+++ ', '--- ', '@@ ', 'diff --git'))
            for line in diff_content.split('\n')[:20]  # Check first 20 lines
        )
    
        print(f"[Sentinel] _extract_content_from_diff_or_raw:", file=sys.stderr)
        print(f"[Sentinel]   Input length: {len(diff_content)} chars", file=sys.stderr)
        print(f"[Sentinel]   Has diff markers: {has_diff_markers}", file=sys.stderr)
    
        if has_diff_markers:
            # Extract added lines from diff
            added_lines = []
            for line in diff_content.split('\n'):
                if line.startswith('+') and not line.startswith('+++'):
                    added_lines.append(line[1:])
        
            if added_lines:
                print(f"[Sentinel]   Extracted {len(added_lines)} added lines from diff", file=sys.stderr)
                return '\n'.join(added_lines), True
    
        # Not a diff or no added lines - treat as raw code
        print(f"[Sentinel]   Treating as raw code", file=sys.stderr)
        return diff_content, False

    async def _detect_zombie_patterns(
        self,
        file_path: str,
        diff_content: str,
        changed_symbols: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Detect if a change reintroduces previously reverted code (zombie patterns).
        
        Handles both:
        1. Standard unified diffs (extracts added lines)
        2. Raw code content (compares entire content against reverted code)
        
        Args:
            file_path: Path to the file being modified
            diff_content: Unified diff OR raw code content
            changed_symbols: List of affected symbol names
            
        Returns:
            List of detected zombie patterns with details
        """
        import sys
        from difflib import SequenceMatcher
        
        zombies = []
        
        # Extract content - handles both diff and raw code
        added_content, is_diff = self._extract_content_from_diff_or_raw(diff_content)
        
        if not added_content.strip():
            print(f"[Sentinel] No content to analyze", file=sys.stderr)
            return zombies
        
        added_hash = compute_structural_hash(added_content)
        
        print(f"[Sentinel] === Zombie Pattern Detection ===", file=sys.stderr)
        print(f"[Sentinel] File: {file_path}", file=sys.stderr)
        print(f"[Sentinel] Input type: {'diff' if is_diff else 'raw code'}", file=sys.stderr)
        print(f"[Sentinel] Content lines: {len(added_content.split(chr(10)))}", file=sys.stderr)
        print(f"[Sentinel] Content preview: {added_content[:200]}...", file=sys.stderr)
        print(f"[Sentinel] Content hash: {added_hash[:16]}...", file=sys.stderr)
        
        # Get cached reverts
        reverts_in_cache = list(self.revert_detector._revert_cache.values())
        print(f"[Sentinel] Reverts in cache: {len(reverts_in_cache)}", file=sys.stderr)
        
        # Check each revert for similarity
        similarity_threshold = 0.6
        
        for revert in reverts_in_cache:
            print(f"[Sentinel] Checking revert: {revert.revert_commit[:8]}", file=sys.stderr)
            print(f"[Sentinel]   Target: {revert.target_commit[:8]}", file=sys.stderr)
            print(f"[Sentinel]   Affected files: {revert.affected_files[:3]}...", file=sys.stderr)
            
            # Check if this file was affected
            file_match = any(
                file_path in f or f in file_path 
                for f in revert.affected_files
            )
            print(f"[Sentinel]   File match: {file_match}", file=sys.stderr)
            
            if not file_match:
                continue
            
            # Get the original commit's content (the code that was reverted)
            try:
                # Get the content that was ADDED in the original commit (before revert)
                original_diff = self.git_service.repo.git.show(
                    revert.target_commit,
                    '--pretty=format:',
                    '--'
                )
                
                # Extract added lines from original commit
                original_added = []
                for line in original_diff.split('\n'):
                    if line.startswith('+') and not line.startswith('+++'):
                        original_added.append(line[1:])
                
                original_content = '\n'.join(original_added)
                print(f"[Sentinel]   Original commit had {len(original_added)} added lines", file=sys.stderr)
                
                if not original_content.strip():
                    print(f"[Sentinel]   No content in original commit to compare", file=sys.stderr)
                    continue
                
                print(f"[Sentinel]   Original content preview: {original_content[:200]}...", file=sys.stderr)
                
                # Compute similarity between new content and originally reverted content
                similarity = SequenceMatcher(
                    None, 
                    added_content.lower(), 
                    original_content.lower()
                ).ratio()
                
                print(f"[Sentinel]   Similarity score: {similarity*100:.2f}%", file=sys.stderr)
                
                if similarity >= similarity_threshold:
                    print(f"[Sentinel]   ZOMBIE DETECTED! Similarity {similarity*100:.1f}% >= threshold", file=sys.stderr)
                    zombies.append({
                        "file_path": file_path,
                        "symbol": changed_symbols[0] if changed_symbols else "unknown",
                        "original_revert_commit": revert.revert_commit,
                        "original_target_commit": revert.target_commit,
                        "revert_reason": revert.reason,
                        "similarity_score": similarity,
                        "structural_hash": added_hash,
                        "explanation": (
                            f"This code is {similarity*100:.0f}% similar to code that was "
                            f"reverted in commit {revert.revert_commit[:8]}. "
                            f"Original reason: {revert.reason}"
                        )
                    })
                else:
                    print(f"[Sentinel]   Similarity below threshold ({similarity_threshold})", file=sys.stderr)
                    
            except Exception as e:
                print(f"[Sentinel]   Error getting original commit: {e}", file=sys.stderr)
        
        # If no zombies found via reverts, scan recent history for similar deletions
        if not zombies:
            print(f"[Sentinel] Scanning for similar deletions in recent history...", file=sys.stderr)
            zombies.extend(await self._scan_for_similar_deletions(
                file_path, added_content, added_hash, similarity_threshold
            ))
        
        print(f"[Sentinel] === Detection complete: {len(zombies)} zombie patterns found ===", file=sys.stderr)
        return zombies

    async def _scan_for_similar_deletions(
        self,
        file_path: str,
        added_content: str,
        added_hash: str,
        similarity_threshold: float
    ) -> List[Dict[str, Any]]:
        """
        Scan recent commits for deletions similar to what we're adding.
        
        This catches cases where code was deleted (but not via formal revert)
        and is now being re-added.
        """
        import sys
        from difflib import SequenceMatcher
        
        zombies = []
        
        try:
            # Get recent commits that touched this file
            commits = list(self.git_service.repo.iter_commits(
                paths=file_path,
                max_count=10
            ))
            
            print(f"[Sentinel] Scanning {len(commits)} commits affecting {file_path}", file=sys.stderr)
            
            for commit in commits:
                try:
                    # Get the diff for this commit
                    if commit.parents:
                        diff = commit.diff(commit.parents[0], paths=file_path)
                    else:
                        continue
                    
                    # Look for deleted lines
                    for d in diff:
                        if d.a_blob:
                            try:
                                old_content = d.a_blob.data_stream.read().decode('utf-8', errors='ignore')
                                new_content = d.b_blob.data_stream.read().decode('utf-8', errors='ignore') if d.b_blob else ""
                                
                                # Find lines that were in old but not in new (deletions)
                                old_lines = set(old_content.split('\n'))
                                new_lines = set(new_content.split('\n'))
                                deleted_lines = old_lines - new_lines
                                
                                if len(deleted_lines) > 5:  # Significant deletion
                                    deleted_content = '\n'.join(deleted_lines)
                                    
                                    # Check similarity with what we're adding
                                    similarity = SequenceMatcher(
                                        None,
                                        added_content.lower(),
                                        deleted_content.lower()
                                    ).ratio()
                                    
                                    print(f"[Sentinel]   Commit {commit.hexsha[:8]}: "
                                          f"{len(deleted_lines)} lines deleted, "
                                          f"similarity {similarity*100:.0f}%", file=sys.stderr)
                                    
                                    if similarity >= similarity_threshold:
                                        print(f"[Sentinel]   Found similar deletion in {commit.hexsha[:8]} "
                                              f"(similarity: {similarity*100:.0f}%)", file=sys.stderr)
                                        
                                        zombies.append({
                                            "file_path": file_path,
                                            "symbol": "unknown",
                                            "original_revert_commit": commit.hexsha,
                                            "original_target_commit": commit.parents[0].hexsha if commit.parents else "",
                                            "revert_reason": f"Code deleted in commit: {commit.message[:50]}",
                                            "similarity_score": similarity,
                                            "structural_hash": added_hash,
                                            "explanation": (
                                                f"This code is {similarity*100:.0f}% similar to code deleted "
                                                f"in commit {commit.hexsha[:8]}: {commit.message.split(chr(10))[0][:50]}"
                                            )
                                        })
                                        
                            except Exception as e:
                                pass  # Skip unreadable blobs
                                
                except Exception as e:
                    pass  # Skip problematic commits
                    
        except Exception as e:
            print(f"[Sentinel] Error scanning history: {e}", file=sys.stderr)
        
        return zombies

    def _parse_diff_symbols(self, file_path: str, diff_content: str) -> List[str]:
        """
        Parse a diff or raw code to extract affected symbol names.
        
        Args:
            file_path: Path to the file being modified
            diff_content: Unified diff OR raw code content
            
        Returns:
            List of symbol names that appear to be affected
        """
        import re
        
        symbols = []
        
        # Determine if this is a diff or raw code
        content, is_diff = self._extract_content_from_diff_or_raw(diff_content)
        
        # Parse for symbol definitions
        for line in content.split('\n'):
            line_content = line.strip()
            
            # Python function/method
            if line_content.startswith('def '):
                match = re.match(r'def\s+(\w+)\s*\(', line_content)
                if match:
                    symbols.append(match.group(1))
            
            # Python class
            elif line_content.startswith('class '):
                match = re.match(r'class\s+(\w+)\s*[:\(]', line_content)
                if match:
                    symbols.append(match.group(1))
            
            # JavaScript/TypeScript function
            elif 'function ' in line_content:
                match = re.search(r'function\s+(\w+)\s*\(', line_content)
                if match:
                    symbols.append(match.group(1))
            
            # Arrow functions and const assignments
            elif re.match(r'(?:const|let|var)\s+\w+\s*=', line_content):
                match = re.match(r'(?:const|let|var)\s+(\w+)\s*=', line_content)
                if match:
                    symbols.append(match.group(1))
        
        # Also create a file-level symbol for the file itself
        if not symbols:
            symbols.append(f"file:`{file_path}`")
        
        return symbols

    async def _populate_oscillation_from_history(self, time_window_days: int = 30):
        """
        Populate oscillation tracker from git history.
        
        This scans recent commits to build oscillation data without
        requiring a full temporal analysis.
        """
        import sys
        from datetime import datetime, timezone, timedelta
        from models.sentinel_schemas import SymbolEvent, ChangeClassification, compute_structural_hash
        
        print(f"[Sentinel] Populating oscillation data from git history...", file=sys.stderr)
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=time_window_days)
        
        try:
            # Get recent commits
            commits = list(self.git_service.repo.iter_commits(max_count=200))
            print(f"[Sentinel] Scanning {len(commits)} commits for oscillation data", file=sys.stderr)
            
            events_recorded = 0
            
            for commit in commits:
                # Skip commits outside time window
                commit_time = commit.committed_datetime
                if commit_time.tzinfo is None:
                    commit_time = commit_time.replace(tzinfo=timezone.utc)
                
                if commit_time < cutoff_date:
                    continue
                
                # Get changed files
                try:
                    if commit.parents:
                        diffs = commit.diff(commit.parents[0])
                    else:
                        diffs = commit.diff(None)  # Initial commit
                except Exception as e:
                    print(f"[Sentinel] Error getting diff for {commit.hexsha[:8]}: {e}", file=sys.stderr)
                    continue
                
                for diff in diffs:
                    file_path = diff.b_path or diff.a_path
                    if not file_path:
                        continue
                    
                    # Skip non-code files
                    if not any(file_path.endswith(ext) for ext in ['.py', '.ts', '.js', '.java', '.go', '.rs']):
                        continue
                    
                    # Determine change type
                    if diff.new_file:
                        change_type = ChangeClassification.ADD
                    elif diff.deleted_file:
                        change_type = ChangeClassification.DELETE
                    elif diff.renamed:
                        change_type = ChangeClassification.RENAME
                    else:
                        change_type = ChangeClassification.MODIFY
                    
                    # Create a symbol event for the file (simplified - no SCIP analysis)
                    # Use file path as symbol ID for file-level tracking
                    symbol_id = f"file:`{file_path}`"
                    
                    # Calculate lines changed
                    try:
                        stats = commit.stats.files.get(file_path, {})
                        lines_added = stats.get('insertions', 0)
                        lines_removed = stats.get('deletions', 0)
                    except Exception:
                        lines_added = 0
                        lines_removed = 0
                    
                    # Create and record the event
                    event = SymbolEvent(
                        symbol_id=symbol_id,
                        commit_hash=commit.hexsha,
                        timestamp=commit_time,
                        change_type=change_type,
                        structural_hash=compute_structural_hash(file_path + commit.hexsha),
                        author=commit.author.name if commit.author else "unknown",
                        message_summary=commit.message[:100] if commit.message else "",
                        lines_added=lines_added,
                        lines_removed=lines_removed
                    )
                    
                    self.oscillation_tracker.record_event(event)
                    events_recorded += 1
            
            print(f"[Sentinel] Recorded {events_recorded} oscillation events from git history", file=sys.stderr)
            
        except Exception as e:
            print(f"[Sentinel] Error populating oscillation data: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc(file=sys.stderr)
            raise


def create_sentinel_service(
    git_service: GitService,
    temporal_service: Optional[Any] = None,
    llm_service: Optional[LLMService] = None,
    store: Optional[SentinelStore] = None,
    graph_manager: Optional[CommitGraphManager] = None,
) -> "HistoricalSentinelService":
    """
    Factory function for creating HistoricalSentinelService.
    
    Used by mcp_server.get_services() to initialize the sentinel.
    
    Args:
        git_service: GitService instance
        temporal_service: Optional TemporalSCIPService (currently unused in V1)
        llm_service: Optional LLMService for insights
        store: Optional SentinelStore for persistence
        graph_manager: Optional CommitGraphManager for dependency analysis
        
    Returns:
        Configured HistoricalSentinelService instance
    """
    storage = store if store is not None else SentinelStore()
    return HistoricalSentinelService(
        git_service=git_service,
        storage=storage,
        llm_service=llm_service,
        graph_manager=graph_manager,
    )


