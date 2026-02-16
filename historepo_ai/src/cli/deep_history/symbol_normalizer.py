"""
Symbol identity normalization for deep history analyses.

Single source of truth for:
1. Version-invariant canonical IDs (normalize_symbol_id)
2. Human-readable display names (extract_display_name)
3. Project attribution from SCIP symbol IDs (extract_project_name)

Both hotspot_velocity and symbol_stability import from here to ensure
consistent cross-snapshot symbol comparison.

SCIP symbol ID formats:
  Python:     scip-python python . 1.0.0 `src.services.extractors`/SymbolInfo#
  TypeScript: scip-typescript npm portcullis-vscode 0.1.91 src/utils/`logger.ts`/Logger#info().
"""
import re
from typing import Optional


# Matches the version field in SCIP symbol IDs.
# Python:     "scip-python python . 1.0.0 ..."  → version is "1.0.0"
# TypeScript: "scip-typescript npm pkg 0.1.91 ..." → version is "0.1.91"
# Pattern: one or more digits/dots that appear as the 4th space-delimited token
# when the ID starts with "scip-".
_SCIP_VERSION_RE = re.compile(
    r"^(scip-\S+ \S+ \S+ )"  # prefix: indexer + manager + package
    r"[\d]+(?:\.[\d]+)*"      # version: e.g. "1.0.0" or "0.1.91"
    r"( .*)$"                  # rest of the symbol ID
)


def normalize_symbol_id(symbol_id: str) -> str:
    """
    Strip the version field from a SCIP symbol ID to produce a canonical,
    version-invariant identifier.

    Examples:
        "scip-python python . 1.0.0 `src.models`/Foo#" →
        "scip-python python . VERSION `src.models`/Foo#"

        "scip-typescript npm portcullis-vscode 0.1.91 src/utils/`logger.ts`/Logger#info()." →
        "scip-typescript npm portcullis-vscode VERSION src/utils/`logger.ts`/Logger#info()."

    Non-SCIP IDs (no "scip-" prefix) are returned unchanged.
    """
    m = _SCIP_VERSION_RE.match(symbol_id)
    if m:
        return m.group(1) + "VERSION" + m.group(2)
    return symbol_id


def extract_display_name(symbol_id: str) -> str:
    """
    Extract a short, human-readable display name from a SCIP symbol ID.

    Strips the SCIP prefix (indexer/manager/package/version) and returns
    the symbol path portion. Falls back to the last 50 chars if parsing fails.

    Examples:
        "scip-python python . 1.0.0 `src.models`/Foo#" → "`src.models`/Foo#"
        "scip-typescript npm pkg 0.1.91 src/utils/`logger.ts`/Logger#" →
            "src/utils/`logger.ts`/Logger#"
        "SimpleSymbol#" → "SimpleSymbol#"
    """
    if symbol_id.startswith("scip-"):
        # Skip first 4 space-delimited tokens (indexer, manager, package, version)
        parts = symbol_id.split(" ", 4)
        if len(parts) >= 5:
            return parts[4]
    # Fallback: return as-is, truncated if too long
    return symbol_id


# Pattern for extracting project name from TypeScript SCIP IDs.
# "scip-typescript npm <package-name> <version> ..." → package-name
_TS_PROJECT_RE = re.compile(r"^scip-typescript \S+ (\S+) ")

# Pattern for extracting project from Python SCIP IDs.
# "scip-python python . <version> `src.module`/..." → uses first backtick-delimited segment
_PY_MODULE_RE = re.compile(r"`([^`]+)`")


def extract_project_name(symbol_id: str) -> Optional[str]:
    """
    Extract the project/package name from a SCIP symbol ID.

    TypeScript: extracts the npm package name.
        "scip-typescript npm portcullis-vscode 0.1.91 ..." → "portcullis-vscode"

    Python: extracts from the first backtick-delimited module path.
        "scip-python python . 1.0.0 `src.services`/Foo#" → infers from module path
        Uses the top-level module prefix before the first dot.

    Returns None if project cannot be determined.
    """
    if symbol_id.startswith("scip-typescript"):
        m = _TS_PROJECT_RE.match(symbol_id)
        if m:
            return m.group(1)

    if symbol_id.startswith("scip-python"):
        # Find the first backtick-delimited module path
        m = _PY_MODULE_RE.search(symbol_id)
        if m:
            module_path = m.group(1)
            # "src.services.extractors" → "src" is too generic;
            # return the full first backtick segment for the caller to map
            return module_path

    return None
