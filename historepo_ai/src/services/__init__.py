# This file is intentionally left blank."""Services module for Historepo.AI"""
from .git_service import GitService
from .llm_service import LLMService

# Optional services - may fail if dependencies not installed
try:
    from .coupling_service import CouplingService
except ImportError:
    CouplingService = None

try:
    from .legend_service import LegendService
except ImportError:
    LegendService = None

__all__ = ["GitService", "LLMService", "CouplingService", "LegendService"]