"""Storage module for Historepo.AI"""
from .base_store import BaseStore
from .json_store import JSONStore

# SCIP Store
try:
    from .scip_store import SCIPStore, SCIPIndexMetadata, IncrementalIndexDelta
    HAS_SCIP_STORE = True
except ImportError:
    HAS_SCIP_STORE = False
    SCIPStore = None
    SCIPIndexMetadata = None
    IncrementalIndexDelta = None

# Sentinel Store (NEW - AI Suggestion Guardrail)
try:
    from .sentinel_store import SentinelStore, LRUCache, CacheEntry
    HAS_SENTINEL_STORE = True
except ImportError:
    HAS_SENTINEL_STORE = False
    SentinelStore = None
    LRUCache = None
    CacheEntry = None

__all__ = [
    # Base
    "BaseStore",
    "JSONStore",
    
    # SCIP
    "SCIPStore",
    "SCIPIndexMetadata",
    "IncrementalIndexDelta",
    "HAS_SCIP_STORE",
    
    # Sentinel (NEW)
    "SentinelStore",
    "LRUCache",
    "CacheEntry",
    "HAS_SENTINEL_STORE",
]