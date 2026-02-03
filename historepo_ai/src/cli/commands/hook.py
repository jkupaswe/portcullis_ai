"""
Portcullis hook commands - Install and manage Claude Code pre-edit hooks.

The hook provides intelligence augmentation for AI-generated code changes,
injecting architectural context into Claude's reasoning at edit time.
"""
import click
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Optional

from .cache import find_git_root, get_cache_dir, get_repo_hash


HOOK_SCRIPT_TEMPLATE = '''#!/usr/bin/env python3
"""
Portcullis Pre-Edit Hook - Claude Code Intelligence Augmentation

This hook automatically runs before every Edit/Write operation and injects
architectural context into Claude Code's reasoning:

1. Sentinel signals: reverts, oscillation, Chesterton's fences (from cache)
2. SCIP signals: dependents, call sites (runtime lookup)
3. LLM signals: historical narrative (on-demand)

Claude Code acts as the classifier, using these signals to self-correct.
"""
import asyncio
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ============== Configuration ==============

PORTCULLIS_MODE = os.environ.get("PORTCULLIS_MODE", "advisory")
PORTCULLIS_SKIP_LLM = os.environ.get("PORTCULLIS_SKIP_LLM", "").lower() in ("true", "1")
PORTCULLIS_SKIP_SCIP = os.environ.get("PORTCULLIS_SKIP_SCIP", "").lower() in ("true", "1")
PORTCULLIS_HOOK_DISABLED = os.environ.get("PORTCULLIS_HOOK_DISABLED", "").lower() in ("true", "1")

# Timeout budgets (milliseconds)
TOTAL_TIMEOUT_MS = 3000
LLM_TIMEOUT_MS = 1000
SCIP_TIMEOUT_MS = 100
SENTINEL_RUNTIME_TIMEOUT_MS = 300


# ============== Graceful Exit ==============

def graceful_exit(message: str, level: str = "info"):
    """Exit with context injection, never crash."""
    emoji = {"info": "✅", "warn": "⚠️", "error": "❌"}.get(level, "ℹ️")
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "additionalContext": f"Portcullis: {emoji} {message}"
        }
    }
    print(json.dumps(output))
    sys.exit(0)


def output_context(context: str):
    """Output context to Claude Code and exit successfully."""
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "additionalContext": context
        }
    }
    print(json.dumps(output))
    sys.exit(0)


# ============== Cache Loading ==============

def get_repo_hash(cwd: str) -> str:
    """Compute a unique hash for the repository."""
    return hashlib.sha256(os.path.abspath(cwd).encode()).hexdigest()[:8]


def get_cache_path(cwd: str) -> Path:
    """Get cache file path for current repo."""
    repo_hash = get_repo_hash(cwd)
    return Path.home() / ".portcullis" / repo_hash / "sentinel_cache.json"


def load_sentinel_cache(cwd: str) -> Optional[Dict[str, Any]]:
    """Load pre-computed Sentinel cache."""
    cache_path = get_cache_path(cwd)
    if not cache_path.exists():
        return None
    try:
        with open(cache_path) as f:
            return json.load(f)
    except Exception:
        return None


# ============== Signal Gathering ==============

def get_sentinel_signals(file_path: str, cache: Dict[str, Any]) -> Dict[str, Any]:
    """Get Sentinel signals from pre-computed cache (< 10ms)."""
    files = cache.get("files", {})

    # Try exact match first
    if file_path in files:
        return files[file_path]

    # Try relative path matching
    for cached_path, data in files.items():
        if file_path.endswith(cached_path) or cached_path.endswith(file_path):
            return data

    return {}


async def get_scip_signals(file_path: str, symbol_name: Optional[str], cwd: str) -> Dict[str, Any]:
    """Get SCIP signals for symbol (dependents, call sites).

    This is a runtime lookup, not from cache.
    Target: < 100ms
    """
    if PORTCULLIS_SKIP_SCIP:
        return {}

    # TODO: Implement SCIP lookup once SCIPService is available
    # For Phase 1, return empty - SCIP integration comes in Phase 1.5
    return {
        "dependent_count": 0,
        "call_site_count": 0,
        "note": "SCIP lookup not yet implemented"
    }


async def get_llm_signal(file_path: str, cwd: str) -> Optional[str]:
    """Get LLM signal (historepo_why_does_this_exist).

    Makes an on-demand LLM call for file-level historical context.
    Target: < 1000ms
    """
    if PORTCULLIS_SKIP_LLM:
        return None

    try:
        # Try to import and use the legend service
        sys.path.insert(0, str(Path(__file__).parent.parent.parent))
        from services.legend_service import LegendService
        from services.git_service import GitService
        from services.llm_service import LLMService
        from git import Repo

        # Initialize services
        git_repo = Repo(cwd)
        git_service = GitService(git_repo)
        llm_service = LLMService()  # Uses proxy with baked-in key
        legend_service = LegendService(git_service, llm_service)

        # Get or create legend with timeout
        result = await asyncio.wait_for(
            legend_service.get_or_create_legend(file_path),
            timeout=LLM_TIMEOUT_MS / 1000
        )

        if result:
            return result.legend
        return None

    except asyncio.TimeoutError:
        return None  # Graceful degradation
    except ImportError:
        return None  # Services not available
    except Exception:
        return None  # Any other error


# ============== Context Synthesis ==============

def synthesize_context(
    file_path: str,
    symbol_name: Optional[str],
    sentinel_signals: Dict[str, Any],
    scip_signals: Dict[str, Any],
    llm_narrative: Optional[str]
) -> str:
    """Synthesize all signals into actionable context for Claude Code."""
    parts = []

    # Determine overall risk level
    risk_level = sentinel_signals.get("risk_level", "low")
    revert_count = sentinel_signals.get("revert_count", 0)
    is_flapping = sentinel_signals.get("is_flapping", False)
    fences = sentinel_signals.get("chestertons_fences", [])
    dependent_count = scip_signals.get("dependent_count", 0)

    # Risk emoji
    if risk_level == "critical":
        risk_emoji = "🔴"
    elif risk_level == "high":
        risk_emoji = "🟠"
    elif risk_level == "medium":
        risk_emoji = "🟡"
    else:
        risk_emoji = "✅"

    # Header with symbol/file info
    display_name = symbol_name or Path(file_path).name

    # Build context based on available signals
    if risk_level in ("critical", "high") or revert_count > 0:
        parts.append(f"{risk_emoji} Portcullis: {display_name}")

        # Revert history
        if revert_count > 0:
            reverts = sentinel_signals.get("reverts", [])
            if reverts:
                commits = ", ".join(r.get("commit", "?")[:8] for r in reverts[:3])
                parts.append(f"was reverted {revert_count} time(s) ({commits})")
                if reverts[0].get("message"):
                    parts.append(f"- Last revert: {reverts[0]['message'][:80]}")

        # Oscillation
        if is_flapping:
            parts.append("- Code is flapping (high oscillation)")

        # Chesterton's fences
        if fences:
            high_risk_fences = [f for f in fences if f.get("risk_level") in ("critical", "high")]
            if high_risk_fences:
                fence = high_risk_fences[0]
                parts.append(f"- Defensive code at line {fence.get('line', '?')}: {fence.get('code', '')[:50]}...")

        # Dependents
        if dependent_count > 0:
            parts.append(f"- {dependent_count} downstream dependents")

        # LLM narrative
        if llm_narrative:
            # Extract key insight (first sentence or 150 chars)
            insight = llm_narrative.split(".")[0][:150]
            parts.append(f"- Context: {insight}")

        return " ".join(parts[:5])  # Limit length

    elif risk_level == "medium":
        parts.append(f"{risk_emoji} Portcullis: {display_name}")
        if sentinel_signals.get("oscillation_score", 0) > 0.5:
            parts.append(f"has moderate volatility (oscillation: {sentinel_signals['oscillation_score']:.1f})")
        if dependent_count > 5:
            parts.append(f"with {dependent_count} dependents")
        return " ".join(parts)

    else:
        # Low risk - minimal context
        return f"{risk_emoji} Portcullis: analyzed {display_name}"


def determine_tier(
    sentinel_signals: Dict[str, Any],
    scip_signals: Dict[str, Any],
    llm_narrative: Optional[str]
) -> int:
    """Determine which context quality tier we achieved."""
    has_sentinel = bool(sentinel_signals.get("risk_level"))
    has_scip = scip_signals.get("dependent_count", 0) > 0 or scip_signals.get("call_site_count", 0) > 0
    has_llm = llm_narrative is not None

    if has_sentinel and has_scip and has_llm:
        return 1  # Full - all 3 signals
    elif has_sentinel and has_scip:
        return 2  # No LLM
    elif has_scip:
        return 3  # Runtime only
    elif has_sentinel:
        return 4  # Minimal
    else:
        return 5  # Degraded


# ============== Main Hook Logic ==============

async def gather_signals(file_path: str, symbol_name: Optional[str], cwd: str, cache: Dict[str, Any]) -> Tuple[Dict, Dict, Optional[str]]:
    """Run all three signal sources concurrently."""
    # Sentinel is synchronous (cache read)
    sentinel_signals = get_sentinel_signals(file_path, cache)

    # SCIP and LLM run concurrently
    scip_task = asyncio.create_task(get_scip_signals(file_path, symbol_name, cwd))
    llm_task = asyncio.create_task(get_llm_signal(file_path, cwd))

    results = await asyncio.gather(
        scip_task, llm_task,
        return_exceptions=True
    )

    scip_signals = results[0] if not isinstance(results[0], Exception) else {}
    llm_narrative = results[1] if not isinstance(results[1], Exception) else None

    return sentinel_signals, scip_signals, llm_narrative


def extract_symbol_from_edit(tool_input: Dict[str, Any]) -> Optional[str]:
    """Try to extract the symbol name being edited from the tool input."""
    old_string = tool_input.get("old_string", "")
    new_string = tool_input.get("new_string", "")

    import re

    # Try to find function/method definition
    for content in [old_string, new_string]:
        # Python function
        match = re.search(r'def\\s+(\\w+)\\s*\\(', content)
        if match:
            return match.group(1)

        # Python class
        match = re.search(r'class\\s+(\\w+)\\s*[:\\(]', content)
        if match:
            return match.group(1)

        # JavaScript/TypeScript function
        match = re.search(r'function\\s+(\\w+)\\s*\\(', content)
        if match:
            return match.group(1)

        # Arrow function or const
        match = re.search(r'(?:const|let|var)\\s+(\\w+)\\s*=', content)
        if match:
            return match.group(1)

    return None


def main():
    """Main hook entry point."""
    start_time = time.time()

    # Check if disabled
    if PORTCULLIS_HOOK_DISABLED:
        graceful_exit("disabled", "info")
        return

    # Parse input from Claude Code
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        graceful_exit("Invalid input from Claude Code", "error")
        return

    # Extract context
    cwd = input_data.get("cwd", os.getcwd())
    tool_name = input_data.get("tool_name", "")
    tool_input = input_data.get("tool_input", {})
    file_path = tool_input.get("file_path", "")

    # Only process Edit and Write tools
    if tool_name not in ("Edit", "Write"):
        graceful_exit("analyzed", "info")
        return

    if not file_path:
        graceful_exit("analyzed (no file)", "info")
        return

    # Load Sentinel cache
    cache = load_sentinel_cache(cwd)
    if not cache:
        graceful_exit(
            f"Cache not found. Run: portcullis cache build (in {cwd})",
            "warn"
        )
        return

    # Extract symbol name if possible
    symbol_name = extract_symbol_from_edit(tool_input)

    # Gather all signals (with timeout protection)
    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        sentinel_signals, scip_signals, llm_narrative = loop.run_until_complete(
            asyncio.wait_for(
                gather_signals(file_path, symbol_name, cwd, cache),
                timeout=TOTAL_TIMEOUT_MS / 1000
            )
        )
        loop.close()

    except asyncio.TimeoutError:
        # Timeout - use whatever we have from cache
        sentinel_signals = get_sentinel_signals(file_path, cache)
        scip_signals = {}
        llm_narrative = None
    except Exception as e:
        graceful_exit(f"Analysis error: {str(e)[:50]}", "warn")
        return

    # Synthesize context
    context = synthesize_context(
        file_path=file_path,
        symbol_name=symbol_name,
        sentinel_signals=sentinel_signals,
        scip_signals=scip_signals,
        llm_narrative=llm_narrative
    )

    # Determine tier achieved
    tier = determine_tier(sentinel_signals, scip_signals, llm_narrative)

    # Log timing (for telemetry)
    duration_ms = (time.time() - start_time) * 1000

    # Output context to Claude Code
    output_context(context)


if __name__ == "__main__":
    main()
'''


SETTINGS_TEMPLATE = {
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Edit|Write",
                "hooks": [
                    {
                        "type": "command",
                        "command": "python3 .claude/hooks/portcullis-pre-edit.py"
                    }
                ]
            }
        ]
    }
}


@click.group(name="hook")
def hook_group():
    """Manage Claude Code pre-edit hooks."""
    pass


@hook_group.command(name="install")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
@click.option("--skip-cache", is_flag=True, help="Skip background cache build")
def hook_install(repo: str, skip_cache: bool):
    """Install the Portcullis pre-edit hook for Claude Code.

    Creates:
    - .claude/hooks/portcullis-pre-edit.py (hook script)
    - .claude/settings.json (hook configuration)

    Also triggers background cache build unless --skip-cache is specified.
    """
    repo_path = find_git_root(repo)
    if not repo_path:
        click.echo(f"❌ Not a git repository: {repo}", err=True)
        sys.exit(1)

    click.echo(f"🔧 Installing Portcullis hook in: {repo_path}")

    # Create .claude/hooks directory
    hooks_dir = Path(repo_path) / ".claude" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)

    # Write hook script
    hook_script_path = hooks_dir / "portcullis-pre-edit.py"
    with open(hook_script_path, "w") as f:
        f.write(HOOK_SCRIPT_TEMPLATE)

    # Make executable
    hook_script_path.chmod(hook_script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    click.echo(f"✅ Created {hook_script_path.relative_to(repo_path)}")

    # Create/update settings.json
    settings_path = Path(repo_path) / ".claude" / "settings.json"

    existing_settings = {}
    if settings_path.exists():
        try:
            with open(settings_path) as f:
                existing_settings = json.load(f)
        except Exception:
            pass

    # Merge hooks into existing settings
    if "hooks" not in existing_settings:
        existing_settings["hooks"] = {}

    existing_settings["hooks"]["PreToolUse"] = SETTINGS_TEMPLATE["hooks"]["PreToolUse"]

    with open(settings_path, "w") as f:
        json.dump(existing_settings, f, indent=2)

    click.echo(f"✅ Created {settings_path.relative_to(repo_path)}")

    # Trigger background cache build
    if not skip_cache:
        click.echo("🔄 Building signal cache (background)...")
        cache_dir = get_cache_dir(repo_path)
        cache_file = cache_dir / "sentinel_cache.json"

        if not cache_file.exists():
            # Run cache build in background
            try:
                subprocess.Popen(
                    [sys.executable, "-m", "cli.main", "cache", "build", "--repo", repo_path],
                    cwd=str(Path(__file__).parent.parent.parent),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True
                )
                click.echo(f"   Cache building in background...")
                click.echo(f"   Use 'portcullis cache status' to check progress")
            except Exception as e:
                click.echo(f"   Warning: Could not start background cache build: {e}", err=True)
                click.echo(f"   Run manually: portcullis cache build")
        else:
            click.echo(f"   Cache already exists at {cache_file}")

    # Print summary
    click.echo("")
    click.echo("✅ Portcullis hook installed!")
    click.echo("")
    click.echo("   Claude Code will now receive architectural context on every edit.")
    click.echo("   Mode: advisory (non-blocking)")
    click.echo("")
    click.echo("   Cache status: " + ("Building" if not skip_cache else "Skipped"))
    click.echo("   LLM synthesis: Enabled via Portcullis proxy (disable with PORTCULLIS_SKIP_LLM=true)")
    click.echo("")
    click.echo("   To verify: claude \"edit any file\" and check for Portcullis context")


@hook_group.command(name="uninstall")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
@click.option("--purge", is_flag=True, help="Also remove cache data")
def hook_uninstall(repo: str, purge: bool):
    """Remove the Portcullis hook from the repository."""
    repo_path = find_git_root(repo)
    if not repo_path:
        click.echo(f"❌ Not a git repository: {repo}", err=True)
        sys.exit(1)

    # Remove hook script
    hook_script_path = Path(repo_path) / ".claude" / "hooks" / "portcullis-pre-edit.py"
    if hook_script_path.exists():
        hook_script_path.unlink()
        click.echo(f"✅ Removed {hook_script_path.relative_to(repo_path)}")
    else:
        click.echo(f"⚠️  Hook script not found")

    # Update settings.json to remove Portcullis hooks
    settings_path = Path(repo_path) / ".claude" / "settings.json"
    if settings_path.exists():
        try:
            with open(settings_path) as f:
                settings = json.load(f)

            # Remove Portcullis from PreToolUse hooks
            if "hooks" in settings and "PreToolUse" in settings["hooks"]:
                pre_tool_hooks = settings["hooks"]["PreToolUse"]
                settings["hooks"]["PreToolUse"] = [
                    h for h in pre_tool_hooks
                    if "portcullis" not in str(h).lower()
                ]

                # Clean up empty hooks
                if not settings["hooks"]["PreToolUse"]:
                    del settings["hooks"]["PreToolUse"]
                if not settings["hooks"]:
                    del settings["hooks"]

            with open(settings_path, "w") as f:
                json.dump(settings, f, indent=2)

            click.echo(f"✅ Updated {settings_path.relative_to(repo_path)}")
        except Exception as e:
            click.echo(f"⚠️  Could not update settings: {e}", err=True)

    # Optionally purge cache
    if purge:
        cache_dir = get_cache_dir(repo_path)
        if cache_dir.exists():
            import shutil
            shutil.rmtree(cache_dir)
            click.echo(f"✅ Removed cache at {cache_dir}")
    else:
        cache_dir = get_cache_dir(repo_path)
        click.echo(f"ℹ️  Cache retained at {cache_dir} (use --purge to remove)")

    click.echo("")
    click.echo("✅ Portcullis hook uninstalled")


@hook_group.command(name="status")
@click.option("--repo", default=".", help="Repository path (default: current directory)")
def hook_status(repo: str):
    """Show hook installation status."""
    repo_path = find_git_root(repo)
    if not repo_path:
        click.echo(f"❌ Not a git repository: {repo}", err=True)
        sys.exit(1)

    hook_script_path = Path(repo_path) / ".claude" / "hooks" / "portcullis-pre-edit.py"
    settings_path = Path(repo_path) / ".claude" / "settings.json"
    cache_dir = get_cache_dir(repo_path)
    cache_file = cache_dir / "sentinel_cache.json"

    click.echo(f"📊 Portcullis hook status for: {repo_path}")
    click.echo("")

    # Hook script
    if hook_script_path.exists():
        click.echo(f"   ✅ Hook script: {hook_script_path.relative_to(repo_path)}")
    else:
        click.echo(f"   ❌ Hook script: not installed")

    # Settings
    hook_registered = False
    if settings_path.exists():
        try:
            with open(settings_path) as f:
                settings = json.load(f)
            if "hooks" in settings and "PreToolUse" in settings["hooks"]:
                for hook in settings["hooks"]["PreToolUse"]:
                    if "portcullis" in str(hook).lower():
                        hook_registered = True
                        break
        except Exception:
            pass

    if hook_registered:
        click.echo(f"   ✅ Hook registered: {settings_path.relative_to(repo_path)}")
    else:
        click.echo(f"   ❌ Hook registered: no")

    # Cache
    if cache_file.exists():
        try:
            with open(cache_file) as f:
                cache_data = json.load(f)
            generated_at = cache_data.get("generated_at", "unknown")
            files_count = len(cache_data.get("files", {}))
            click.echo(f"   ✅ Cache: {files_count} files (generated {generated_at})")
        except Exception:
            click.echo(f"   ⚠️  Cache: exists but unreadable")
    else:
        click.echo(f"   ❌ Cache: not built")

    click.echo("")

    # Overall status
    if hook_script_path.exists() and hook_registered and cache_file.exists():
        click.echo("   Status: ✅ Fully operational")
    elif hook_script_path.exists() and hook_registered:
        click.echo("   Status: ⚠️  Installed but cache missing (run: portcullis cache build)")
    else:
        click.echo("   Status: ❌ Not installed (run: portcullis hook install)")
