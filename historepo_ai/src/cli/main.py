"""
Portcullis CLI - Main entry point.

Usage:
    portcullis hook install     # Install pre-edit hook in current repo
    portcullis hook uninstall   # Remove hook from current repo
    portcullis cache build      # Build/refresh Sentinel signal cache
    portcullis cache status     # Show cache status
"""
import click
import sys


@click.group()
@click.version_option(version="0.1.0", prog_name="portcullis")
def cli():
    """Portcullis: Governance and guardrails for AI-assisted development."""
    pass


# Import and register command groups
from .commands.hook import hook_group
from .commands.cache import cache_group

cli.add_command(hook_group)
cli.add_command(cache_group)


def main():
    """Main entry point for CLI."""
    try:
        cli()
    except KeyboardInterrupt:
        click.echo("\nInterrupted.", err=True)
        sys.exit(1)
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
