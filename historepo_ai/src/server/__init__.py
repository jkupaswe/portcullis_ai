"""MCP Server tools and handlers."""

from .scip_tools import get_scip_tools, handle_scip_tool
from .installer_tools import get_installer_tools, handle_installer_tool
from .temporal_tools import get_temporal_tools, handle_temporal_tool

# Semantic tools
try:
    from .semantic_tools import get_semantic_tools, handle_semantic_tool
    HAS_SEMANTIC_TOOLS = True
except ImportError:
    HAS_SEMANTIC_TOOLS = False
    get_semantic_tools = lambda: []
    handle_semantic_tool = None

# Sentinel tools (NEW - AI Suggestion Guardrail)
try:
    from .sentinel_tools import get_sentinel_tools, handle_sentinel_tool
    HAS_SENTINEL_TOOLS = True
except ImportError:
    HAS_SENTINEL_TOOLS = False
    get_sentinel_tools = lambda: []
    handle_sentinel_tool = None

__all__ = [
    # SCIP
    "get_scip_tools",
    "handle_scip_tool",
    
    # Installer
    "get_installer_tools", 
    "handle_installer_tool",
    
    # Temporal
    "get_temporal_tools",
    "handle_temporal_tool",
    
    # Semantic
    "get_semantic_tools",
    "handle_semantic_tool",
    "HAS_SEMANTIC_TOOLS",
    
    # Sentinel (NEW)
    "get_sentinel_tools",
    "handle_sentinel_tool",
    "HAS_SENTINEL_TOOLS",
]