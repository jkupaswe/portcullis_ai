"""
Revert Detection Service.

Detects explicit and implicit reverts in the git history,
building a map of "rejected" changes for risk assessment.
"""
import re
import sys
import hashlib
from typing import Dict, List, Optional, Set, Tuple, Any
from datetime import datetime, timezone
from collections import defaultdict
from enum import Enum

from models.sentinel_schemas import (
    RevertEvent, RevertType, SymbolEvent,
    ChangeClassification, compute_structural_hash
)
from services.git_service import GitService


class DetectionMethod(Enum):
    """How a revert was detected."""
    METADATA = "metadata"
    PATCH_INVERSION = "patch_inversion"
    MANUAL = "manual"
    HYBRID = "hybrid"


class RevertDetector:
    """
    Detects reverts in git history.
    
    Handles:
    1. Explicit reverts (git revert command)
    2. Implicit reverts (manual inversion of changes)
    3. Revert-of-revert patterns (vindicated code)
    """
    
    # Pattern for explicit revert messages - IMPROVED
    EXPLICIT_REVERT_PATTERNS = [
        # Standard git revert format
        re.compile(r'^Revert\s+"(.+)"', re.MULTILINE | re.IGNORECASE),
        re.compile(r'^Revert\s+\'(.+)\'', re.MULTILINE | re.IGNORECASE),
        re.compile(r'^Revert\s+(.+)$', re.MULTILINE | re.IGNORECASE),
        # "This reverts commit" in body
        re.compile(r'This reverts commit ([0-9a-f]{40})', re.MULTILINE | re.IGNORECASE),
        re.compile(r'This reverts commit ([0-9a-f]{7,12})', re.MULTILINE | re.IGNORECASE),
        # Reapply patterns (revert of revert)
        re.compile(r'^Reapply\s+"(.+)"', re.MULTILINE | re.IGNORECASE),
        re.compile(r'^Reapply\s+\'(.+)\'', re.MULTILINE | re.IGNORECASE),
    ]
    
    # Similarity threshold for implicit revert detection
    IMPLICIT_REVERT_THRESHOLD = 0.85
    
    def __init__(self, git_service: GitService, llm_service: Optional[Any] = None):
        self.git_service = git_service
        self.llm_service = llm_service
        self._revert_cache: Dict[str, RevertEvent] = {}
        self._target_to_revert: Dict[str, List[str]] = defaultdict(list)
        self._patch_hashes: Dict[str, Tuple[str, str]] = {}  # commit -> (add_hash, del_hash)
    
    async def scan_history(
        self,
        max_commits: int = 500,
        since_commit: Optional[str] = None
    ) -> List[RevertEvent]:
        """
        Scan git history for revert events.
        """
        print(f"[RevertDetector] Scanning history for reverts...", file=sys.stderr)
        
        reverts: List[RevertEvent] = []
        
        try:
            commits = list(self.git_service.repo.iter_commits(max_count=max_commits))
        except Exception as e:
            print(f"[RevertDetector] Error getting commits: {e}", file=sys.stderr)
            return []
        
        print(f"[RevertDetector] Scanning {len(commits)} commits...", file=sys.stderr)
        
        # First pass: detect explicit reverts and build patch hashes
        for commit in commits:
            # Use await for async detection
            revert_event = await self._detect_explicit_revert(commit)
            if revert_event:
                reverts.append(revert_event)
                self._revert_cache[revert_event.revert_commit] = revert_event
                self._target_to_revert[revert_event.target_commit].append(revert_event.revert_commit)
            
            self._compute_patch_hashes(commit)
        
        # Second pass: detect implicit reverts
        implicit_reverts = self._detect_implicit_reverts(commits)
        reverts.extend(implicit_reverts)
        
        # Third pass: detect revert-of-revert patterns
        self._mark_revert_of_reverts(reverts)
        
        print(f"[RevertDetector] Found {len(reverts)} revert events", file=sys.stderr)
        return reverts
    
    async def _detect_explicit_revert(self, commit) -> Optional[RevertEvent]:
        """Detect if a commit is an explicit revert.

        Only considers a commit to be a revert when the **subject line**
        (first line) signals it.  This avoids false positives from PR merge
        commits whose *body* (the PR description) happens to contain the
        word "revert" or "This reverts commit" referencing changes made
        inside the branch.
        """
        message = commit.message
        subject_line = message.split("\n")[0].strip()
        subject_lower = subject_line.lower()

        # Quick check — the SUBJECT LINE must mention revert/reapply
        is_revert = 'revert' in subject_lower or 'reapply' in subject_lower
        if not is_revert:
            return None

        print(f"[RevertDetector] Checking commit {commit.hexsha[:8]}: {subject_line[:60]}...", file=sys.stderr)

        # Try subject-anchored patterns (0-2, 5-6) on the full message
        # and hash-extraction patterns (3-4) to find the target commit
        for i, pattern in enumerate(self.EXPLICIT_REVERT_PATTERNS):
            match = pattern.search(message)
            if match:
                target_hash = self._extract_target_hash(message, match, commit)
                if target_hash:
                    print(f"[RevertDetector]   Pattern {i} matched, target: {target_hash[:8]}", file=sys.stderr)

                    reason = await self._extract_revert_reason(commit, target_hash)
                    affected_files = self._get_affected_files(commit)
                    affected_file_changes = self._get_affected_file_changes(commit)

                    return RevertEvent(
                        revert_commit=commit.hexsha,
                        target_commit=target_hash,
                        revert_type=RevertType.EXPLICIT,
                        timestamp=commit.committed_datetime,
                        author=commit.author.name,
                        reason=reason,
                        affected_symbols=[],
                        affected_files=affected_files,
                        similarity_score=1.0,
                        affected_file_changes=affected_file_changes,
                    )

        # Fallback: only when the subject starts with "Revert" and
        # we have parent-of-parent (standard git revert topology)
        if subject_lower.startswith('revert') and commit.parents:
            parent = commit.parents[0]
            if parent.parents:
                target_hash = parent.parents[0].hexsha
                print(f"[RevertDetector]   Fallback: using grandparent {target_hash[:8]} as target", file=sys.stderr)

                reason = await self._extract_revert_reason(commit, target_hash)
                affected_files = self._get_affected_files(commit)
                affected_file_changes = self._get_affected_file_changes(commit)

                return RevertEvent(
                    revert_commit=commit.hexsha,
                    target_commit=target_hash,
                    revert_type=RevertType.EXPLICIT,
                    timestamp=commit.committed_datetime,
                    author=commit.author.name,
                    reason=reason,
                    affected_symbols=[],
                    affected_files=affected_files,
                    similarity_score=0.8,
                    affected_file_changes=affected_file_changes,
                )

        print(f"[RevertDetector]   No revert detected for this commit", file=sys.stderr)
        return None
    
    def _extract_target_hash(self, message: str, match: re.Match, commit) -> Optional[str]:
        """Extract the target commit hash from a revert message."""
        # Check if match group is a hash
        captured = match.group(1)
        if re.match(r'^[0-9a-f]{7,40}$', captured):
            return self._resolve_commit_hash(captured)
        
        # Otherwise, look for "This reverts commit" in the full message
        hash_match = re.search(r'This reverts commit ([0-9a-f]{7,40})', message, re.IGNORECASE)
        if hash_match:
            return self._resolve_commit_hash(hash_match.group(1))
        
        # Look for any commit hash in the message
        any_hash = re.search(r'\b([0-9a-f]{40})\b', message)
        if any_hash:
            return self._resolve_commit_hash(any_hash.group(1))
        
        any_short_hash = re.search(r'\b([0-9a-f]{7,12})\b', message)
        if any_short_hash:
            return self._resolve_commit_hash(any_short_hash.group(1))
        
        # If this is a revert and we can't find the target, use parent's parent
        if commit.parents:
            parent = commit.parents[0]
            if parent.parents:
                return parent.parents[0].hexsha
        
        return None
    
    def _resolve_commit_hash(self, short_hash: str) -> Optional[str]:
        """Resolve a short hash to full hash."""
        try:
            commit = self.git_service.repo.commit(short_hash)
            return commit.hexsha
        except Exception:
            return short_hash if len(short_hash) == 40 else None
    
    async def _extract_revert_reason(self, commit, target_commit_hash: str) -> str:
        """Extract and summarize the reason for a revert using LLM if available."""
        message = commit.message
        lines = message.strip().split('\n')
        
        # Skip the first line (revert header) and "This reverts commit" line
        reason_lines = []
        for line in lines[1:]:
            line = line.strip()
            if line and not line.lower().startswith('this reverts commit'):
                reason_lines.append(line)
        
        # If we have explicit reason text in the commit message, use it
        reason = ' '.join(reason_lines)
        if reason and len(reason) > 10:
            # Compress to max 200 chars
            if len(reason) > 200:
                reason = reason[:197] + "..."
            return reason
        
        # If no explicit reason and we have LLM service, analyze the diff
        if self.llm_service:
            try:
                llm_reason = await self._generate_revert_reason_with_llm(commit, target_commit_hash)
                if llm_reason:
                    return llm_reason
            except Exception as e:
                print(f"[RevertDetector] LLM reason generation failed: {e}", file=sys.stderr)
        
        return "No reason provided"
    
    async def _generate_revert_reason_with_llm(self, commit, target_commit_hash: str) -> Optional[str]:
        """Use LLM to analyze the diff and generate a reason for the revert."""
        if not self.llm_service:
            return None
        
        try:
            # Get the target commit
            target_commit = self.git_service.repo.commit(target_commit_hash)
            
            # Get diff summary (limit to avoid token explosion)
            diff_stats = []
            try:
                if commit.parents:
                    diff = commit.diff(commit.parents[0])
                    for d in diff[:10]:  # Limit to 10 files
                        change_type = "M"
                        if d.new_file:
                            change_type = "A"
                        elif d.deleted_file:
                            change_type = "D"
                        elif d.renamed:
                            change_type = "R"
                        
                        file_path = d.a_path or d.b_path
                        if file_path:
                            diff_stats.append(f"  [{change_type}] {file_path}")
            except Exception as e:
                print(f"[RevertDetector] Error getting diff: {e}", file=sys.stderr)
            
            diff_summary = "\n".join(diff_stats) if diff_stats else "No diff available"
            
            # Build the prompt
            prompt = f"""Analyze this git revert and explain why it was likely made.

Original commit being reverted:
- Hash: {target_commit_hash[:8]}
- Author: {target_commit.author.name}
- Date: {target_commit.committed_datetime.strftime('%Y-%m-%d')}
- Message: {target_commit.message.strip()[:300]}

Revert commit:
- Author: {commit.author.name}
- Date: {commit.committed_datetime.strftime('%Y-%m-%d')}
- Message: {commit.message.strip()[:200]}

Files affected by the revert:
{diff_summary}

Based on the original commit message and the files affected, provide a brief (1-2 sentences) explanation of why this change was likely reverted. Focus on the probable technical or business reason. Be concise and specific."""

            # Call the LLM
            response = await self.llm_service._provider.complete(prompt)
            reason = response.content.strip()
            
            # Clean up the response
            reason = reason.replace('\n', ' ').strip()
            
            # Compress if needed
            if len(reason) > 250:
                reason = reason[:247] + "..."
            
            print(f"[RevertDetector] LLM generated reason: {reason[:80]}...", file=sys.stderr)
            return reason
            
        except Exception as e:
            print(f"[RevertDetector] Error generating LLM reason: {e}", file=sys.stderr)
            return None
    
    def _get_affected_files(self, commit) -> List[str]:
        """Get list of files affected by a commit."""
        try:
            if commit.parents:
                diff = commit.diff(commit.parents[0])
                files = []
                for d in diff:
                    path = d.a_path or d.b_path
                    if path:
                        files.append(path)
                return files
            return []
        except Exception as e:
            print(f"[RevertDetector] Error getting affected files: {e}", file=sys.stderr)
            return []

    def _get_affected_file_changes(self, commit) -> Dict[str, str]:
        """
        Get per-file change types for a commit.

        Returns dict mapping file_path -> change_type where change_type
        is one of: 'A' (added), 'D' (deleted), 'M' (modified), 'R' (renamed).

        Used for Chesterton's Fence Signal 3: deletion-attempted-and-reverted.
        """
        try:
            if not commit.parents:
                return {}
            diff = commit.diff(commit.parents[0])
            changes: Dict[str, str] = {}
            for d in diff:
                path = d.a_path or d.b_path
                if not path:
                    continue
                if d.new_file:
                    changes[path] = 'A'
                elif d.deleted_file:
                    changes[path] = 'D'
                elif d.renamed_file:
                    changes[path] = 'R'
                else:
                    changes[path] = 'M'
            return changes
        except Exception as e:
            print(f"[RevertDetector] Error getting file changes: {e}", file=sys.stderr)
            return {}
    
    def _compute_patch_hashes(self, commit):
        """Compute hashes of added and removed lines for a commit."""
        try:
            if not commit.parents:
                return
            
            diff = commit.diff(commit.parents[0], create_patch=True)
            
            added_lines = []
            removed_lines = []
            
            for d in diff:
                try:
                    patch = d.diff.decode('utf-8', errors='ignore') if d.diff else ""
                    for line in patch.split('\n'):
                        if line.startswith('+') and not line.startswith('+++'):
                            added_lines.append(line[1:].strip())
                        elif line.startswith('-') and not line.startswith('---'):
                            removed_lines.append(line[1:].strip())
                except Exception:
                    continue
            
            # Create hashes
            add_hash = hashlib.sha256('\n'.join(sorted(added_lines)).encode()).hexdigest()[:16]
            del_hash = hashlib.sha256('\n'.join(sorted(removed_lines)).encode()).hexdigest()[:16]
            
            self._patch_hashes[commit.hexsha] = (add_hash, del_hash)
            
        except Exception as e:
            print(f"[RevertDetector] Error computing patch hashes: {e}", file=sys.stderr)
    
    # Maximum days between a commit and its implicit revert
    IMPLICIT_REVERT_MAX_DAYS = 14

    # Minimum fraction of files that must overlap for implicit revert
    IMPLICIT_REVERT_MIN_FILE_OVERLAP = 0.5

    def _detect_implicit_reverts(self, commits: List) -> List[RevertEvent]:
        """Detect implicit reverts by comparing patch hashes.

        Guards against false positives:
        1. Skip empty diffs (hashes of zero-line patches collide trivially).
        2. Temporal proximity: the reverting commit must be within
           IMPLICIT_REVERT_MAX_DAYS of the target commit.
        3. File overlap: at least IMPLICIT_REVERT_MIN_FILE_OVERLAP of affected
           files must be in common between the two commits.
        4. Exclude commits already identified as explicit reverts.
        """
        implicit_reverts = []

        # Set of commits already flagged as explicit reverts or their targets
        explicit_set: Set[str] = set()
        for sha, event in self._revert_cache.items():
            explicit_set.add(event.revert_commit)
            explicit_set.add(event.target_commit)

        # Pre-compute affected file sets for overlap check
        commit_files: Dict[str, Set[str]] = {}
        for commit in commits:
            commit_files[commit.hexsha] = set(self._get_affected_files(commit))

        # Sentinel hash: the SHA-256 of an empty string (no added/removed lines)
        _EMPTY_HASH = hashlib.sha256(b'').hexdigest()[:16]

        for commit in commits:
            if commit.hexsha not in self._patch_hashes:
                continue
            if commit.hexsha in explicit_set:
                continue

            add_hash, del_hash = self._patch_hashes[commit.hexsha]

            # Guard 1: skip empty diffs
            if add_hash == _EMPTY_HASH and del_hash == _EMPTY_HASH:
                continue

            for other_commit in commits:
                if other_commit.hexsha == commit.hexsha:
                    continue
                if other_commit.hexsha not in self._patch_hashes:
                    continue
                if other_commit.hexsha in explicit_set:
                    continue

                other_add, other_del = self._patch_hashes[other_commit.hexsha]
                if other_add == _EMPTY_HASH and other_del == _EMPTY_HASH:
                    continue

                # Hash inversion check
                if add_hash != other_del or del_hash != other_add:
                    continue

                # Only the later commit "reverts" the earlier one
                if commit.committed_datetime <= other_commit.committed_datetime:
                    continue

                # Guard 2: temporal proximity
                delta = (commit.committed_datetime - other_commit.committed_datetime)
                if delta.days > self.IMPLICIT_REVERT_MAX_DAYS:
                    continue

                # Guard 3: file overlap
                files_a = commit_files.get(commit.hexsha, set())
                files_b = commit_files.get(other_commit.hexsha, set())
                if files_a and files_b:
                    overlap = len(files_a & files_b) / min(len(files_a), len(files_b))
                    if overlap < self.IMPLICIT_REVERT_MIN_FILE_OVERLAP:
                        continue

                implicit_reverts.append(RevertEvent(
                    revert_commit=commit.hexsha,
                    target_commit=other_commit.hexsha,
                    revert_type=RevertType.IMPLICIT,
                    timestamp=commit.committed_datetime,
                    author=commit.author.name,
                    reason=f"Implicit revert detected (inverse patch pattern)",
                    affected_symbols=[],
                    affected_files=list(files_a),
                    similarity_score=0.9,
                    affected_file_changes=self._get_affected_file_changes(commit),
                ))

        return implicit_reverts
    
    def _mark_revert_of_reverts(self, reverts: List[RevertEvent]):
        """Mark reverts that are themselves reverting a revert."""
        revert_commits = {r.revert_commit for r in reverts}
        
        for revert in reverts:
            if revert.target_commit in revert_commits:
                revert.revert_type = RevertType.REVERT_OF_REVERT
    
    def get_reverts_for_symbol(self, symbol_id: str) -> List[RevertEvent]:
        """Get all reverts affecting a specific symbol."""
        return [
            r for r in self._revert_cache.values()
            if symbol_id in r.affected_symbols
        ]
    
    def get_reverts_for_file(self, file_path: str) -> List[RevertEvent]:
        """Get all reverts affecting a specific file."""
        return [
            r for r in self._revert_cache.values()
            if file_path in r.affected_files
        ]
    
    def is_commit_reverted(self, commit_hash: str) -> bool:
        """Check if a commit has been reverted."""
        return commit_hash in self._target_to_revert
    
    def get_revert_chain(self, commit_hash: str) -> List[str]:
        """Get the chain of reverts for a commit."""
        chain = []
        current = commit_hash
        
        while current in self._target_to_revert:
            revert_commits = self._target_to_revert[current]
            if revert_commits:
                chain.append(revert_commits[0])
                current = revert_commits[0]
            else:
                break
        
        return chain