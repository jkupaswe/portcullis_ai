#!/usr/bin/env python3
"""
Entry point for running the Historepo.AI MCP server.
Auto-detects the git repository from the current working directory.
"""
import asyncio
import sys
import os

# Get the directory where this script is located
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Add src to path BEFORE any imports
src_path = os.path.join(SCRIPT_DIR, 'src')
sys.path.insert(0, src_path)

# Load environment variables from .env file if it exists
from dotenv import load_dotenv
env_path = os.path.join(SCRIPT_DIR, '.env')
if os.path.exists(env_path):
    load_dotenv(env_path)


def find_git_root() -> str:
    """
    Find the git repository root by searching upward from multiple starting points.
    
    Search order:
    1. Current working directory (MCP server's cwd from VS Code config)
    2. Script directory and its parents
    """
    search_starts = [
        os.getcwd(),                                    # CWD from MCP config
        SCRIPT_DIR,                                     # Where run_server.py is
        os.path.dirname(SCRIPT_DIR),                    # Parent of script dir
        os.path.dirname(os.path.dirname(SCRIPT_DIR)),   # Grandparent
    ]
    
    # Debug: print search paths to stderr (visible in MCP logs)
    print(f"[Historepo.AI] Searching for git repo...", file=sys.stderr)
    print(f"[Historepo.AI] CWD: {os.getcwd()}", file=sys.stderr)
    print(f"[Historepo.AI] Script dir: {SCRIPT_DIR}", file=sys.stderr)
    
    for start in search_starts:
        current = os.path.abspath(start)
        for _ in range(10):  # Max 10 levels up
            git_dir = os.path.join(current, '.git')
            if os.path.isdir(git_dir):
                print(f"[Historepo.AI] Found git repo at: {current}", file=sys.stderr)
                return current
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
    
    # Fallback
    print(f"[Historepo.AI] WARNING: No git repo found!", file=sys.stderr)
    return os.getcwd()


# Resolve the repo path.
# Respect HISTOREPO_AUTO_REPO if the launcher already set it
# (e.g. Codex CLI passes the user's workspace root).  Only
# fall back to find_git_root() when no explicit path is given.
_env_repo = os.environ.get('HISTOREPO_AUTO_REPO', '').strip()
if _env_repo and os.path.isdir(_env_repo):
    AUTO_DETECTED_REPO = _env_repo
    print(f"[Historepo.AI] Using repo from env: {AUTO_DETECTED_REPO}", file=sys.stderr)
else:
    AUTO_DETECTED_REPO = find_git_root()
    os.environ['HISTOREPO_AUTO_REPO'] = AUTO_DETECTED_REPO
    print(f"[Historepo.AI] Auto-detected repo: {AUTO_DETECTED_REPO}", file=sys.stderr)

from server.mcp_server import main

if __name__ == "__main__":
    asyncio.run(main())