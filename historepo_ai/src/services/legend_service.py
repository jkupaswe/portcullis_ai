"""
Living Legend Service.
Creates and maintains evolutionary summaries of code files.

Enhanced to analyze actual code diffs, not just commit messages.
Builds a layered understanding: Snapshot A → Changes → Snapshot B

INCREMENTAL UPDATE SUPPORT:
- Tracks last processed commit per file
- Only analyzes new commits since last update
- Merges new epochs with existing legend
- Regenerates narrative only when new epochs are added
"""
import os
import sys
import re

# Ensure src is in path for absolute imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timedelta
from dataclasses import dataclass, field

from services.git_service import GitService
from services.llm_service import LLMService
from storage.base_store import BaseStore
from services.extractors import get_extractor_for_file, ExtractorFactory
from services.extractors.base_extractor import SymbolType


@dataclass
class DiffAnalysis:
    """Analysis of a single commit's diff for a file."""
    commit_hash: str
    additions: int
    deletions: int
    added_lines: List[str]
    removed_lines: List[str]
    functions_added: List[str]
    functions_removed: List[str]
    functions_modified: List[str]
    imports_added: List[str]
    imports_removed: List[str]
    classes_added: List[str]
    classes_removed: List[str]
    change_type: str
    complexity_delta: int


@dataclass
class EpochSummary:
    """Summary of a group of commits (an epoch)."""
    epoch_id: str
    period: str
    summary: str
    commit_count: int
    start_commit: str
    end_commit: str
    total_additions: int = 0
    total_deletions: int = 0
    net_lines: int = 0
    functions_introduced: List[str] = field(default_factory=list)
    functions_retired: List[str] = field(default_factory=list)
    major_changes: List[str] = field(default_factory=list)
    snapshot_before: str = ""
    snapshot_after: str = ""


@dataclass 
class LivingLegend:
    """Complete living legend for a file."""
    file_path: str
    narrative: str
    epochs: List[EpochSummary]
    last_updated: datetime
    total_commits: int
    current_purpose: str = ""
    key_functions: List[str] = field(default_factory=list)
    evolution_arc: str = ""
    complexity_trend: str = ""
    # NEW: Track incremental update state
    last_processed_commit: str = ""
    version: int = 1  # Schema version for future migrations


class LegendService:
    """Creates and maintains Living Legends - narrative histories of code files."""
    
    # Schema version - increment when changing legend format
    LEGEND_VERSION = 2
    
    def __init__(
        self,
        git_service: GitService,
        llm_service: LLMService,
        store: BaseStore,
        epoch_size: int = 10
    ):
        self.git_service = git_service
        self.llm_service = llm_service
        self.store = store
        self.epoch_size = epoch_size
        self.repo_id = git_service.repo_path
    
    # ==================== PUBLIC API ====================
    
    async def get_or_create_legend(self, file_path: str) -> LivingLegend:
        """
        Get existing legend or create/update one for a file.
        
        Uses incremental updates when possible:
        1. If no cached legend exists → full generation
        2. If cached legend exists and is current → return cached
        3. If cached legend exists but has new commits → incremental update
        """
        cached = await self.store.get_legend(self.repo_id, file_path)
        
        if cached:
            # Check if we can use incremental update
            cached_legend = self._deserialize_legend(cached)
            
            # Check schema version
            if cached_legend.version < self.LEGEND_VERSION:
                print(f"[LegendService] Schema upgrade needed (v{cached_legend.version} → v{self.LEGEND_VERSION}), regenerating...", file=sys.stderr)
                return await self._create_legend(file_path)
            
            # Check for new commits
            new_commits = self._get_new_commits(file_path, cached_legend.last_processed_commit)
            
            if not new_commits:
                # Legend is current, check freshness for time-based invalidation
                if self._is_legend_fresh(cached):
                    print(f"[LegendService] Using cached legend for {file_path} (no new commits)", file=sys.stderr)
                    return cached_legend
                else:
                    # Time-based refresh (update metadata only)
                    cached_legend.last_updated = datetime.utcnow()
                    await self.store.save_legend(self.repo_id, file_path, self._serialize_legend(cached_legend))
                    return cached_legend
            
            # Incremental update
            print(f"[LegendService] Incremental update for {file_path}: {len(new_commits)} new commits", file=sys.stderr)
            return await self._incremental_update(file_path, cached_legend, new_commits)
        
        # No cached legend - full generation
        print(f"[LegendService] Creating new legend for {file_path}", file=sys.stderr)
        return await self._create_legend(file_path)

    async def get_quick_summary(self, file_path: str) -> str:
        """Get a quick summary, using cached legend or LLM fallback."""
        # Try cached legend first (FREE)
        cached = await self.store.get_legend(self.repo_id, file_path)
        
        if cached and self._is_legend_fresh(cached):
            legend = self._deserialize_legend(cached)
            
            # Build rich summary from legend data
            parts = [f"`{file_path}`"]
            parts.append(f"{legend.total_commits} commits")
            
            if legend.evolution_arc:
                parts.append(f"*{legend.evolution_arc}*")
            
            if legend.key_functions:
                funcs = ", ".join(legend.key_functions[:3])
                parts.append(f"key: {funcs}")
            
            if legend.epochs:
                latest = legend.epochs[-1]
                parts.append(f"last epoch: {latest.period}")
            
            return " | ".join(parts)
        
        # No cache - try lightweight LLM summary
        commits = self.git_service.get_file_commits(file_path, limit=5)
        
        if not commits:
            return f"No history found for `{file_path}`"
        
        # Build minimal context for LLM (token-efficient)
        first_commit = commits[-1]
        last_commit = commits[0]
        
        # Only call LLM if we have meaningful history
        if len(commits) >= 3 and self.llm_service:
            try:
                summary = await self._generate_lightweight_summary(file_path, commits)
                if summary:
                    return summary
            except Exception as e:
                print(f"[LegendService] LLM summary failed: {e}", file=sys.stderr)
        
        # Ultimate fallback - basic stats
        return (
            f"`{file_path}`: {len(commits)}+ commits, "
            f"created {first_commit.committed_datetime.strftime('%Y-%m-%d')}, "
            f"last modified by {last_commit.author.name}"
        )

    async def _generate_lightweight_summary(self, file_path: str, commits: list) -> str:
        """Generate a quick LLM summary with minimal tokens (~300)."""
        # Build compact commit history context
        commit_lines = []
        for c in commits[:5]:  # Limit to 5 most recent commits
            msg = c.message.strip().split('\n')[0][:60]
            author = c.author.name.split()[0] if c.author else "unknown"
            date = c.committed_datetime.strftime('%Y-%m')
            commit_lines.append(f"- [{date}] [{author}] {msg}")
        
        # Get file metadata
        file_ext = os.path.splitext(file_path)[1]
        file_type = self._get_file_type(file_ext)
        file_name = os.path.basename(file_path)
        
        # Get first and last commit dates for history span
        first_date = commits[-1].committed_datetime.strftime('%Y-%m-%d') if commits else ""
        last_date = commits[0].committed_datetime.strftime('%Y-%m-%d') if commits else ""
        total_commits = len(commits)
        
        # Count unique authors
        authors = set(c.author.name for c in commits if c.author)
        
        prompt = f"""Summarize this file's HISTORY and EVOLUTION in ONE sentence based on commit messages.

File: {file_name}
Type: {file_type}
History: {first_date} to {last_date} ({total_commits}+ commits, {len(authors)} authors)

Recent commit history (newest first):
{chr(10).join(commit_lines)}

Focus on: What changes happened? Why was it modified? What's the trend?
Respond with ONLY: `{file_name}`: <history summary> | <current state>
Example: `auth.py`: Added OAuth support, fixed token refresh bugs, refactored for async | Stable authentication module"""

        response = await self.llm_service._provider.complete(
            prompt,
            system_prompt="You are a code historian. Summarize the FILE'S HISTORY based on commit messages. Be specific about what changed over time."
        )
        
        # Validate and clean response
        content = response.content.strip()
        content = content.replace("```", "").strip()
        
        if not content.startswith("`"):
            content = f"`{file_name}`: {content}"
        
        if len(content) > 250:
            content = content[:247] + "..."
        
        return content

    def _get_file_type(self, ext: str) -> str:
        """Map extension to human-readable file type."""
        type_map = {
            ".py": "Python",
            ".ts": "TypeScript",
            ".tsx": "React/TypeScript",
            ".js": "JavaScript",
            ".jsx": "React",
            ".go": "Go",
            ".rs": "Rust",
            ".java": "Java",
            ".cs": "C#",
            ".cpp": "C++",
            ".c": "C",
            ".h": "C/C++ header",
        }
        return type_map.get(ext.lower(), "code")

    def _extract_header(self, lines: list, ext: str) -> str:
        """Extract docstring or header comment from first lines."""
        content = "".join(lines)
        
        # Python docstring
        if ext in (".py", ".pyw"):
            match = re.search(r'^"""(.*?)"""', content, re.DOTALL)
            if match:
                return match.group(1).strip().split('\n')[0]
            match = re.search(r"^'''(.*?)'''", content, re.DOTALL)
            if match:
                return match.group(1).strip().split('\n')[0]
        
        # JS/TS JSDoc
        if ext in (".js", ".ts", ".tsx", ".jsx"):
            match = re.search(r'/\*\*(.*?)\*/', content, re.DOTALL)
            if match:
                return match.group(1).strip().split('\n')[0].lstrip('* ')
        
        # C-style header comment
        match = re.search(r'^/\*(.*?)\*/', content, re.DOTALL)
        if match:
            return match.group(1).strip().split('\n')[0].lstrip('* ')
    
        return ""

    async def invalidate_legend(self, file_path: str) -> bool:
        """
        Force invalidation of a cached legend.
        Useful when user wants to regenerate from scratch.
        """
        try:
            # Save an empty/invalid legend to force regeneration
            await self.store.save_legend(self.repo_id, file_path, {"_invalidated": True})
            print(f"[LegendService] Invalidated legend for {file_path}", file=sys.stderr)
            return True
        except Exception as e:
            print(f"[LegendService] Failed to invalidate legend: {e}", file=sys.stderr)
            return False
    
    # ==================== INCREMENTAL UPDATE ====================
    
    def _get_new_commits(self, file_path: str, last_processed_commit: str) -> List:
        """
        Get commits for a file that are newer than the last processed commit.
        
        Args:
            file_path: The file to check
            last_processed_commit: The hash of the last processed commit
            
        Returns:
            List of new commits (oldest first for processing)
        """
        if not last_processed_commit:
            return []
        
        try:
            # Get all commits for this file
            all_commits = self.git_service.get_file_commits(file_path, limit=100)
            
            if not all_commits:
                return []
            
            # Find the index of the last processed commit
            last_processed_idx = None
            for idx, commit in enumerate(all_commits):
                if commit.hexsha.startswith(last_processed_commit) or last_processed_commit.startswith(commit.hexsha[:8]):
                    last_processed_idx = idx
                    break
            
            if last_processed_idx is None:
                # Last processed commit not found - might be rebased or ancient history
                # Return empty to trigger full regeneration check
                print(f"[LegendService] Last processed commit {last_processed_commit} not found in recent history", file=sys.stderr)
                return []
            
            if last_processed_idx == 0:
                # No new commits
                return []
            
            # Return new commits (they come in reverse chronological order, so slice and reverse)
            new_commits = all_commits[:last_processed_idx]
            return list(reversed(new_commits))  # Oldest first for epoch building
            
        except Exception as e:
            print(f"[LegendService] Error getting new commits: {e}", file=sys.stderr)
            return []
    
    async def _incremental_update(self, file_path: str, existing_legend: LivingLegend, new_commits: List) -> LivingLegend:
        """
        Incrementally update a legend with new commits.
        
        Strategy:
        1. Group new commits into epochs
        2. Analyze each new epoch
        3. Append new epochs to existing legend
        4. Regenerate narrative with all epochs
        5. Update metadata and save
        """
        print(f"[LegendService] Processing {len(new_commits)} new commits for {file_path}", file=sys.stderr)
        
        # Determine epoch numbering - continue from last epoch
        existing_epoch_count = len(existing_legend.epochs)
        
        # Group new commits into epochs
        new_epochs = []
        for i in range(0, len(new_commits), self.epoch_size):
            epoch_commits = new_commits[i:i + self.epoch_size]
            epoch_id = f"epoch_{existing_epoch_count + (i // self.epoch_size)}"
            
            epoch_summary = await self._analyze_epoch_with_diffs(
                file_path,
                epoch_commits,
                epoch_id
            )
            new_epochs.append(epoch_summary)
        
        if not new_epochs:
            # No new epochs to add (shouldn't happen, but handle gracefully)
            existing_legend.last_updated = datetime.utcnow()
            await self.store.save_legend(self.repo_id, file_path, self._serialize_legend(existing_legend))
            return existing_legend
        
        # Merge epochs
        all_epochs = existing_legend.epochs + new_epochs
        
        # Regenerate narrative with all epochs
        narrative = await self._generate_narrative(file_path, all_epochs)
        
        # Update state analysis
        key_functions = self._extract_current_functions(file_path)
        evolution_arc = self._determine_evolution_arc(all_epochs)
        complexity_trend = self._determine_complexity_trend(all_epochs)
        
        # Get the latest commit hash for tracking
        latest_commit = new_commits[-1].hexsha[:8] if new_commits else existing_legend.last_processed_commit
        
        # Build updated legend
        updated_legend = LivingLegend(
            file_path=file_path,
            narrative=narrative,
            epochs=all_epochs,
            last_updated=datetime.utcnow(),
            total_commits=existing_legend.total_commits + len(new_commits),
            key_functions=key_functions,
            evolution_arc=evolution_arc,
            complexity_trend=complexity_trend,
            last_processed_commit=latest_commit,
            version=self.LEGEND_VERSION
        )
        
        # Cache the updated legend
        await self.store.save_legend(self.repo_id, file_path, self._serialize_legend(updated_legend))
        
        print(f"[LegendService] Incremental update complete: added {len(new_epochs)} epochs", file=sys.stderr)
        return updated_legend
    
    # ==================== LEGEND CREATION ====================
    
    async def _create_legend(self, file_path: str) -> LivingLegend:
        """Create a complete living legend for a file."""
        print(f"[LegendService] Creating legend for: {file_path}", file=sys.stderr)
        
        # Get all commits for this file
        commits = self.git_service.get_file_commits(file_path, limit=100)
        
        if not commits:
            return LivingLegend(
                file_path=file_path,
                narrative="No commit history found for this file.",
                epochs=[],
                last_updated=datetime.utcnow(),
                total_commits=0,
                last_processed_commit="",
                version=self.LEGEND_VERSION
            )
        
        # Track the latest commit for incremental updates
        latest_commit = commits[0].hexsha[:8]
        
        # Reverse to chronological order (oldest first)
        commits = list(reversed(commits))
        
        # Group commits into epochs
        epochs = []
        for i in range(0, len(commits), self.epoch_size):
            epoch_commits = commits[i:i + self.epoch_size]
            epoch_id = f"epoch_{i // self.epoch_size}"
            
            epoch_summary = await self._analyze_epoch_with_diffs(
                file_path, 
                epoch_commits, 
                epoch_id
            )
            epochs.append(epoch_summary)
        
        # Generate overall narrative
        narrative = await self._generate_narrative(file_path, epochs)
        
        # Analyze current state
        key_functions = self._extract_current_functions(file_path)
        evolution_arc = self._determine_evolution_arc(epochs)
        complexity_trend = self._determine_complexity_trend(epochs)
        
        legend = LivingLegend(
            file_path=file_path,
            narrative=narrative,
            epochs=epochs,
            last_updated=datetime.utcnow(),
            total_commits=len(commits),
            key_functions=key_functions,
            evolution_arc=evolution_arc,
            complexity_trend=complexity_trend,
            last_processed_commit=latest_commit,
            version=self.LEGEND_VERSION
        )
        
        # Cache the legend
        await self.store.save_legend(self.repo_id, file_path, self._serialize_legend(legend))
        
        return legend
    
    # ==================== DIFF ANALYSIS ====================
    
    def _find_file_in_commit(self, commit, file_path: str) -> Optional[str]:
        """Find the actual path of a file in a commit."""
        try:
            files_in_commit = list(commit.stats.files.keys())
            
            if file_path in files_in_commit:
                return file_path
            
            normalized_search = file_path.strip('/')
            
            for f in files_in_commit:
                normalized_f = f.strip('/')
                
                if normalized_f == normalized_search:
                    return f
                
                if os.path.basename(normalized_f) == os.path.basename(normalized_search):
                    return f
                
                if normalized_f.endswith(normalized_search) or normalized_search.endswith(normalized_f):
                    return f
            
            path_parts = normalized_search.split('/')
            for i in range(len(path_parts)):
                partial_path = '/'.join(path_parts[i:])
                for f in files_in_commit:
                    if f.endswith(partial_path) or partial_path == f.strip('/'):
                        return f
            
            return None
        except Exception as e:
            print(f"[LegendService] Error in _find_file_in_commit: {e}", file=sys.stderr)
            return None
    
    def _get_file_diff_for_commit(self, commit, file_path: str) -> Optional[str]:
        """Get the diff for a specific file in a commit."""
        try:
            if commit.parents:
                parent = commit.parents[0]
                # Attempt 1: Direct file diff
                try:
                    diff = self.git_service.repo.git.diff(
                        parent.hexsha, commit.hexsha, "--", file_path, unified=3
                    )
                    if diff:
                        return diff
                except Exception as e:
                    print(f"[LegendService] Direct diff failed for {file_path} at {commit.hexsha[:8]}: {e}", file=sys.stderr)

                # Attempt 2: Full diff, then extract
                try:
                    full_diff = self.git_service.repo.git.diff(
                        parent.hexsha, commit.hexsha, unified=3
                    )
                    result = self._extract_file_from_diff(full_diff, file_path)
                    if result:
                        return result
                    print(f"[LegendService] File {file_path} not found in full diff at {commit.hexsha[:8]}", file=sys.stderr)
                except Exception as e:
                    print(f"[LegendService] Full diff extraction failed for {file_path} at {commit.hexsha[:8]}: {e}", file=sys.stderr)
            else:
                # Initial commit - use git show
                try:
                    diff = self.git_service.repo.git.show(
                        commit.hexsha, "--", file_path, format=""
                    )
                    return diff
                except Exception as e:
                    print(f"[LegendService] git show failed for {file_path} at initial commit {commit.hexsha[:8]}: {e}", file=sys.stderr)

            print(f"[LegendService] All diff retrieval methods failed for {file_path} at {commit.hexsha[:8]}", file=sys.stderr)
            return None
        except Exception as e:
            print(f"[LegendService] Error getting diff: {e}", file=sys.stderr)
            return None
    
    def _extract_file_from_diff(self, full_diff: str, file_path: str) -> Optional[str]:
        """Extract the diff for a specific file from a full commit diff."""
        if not full_diff:
            return None
        
        lines = full_diff.split('\n')
        file_name = os.path.basename(file_path)
        
        in_file = False
        file_diff_lines = []
        
        for line in lines:
            if line.startswith('diff --git'):
                if file_name in line or file_path in line:
                    in_file = True
                    file_diff_lines = [line]
                else:
                    if in_file:
                        break
                    in_file = False
            elif in_file:
                file_diff_lines.append(line)
        
        return '\n'.join(file_diff_lines) if file_diff_lines else None
    
    def _parse_diff(self, diff_text: str) -> Tuple[List[str], List[str]]:
        """Parse a diff into added and removed lines."""
        added = []
        removed = []
        
        if not diff_text:
            return added, removed
        
        for line in diff_text.split('\n'):
            if line.startswith('+') and not line.startswith('+++'):
                added.append(line[1:].strip())
            elif line.startswith('-') and not line.startswith('---'):
                removed.append(line[1:].strip())
        
        return added, removed
    
    def _extract_symbols_from_lines(self, lines: List[str], file_path: str) -> Dict[str, List[str]]:
        """
        Extract symbols from code lines using language-appropriate extractor.
        
        Args:
            lines: List of code lines
            file_path: File path to determine language
            
        Returns:
            Dict with keys: 'functions', 'classes', 'imports'
        """
        code = '\n'.join(lines)
        
        # Get appropriate extractor
        extractor = get_extractor_for_file(file_path)
        
        if not extractor:
            # Fallback to regex for unsupported languages
            return self._extract_python_symbols_fallback(lines)
        
        try:
            # Use Tree-sitter extraction
            symbol_info = extractor.extract_symbols(code)
            
            # Convert SymbolInfo objects to simple name lists
            return {
                "functions": [s.name for s in symbol_info.get("functions", [])],
                "classes": [s.name for s in symbol_info.get("classes", [])],
                "imports": [s.name for s in symbol_info.get("imports", [])]
            }
        except Exception as e:
            print(f"[LegendService] Tree-sitter extraction failed: {e}, using fallback", file=sys.stderr)
            return self._extract_python_symbols_fallback(lines)
    
    def _extract_python_symbols_fallback(self, lines: List[str]) -> Dict[str, List[str]]:
        """
        Fallback regex-based extraction for when Tree-sitter fails.
        Keeps the old logic as a backup.
        """
        symbols = {"functions": [], "classes": [], "imports": []}
        
        for line in lines:
            if not line or line.strip().startswith('#'):
                continue
            
            func_match = re.match(r'^\s*(?:async\s+)?def\s+(\w+)\s*\(', line)
            if func_match:
                symbols["functions"].append(func_match.group(1))
            
            class_match = re.match(r'^\s*class\s+(\w+)\s*[:\(]', line)
            if class_match:
                symbols["classes"].append(class_match.group(1))
            
            import_match = re.match(r'^\s*(?:from\s+(\S+)\s+)?import\s+(.+)', line)
            if import_match:
                module = import_match.group(1) or ""
                imports = import_match.group(2)
                if module:
                    symbols["imports"].append(f"from {module}: {imports.strip()}")
                else:
                    symbols["imports"].append(imports.strip())
        
        return symbols
    
    def _classify_change_type(self, commit_message: str, added_symbols: Dict, 
                              removed_symbols: Dict, additions: int, deletions: int) -> str:
        """Classify the type of change."""
        message_lower = commit_message.lower()
        
        if any(kw in message_lower for kw in ['fix', 'bug', 'issue', 'error']):
            return "bugfix"
        if any(kw in message_lower for kw in ['refactor', 'reorganize', 'cleanup']):
            return "refactor"
        if any(kw in message_lower for kw in ['test', 'spec']):
            return "test"
        
        new_functions = len(added_symbols.get("functions", []))
        if new_functions > 0:
            return "feature"
        if deletions > additions * 2:
            return "cleanup"
        
        return "enhancement"
    
    def _analyze_commit_diff(self, commit, file_path: str) -> DiffAnalysis:
        """Analyze a single commit's changes to a file."""
        actual_path = self._find_file_in_commit(commit, file_path)
        
        diff_text = None
        additions = 0
        deletions = 0
        
        if actual_path:
            diff_text = self._get_file_diff_for_commit(commit, actual_path)
            stats = commit.stats.files.get(actual_path, {})
            additions = stats.get("insertions", 0)
            deletions = stats.get("deletions", 0)
        else:
            diff_text = self._get_file_diff_for_commit(commit, file_path)
            for path_key in commit.stats.files.keys():
                if self._paths_match(path_key, file_path):
                    stats = commit.stats.files[path_key]
                    additions = stats.get("insertions", 0)
                    deletions = stats.get("deletions", 0)
                    break
        
        added_lines, removed_lines = self._parse_diff(diff_text or "")
        
        if additions == 0 and deletions == 0:
            additions = len(added_lines)
            deletions = len(removed_lines)
        
        # USE THE NEW EXTRACTOR (passing file_path)
        added_symbols = self._extract_symbols_from_lines(added_lines, file_path)
        removed_symbols = self._extract_symbols_from_lines(removed_lines, file_path)
        
        added_funcs = set(added_symbols["functions"])
        removed_funcs = set(removed_symbols["functions"])
        
        return DiffAnalysis(
            commit_hash=commit.hexsha[:8],
            additions=additions,
            deletions=deletions,
            added_lines=added_lines[:50],
            removed_lines=removed_lines[:50],
            functions_added=list(added_funcs - removed_funcs),
            functions_removed=list(removed_funcs - added_funcs),
            functions_modified=list(added_funcs & removed_funcs),
            imports_added=added_symbols["imports"],
            imports_removed=removed_symbols["imports"],
            classes_added=added_symbols["classes"],
            classes_removed=removed_symbols["classes"],
            change_type=self._classify_change_type(
                commit.message, added_symbols, removed_symbols, additions, deletions
            ),
            complexity_delta=len(added_symbols["functions"]) - len(removed_symbols["functions"])
        )
    
    def _paths_match(self, path1: str, path2: str) -> bool:
        """Check if two paths refer to the same file."""
        p1 = path1.strip('/').lower()
        p2 = path2.strip('/').lower()
        
        if p1 == p2:
            return True
        if p1.endswith(p2) or p2.endswith(p1):
            return True
        if os.path.basename(p1) == os.path.basename(p2):
            return True
        
        return False
    
    # ==================== EPOCH ANALYSIS ====================
    
    async def _analyze_epoch_with_diffs(self, file_path: str, commits: List, 
                                         epoch_id: str) -> EpochSummary:
        """Analyze an epoch with full diff analysis."""
        diff_analyses = []
        for commit in commits:
            analysis = self._analyze_commit_diff(commit, file_path)
            diff_analyses.append(analysis)
        
        # Aggregate stats
        total_additions = sum(a.additions for a in diff_analyses)
        total_deletions = sum(a.deletions for a in diff_analyses)
        
        all_functions_added = []
        all_functions_removed = []
        for a in diff_analyses:
            all_functions_added.extend(a.functions_added)
            all_functions_removed.extend(a.functions_removed)
        
        # Get period
        start_date = commits[0].committed_datetime.strftime('%b %d, %Y')
        end_date = commits[-1].committed_datetime.strftime('%b %d, %Y')
        period = f"{start_date} → {end_date}"
        
        # Build commit summary for LLM
        commits_text = self._build_epoch_context(commits, diff_analyses)
        
        # Generate summary using LLM
        summary = await self.llm_service.summarize_commits(commits_text)
        
        # Get snapshots
        snapshot_before = self._get_file_snapshot(commits[0].hexsha + "~1", file_path)
        snapshot_after = self._get_file_snapshot(commits[-1].hexsha, file_path)
        
        return EpochSummary(
            epoch_id=epoch_id,
            period=period,
            summary=summary,
            commit_count=len(commits),
            start_commit=commits[0].hexsha[:8],
            end_commit=commits[-1].hexsha[:8],
            total_additions=total_additions,
            total_deletions=total_deletions,
            net_lines=total_additions - total_deletions,
            functions_introduced=list(set(all_functions_added)),
            functions_retired=list(set(all_functions_removed)),
            major_changes=self._identify_major_changes(diff_analyses),
            snapshot_before=snapshot_before,
            snapshot_after=snapshot_after
        )
    
    def _build_epoch_context(self, commits: List, analyses: List[DiffAnalysis]) -> str:
        """Build context text for LLM summarization."""
        lines = []

        for commit, analysis in zip(commits, analyses):
            date = commit.committed_datetime.strftime('%Y-%m-%d')
            lines.append(f"## {commit.hexsha[:8]} ({date})")
            lines.append(f"Author: {commit.author.name}")
            lines.append(f"Message: {self._truncate_commit_message(commit.message)}")
            lines.append(f"Changes: +{analysis.additions}/-{analysis.deletions} lines")

            if analysis.functions_added:
                lines.append(f"New functions: {', '.join(analysis.functions_added)}")
            if analysis.functions_removed:
                lines.append(f"Removed functions: {', '.join(analysis.functions_removed)}")
            if analysis.classes_added:
                lines.append(f"New classes: {', '.join(analysis.classes_added)}")

            lines.append("")

        return "\n".join(lines)

    def _truncate_commit_message(self, message: str, max_body_chars: int = 500) -> str:
        """
        Truncate commit message while preserving semantic value.

        Strategy:
        - Always keep the subject line (first line) - contains primary intent
        - Truncate body to max_body_chars if needed
        - Short messages pass through unchanged (no loss of fidelity)
        """
        message = message.strip()
        if not message:
            return ""

        # Split into subject and body
        parts = message.split('\n', 1)
        subject = parts[0].strip()

        if len(parts) == 1:
            # No body, just subject - return as-is
            return subject

        body = parts[1].strip()

        if not body:
            # Empty body
            return subject

        if len(body) <= max_body_chars:
            # Body fits within limit - preserve full message
            return message

        # Truncate body, keeping subject intact
        truncated_body = body[:max_body_chars].rsplit(' ', 1)[0]  # Break at word boundary
        return f"{subject}\n\n{truncated_body}..."
    
    def _get_file_snapshot(self, commit_hash: str, file_path: str) -> str:
        """Get a summary of file state at a commit."""
        try:
            content = self.git_service.repo.git.show(f"{commit_hash}:{file_path}")
            lines = content.split('\n')
            
            # USE NEW EXTRACTOR
            symbols = self._extract_symbols_from_lines(lines, file_path)
            
            parts = [f"{len(lines)} lines"]
            if symbols["classes"]:
                parts.append(f"Classes: {', '.join(symbols['classes'][:3])}")
            if symbols["functions"]:
                parts.append(f"Functions: {', '.join(symbols['functions'][:5])}")
            
            return " | ".join(parts)
        except Exception:
            return "File did not exist"
    
    def _identify_major_changes(self, analyses: List[DiffAnalysis]) -> List[str]:
        """Identify major changes in an epoch."""
        major = []
        
        total_additions = sum(a.additions for a in analyses)
        total_deletions = sum(a.deletions for a in analyses)
        
        if total_additions > 100:
            major.append(f"Significant expansion (+{total_additions} lines)")
        if total_deletions > 50:
            major.append(f"Major cleanup (-{total_deletions} lines)")
        
        all_new_funcs = []
        for a in analyses:
            all_new_funcs.extend(a.functions_added)
        
        if len(all_new_funcs) > 3:
            major.append(f"Added {len(all_new_funcs)} new functions")
        
        return major
    
    # ==================== NARRATIVE GENERATION ====================
    
    async def _generate_narrative(self, file_path: str, epochs: List[EpochSummary]) -> str:
        """Generate the overall narrative for a file."""
        epoch_summaries = []
        for epoch in epochs:
            epoch_summaries.append({
                "period": epoch.period,
                "summary": epoch.summary,
                "net_lines": epoch.net_lines,
                "functions_introduced": epoch.functions_introduced,
                "functions_retired": epoch.functions_retired
            })
        
        return await self.llm_service.generate_file_narrative(file_path, epoch_summaries)
    
    # ==================== STATE ANALYSIS ====================
    
    def _extract_current_functions(self, file_path: str) -> List[str]:
        """Extract current functions from the file."""
        try:
            full_path = os.path.join(self.git_service.repo_path, file_path)
            if not os.path.exists(full_path):
                return []
            
            with open(full_path, 'r') as f:
                content = f.read()
            
            # USE NEW EXTRACTOR
            symbols = self._extract_symbols_from_lines(content.split('\n'), file_path)
            return symbols["functions"]
        except Exception:
            return []
    
    def _determine_evolution_arc(self, epochs: List[EpochSummary]) -> str:
        """Determine the overall evolution arc."""
        if not epochs:
            return "unknown"
        
        recent = epochs[-1] if epochs else None
        
        if recent:
            if recent.net_lines > 50:
                return "growing"
            elif recent.net_lines < -20:
                return "refactoring"
            else:
                return "stabilizing"
        
        return "stable"
    
    def _determine_complexity_trend(self, epochs: List[EpochSummary]) -> str:
        """Determine complexity trend."""
        if not epochs:
            return "unknown"
        
        total_net = sum(e.net_lines for e in epochs)
        
        if total_net > 100:
            return "increasing"
        elif total_net < -50:
            return "decreasing"
        else:
            return "stable"
    
    # ==================== CACHING ====================
    
    def _is_legend_fresh(self, cached: Dict) -> bool:
        """Check if cached legend is still fresh and has valid format."""
        if not cached or "_meta" not in cached:
            return False
        
        # Check for invalidation marker
        if cached.get("_invalidated"):
            return False
        
        # Check schema version
        version = cached.get("version", 1)
        if version < self.LEGEND_VERSION:
            return False
        
        # Check for required fields to ensure cache format is valid
        epochs = cached.get("epochs", [])
        if epochs:
            first_epoch = epochs[0]
            # If old format (missing start_commit), invalidate cache
            if "start_commit" not in first_epoch:
                print("[LegendService] Cache has old format, regenerating...", file=sys.stderr)
                return False
        
        try:
            updated_str = cached["_meta"].get("updated_at", "")
            updated = datetime.fromisoformat(updated_str.replace('Z', '+00:00'))
            age = datetime.utcnow() - updated.replace(tzinfo=None)
            return age < timedelta(hours=24)
        except Exception:
            return False
    
    def _serialize_legend(self, legend: LivingLegend) -> Dict[str, Any]:
        """Serialize a LivingLegend to dict for storage."""
        return {
            "file_path": legend.file_path,
            "narrative": legend.narrative,
            "epochs": [
                {
                    "epoch_id": e.epoch_id,
                    "period": e.period,
                    "summary": e.summary,
                    "commit_count": e.commit_count,
                    "start_commit": e.start_commit,
                    "end_commit": e.end_commit,
                    "total_additions": e.total_additions,
                    "total_deletions": e.total_deletions,
                    "net_lines": e.net_lines,
                    "functions_introduced": e.functions_introduced,
                    "functions_retired": e.functions_retired,
                    "major_changes": e.major_changes,
                    "snapshot_before": e.snapshot_before,
                    "snapshot_after": e.snapshot_after
                }
                for e in legend.epochs
            ],
            "last_updated": legend.last_updated.isoformat(),
            "total_commits": legend.total_commits,
            "current_purpose": legend.current_purpose,
            "key_functions": legend.key_functions,
            "evolution_arc": legend.evolution_arc,
            "complexity_trend": legend.complexity_trend,
            "last_processed_commit": legend.last_processed_commit,
            "version": legend.version
        }
    
    def _deserialize_legend(self, data: Dict[str, Any]) -> LivingLegend:
        """Deserialize a dict to LivingLegend."""
        epochs = []
        
        for e in data.get("epochs", []):
            try:
                epoch = EpochSummary(
                    epoch_id=e.get("epoch_id", "unknown"),
                    period=e.get("period", "Unknown period"),
                    summary=e.get("summary", ""),
                    commit_count=e.get("commit_count", 0),
                    start_commit=e.get("start_commit", ""),
                    end_commit=e.get("end_commit", ""),
                    total_additions=e.get("total_additions", 0),
                    total_deletions=e.get("total_deletions", 0),
                    net_lines=e.get("net_lines", 0),
                    functions_introduced=e.get("functions_introduced", []),
                    functions_retired=e.get("functions_retired", []),
                    major_changes=e.get("major_changes", []),
                    snapshot_before=e.get("snapshot_before", ""),
                    snapshot_after=e.get("snapshot_after", "")
                )
                epochs.append(epoch)
            except Exception as ex:
                print(f"[LegendService] Skipping malformed epoch: {ex}", file=sys.stderr)
                continue
        
        try:
            last_updated = datetime.fromisoformat(data.get("last_updated", datetime.utcnow().isoformat()))
        except Exception:
            last_updated = datetime.utcnow()
        
        return LivingLegend(
            file_path=data.get("file_path", "unknown"),
            narrative=data.get("narrative", ""),
            epochs=epochs,
            last_updated=last_updated,
            total_commits=data.get("total_commits", 0),
            current_purpose=data.get("current_purpose", ""),
            key_functions=data.get("key_functions", []),
            evolution_arc=data.get("evolution_arc", ""),
            complexity_trend=data.get("complexity_trend", ""),
            last_processed_commit=data.get("last_processed_commit", ""),
            version=data.get("version", 1)
        )