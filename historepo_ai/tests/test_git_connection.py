#!/usr/bin/env python3
"""
Quick validation script to test GitService before MCP integration.
Run this to verify git access works correctly.
"""
import sys
import os

# Get the correct path to src directory
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)  # historepo_ai/
src_path = os.path.join(project_root, 'src')
sys.path.insert(0, src_path)

from services.git_service import GitService


def test_git_connection():
    """Test basic git operations."""
    print("=" * 50)
    print("Historepo.AI - Local Validation Test")
    print("=" * 50)
    print(f"\n📁 Project root: {project_root}")
    print(f"📁 Source path: {src_path}")
    
    try:
        # Search for git repo in parent directories
        search_paths = [
            project_root,
            os.path.dirname(project_root),
            os.path.dirname(os.path.dirname(project_root))
        ]
        
        git = None
        for path in search_paths:
            try:
                git = GitService(path)
                break
            except Exception:
                continue
        
        if not git:
            print(f"\n❌ No git repository found")
            sys.exit(1)
        
        print(f"\n✅ Git connection successful!")
        print(f"   Repository: {git.repo_path}")
        print(f"   Current branch: {git.get_current_branch()}")
        
        # Test fetching commits
        commits = git.get_commit_history(limit=5)
        print(f"\n📜 Recent commits ({len(commits)} shown):\n")
        
        for c in commits:
            date = c.committed_datetime.strftime('%Y-%m-%d %H:%M')
            message = c.message.strip()[:60]
            print(f"   {c.hexsha[:8]} | {date} | {message}")
        
        # Test repo info
        info = git.get_repo_info()
        print(f"\n📊 Repository Info:")
        print(f"   Total commits: ~{info['total_commits']}")
        print(f"   Has uncommitted changes: {info['is_dirty']}")
        
        print("\n" + "=" * 50)
        print("✅ All tests passed! MCP server should work correctly.")
        print("=" * 50)
        
    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        print("\nMake sure you're running this from within a git repository.")
        sys.exit(1)


if __name__ == "__main__":
    test_git_connection()