from git import Repo
from typing import List, Optional
import os


class GitService:
    def __init__(self, repo_path: str = "."):
        """Initialize GitService with a repository path."""
        self.repo_path = os.path.abspath(repo_path)
        self.repo = Repo(self.repo_path)

    def fetch_commits(self, branch: str = 'main', limit: int = 50):
        """Fetch commits from the specified branch."""
        try:
            commits = list(self.repo.iter_commits(branch, max_count=limit))
        except Exception:
            # Try 'master' if 'main' doesn't exist
            commits = list(self.repo.iter_commits('master', max_count=limit))
        return commits

    def get_diff(self, commit_a: str, commit_b: str) -> str:
        """Get the diff between two commits."""
        return self.repo.git.diff(commit_a, commit_b)

    def get_file_commits(self, file_path: str, limit: int = 50) -> List:
        """Get commits that modified a specific file."""
        try:
            return list(self.repo.iter_commits(paths=file_path, max_count=limit))
        except Exception:
            return []

    def get_commit_history(self, branch: Optional[str] = None, limit: int = 10) -> List:
        """Get the commit history for the specified branch."""
        try:
            if branch:
                return list(self.repo.iter_commits(branch, max_count=limit))
            else:
                # Use HEAD if no branch specified
                return list(self.repo.iter_commits(max_count=limit))
        except Exception:
            return []

    def get_commits_by_author(self, author_name: str, limit: int = 20) -> List:
        """Get commits by a specific author (searches name and email)."""
        all_commits = list(self.repo.iter_commits(max_count=500))
        author_commits = [
            c for c in all_commits 
            if author_name.lower() in c.author.name.lower() 
            or author_name.lower() in c.author.email.lower()
        ]
        return author_commits[:limit]

    def get_file_blame(self, file_path: str) -> str:
        """Get blame information for a file."""
        try:
            blame_output = self.repo.git.blame(file_path, '--line-porcelain')
            
            # Parse and format blame output
            lines = []
            current_commit = None
            current_author = None
            line_content = None
            
            summary_map = {}  # commit_hash -> (author, summary)
            
            for line in blame_output.split('\n'):
                if line.startswith('\t'):
                    line_content = line[1:]
                elif line.startswith('author '):
                    current_author = line[7:]
                elif line.startswith('summary '):
                    if current_commit:
                        summary_map[current_commit] = (current_author, line[8:])
                elif len(line) == 40 or (len(line) > 40 and line[40] == ' '):
                    # This is a commit hash line
                    current_commit = line[:40]
            
            # Create formatted blame output
            result = f"# Blame for `{file_path}`\n\n"
            result += "| Commit | Author | Summary |\n"
            result += "|--------|--------|----------|\n"
            
            seen_commits = set()
            for commit_hash, (author, summary) in list(summary_map.items())[:30]:
                if commit_hash not in seen_commits:
                    result += f"| `{commit_hash[:8]}` | {author} | {summary[:50]} |\n"
                    seen_commits.add(commit_hash)
            
            return result
            
        except Exception as e:
            return f"Could not get blame for `{file_path}`: {str(e)}"

    def checkout_branch(self, branch_name: str):
        """Checkout to the specified branch."""
        self.repo.git.checkout(branch_name)

    def create_branch(self, branch_name: str):
        """Create a new branch."""
        self.repo.git.branch(branch_name)

    def delete_branch(self, branch_name: str):
        """Delete the specified branch."""
        self.repo.git.branch('-d', branch_name)

    def get_current_branch(self) -> str:
        """Get the current active branch name."""
        return self.repo.active_branch.name

    def get_repo_info(self) -> dict:
        """Get basic repository information."""
        return {
            "path": self.repo_path,
            "current_branch": self.get_current_branch(),
            "is_dirty": self.repo.is_dirty(),
            "total_commits": len(list(self.repo.iter_commits(max_count=1000))),
        }