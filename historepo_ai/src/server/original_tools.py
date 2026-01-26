"""
Original Historepo tools - core file history and analysis tools.

These were the first tools defined inline in mcp_server.py.
Extracted here so they can be discovered by both the MCP server
and diagnostic tooling (e.g. portcullis doctor).
"""

from mcp.types import Tool


def get_original_tools() -> list[Tool]:
    """Return the original core Historepo tools."""
    return [
        Tool(
            name="get_file_history",
            description="Returns the commit history and evolution story of a specific file.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_commit_intent",
            description="Analyzes a specific commit and explains the business intent.",
            inputSchema={
                "type": "object",
                "properties": {
                    "commit_hash": {"type": "string", "description": "The commit SHA"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["commit_hash"]
            }
        ),
        Tool(
            name="get_recent_changes",
            description="Returns a narrative summary of recent commits.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."},
                    "limit": {"type": "integer", "default": 10}
                }
            }
        ),
        Tool(
            name="get_impact_analysis",
            description="Analyzes temporal coupling to identify files that frequently change together.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "default": "."},
                    "threshold": {"type": "number", "default": 50}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_living_legend",
            description="Returns an AI-generated narrative story of how a file evolved over time.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_file_summary",
            description="Get a quick one-line summary of a file's history.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string"},
                    "repo_path": {"type": "string", "default": "."}
                },
                "required": ["file_path"]
            }
        ),
        Tool(
            name="get_coupling_stats",
            description="Get statistics about file coupling in the repository.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="historepo_status",
            description="Check the status of Historepo.AI services and configuration.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "default": "."}
                }
            }
        ),
        Tool(
            name="search_commits_by_author",
            description="Search for commits by a specific author name.",
            inputSchema={
                "type": "object",
                "properties": {
                    "author_name": {"type": "string", "description": "Name of the commit author"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."},
                    "limit": {"type": "integer", "description": "Maximum number of commits to return", "default": 20}
                },
                "required": ["author_name"]
            }
        ),
        Tool(
            name="get_file_blame",
            description="Get blame/annotation information for a file, showing who last modified each line.",
            inputSchema={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Path to the file"},
                    "repo_path": {"type": "string", "description": "Repository path", "default": "."}
                },
                "required": ["file_path"]
            }
        )
    ]
