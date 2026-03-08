"""Node classification engine.

Takes raw nodes and an OntologyConfig, returns ClassifiedNodes.
All classification logic is driven by YAML rules — nothing hardcoded.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from ontology.schema import ClassifiedNode, Node, OntologyConfig


def classify_nodes(
    nodes: List[Node],
    config: OntologyConfig,
) -> List[ClassifiedNode]:
    """Classify every node by layer (from file_path) and role (from name/kind).

    Nodes whose file_path matches an ``exclude_patterns`` entry are dropped.
    Returns a list of ``ClassifiedNode`` preserving input order (minus excluded).
    """
    results: List[ClassifiedNode] = []
    for node in nodes:
        if _is_excluded(node.file_path, config):
            continue
        layer, layer_rule = _match_layer(node.file_path, config)
        # Guard 2: test layer nodes describe what they test, not what
        # they are.  Skip role classification entirely for test nodes.
        if layer == "test":
            role, role_rule = None, ""
        else:
            role, role_rule = _match_role(node.name, node.kind, config)
        results.append(
            ClassifiedNode(
                node_id=node.node_id,
                name=node.name,
                kind=node.kind,
                file_path=node.file_path,
                layer=layer,
                role=role,
                layer_rule=layer_rule,
                role_rule=role_rule,
            )
        )
    return results


def classify_file_layer(file_path: str, config: OntologyConfig) -> str:
    """Classify a file path to its ontology layer."""
    layer, _ = _match_layer(file_path, config)
    return layer


def build_node_lookup(classified: List[ClassifiedNode]) -> Dict[str, ClassifiedNode]:
    """Index classified nodes by node_id for O(1) edge lookups."""
    return {n.node_id: n for n in classified}


# ── Internal helpers ────────────────────────────────────────────────────────

def _is_excluded(file_path: str, config: OntologyConfig) -> bool:
    """Return True if the file_path matches any exclude pattern (prefix match)."""
    for pattern in config.exclude_patterns:
        if file_path.startswith(pattern):
            return True
    return False


def _match_layer(
    file_path: str,
    config: OntologyConfig,
) -> tuple[str, str]:
    """Return (layer, matched_pattern) using first-match-wins on path prefix.

    Nodes with no file_path (external stubs) are classified as "external".
    If nothing matches, returns "unclassified".
    """
    if not file_path:
        return "external", "(no file_path)"

    for rule in config.layer_rules:
        if file_path.startswith(rule.pattern):
            return rule.layer, rule.pattern

    return "unclassified", "(no match)"


def _match_role(
    name: str,
    kind: str,
    config: OntologyConfig,
) -> tuple[Optional[str], str]:
    """Return (role, matched_heuristic) using first-match-wins on name substring.

    Returns (None, "") if no heuristic matches.
    """
    name_lower = name.lower()
    for rule in config.role_rules:
        if rule.kind and rule.kind != kind:
            continue
        if rule.name_contains.lower() in name_lower:
            detail = f"name_contains={rule.name_contains}"
            if rule.kind:
                detail += f", kind={rule.kind}"
            return rule.role, detail

    return None, ""
