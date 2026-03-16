"""SCIP index parser for Python and TypeScript code.

Runs ``scip-python`` or ``scip-typescript`` against the repository,
reads the resulting ``index.scip`` protobuf, and extracts cross-file
symbol relationships (definitions, references, implementations) that
Tree-sitter alone cannot resolve.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Supported languages and their SCIP indexer binaries
INDEXER_CONFIG: Dict[str, Dict[str, str]] = {
    "python": {
        "binary": "scip-python",
        "install_hint": "npm install -g @sourcegraph/scip-python",
    },
    "typescript": {
        "binary": "scip-typescript",
        "install_hint": "npm install -g @anthropic-ai/scip-typescript",
    },
}

# SCIP symbol prefixes that map to language="typescript" nodes
_TS_SCIP_PREFIXES = frozenset({"scip-typescript npm", "scip-javascript npm"})


# ---------------------------------------------------------------------------
# Data transfer objects
# ---------------------------------------------------------------------------

@dataclass
class SCIPSymbolInfo:
    """A resolved symbol from the SCIP index."""

    scip_id: str  # Full SCIP symbol identifier
    display_name: str
    kind: str  # MODULE, CLASS, FUNCTION, METHOD, VARIABLE, etc.
    file_path: str
    definition_range: Optional[Tuple[int, int, int, int]] = None  # (startLine, startCol, endLine, endCol)
    documentation: List[str] = field(default_factory=list)
    relationships: List[SCIPRelationship] = field(default_factory=list)


@dataclass
class SCIPRelationship:
    """A directed relationship between two SCIP symbols."""

    source_symbol: str
    target_symbol: str
    kind: str  # CALLS, IMPORTS, IMPLEMENTS, INHERITS, REFERENCES


@dataclass
class SCIPOccurrence:
    """A single occurrence (definition or reference) of a symbol."""

    symbol: str
    file_path: str
    line: int
    start_col: int
    end_col: int
    is_definition: bool


# ---------------------------------------------------------------------------
# SCIP runner / parser
# ---------------------------------------------------------------------------

class SCIPParser:
    """Run a SCIP indexer (scip-python or scip-typescript) and parse the result."""

    SCIP_OUTPUT = "index.scip"

    def __init__(self, repo_path: Path, language: str = "python") -> None:
        self.repo_path = repo_path
        self.language = language
        self._index_data: Optional[object] = None
        self._package_name: Optional[str] = None

    # ------ public ---------------------------------------------------------

    def run_indexer(self) -> bool:
        """Execute the SCIP indexer for the configured language.

        Returns True if the indexer ran successfully and produced an output file.
        """
        config = INDEXER_CONFIG.get(self.language)
        if config is None:
            logger.warning("No SCIP indexer configured for language %r", self.language)
            return False

        binary_name = config["binary"]
        binary_path = shutil.which(binary_name)
        if not binary_path:
            logger.warning(
                "%s not found on PATH – SCIP cross-file analysis will be "
                "skipped for %s.  Install via: %s",
                binary_name, self.language, config["install_hint"],
            )
            return False

        cmd = self._build_indexer_command(binary_path)

        logger.info(
            "Running %s indexer (language=%s) …", binary_name, self.language,
        )
        try:
            result = subprocess.run(
                cmd,
                cwd=str(self.repo_path),
                capture_output=True,
                text=True,
                timeout=300,
                env={**os.environ, "NODE_OPTIONS": "--max-old-space-size=4096"},
            )
        except subprocess.TimeoutExpired:
            logger.error("%s timed out after 300 s", binary_name)
            return False
        except FileNotFoundError:
            logger.error("%s binary not found", binary_name)
            return False

        if result.returncode != 0:
            logger.warning(
                "%s exited %d:\n%s",
                binary_name, result.returncode, result.stderr[:2000],
            )
            # It may still produce a partial index
        index_path = self.repo_path / self.SCIP_OUTPUT
        if not index_path.exists():
            logger.warning("No index.scip produced – SCIP analysis unavailable.")
            return False

        logger.info("SCIP index written to %s (%d bytes)", index_path, index_path.stat().st_size)
        return True

    def _build_indexer_command(self, binary_path: str) -> List[str]:
        """Build the CLI command for the configured language's SCIP indexer."""
        if self.language == "python":
            project_name = self.repo_path.name
            return [
                binary_path,
                "index",
                ".",
                "--project-name",
                project_name,
                "--project-version",
                "1.0.0",
            ]
        elif self.language == "typescript":
            return [
                binary_path,
                "index",
                "--infer-tsconfig",
            ]
        else:
            raise ValueError(f"Unsupported language: {self.language}")

    def _get_package_name(self) -> Optional[str]:
        """Read the project name from package.json (for TS symbol filtering)."""
        if self._package_name is not None:
            return self._package_name

        pkg_json = self.repo_path / "package.json"
        if not pkg_json.exists():
            return None
        try:
            data = json.loads(pkg_json.read_text())
            self._package_name = data.get("name", "")
            return self._package_name
        except (json.JSONDecodeError, OSError):
            return None

    def is_local_project_symbol(self, symbol_id: str) -> bool:
        """Return True if the SCIP symbol belongs to the local project.

        For Python: accept ``scip-python python <pkg>`` and ``local ``
        For TypeScript: accept project's own package name from package.json,
        reject third-party npm packages and ``@types/`` definitions.
        """
        if not symbol_id:
            return False

        # Local symbols (used by both languages)
        if symbol_id.startswith("local "):
            return True

        if self.language == "python":
            return symbol_id.startswith("scip-python python")

        if self.language == "typescript":
            # Accept scip-typescript/scip-javascript with the project's package name
            pkg_name = self._get_package_name()
            for prefix in _TS_SCIP_PREFIXES:
                if symbol_id.startswith(prefix):
                    # Reject known third-party markers
                    remainder = symbol_id[len(prefix):].lstrip()
                    if remainder.startswith("typescript "):
                        return False  # TypeScript stdlib
                    if remainder.startswith("@types/"):
                        return False  # DefinitelyTyped stubs
                    # If we have a package name, check it matches
                    if pkg_name and remainder.startswith(pkg_name):
                        return True
                    # If no package name, accept all non-stdlib
                    if not pkg_name:
                        return True
                    return False
            return False

        return False

    def parse_index(self) -> Tuple[List[SCIPSymbolInfo], List[SCIPOccurrence], List[SCIPRelationship]]:
        """Parse ``index.scip`` protobuf and return symbols, occurrences, relationships."""
        index_path = self.repo_path / self.SCIP_OUTPUT
        if not index_path.exists():
            logger.info("No SCIP index file found – returning empty results.")
            return [], [], []

        # Lazy-import protobuf (might not be installed)
        try:
            from google.protobuf.internal.decoder import _DecodeVarint32  # type: ignore[attr-defined]
            from portcullis_engine.scip_pb2 import Index as SCIPIndex  # type: ignore
        except ImportError:
            logger.warning(
                "protobuf or scip_pb2 not available – attempting manual parse."
            )
            return self._parse_index_fallback(index_path)

        raw = index_path.read_bytes()
        scip_index = SCIPIndex()
        scip_index.ParseFromString(raw)

        symbols: list[SCIPSymbolInfo] = []
        occurrences: list[SCIPOccurrence] = []
        relationships: list[SCIPRelationship] = []

        for doc in scip_index.documents:
            file_path = doc.relative_path

            # Build a per-document symbol info map
            sym_info_map: dict[str, SCIPSymbolInfo] = {}
            for sym in doc.symbols:
                kind = self._determine_kind(sym.symbol)
                display = self._extract_display_name(sym.symbol)
                info = SCIPSymbolInfo(
                    scip_id=sym.symbol,
                    display_name=display,
                    kind=kind,
                    file_path=file_path,
                    documentation=list(sym.documentation),
                )
                sym_info_map[sym.symbol] = info
                symbols.append(info)

                # Relationships from SymbolInformation
                for rel in sym.relationships:
                    rel_kind = self._relationship_kind(rel)
                    if rel_kind:
                        relationships.append(
                            SCIPRelationship(
                                source_symbol=sym.symbol,
                                target_symbol=rel.symbol,
                                kind=rel_kind,
                            )
                        )

            # Occurrences
            for occ in doc.occurrences:
                rng = list(occ.range)
                if len(rng) == 3:
                    start_line, start_col, end_col = rng
                    end_line = start_line
                elif len(rng) >= 4:
                    start_line, start_col, end_line, end_col = rng[0], rng[1], rng[2], rng[3]
                else:
                    continue

                is_def = bool(occ.symbol_roles & 0x1)  # SymbolRole.Definition = 1

                occurrences.append(
                    SCIPOccurrence(
                        symbol=occ.symbol,
                        file_path=file_path,
                        line=start_line,
                        start_col=start_col,
                        end_col=end_col,
                        is_definition=is_def,
                    )
                )

                # If there is a definition for a symbol that we saw referenced
                # elsewhere, record a REFERENCES relationship edge.
                if not is_def and occ.symbol:
                    # We will connect this at the ingestion layer
                    pass

        # Cleanup the generated file
        try:
            index_path.unlink()
        except OSError:
            pass

        logger.info(
            "SCIP parse: %d symbols, %d occurrences, %d relationships",
            len(symbols),
            len(occurrences),
            len(relationships),
        )
        return symbols, occurrences, relationships

    # ------ SCIP symbol helpers ---------------------------------------------

    @staticmethod
    def _determine_kind(scip_id: str) -> str:
        """Heuristic to determine the kind from a SCIP symbol ID.

        SCIP symbol format examples:
          scip-python python <pkg> <version> `module`/ClassName#method_name().
        """
        if not scip_id:
            return "UNKNOWN"
        # Trailing characters give hints
        if scip_id.endswith("()."):
            return "FUNCTION"
        if scip_id.endswith("#"):
            return "CLASS"
        if scip_id.endswith("."):
            # Could be module or variable
            # If it contains a '#', the part after '#' is a member
            if "#" in scip_id:
                return "METHOD"
            return "MODULE"
        if scip_id.endswith("("):
            return "FUNCTION"
        return "VARIABLE"

    @staticmethod
    def _extract_display_name(scip_id: str) -> str:
        """Extract a human-readable name from a SCIP symbol identifier."""
        if not scip_id:
            return "<unknown>"
        # Strip trailing delimiters
        cleaned = scip_id.rstrip(".#()/")
        # Take last segment (after last `/` or backtick boundary)
        if "`" in cleaned:
            parts = cleaned.split("`")
            # Find the last non-empty
            for part in reversed(parts):
                if part:
                    cleaned = part
                    break
        if "/" in cleaned:
            cleaned = cleaned.rsplit("/", 1)[-1]
        return cleaned

    @staticmethod
    def _relationship_kind(rel) -> str | None:  # type: ignore[type-arg]
        """Map SCIP Relationship flags to a human-readable kind."""
        # Relationship has: is_implementation, is_type_definition, is_reference, is_definition
        if getattr(rel, "is_implementation", False):
            return "IMPLEMENTS"
        if getattr(rel, "is_type_definition", False):
            return "TYPE_DEFINES"
        if getattr(rel, "is_reference", False):
            return "REFERENCES"
        if getattr(rel, "is_definition", False):
            return "DEFINES"
        return None

    # ------ fallback parser (no protobuf) ------------------------------------

    def _parse_index_fallback(self, index_path: Path) -> Tuple[List[SCIPSymbolInfo], List[SCIPOccurrence], List[SCIPRelationship]]:
        """Minimal fallback when protobuf is unavailable – returns empty results."""
        logger.warning(
            "Protobuf-based parsing unavailable; SCIP cross-file edges will be absent. "
            "Install protobuf>=4.21.0 and ensure scip_pb2.py is available."
        )
        return [], [], []
