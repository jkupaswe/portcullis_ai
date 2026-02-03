"""
Portcullis CLI - Command-line interface for AI-assisted development governance.

Provides commands for:
- Hook management: `portcullis hook install|uninstall|status`
- Cache management: `portcullis cache build|status|refresh`
"""

from .main import cli

__all__ = ["cli"]
