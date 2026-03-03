"""Data classes for the ontology layer.

All structural types live here: classified nodes, edges, violations,
and the ontology configuration model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


# ── Graph primitives ────────────────────────────────────────────────────────

@dataclass
class Node:
    """A raw graph node loaded from nodes.csv."""
    node_id: str
    name: str
    kind: str        # MODULE, CLASS, FUNCTION, METHOD
    file_path: str   # relative to repo root; empty for external stubs


@dataclass
class Edge:
    """A raw graph edge loaded from edges.csv."""
    source_node_id: str
    target_node_id: str
    edge_type: str   # CONTAINS, IMPORTS, REFERENCES, IMPLEMENTS, INHERITS


# Dependency edge types considered during rule evaluation.
# CONTAINS is structural (AST hierarchy) and excluded.
#
# Architectural significance for boundary analysis:
#   REFERENCES  — legacy generic coupling (pre-enrichment pipeline).
#   CALL        — hard runtime: function/method invocation.
#   INSTANTIATION — hard runtime: constructor call (class instantiation).
#   TYPE_REFERENCE — soft: removable with TYPE_CHECKING guard.
#   PARAMETER_TYPE — contract surface: changing breaks callers.
#   RETURN_TYPE — contract surface: changing breaks callers.
#   INHERITANCE — structural: class contract binding.
#   IMPLEMENTATION — structural: interface contract.
#   ATTRIBUTE_ACCESS — semantic: depends on value/constant.
#   ARGUMENT    — passed as argument.
#   ASSIGNMENT  — assigned to variable.
#   IMPORT      — hard runtime: module dependency.
#   REFERENCE   — unclassified coupling (enrichment fallback).
#   IMPLEMENTS  — class/method inheritance coupling across hierarchies.
#   INHERITS    — class→base-class relationships.
#   IMPORTS     — module→external-module; targets are external stubs with no
#                 layer classification, so these never trigger deny-rule
#                 violations.  Retained for dependency auditing.
DEPENDENCY_EDGE_TYPES = frozenset({
    # Original types
    "IMPORTS", "REFERENCES", "IMPLEMENTS", "INHERITS",
    # Enriched types (replace REFERENCES when enrichment is active)
    "CALL", "INSTANTIATION", "TYPE_REFERENCE", "PARAMETER_TYPE",
    "RETURN_TYPE", "INHERITANCE", "IMPLEMENTATION", "IMPORT",
    "ARGUMENT", "ASSIGNMENT", "ATTRIBUTE_ACCESS", "REFERENCE",
})

# Architectural severity per edge type
EDGE_SEVERITY = {
    "INSTANTIATION": 3,      # Hard runtime: constructor call
    "CALL": 3,               # Hard runtime: function invocation
    "IMPORT": 3,             # Hard runtime: module dependency
    "INHERITANCE": 3,        # Structural: class contract binding
    "IMPLEMENTATION": 3,     # Structural: interface contract
    "PARAMETER_TYPE": 2,     # Contract surface: changing breaks callers
    "RETURN_TYPE": 2,        # Contract surface: changing breaks callers
    "ATTRIBUTE_ACCESS": 2,   # Semantic: depends on value/constant
    "ARGUMENT": 2,           # Passed as argument
    "ASSIGNMENT": 2,         # Assigned to variable
    "TYPE_REFERENCE": 1,     # Soft: removable with TYPE_CHECKING guard
    "REFERENCE": 2,          # Unclassified coupling
    "REFERENCES": 2,         # Legacy generic (pre-enrichment)
    "IMPORTS": 2,            # Legacy import edge type
    "IMPLEMENTS": 3,         # Legacy implements
    "INHERITS": 3,           # Legacy inherits
}


# ── Classification results ──────────────────────────────────────────────────

@dataclass
class ClassifiedNode:
    """A node enriched with its ontology classification."""
    node_id: str
    name: str
    kind: str
    file_path: str
    layer: str              # e.g. "service", "interface", …
    role: Optional[str]     # e.g. "orchestrator", "utility", … or None
    layer_rule: str = ""    # which pattern matched (traceability)
    role_rule: str = ""     # which heuristic matched


# ── Configuration model ─────────────────────────────────────────────────────

@dataclass
class LayerRule:
    """A single path-prefix → layer mapping from the YAML config."""
    pattern: str
    layer: str


@dataclass
class RoleRule:
    """A single name/kind heuristic → role mapping from the YAML config."""
    name_contains: str
    role: str
    kind: Optional[str] = None   # if set, only match this kind


@dataclass
class DenyRule:
    """An edge between two layers that should not exist."""
    from_layer: str
    to_layer: str
    severity: str   # "error" or "warning"
    message: str


@dataclass
class ThresholdRule:
    """Coupling limit per module or per role."""
    name: str
    severity: str
    message: str
    per: Optional[str] = None       # "module" — count cross-layer edges per module
    max: Optional[int] = None       # max cross-layer edges
    role: Optional[str] = None      # limit applies to nodes with this role
    max_degree: Optional[int] = None  # max total dependency degree


@dataclass
class RoleExpectationRule:
    """Context-aware rule for a specific role."""
    role: str
    message: str
    high_betweenness: Optional[str] = None   # "expected"
    high_degree: Optional[str] = None        # "expected"
    high_in_degree: Optional[str] = None     # "expected"
    max_direct_persistence_edges: Optional[int] = None
    max_out_degree: Optional[int] = None
    bypass_detection: Optional[bool] = None


@dataclass
class OntologyConfig:
    """Parsed contents of a .ontology.yaml file."""
    project: str
    description: str
    layer_rules: List[LayerRule]
    role_rules: List[RoleRule]
    deny_rules: List[DenyRule] = field(default_factory=list)
    threshold_rules: List[ThresholdRule] = field(default_factory=list)
    role_expectation_rules: List[RoleExpectationRule] = field(default_factory=list)
    exclude_patterns: List[str] = field(default_factory=list)


# ── Violations ──────────────────────────────────────────────────────────────

@dataclass
class Violation:
    """A single rule violation."""
    rule_type: str          # "deny", "threshold", "role_expectation"
    severity: str           # "error" or "warning"
    message: str            # human-readable explanation
    source_node_id: Optional[str] = None
    target_node_id: Optional[str] = None
    source_name: Optional[str] = None
    target_name: Optional[str] = None
    source_layer: Optional[str] = None
    target_layer: Optional[str] = None
    edge_type: Optional[str] = None
    rule_detail: str = ""   # which specific rule fired
