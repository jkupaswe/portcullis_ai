"""MCP Server tools and handlers."""

from .scip_tools import get_scip_tools, handle_scip_tool
from .installer_tools import get_installer_tools, handle_installer_tool
from .temporal_tools import get_temporal_tools, handle_temporal_tool

# Semantic tools (NEW)
try:
    from .semantic_tools import get_semantic_tools, handle_semantic_tool
    HAS_SEMANTIC_TOOLS = True
except ImportError:
    HAS_SEMANTIC_TOOLS = False
    get_semantic_tools = lambda: []
    handle_semantic_tool = None

__all__ = [
    "get_scip_tools",
    "handle_scip_tool",
    "get_installer_tools", 
    "handle_installer_tool",
    "get_temporal_tools",
    "handle_temporal_tool",
    
    # Semantic (NEW)
    "get_semantic_tools",
    "handle_semantic_tool",
    "HAS_SEMANTIC_TOOLS",
]