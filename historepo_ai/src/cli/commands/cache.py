"""
Portcullis cache commands - Build and manage Sentinel signal caches.

The cache stores pre-computed signals for fast hook runtime:
- Revert history per file
- Oscillation scores
- Chesterton's fences (defensive code patterns)
- Symbol risk profiles
"""
import asyncio
import click
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Add src to path for imports
src_path = Path(__file__).parent.parent.parent
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))


def get_repo_hash(repo_path: str) -> str:
    """Compute a unique hash for the repository."""
    return hashlib.sha256(os.path.abspath(repo_path).encode()).hexdigest()[:8]


def get_cache_dir(repo_path: str) -> Path:
    """Get the cache directory for a repository."""
    repo_hash = get_repo_hash(repo_path)
    cache_dir = Path.home() / ".portcullis" / repo_hash
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def find_git_root(start_path: str) -> Optional[str]:
    """Find the git repository root from a starting path."""
    current = Path(start_path).resolve()
    while current != current.parent:
        if (current / ".git").exists():
            return str(current)
        current = current.parent
    return None


@click.group(name="cache")
def cache_group():
    """Manage Portcullis signal caches."""
    pass


@cache_group.command(name="build")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
@click.option("--max-commits", default=500, help="Maximum commits to analyze")
@click.option("--max-files", default=200, help="Maximum files to analyze for fences (0 = skip)")
@click.option("--verbose", "-v", is_flag=True, help="Verbose output")
def cache_build(repo: str, max_commits: int, max_files: int, verbose: bool):
    """Build/refresh Sentinel signal cache for the repository.

    Scans git history to pre-compute:
    - Revert detection (explicit and implicit)
    - Oscillation scoring (flapping code detection)
    - Chesterton's fences (defensive code patterns)
    - Per-file and per-symbol risk profiles

    Cache is stored at: ~/.portcullis/<repo_hash>/sentinel_cache.json
    """
    repo_path = find_git_root(repo)
    if not repo_path:
        click.echo(f"❌ Not a git repository: {repo}", err=True)
        sys.exit(1)

    click.echo(f"🔍 Building Sentinel cache for: {repo_path}")
    click.echo(f"   Analyzing up to {max_commits} commits...")

    start_time = time.time()

    try:
        # Run the async cache builder
        cache_data = asyncio.run(build_sentinel_cache(repo_path, max_commits, max_files, verbose))

        # Save to cache file
        cache_dir = get_cache_dir(repo_path)
        cache_file = cache_dir / "sentinel_cache.json"

        with open(cache_file, "w") as f:
            json.dump(cache_data, f, indent=2, default=str)

        duration = time.time() - start_time

        # Print summary
        click.echo(f"\n✅ Cache built successfully in {duration:.1f}s")
        click.echo(f"   📁 Cache location: {cache_file}")
        click.echo(f"   📊 Files analyzed: {cache_data.get('files_analyzed', 0)}")
        click.echo(f"   🔄 Reverts found: {cache_data.get('reverts_found', 0)}")
        click.echo(f"   📈 High-risk files: {len([f for f in cache_data.get('files', {}).values() if f.get('risk_level') in ('high', 'critical')])}")

    except Exception as e:
        click.echo(f"❌ Cache build failed: {e}", err=True)
        if verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


@cache_group.command(name="status")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
def cache_status(repo: str):
    """Show cache status for the repository."""
    repo_path = find_git_root(repo)
    if not repo_path:
        click.echo(f"❌ Not a git repository: {repo}", err=True)
        sys.exit(1)

    cache_dir = get_cache_dir(repo_path)
    cache_file = cache_dir / "sentinel_cache.json"

    if not cache_file.exists():
        click.echo(f"⚠️  No cache found for: {repo_path}")
        click.echo(f"   Run: portcullis cache build")
        return

    try:
        with open(cache_file) as f:
            cache_data = json.load(f)

        generated_at = cache_data.get("generated_at", "unknown")
        head_commit = cache_data.get("head_commit", "unknown")[:8]
        files_count = len(cache_data.get("files", {}))
        reverts_count = cache_data.get("reverts_found", 0)

        click.echo(f"📊 Cache status for: {repo_path}")
        click.echo(f"   Generated: {generated_at}")
        click.echo(f"   HEAD commit: {head_commit}")
        click.echo(f"   Files cached: {files_count}")
        click.echo(f"   Reverts tracked: {reverts_count}")
        click.echo(f"   Cache location: {cache_file}")

        # Check if cache is stale
        try:
            from git import Repo
            git_repo = Repo(repo_path)
            current_head = git_repo.head.commit.hexsha
            if current_head != cache_data.get("head_commit"):
                click.echo(f"\n⚠️  Cache is stale (HEAD changed)")
                click.echo(f"   Cached HEAD: {head_commit}")
                click.echo(f"   Current HEAD: {current_head[:8]}")
                click.echo(f"   Run: portcullis cache build")
        except Exception:
            pass

    except Exception as e:
        click.echo(f"❌ Error reading cache: {e}", err=True)


@cache_group.command(name="refresh")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
@click.option("--incremental", "-i", is_flag=True, help="Incremental refresh (only changed files)")
@click.pass_context
def cache_refresh(ctx, repo: str, incremental: bool):
    """Refresh the Sentinel cache.

    By default, performs a full rebuild. Use --incremental for faster
    updates that only re-analyze changed files.
    """
    # For now, just call build (incremental will be added in Phase 2)
    if incremental:
        click.echo("⚠️  Incremental refresh not yet implemented. Running full rebuild...")

    ctx.invoke(cache_build, repo=repo)


async def build_sentinel_cache(repo_path: str, max_commits: int, max_files: int, verbose: bool) -> Dict[str, Any]:
    """Build the Sentinel cache for a repository.

    This is the core cache builder that:
    1. Scans git history for reverts
    2. Calculates oscillation scores per file
    3. Detects Chesterton's fences (limited to max_files for performance)
    4. Computes risk profiles

    Returns a cache dict ready to be serialized to JSON.
    """
    from git import Repo
    from services.git_service import GitService
    from services.sentinel.sentinel_service import HistoricalSentinelService
    from storage.sentinel_store import SentinelStore

    # Initialize services
    git_repo = Repo(repo_path)
    git_service = GitService(repo_path)  # GitService takes path, not Repo
    sentinel_store = SentinelStore()

    sentinel_service = HistoricalSentinelService(
        git_service=git_service,
        storage=sentinel_store,
        llm_service=None,  # No LLM for cache build
        graph_manager=None
    )

    if verbose:
        click.echo(f"   Initializing services...")

    # Get current HEAD
    head_commit = git_repo.head.commit.hexsha

    cache_data = {
        "repo_hash": get_repo_hash(repo_path),
        "head_commit": head_commit,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "max_commits_analyzed": max_commits,
        "files": {},
        "reverts_found": 0,
        "files_analyzed": 0
    }

    # Step 1: Scan for reverts
    if verbose:
        click.echo(f"   Scanning for reverts...")

    reverts = await sentinel_service.revert_detector.scan_history(max_commits=max_commits)
    cache_data["reverts_found"] = len(reverts)

    if verbose:
        click.echo(f"   Found {len(reverts)} reverts")

    # Step 2: Populate oscillation data from history
    if verbose:
        click.echo(f"   Analyzing oscillation patterns...")

    await sentinel_service._populate_oscillation_from_history(time_window_days=90)

    # Step 3: Get all tracked code files
    tracked_files = [f for f in get_tracked_files(git_repo) if is_code_file(f)]
    cache_data["files_analyzed"] = len(tracked_files)

    if verbose:
        click.echo(f"   Processing {len(tracked_files)} code files...")

    # Step 4: Build per-file cache entries
    # For performance, only analyze Chesterton's fences on a limited set of files
    files_processed = 0
    files_with_reverts = set()
    for revert in reverts:
        for f in revert.affected_files:
            files_with_reverts.add(f)

    # Prioritize files that have reverts
    priority_files = [f for f in tracked_files if any(f.endswith(rf) or rf.endswith(f) for rf in files_with_reverts)]
    other_files = [f for f in tracked_files if f not in priority_files]

    # Process files in order of priority
    all_files = priority_files + other_files

    for file_path in all_files:
        # Determine if we should analyze fences for this file
        analyze_fences = (
            max_files > 0 and
            (files_processed < max_files or file_path in priority_files)
        )

        file_data = await build_file_cache_entry(
            sentinel_service,
            git_service,
            file_path,
            reverts,
            analyze_fences,
            verbose
        )

        if file_data:
            cache_data["files"][file_path] = file_data

        files_processed += 1
        if verbose and files_processed % 50 == 0:
            click.echo(f"   Processed {files_processed}/{len(all_files)} files...")

    return cache_data


def get_tracked_files(repo) -> List[str]:
    """Get all tracked files in the repository."""
    try:
        # Use git ls-files for efficiency
        output = repo.git.ls_files()
        return [f.strip() for f in output.split("\n") if f.strip()]
    except Exception:
        return []


def is_code_file(file_path: str) -> bool:
    """Check if a file is a code file worth analyzing."""
    code_extensions = {
        ".py", ".ts", ".tsx", ".js", ".jsx",
        ".java", ".go", ".rs", ".c", ".cpp", ".h",
        ".rb", ".php", ".swift", ".kt", ".scala"
    }
    return any(file_path.endswith(ext) for ext in code_extensions)


async def build_file_cache_entry(
    sentinel_service: Any,
    git_service: Any,
    file_path: str,
    reverts: List[Any],
    analyze_fences: bool,
    verbose: bool
) -> Optional[Dict[str, Any]]:
    """Build a cache entry for a single file."""
    try:
        # Find reverts affecting this file
        file_reverts = [
            r for r in reverts
            if file_path in r.affected_files or
               any(file_path.endswith(f) or f.endswith(file_path) for f in r.affected_files)
        ]

        # Get oscillation for file-level symbol
        file_symbol = f"file:`{file_path}`"
        oscillation = sentinel_service.oscillation_tracker.calculate_oscillation(
            symbol_id=file_symbol,
            window_days=90
        )

        # Find Chesterton's fences (defensive code patterns)
        # This is slow (uses git blame), so only do it for high-priority files
        fences = []
        if analyze_fences:
            try:
                fences = await sentinel_service.find_chestertons_fences(file_path)
            except Exception:
                pass  # Skip if file not accessible

        # Calculate risk level based on signals
        risk_level = calculate_file_risk_level(
            revert_count=len(file_reverts),
            oscillation_index=oscillation.oscillation_index,
            is_flapping=oscillation.is_flapping,
            fence_count=len(fences)
        )

        return {
            "risk_level": risk_level,
            "revert_count": len(file_reverts),
            "reverts": [
                {
                    "commit": r.revert_commit[:8],
                    "target": r.target_commit[:8],
                    "date": r.timestamp.strftime("%Y-%m-%d") if r.timestamp else None,
                    "message": (r.reason or "")[:100]
                }
                for r in file_reverts[:5]  # Keep top 5
            ],
            "oscillation_score": oscillation.oscillation_index,
            "is_flapping": oscillation.is_flapping,
            "change_count": oscillation.change_count,
            "chestertons_fences": [
                {
                    "line": f.get("line_number"),
                    "code": f.get("code", "")[:100],
                    "type": "defensive_check" if "defensive" in str(f.get("detection_reasons", [])).lower() else "bug_fix",
                    "commit": f.get("added_in_commit", "")[:8],
                    "age_days": f.get("age_days", 0),
                    "risk_level": f.get("risk_level", "low")
                }
                for f in fences[:10]  # Keep top 10 fences
            ],
            "last_modified": oscillation.last_change.isoformat() if oscillation.last_change else None
        }

    except Exception as e:
        if verbose:
            click.echo(f"   Warning: Failed to process {file_path}: {e}", err=True)
        return None


def calculate_file_risk_level(
    revert_count: int,
    oscillation_index: float,
    is_flapping: bool,
    fence_count: int
) -> str:
    """Calculate risk level for a file based on signals."""
    score = 0

    # Reverts are the strongest signal
    if revert_count >= 3:
        score += 4
    elif revert_count >= 2:
        score += 3
    elif revert_count >= 1:
        score += 2

    # Oscillation/flapping
    if is_flapping:
        score += 2
    elif oscillation_index > 0.7:
        score += 1

    # Defensive code patterns
    if fence_count >= 5:
        score += 1

    if score >= 5:
        return "critical"
    elif score >= 3:
        return "high"
    elif score >= 1:
        return "medium"
    else:
        return "low"
