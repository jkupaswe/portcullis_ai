"""
Analyzes git diffs to extract structural changes.

Provides detailed analysis of what changed between commits,
going beyond simple line counts to understand semantic changes.
"""
import re
from typing import Dict, List, Optional, Tuple, Set
from dataclasses import dataclass, field
from datetime import datetime

from services.git_service import GitService
from services.extractors import get_extractor_for_file


@dataclass
class FileDiff:
    """Represents changes to a single file."""
    file_path: str
    old_path: Optional[str]  # For renames
    status: str  # added, modified, deleted, renamed
    additions: int
    deletions: int
    added_lines: List[str] = field(default_factory=list)
    removed_lines: List[str] = field(default_factory=list)
    
    # Semantic changes
    functions_added: List[str] = field(default_factory=list)
    functions_removed: List[str] = field(default_factory=list)
    functions_modified: List[str] = field(default_factory=list)
    classes_added: List[str] = field(default_factory=list)
    classes_removed: List[str] = field(default_factory=list)
    imports_added: List[str] = field(default_factory=list)
    imports_removed: List[str] = field(default_factory=list)


@dataclass
class CommitDiff:
    """Complete diff for a commit."""
    commit_hash: str
    parent_hash: str
    author: str
    message: str
    timestamp: datetime
    files: List[FileDiff] = field(default_factory=list)
    
    # Summary stats
    total_additions: int = 0
    total_deletions: int = 0
    files_added: int = 0
    files_modified: int = 0
    files_deleted: int = 0
    files_renamed: int = 0


class DiffAnalyzer:
    """
    Analyzes git diffs with semantic understanding.
    
    Goes beyond line-level changes to understand:
    - What functions/classes were added, removed, or modified
    - What imports changed
    - What the likely intent of the change was
    """
    
    def __init__(self, git_service: GitService):
        self.git_service = git_service
        self._extractor_cache: Dict[str, object] = {}
    
    async def analyze_commit(self, commit_hash: str) -> CommitDiff:
        """
        Analyze all changes in a commit.
        
        Args:
            commit_hash: The commit to analyze
            
        Returns:
            CommitDiff with detailed change information
        """
        try:
            commit = self.git_service.repo.commit(commit_hash)
        except Exception as e:
            raise ValueError(f"Invalid commit hash: {commit_hash}") from e
        
        # Get parent commit (handle initial commit)
        parents = commit.parents
        parent_hash = parents[0].hexsha if parents else None
        
        # Create the result
        result = CommitDiff(
            commit_hash=commit_hash,
            parent_hash=parent_hash or "",
            author=commit.author.name,
            message=commit.message.strip(),
            timestamp=commit.committed_datetime
        )
        
        if parent_hash is None:
            # Initial commit - all files are "added"
            for item in commit.tree.traverse():
                if item.type == 'blob':
                    file_diff = await self._analyze_new_file(item.path, commit_hash)
                    result.files.append(file_diff)
                    result.files_added += 1
        else:
            # Normal commit - compare with parent
            diffs = commit.diff(parent_hash)
            
            for diff_item in diffs:
                file_diff = await self._analyze_diff_item(diff_item, commit_hash, parent_hash)
                result.files.append(file_diff)
                
                # Update summary stats
                if diff_item.new_file:
                    result.files_added += 1
                elif diff_item.deleted_file:
                    result.files_deleted += 1
                elif diff_item.renamed:
                    result.files_renamed += 1
                else:
                    result.files_modified += 1
        
        # Calculate totals
        result.total_additions = sum(f.additions for f in result.files)
        result.total_deletions = sum(f.deletions for f in result.files)
        
        return result
    
    async def analyze_file_between_commits(
        self,
        file_path: str,
        old_commit: str,
        new_commit: str
    ) -> FileDiff:
        """
        Analyze changes to a specific file between two commits.
        
        Args:
            file_path: Path to the file
            old_commit: Earlier commit
            new_commit: Later commit
            
        Returns:
            FileDiff with detailed change information
        """
        try:
            old_content = self._get_file_at_commit(file_path, old_commit)
        except Exception:
            old_content = None
        
        try:
            new_content = self._get_file_at_commit(file_path, new_commit)
        except Exception:
            new_content = None
        
        # Determine status
        if old_content is None and new_content is not None:
            status = "added"
        elif old_content is not None and new_content is None:
            status = "deleted"
        elif old_content is None and new_content is None:
            status = "unknown"
        else:
            status = "modified"
        
        return await self._analyze_content_diff(
            file_path, old_content, new_content, status
        )
    
    async def get_symbol_changes_in_commit(
        self,
        commit_hash: str
    ) -> Dict[str, List[str]]:
        """
        Get all symbol changes in a commit.
        
        Returns:
            Dictionary with keys: added, removed, modified
            Each containing lists of symbol names
        """
        commit_diff = await self.analyze_commit(commit_hash)
        
        all_added = []
        all_removed = []
        all_modified = []
        
        for file_diff in commit_diff.files:
            all_added.extend(file_diff.functions_added)
            all_added.extend(file_diff.classes_added)
            all_removed.extend(file_diff.functions_removed)
            all_removed.extend(file_diff.classes_removed)
            all_modified.extend(file_diff.functions_modified)
        
        return {
            "added": list(set(all_added)),
            "removed": list(set(all_removed)),
            "modified": list(set(all_modified))
        }
    
    async def _analyze_diff_item(
        self,
        diff_item,
        new_commit: str,
        old_commit: str
    ) -> FileDiff:
        """Analyze a single diff item."""
        # Determine file path and status
        if diff_item.new_file:
            file_path = diff_item.b_path
            old_path = None
            status = "added"
        elif diff_item.deleted_file:
            file_path = diff_item.a_path
            old_path = None
            status = "deleted"
        elif diff_item.renamed:
            file_path = diff_item.b_path
            old_path = diff_item.a_path
            status = "renamed"
        else:
            file_path = diff_item.b_path or diff_item.a_path
            old_path = None
            status = "modified"
        
        # Get file contents
        old_content = None
        new_content = None
        
        if status != "added":
            try:
                old_content = self._get_file_at_commit(
                    old_path or file_path, old_commit
                )
            except Exception:
                pass
        
        if status != "deleted":
            try:
                new_content = self._get_file_at_commit(file_path, new_commit)
            except Exception:
                pass
        
        return await self._analyze_content_diff(
            file_path, old_content, new_content, status, old_path
        )
    
    async def _analyze_new_file(self, file_path: str, commit_hash: str) -> FileDiff:
        """Analyze a newly added file."""
        try:
            content = self._get_file_at_commit(file_path, commit_hash)
        except Exception:
            content = ""
        
        return await self._analyze_content_diff(
            file_path, None, content, "added"
        )
    
    async def _analyze_content_diff(
        self,
        file_path: str,
        old_content: Optional[str],
        new_content: Optional[str],
        status: str,
        old_path: Optional[str] = None
    ) -> FileDiff:
        """Analyze the difference between two file contents."""
        result = FileDiff(
            file_path=file_path,
            old_path=old_path,
            status=status,
            additions=0,
            deletions=0
        )
        
        # Calculate line-level changes
        old_lines = old_content.split('\n') if old_content else []
        new_lines = new_content.split('\n') if new_content else []
        
        old_set = set(old_lines)
        new_set = set(new_lines)
        
        result.added_lines = [l for l in new_lines if l not in old_set and l.strip()]
        result.removed_lines = [l for l in old_lines if l not in new_set and l.strip()]
        result.additions = len(result.added_lines)
        result.deletions = len(result.removed_lines)
        
        # Extract semantic changes
        old_symbols = self._extract_symbols(old_content, file_path) if old_content else {}
        new_symbols = self._extract_symbols(new_content, file_path) if new_content else {}
        
        old_funcs = set(old_symbols.get("functions", []))
        new_funcs = set(new_symbols.get("functions", []))
        old_classes = set(old_symbols.get("classes", []))
        new_classes = set(new_symbols.get("classes", []))
        old_imports = set(old_symbols.get("imports", []))
        new_imports = set(new_symbols.get("imports", []))
        
        result.functions_added = list(new_funcs - old_funcs)
        result.functions_removed = list(old_funcs - new_funcs)
        result.functions_modified = list(old_funcs & new_funcs)  # Simplified
        result.classes_added = list(new_classes - old_classes)
        result.classes_removed = list(old_classes - new_classes)
        result.imports_added = list(new_imports - old_imports)
        result.imports_removed = list(old_imports - new_imports)
        
        return result
    
    def _extract_symbols(
        self,
        content: str,
        file_path: str
    ) -> Dict[str, List[str]]:
        """Extract symbols from file content using appropriate extractor."""
        if not content:
            return {"functions": [], "classes": [], "imports": []}
        
        # Try to get extractor
        extractor = get_extractor_for_file(file_path)
        
        if extractor:
            try:
                symbols = extractor.extract_from_string(content)
                return {
                    "functions": [s.name for s in symbols.get("functions", [])],
                    "classes": [s.name for s in symbols.get("classes", [])],
                    "imports": [s.name for s in symbols.get("imports", [])]
                }
            except Exception:
                pass
        
        # Fallback to regex-based extraction
        return self._extract_symbols_regex(content, file_path)
    
    def _extract_symbols_regex(
        self,
        content: str,
        file_path: str
    ) -> Dict[str, List[str]]:
        """Fallback regex-based symbol extraction."""
        functions = []
        classes = []
        imports = []
        
        ext = file_path.split('.')[-1].lower() if '.' in file_path else ''
        
        if ext in ('py', 'pyw', 'pyi'):
            # Python
            for match in re.finditer(r'^\s*(?:async\s+)?def\s+(\w+)\s*\(', content, re.MULTILINE):
                functions.append(match.group(1))
            for match in re.finditer(r'^\s*class\s+(\w+)\s*[:\(]', content, re.MULTILINE):
                classes.append(match.group(1))
            for match in re.finditer(r'^\s*(?:from\s+\S+\s+)?import\s+(.+)', content, re.MULTILINE):
                imports.append(match.group(1).split(',')[0].strip().split()[0])
        
        elif ext in ('ts', 'js', 'tsx', 'jsx'):
            # TypeScript/JavaScript
            for match in re.finditer(r'(?:function|async function)\s+(\w+)\s*\(', content):
                functions.append(match.group(1))
            for match in re.finditer(r'(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\(', content):
                functions.append(match.group(1))
            for match in re.finditer(r'class\s+(\w+)\s*(?:extends|implements|{)', content):
                classes.append(match.group(1))
            for match in re.finditer(r'import\s+.*?from\s+[\'"](.+?)[\'"]', content):
                imports.append(match.group(1))
        
        elif ext in ('java', 'cs'):
            # Java/C#
            for match in re.finditer(r'(?:public|private|protected|static|\s)+\w+\s+(\w+)\s*\([^)]*\)\s*{', content):
                functions.append(match.group(1))
            for match in re.finditer(r'class\s+(\w+)\s*(?:extends|implements|{)', content):
                classes.append(match.group(1))
            for match in re.finditer(r'import\s+([\w.]+)', content):
                imports.append(match.group(1))
        
        return {
            "functions": functions,
            "classes": classes,
            "imports": imports
        }
    
    def _get_file_at_commit(self, file_path: str, commit_hash: str) -> str:
        """Get file content at a specific commit."""
        return self.git_service.repo.git.show(f"{commit_hash}:{file_path}")
    
    def compute_diff_stats(self, commit_diff: CommitDiff) -> Dict:
        """Compute summary statistics for a commit diff."""
        return {
            "commit": commit_diff.commit_hash[:8],
            "author": commit_diff.author,
            "message": commit_diff.message[:100],
            "files_changed": len(commit_diff.files),
            "additions": commit_diff.total_additions,
            "deletions": commit_diff.total_deletions,
            "functions_added": sum(len(f.functions_added) for f in commit_diff.files),
            "functions_removed": sum(len(f.functions_removed) for f in commit_diff.files),
            "classes_added": sum(len(f.classes_added) for f in commit_diff.files),
            "classes_removed": sum(len(f.classes_removed) for f in commit_diff.files),
            "imports_changed": sum(
                len(f.imports_added) + len(f.imports_removed) 
                for f in commit_diff.files
            )
        }