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
import os
import sys
import hashlib
import subprocess
import traceback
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
        
        # Normalize file path
        file_path = self._normalize_file_path(file_path)
        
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

    def _normalize_file_path(self, file_path: str) -> str:
        """
        Normalize a file path for git operations.

        - If `file_path` is inside the current repo, return a path relative to repo root.
        - If it's outside the repo (or cannot be normalized safely), return the original input.
        """
        if not file_path:
            return file_path

        repo_root = os.path.abspath(getattr(self.git_service.repo, "working_dir", "") or "")
        if not repo_root:
            return file_path

        # Convert to absolute so we can reliably check containment.
        abs_path = os.path.abspath(file_path) if os.path.isabs(file_path) else os.path.abspath(
            os.path.join(repo_root, file_path)
        )

        try:
            common = os.path.commonpath([repo_root, abs_path])
        except ValueError:
            # e.g., different drives on Windows
            return file_path

        # If outside repo, keep as-is (caller should avoid git commands).
        if common != repo_root:
            return file_path

        return os.path.relpath(abs_path, repo_root)

    def _is_path_in_repo(self, file_path: str) -> bool:
        """Return True if file_path is relative-to-repo (i.e., safe for `git show HEAD:{path}` usage)."""
        if not file_path:
            return False
        return not os.path.isabs(file_path) and not file_path.startswith("..")

    async def _populate_oscillation_from_history(self, time_window_days: int = 30):
        """
        Populate oscillation tracker from git history.

        This scans recent commits to build oscillation data without
        requiring a full temporal analysis.
        """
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
            traceback.print_exc(file=sys.stderr)
            raise
        
# ==================== Chesterton's Fence API ====================

    
    async def find_chestertons_fences(
        self,
        file_path: str
    ) -> List[Dict[str, Any]]:
        """
        Find potential Chesterton's Fences in a file.
        
        A Chesterton's Fence is code that appears unnecessary but exists for
        a specific historical reason - often to prevent a past bug.
        
        Returns rich context including:
        - The commit that added the code and WHY
        - Whether it was added after a bug fix or incident
        - Revert events that motivated the code
        - Risk classification for removal
        """
        fences: List[Dict[str, Any]] = []
        normalized_path = self._normalize_file_path(file_path)
        
        # ==================== Step 1: Get git blame for the file ====================
        try:
            blame_data = await self._get_file_blame(normalized_path)
        except Exception as e:
            print(f"[Sentinel] Could not get blame for {file_path}: {e}", file=sys.stderr)
            return []
        
        # ==================== Step 2: Identify candidate lines ====================
        # Lines with defensive patterns, bug-related comments, or old stable code
        candidates = self._identify_fence_candidates(normalized_path, blame_data)
        
        # ==================== Step 3: Enrich each candidate with historical context ====================
        for candidate in candidates:
            fence = await self._enrich_fence_candidate(candidate, normalized_path)
            if fence:
                fences.append(fence)
        
        # Sort by risk level (highest first)
        risk_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        fences.sort(key=lambda f: risk_order.get(f.get("risk_level", "low"), 4))
        
        return fences
    
    async def _get_file_blame(self, file_path: str) -> List[Dict[str, Any]]:
        """Get git blame data for a file."""
        try:
            # Normalize file path to relative
            file_path = self._normalize_file_path(file_path)
            
            result = subprocess.run(
                ["git", "blame", "--line-porcelain", file_path],
                cwd=self.git_service.repo.working_dir,
                capture_output=True,
                text=True,
                timeout=30
            )
            if result.returncode != 0:
                print(f"[Sentinel] Blame command failed: {result.stderr}", file=sys.stderr)
                return []
            
            blame_lines = []
            current_entry = {}
            current_line_number = 0
            
            for line in result.stdout.split('\n'):
                if line.startswith('\t'):
                    # This is the actual code line
                    current_entry['code'] = line[1:]  # Remove leading tab
                    current_entry['line_number'] = current_line_number
                    blame_lines.append(current_entry)
                    current_entry = {}
                elif line.startswith('author '):
                    current_entry['author'] = line[7:]
                elif line.startswith('author-time '):
                    try:
                        current_entry['timestamp'] = int(line[12:])
                    except ValueError:
                        current_entry['timestamp'] = 0
                elif line.startswith('summary '):
                    current_entry['message'] = line[8:]
                elif line and not line.startswith((' ', '\t')):
                    # This might be a commit hash line
                    # Format: <sha1> <orig-line> <final-line> [<num-lines>]
                    # The SHA1 is always 40 hex characters
                    parts = line.split(' ')
                    if len(parts) >= 1 and len(parts[0]) == 40:
                        # Valid commit hash
                        try:
                            # Verify it's a valid hex string
                            int(parts[0], 16)
                            current_entry['commit'] = parts[0]
                            
                            # Try to extract line number from parts[2] (final-line)
                            if len(parts) >= 3:
                                try:
                                    current_line_number = int(parts[2])
                                except ValueError:
                                    # parts[2] is not a number, use incremental
                                    current_line_number += 1
                            else:
                                current_line_number += 1
                        except ValueError:
                            # Not a valid hex hash, skip
                            pass
            
            return blame_lines
        except subprocess.TimeoutExpired:
            print(f"[Sentinel] Blame timed out for {file_path}", file=sys.stderr)
            return []
        except Exception as e:
            print(f"[Sentinel] Blame failed: {e}", file=sys.stderr)
            return []
    
    def _identify_fence_candidates(
        self,
        file_path: str,
        blame_data: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Identify lines that might be Chesterton's Fences."""
        candidates = []
        
        # Keywords that suggest defensive/bug-fix code
        defensive_keywords = {
            'fix', 'bug', 'workaround', 'hack', 'todo', 'fixme', 'xxx',
            'note:', 'warning:', 'caution:', 'do not remove', 'do not delete',
            'needed for', 'required for', 'prevents', 'handles edge case',
            'backwards compat', 'legacy', 'deprecated but'
        }
        
        # Patterns that suggest defensive code structure
        defensive_patterns = [
            r'if\s+\w+\s+is\s+None',           # None checks
            r'if\s+not\s+\w+',                  # Falsy checks
            r'except\s+\w*:',                   # Exception handlers
            r'try:',                            # Try blocks
            r'assert\s+',                       # Assertions
            r'\.get\([^,]+,\s*[^)]+\)',        # Dict.get with default
            r'or\s+["\'][^"\']*["\']',         # Fallback values
            r'if\s+len\(\w+\)\s*[<>=]',        # Length checks
        ]
        
        for i, blame_entry in enumerate(blame_data):
            code = blame_entry.get('code', '')
            code_lower = code.lower()
            message = blame_entry.get('message', '').lower()
            
            is_candidate = False
            reason = []
            
            # Check for defensive keywords in comments
            if '#' in code:
                comment = code[code.index('#'):].lower()
                for keyword in defensive_keywords:
                    if keyword in comment:
                        is_candidate = True
                        reason.append(f"Comment contains '{keyword}'")
                        break
            
            # Check commit message for bug-fix indicators
            bug_message_keywords = ['fix', 'bug', 'issue', 'error', 'crash', 'revert', 'hotfix']
            for keyword in bug_message_keywords:
                if keyword in message:
                    is_candidate = True
                    reason.append(f"Commit message indicates '{keyword}'")
                    break
            
            # Check for defensive code patterns
            for pattern in defensive_patterns:
                if re.search(pattern, code):
                    is_candidate = True
                    reason.append(f"Defensive pattern: {pattern[:30]}...")
                    break
            
            # Check for old stable code (> 1 year without changes)
            timestamp = blame_entry.get('timestamp', 0)
            if timestamp:
                age_days = (datetime.now().timestamp() - timestamp) / 86400
                if age_days > 365:
                    is_candidate = True
                    reason.append(f"Code unchanged for {int(age_days)} days")
            
            if is_candidate:
                candidates.append({
                    'line_number': blame_entry.get('line_number', i + 1),
                    'code': code,
                    'commit': blame_entry.get('commit', ''),
                    'author': blame_entry.get('author', ''),
                    'timestamp': timestamp,
                    'message': blame_entry.get('message', ''),
                    'detection_reasons': reason
                })
        
        return candidates
    
    async def _enrich_fence_candidate(
        self,
        candidate: Dict[str, Any],
        file_path: str
    ) -> Optional[Dict[str, Any]]:
        """Enrich a fence candidate with deep historical context."""
        commit_hash = candidate.get('commit', '')
        if not commit_hash or len(commit_hash) < 7:
            return None
        
        # ==================== Get commit details ====================
        try:
            commit = self.git_service.repo.commit(commit_hash)
        except Exception:
            return None
        
        commit_message = commit.message.strip()
        commit_date = commit.committed_datetime
        author = commit.author.name
        
        # ==================== Check if this commit was a bug fix ====================
        is_bug_fix = self._is_bug_fix_commit(commit_message)
        
        # ==================== Check if related to a revert ====================
        related_reverts = await self._find_related_reverts(commit_hash, file_path)
        
        # ==================== Check if commit was right after a revert ====================
        is_post_revert_fix = await self._is_post_revert_fix(commit_hash, file_path)
        
        # ==================== Calculate age and churn ====================
        age_days = (datetime.now(timezone.utc) - commit_date.replace(tzinfo=timezone.utc)).days
        recent_churn = await self._get_line_churn(file_path, candidate['line_number'])
        
        # ==================== Determine risk level ====================
        risk_level = self._calculate_fence_risk(
            is_bug_fix=is_bug_fix,
            related_reverts=related_reverts,
            is_post_revert_fix=is_post_revert_fix,
            age_days=age_days,
            recent_churn=recent_churn
        )
        
        # ==================== Generate LLM insight if available ====================
        insight = await self._generate_fence_insight(
            candidate, commit_message, is_bug_fix, related_reverts, risk_level
        )
        
        return {
            "line_number": candidate['line_number'],
            "code": candidate['code'],
            "risk_level": risk_level,
            
            # Historical context
            "added_in_commit": commit_hash[:8],
            "added_by": author,
            "added_date": commit_date.strftime('%Y-%m-%d'),
            "age_days": age_days,
            "commit_message": commit_message[:200],
            
            # Classification
            "is_bug_fix": is_bug_fix,
            "is_post_revert_fix": is_post_revert_fix,
            "related_reverts": [r['revert_commit'][:8] for r in related_reverts],
            
            # Detection info
            "detection_reasons": candidate['detection_reasons'],
            "recent_churn": recent_churn,
            
            # Actionable insight
            "insight": insight,
            "recommendation": self._get_recommendation(risk_level, is_bug_fix, related_reverts)
        }
    
    def _is_bug_fix_commit(self, message: str) -> bool:
        """Check if a commit message indicates a bug fix."""
        message_lower = message.lower()
        bug_keywords = [
            'fix', 'bug', 'issue', 'error', 'crash', 'broken', 'regression',
            'hotfix', 'patch', 'resolve', 'correct', 'repair'
        ]
        return any(kw in message_lower for kw in bug_keywords)
    
    async def _find_related_reverts(
        self,
        commit_hash: str,
        file_path: str
    ) -> List[Dict[str, Any]]:
        """Find revert events related to this commit or file."""
        related = []
        
        # Check if this commit was later reverted
        for revert in self.revert_detector._revert_cache.values():
            if revert.target_commit.startswith(commit_hash[:8]):
                related.append({
                    'revert_commit': revert.revert_commit,
                    'reason': revert.reason,
                    'relationship': 'this_commit_was_reverted'
                })
            elif file_path in revert.affected_files:
                related.append({
                    'revert_commit': revert.revert_commit,
                    'reason': revert.reason,
                    'relationship': 'same_file_had_revert'
                })
        
        return related
    
    async def _is_post_revert_fix(self, commit_hash: str, file_path: str) -> bool:
        """Check if this commit came right after a revert affecting the same file."""
        try:
            commit = self.git_service.repo.commit(commit_hash)
            if not commit.parents:
                return False
            
            # Check the 3 commits before this one
            for parent in list(commit.parents)[:1]:
                for ancestor in list(parent.iter_parents())[:3]:
                    message = ancestor.message.lower()
                    if 'revert' in message:
                        # Check if revert affected same file
                        try:
                            diff = ancestor.diff(ancestor.parents[0] if ancestor.parents else None)
                            for d in diff:
                                if file_path in (d.a_path or '', d.b_path or ''):
                                    return True
                        except Exception:
                            pass
        except Exception:
            pass
        
        return False
    
    async def _get_line_churn(self, file_path: str, line_number: int) -> int:
        """Get how many times this line area has changed recently."""
        # Simplified: count commits touching this file in last 90 days
        try:
            result = subprocess.run(
                ["git", "log", "--oneline", "--since=90.days", "--", file_path],
                cwd=self.git_service.repo.working_dir,
                capture_output=True,
                text=True,
                timeout=10
            )
            return len(result.stdout.strip().split('\n')) if result.stdout.strip() else 0
        except Exception:
            return 0
    
    def _calculate_fence_risk(
        self,
        is_bug_fix: bool,
        related_reverts: List[Dict],
        is_post_revert_fix: bool,
        age_days: int,
        recent_churn: int
    ) -> str:
        """Calculate risk level for removing/modifying this fence."""
        score = 0
        
        # Bug fix code = higher risk
        if is_bug_fix:
            score += 2
        
        # Related to reverts = much higher risk
        if related_reverts:
            score += 3
        
        # Post-revert fix = critical
        if is_post_revert_fix:
            score += 4
        
        # Old stable code = higher risk (load-bearing legacy)
        if age_days > 730:  # > 2 years
            score += 2
        elif age_days > 365:  # > 1 year
            score += 1
        
        # Low recent churn = stable, risky to change
        if recent_churn == 0:
            score += 1
        
        if score >= 6:
            return "critical"
        elif score >= 4:
            return "high"
        elif score >= 2:
            return "medium"
        else:
            return "low"
    
    async def _generate_fence_insight(
        self,
        candidate: Dict[str, Any],
        commit_message: str,
        is_bug_fix: bool,
        related_reverts: List[Dict],
        risk_level: str
    ) -> str:
        """Generate an LLM-powered insight about why this fence exists."""
        if not self.llm_service:
            # Fallback to rule-based insight
            return self._generate_fallback_insight(
                candidate, commit_message, is_bug_fix, related_reverts, risk_level
            )
        
        prompt = f"""Analyze this code and explain WHY it likely exists based on the historical context.

Code: {candidate['code'][:200]}
Commit message: {commit_message[:200]}
Is bug fix: {is_bug_fix}
Related reverts: {len(related_reverts)}
Risk level: {risk_level}

In 1-2 sentences, explain:
1. Why this code was likely added
2. What might break if it's removed

Be specific and actionable."""

        try:
            response = await self.llm_service.complete(prompt)
            return response.content[:500]
        except Exception:
            return self._generate_fallback_insight(
                candidate, commit_message, is_bug_fix, related_reverts, risk_level
            )
    
    def _generate_fallback_insight(
        self,
        candidate: Dict[str, Any],
        commit_message: str,
        is_bug_fix: bool,
        related_reverts: List[Dict],
        risk_level: str
    ) -> str:
        """Generate insight without LLM."""
        parts = []
        
        if is_bug_fix:
            parts.append(f"Added as part of a bug fix: '{commit_message[:80]}...'")
        
        if related_reverts:
            parts.append(f"Related to {len(related_reverts)} revert event(s) - likely prevents a previously-fixed bug")
        
        if 'defensive' in str(candidate.get('detection_reasons', [])).lower():
            parts.append("Contains defensive patterns that may handle edge cases")
        
        if not parts:
            parts.append(f"Code from commit: '{commit_message[:80]}...'")
        
        return " ".join(parts)
    
    def _get_recommendation(
        self,
        risk_level: str,
        is_bug_fix: bool,
        related_reverts: List[Dict]
    ) -> str:
        """Get a specific recommendation based on risk analysis."""
        if risk_level == "critical":
            if related_reverts:
                return "🔴 DO NOT REMOVE - This code was added after a revert to prevent a previously-fixed bug. Removing it may reintroduce the original issue."
            return "🔴 DO NOT REMOVE without understanding the full bug-fix context. This is load-bearing legacy code."
        
        elif risk_level == "high":
            if is_bug_fix:
                return "🟠 CAUTION - This was added as a bug fix. Before removal, verify the original bug is no longer possible."
            return "🟠 CAUTION - This is stable legacy code. Change only with thorough testing."
        
        elif risk_level == "medium":
            return "🟡 REVIEW REQUIRED - Check commit history before modifying. Consider adding tests first."
        
        else:
            return "🟢 PROCEED WITH CAUTION - Lower risk, but still verify behavior after changes."

    # ==================== Symbol Risk Profile API ====================
    
    async def get_symbol_risk_profile(
        self,
        symbol_name: str,
        file_path: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Get the complete risk profile for a specific symbol.
        """
        print(f"[Sentinel] Getting risk profile for symbol: {symbol_name}", file=sys.stderr)
        
        # Normalize file path if provided
        if file_path:
            file_path = self._normalize_file_path(file_path)
        
        # Ensure we have revert history
        if not self.revert_detector._revert_cache:
            await self.revert_detector.scan_history()
        
        # Find reverts affecting this symbol/file FIRST (before oscillation)
        reverts_for_symbol: List[RevertEvent] = []
        for revert in self.revert_detector._revert_cache.values():
            # Check symbol match
            symbol_match = symbol_name.lower() in ' '.join(revert.affected_symbols).lower() if revert.affected_symbols else False
            
            # Check file match
            file_match = False
            if file_path:
                file_match = any(
                    file_path in f or f in file_path or
                    file_path.endswith(f) or f.endswith(file_path)
                    for f in revert.affected_files
                )
            
            if symbol_match or file_match:
                reverts_for_symbol.append(revert)
        
        print(f"[Sentinel] Found {len(reverts_for_symbol)} reverts for symbol/file", file=sys.stderr)
        
        # Get oscillation metrics for the symbol
        # NOTE: Oscillation tracker may not have events if we haven't scanned history
        oscillation = self.oscillation_tracker.calculate_oscillation(
            symbol_id=symbol_name,
            window_days=self.OSCILLATION_WINDOW_DAYS
        )
        
        # IMPORTANT: If oscillation is 0 but we have reverts, the code is still volatile!
        # Override oscillation metrics based on revert count
        if len(reverts_for_symbol) >= 2 and oscillation.oscillation_index < 0.5:
            print(f"[Sentinel] Overriding oscillation: {len(reverts_for_symbol)} reverts detected", file=sys.stderr)
            # Create adjusted metrics that reflect the revert history
            oscillation = OscillationMetrics(
                symbol_id=symbol_name,
                oscillation_index=min(1.0, len(reverts_for_symbol) * 0.4),  # Each revert adds 0.4
                change_count=len(reverts_for_symbol) * 2,  # Approximate (revert + original)
                distinct_authors=len(set(r.author for r in reverts_for_symbol)),
                revert_count=len(reverts_for_symbol),
                last_change=max((r.timestamp for r in reverts_for_symbol), default=datetime.now(timezone.utc)),
                window_days=self.OSCILLATION_WINDOW_DAYS,
                is_flapping=len(reverts_for_symbol) >= 2,  # Multiple reverts = flapping
                is_contentious=len(set(r.author for r in reverts_for_symbol)) >= 2
            )
        
        # Calculate stability score
        stability_score = self._calculate_stability_score(oscillation, reverts_for_symbol)
        
        # Determine risk level
        risk_level = self._determine_symbol_risk_level(oscillation, reverts_for_symbol, stability_score)
        
        # Get last modification info
        last_modified = await self._get_last_modification_info(symbol_name, file_path)
        
        return {
            "symbol_name": symbol_name,
            "file_path": file_path,
            "oscillation_index": oscillation.oscillation_index,
            "is_flapping": oscillation.is_flapping,
            "is_contentious": oscillation.is_contentious,
            "change_count": oscillation.change_count,
            "distinct_authors": oscillation.distinct_authors,
            "revert_count": len(reverts_for_symbol),
            "reverts": [
                {
                    "revert_commit": r.revert_commit[:8],
                    "target_commit": r.target_commit[:8],
                    "reason": r.reason,
                    "timestamp": r.timestamp.isoformat() if r.timestamp else None
                }
                for r in reverts_for_symbol[:5]
            ],
            "stability_score": stability_score,
            "risk_level": risk_level,
            "modification_count": oscillation.change_count,
            "last_change": oscillation.last_change.isoformat() if oscillation.last_change else None,
            "last_modified": last_modified
        }
    
    def _calculate_stability_score(
        self,
        oscillation: OscillationMetrics,
        reverts: List[RevertEvent]
    ) -> float:
        """Calculate stability score from 0.0 (volatile) to 1.0 (stable)."""
        score = 1.0
        
        # Reduce for high oscillation
        if oscillation.oscillation_index > 0:
            score -= min(oscillation.oscillation_index * 0.3, 0.3)
        
        # Reduce for flapping
        if oscillation.is_flapping:
            score -= 0.2
        
        # Reduce for contention
        if oscillation.is_contentious:
            score -= 0.1
        
        # Reduce for reverts
        revert_penalty = len(reverts) * 0.1
        score -= min(revert_penalty, 0.3)
        
        # Reduce for high churn
        if oscillation.change_count > 10:
            score -= 0.1
        elif oscillation.change_count > 5:
            score -= 0.05
        
        return max(0.0, min(1.0, score))
    
    def _determine_symbol_risk_level(
        self,
        oscillation: OscillationMetrics,
        reverts: List[RevertEvent],
        stability_score: float
    ) -> str:
        """Determine risk level for a symbol."""
        # Critical: has been reverted multiple times
        if len(reverts) >= 2:
            return "critical"
        
        # High: reverted once or very high oscillation
        if len(reverts) == 1 or oscillation.oscillation_index > 0.8:
            return "high"
        
        # Medium: flapping or contentious
        if oscillation.is_flapping or oscillation.is_contentious:
            return "medium"
        
        # Medium: moderate oscillation
        if oscillation.oscillation_index > 0.5:
            return "medium"
        
        # Low: some activity but stable
        if stability_score < 0.7:
            return "low"
        
        return "none"
    
    async def _get_last_modification_info(
        self,
        symbol_name: str,
        file_path: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Get info about the last modification to a symbol."""
        if not file_path:
            return None
        
        try:
            # Get the most recent commit touching this file
            commits = list(self.git_service.repo.iter_commits(
                paths=file_path,
                max_count=1
            ))
            
            if commits:
                commit = commits[0]
                return {
                    "commit": commit.hexsha[:8],
                    "author": commit.author.name,
                    "date": commit.committed_datetime.isoformat(),
                    "message": commit.message.strip()[:100]
                }
        except Exception:
            pass
        
        return None

    # ==================== Refactor Validation API ====================
    
    async def validate_refactor_safety(
        self,
        file_path: str,
        refactor_type: str,
        affected_symbols: List[str] = None,
        diff_content: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Validate if a refactoring operation is safe based on historical patterns.
        
        Args:
            file_path: File being refactored
            refactor_type: Type of refactoring (rename, move, extract, inline, simplify, other)
            affected_symbols: Symbols affected by the refactor
            diff_content: Optional proposed diff
            
        Returns:
            Dict with safety assessment and recommendations
        """
        print(f"[Sentinel] Validating refactor safety for {file_path}", file=sys.stderr)
        print(f"[Sentinel] Refactor type: {refactor_type}", file=sys.stderr)
        print(f"[Sentinel] Affected symbols: {affected_symbols}", file=sys.stderr)
        
        affected_symbols = affected_symbols or []
        file_path = self._normalize_file_path(file_path)
        
        # Check for similar past refactors that were reverted
        similar_reverted_refactors = await self._find_similar_reverted_refactors(
            file_path, refactor_type, affected_symbols
        )
        
        # Check oscillation for affected symbols
        symbol_oscillations: Dict[str, OscillationMetrics] = {}
        volatile_symbols: List[str] = []
        for symbol in affected_symbols:
            metrics = self.oscillation_tracker.calculate_oscillation(symbol)
            symbol_oscillations[symbol] = metrics
            if metrics.is_flapping or metrics.oscillation_index > 0.5:
                volatile_symbols.append(symbol)
        
        # Check for zombie patterns if diff provided
        zombie_check = None
        if diff_content:
            zombie_check = await self.check_zombie_pattern(file_path, diff_content)
        
        # Get dependents count (blast radius)
        blast_radius = await self._estimate_blast_radius(file_path, affected_symbols)
        
        # Calculate overall safety
        is_safe, risk_level, warnings, recommendations = self._assess_refactor_safety(
            similar_reverted_refactors=similar_reverted_refactors,
            volatile_symbols=volatile_symbols,
            zombie_check=zombie_check,
            blast_radius=blast_radius,
            refactor_type=refactor_type
        )
        
        return {
            "file_path": file_path,
            "refactor_type": refactor_type,
            "is_safe": is_safe,
            "risk_level": risk_level,
            "blast_radius": blast_radius,
            "similar_reverted_refactors": [
                {
                    "commit": r.revert_commit[:8],
                    "reason": r.reason,
                    "date": r.timestamp.isoformat() if r.timestamp else None
                }
                for r in similar_reverted_refactors[:3]
            ],
            "volatile_symbols": volatile_symbols,
            "zombie_detected": zombie_check.get("zombies_found", False) if zombie_check else False,
            "warnings": warnings,
            "recommendations": recommendations,
            "symbol_risks": {
                sym: {
                    "oscillation_index": m.oscillation_index,
                    "is_flapping": m.is_flapping,
                    "risk_level": "high" if m.is_flapping else "medium" if m.oscillation_index > 0.5 else "low"
                }
                for sym, m in symbol_oscillations.items()
            }
        }
    
    async def _find_similar_reverted_refactors(
        self,
        file_path: str,
        refactor_type: str,
        affected_symbols: List[str]
    ) -> List[RevertEvent]:
        """Find past refactors on similar code that were reverted."""
        similar: List[RevertEvent] = []
        
        # Ensure we have revert history
        if not self.revert_detector._revert_cache:
            await self.revert_detector.scan_history()
        
        print(f"[Sentinel] Searching {len(self.revert_detector._revert_cache)} reverts for file: {file_path}", file=sys.stderr)
        print(f"[Sentinel] Affected symbols: {affected_symbols}", file=sys.stderr)
        
        for revert in self.revert_detector._revert_cache.values():
            # Check if this revert affected the same file
            # Use flexible matching since paths may be absolute vs relative
            file_match = False
            for f in revert.affected_files:
                # Normalize both paths for comparison
                f_normalized = f.replace('\\', '/').strip('/')
                file_path_normalized = file_path.replace('\\', '/').strip('/')
                
                # Check various match conditions
                if (f_normalized == file_path_normalized or
                    f_normalized.endswith(file_path_normalized) or
                    file_path_normalized.endswith(f_normalized) or
                    f_normalized in file_path_normalized or
                    file_path_normalized in f_normalized):
                    file_match = True
                    break
            
            if not file_match:
                continue
            
            print(f"[Sentinel] Found file match: {revert.revert_commit[:8]} -> {revert.affected_files}", file=sys.stderr)
            
            # If file matches, check symbol overlap (optional - file match is enough for risk)
            # Include all file-level reverts, symbol matching is bonus
            symbol_overlap = True  # Default to True for file matches
            
            if affected_symbols and revert.affected_symbols:
                # Check if any affected symbols overlap (fuzzy match)
                for sym in affected_symbols:
                    sym_lower = sym.lower()
                    for rev_sym in revert.affected_symbols:
                        rev_sym_lower = rev_sym.lower()
                        if (sym_lower in rev_sym_lower or 
                            rev_sym_lower in sym_lower or
                            sym_lower == rev_sym_lower):
                            print(f"[Sentinel] Symbol match: {sym} ~ {rev_sym}", file=sys.stderr)
                            break
            
            # File matched - this is a similar revert
            similar.append(revert)
            print(f"[Sentinel] Added revert {revert.revert_commit[:8]} to similar list", file=sys.stderr)
        
        # Sort by recency
        similar.sort(key=lambda r: r.timestamp if r.timestamp else datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        
        print(f"[Sentinel] Found {len(similar)} similar reverted refactors", file=sys.stderr)
        return similar
    
    async def _estimate_blast_radius(
        self,
        file_path: str,
        affected_symbols: List[str]
    ) -> Dict[str, Any]:
        """Estimate how many files/symbols would be affected by changes."""
        # If we have a graph manager, use it for accurate analysis
        if self.graph_manager:
            total_dependents = 0
            affected_files: Set[str] = set()
            
            for symbol in affected_symbols:
                try:
                    # Try to get dependents from graph
                    graph = await self.graph_manager.get_graph_at_commit("HEAD")
                    if graph:
                        dependents = graph.get_dependents(symbol)
                        total_dependents += len(dependents)
                        for dep in dependents:
                            sym_info = graph.get_symbol(dep)
                            if sym_info and sym_info.get("file_path"):
                                affected_files.add(sym_info["file_path"])
                except Exception:
                    pass
            
            return {
                "dependent_count": total_dependents,
                "affected_files": list(affected_files)[:10],
                "affected_file_count": len(affected_files)
            }
        
        # Fallback: estimate based on file
        return {
            "dependent_count": 0,
            "affected_files": [],
            "affected_file_count": 0,
            "note": "Dependency graph not available for accurate analysis"
        }
    
    def _assess_refactor_safety(
        self,
        similar_reverted_refactors: List[RevertEvent],
        volatile_symbols: List[str],
        zombie_check: Optional[Dict[str, Any]],
        blast_radius: Dict[str, Any],
        refactor_type: str
    ) -> Tuple[bool, str, List[str], List[str]]:
        """Assess overall refactor safety."""
        warnings: List[str] = []
        recommendations: List[str] = []
        risk_score = 0.0
        
        # Check for similar reverted refactors - THIS IS THE KEY SIGNAL
        if similar_reverted_refactors:
            # Multiple reverts = very dangerous
            revert_count = len(similar_reverted_refactors)
            if revert_count >= 2:
                risk_score += 0.8  # Almost guaranteed to be critical
                warnings.append(
                    f"🔴 CRITICAL: {revert_count} similar changes to this file/symbol were reverted in the past!"
                )
            else:
                risk_score += 0.4  # Single revert = high risk
                warnings.append(
                    f"⚠️ {revert_count} similar refactor(s) were reverted in the past"
                )
            
            # Add specific revert info
            for revert in similar_reverted_refactors[:3]:
                reason = revert.reason[:100] if revert.reason else "Unknown reason"
                warnings.append(
                    f"   - Revert `{revert.revert_commit[:8]}`: {reason}"
                )
            
            recommendations.append(
                "Review the reasons for past reverts before proceeding"
            )
            recommendations.append(
                "This exact type of change has been tried and rejected before"
            )
        
        # Check for volatile symbols
        if volatile_symbols:
            risk_score += len(volatile_symbols) * 0.2
            warnings.append(
                f"⚠️ {len(volatile_symbols)} symbol(s) have high oscillation"
            )
            recommendations.append(
                "Consider stabilizing volatile symbols before refactoring"
            )
        
        # Check for zombie patterns
        if zombie_check and zombie_check.get("zombies_found"):
            risk_score += 0.4
            warnings.append(
                "🧟 Proposed change may reintroduce previously reverted code"
            )
            recommendations.append(
                "Verify this change doesn't reintroduce past bugs"
            )
        
        # Check blast radius
        dependent_count = blast_radius.get("dependent_count", 0)
        if dependent_count > 10:
            risk_score += 0.3
            warnings.append(
                f"💥 High blast radius: {dependent_count} dependents may be affected"
            )
            recommendations.append(
                "Consider incremental refactoring to reduce risk"
            )
        elif dependent_count > 5:
            risk_score += 0.15
            warnings.append(
                f"⚡ Moderate blast radius: {dependent_count} dependents"
            )
        
        # Determine risk level - FIXED: Lower thresholds and clearer logic
        if risk_score >= 0.6:
            risk_level = "critical"
            is_safe = False
        elif risk_score >= 0.4:
            risk_level = "high"
            is_safe = False
        elif risk_score >= 0.2:
            risk_level = "medium"
            is_safe = True  # Safe but with caution
        elif risk_score >= 0.1:
            risk_level = "low"
            is_safe = True
        else:
            risk_level = "none"
            is_safe = True
        
        # Add general recommendations
        if not recommendations:
            recommendations.append("✅ No significant historical risks detected")
        
        if refactor_type in ("rename", "move"):
            recommendations.append(
                "Use IDE refactoring tools to update all references automatically"
            )
        
        if is_safe and warnings:
            recommendations.append(
                "Proceed with standard code review process"
            )
        elif not is_safe:
            recommendations.append(
                "🔴 Consider team lead review before proceeding"
            )
        
        return is_safe, risk_level, warnings, recommendations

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


