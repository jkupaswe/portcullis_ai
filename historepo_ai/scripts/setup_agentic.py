#!/usr/bin/env python3
"""
One-click setup for Historepo agentic integration.

This script:
1. Creates the .github/agents/ directory structure
2. Installs the historepo-architect agent definition
3. Sets up copilot-instructions.md
4. Installs prompt templates
5. Configures VS Code settings
"""
import os
import sys
import shutil
from pathlib import Path


def setup_agentic_integration(repo_path: str = "."):
    """Set up the complete agentic integration for a repository."""
    repo_path = Path(repo_path).resolve()
    
    print(f"🚀 Setting up Historepo agentic integration for: {repo_path}")
    
    # 1. Create directory structure
    github_dir = repo_path / ".github"
    agents_dir = github_dir / "agents"
    prompts_dir = github_dir / "prompts"
    
    for d in [agents_dir, prompts_dir]:
        d.mkdir(parents=True, exist_ok=True)
        print(f"  ✓ Created {d.relative_to(repo_path)}")
    
    # 2. Get the source files from historepo installation
    historepo_root = Path(__file__).parent.parent
    template_dir = historepo_root / "templates" / "agentic"
    
    # Files to copy
    files_to_copy = [
        ("historepo-agent.md", agents_dir / "historepo-agent.md"),
        ("copilot-instructions.md", github_dir / "copilot-instructions.md"),
        ("analyze-cycles.prompt.md", prompts_dir / "analyze-cycles.prompt.md"),
        ("chestertons-fence.prompt.md", prompts_dir / "chestertons-fence.prompt.md"),
        ("refactor-safely.prompt.md", prompts_dir / "refactor-safely.prompt.md"),
    ]
    
    for src_name, dest_path in files_to_copy:
        src_path = template_dir / src_name
        if src_path.exists():
            shutil.copy(src_path, dest_path)
            print(f"  ✓ Installed {dest_path.relative_to(repo_path)}")
        else:
            # Generate from embedded content if template not found
            print(f"  ⚠ Template {src_name} not found, generating...")
            _generate_template(src_name, dest_path)
    
    # 3. Update VS Code settings if .vscode exists
    vscode_dir = repo_path / ".vscode"
    if vscode_dir.exists():
        _update_vscode_settings(vscode_dir / "settings.json", repo_path)
        print(f"  ✓ Updated VS Code settings")
    else:
        print(f"  ℹ No .vscode directory found, skipping VS Code config")
    
    print("\n✅ Agentic integration setup complete!")
    print("\nNext steps:")
    print("  1. Restart VS Code to load the new agent")
    print("  2. Open Copilot Chat and select 'Historepo Agent' from agents")
    print("  3. Try: 'What is the risk of modifying [symbol]?'")


def _generate_template(name: str, dest_path: Path):
    """Generate template content if file not found."""
    # Embedded minimal templates
    templates = {
        "historepo-agent.md": """---
name: Historepo Agent
description: Agent with deep codebase insight for safe and consistent changes
tools:
  - historepo_quick_safety_check
  - historepo_why_does_this_exist
  - historepo_architecture_audit
  - predict_change_impact
  - get_temporal_context
---

# Historepo Agent

You are an expert in legacy code safety. Always check historical context before suggesting changes.
Use historepo_why_does_this_exist before any code modification to understand original intent.
""",
        "copilot-instructions.md": """# Historepo Safety Instructions

Before removing or modifying any code:
1. Use historepo_why_does_this_exist to understand historical context
2. Check for Chesterton's Fences
3. Assess the blast radius with historepo_predict_change_impact
""",
    }

    content = templates.get(name, f"# {name}\n\nTemplate content goes here.")
    dest_path.write_text(content)


def _update_vscode_settings(settings_path: Path, repo_path: Path):
    """Update VS Code settings with MCP configuration."""
    import json
    
    settings = {}
    if settings_path.exists():
        try:
            settings = json.loads(settings_path.read_text())
        except json.JSONDecodeError:
            pass
    
    # Add MCP server config
    if "mcp.servers" not in settings:
        settings["mcp.servers"] = {}
    
    settings["mcp.servers"]["historepo-ai"] = {
        "command": "python",
        "args": ["run_server.py"],
        "cwd": str(repo_path / "historepo_ai"),
        "env": {
            "HISTOREPO_AUTO_REPO": str(repo_path)
        }
    }
    
    settings_path.write_text(json.dumps(settings, indent=4))


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    setup_agentic_integration(target)