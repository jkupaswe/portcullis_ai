"""Synthetic fixture graph for ontology rule testing.

Each _build_XX_*() function constructs the nodes and edges for one
named pattern.  Pattern names (D1, D2, A1, T1, R1, etc.) match the
test docstrings and the ontology validation phases they codify.

The graph is constructed in-memory — no files parsed, no SCIP, no
Docker.  This tests rule logic in isolation from the parsing pipeline.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from ontology.classifier import classify_nodes, build_node_lookup
from ontology.loader import load_config
from ontology.rules import evaluate
from ontology.schema import ClassifiedNode, Edge, Node, Violation

FIXTURE_CONFIG = Path(__file__).parent / "synthetic_codebase" / "ontology.yaml"


# ── Analysis result container ──────────────────────────────────────────────


@dataclasses.dataclass
class SyntheticAnalysis:
    """Cached pipeline result for the synthetic graph."""

    nodes: List[Node]
    edges: List[Edge]
    classified: List[ClassifiedNode]
    lookup: Dict[str, ClassifiedNode]
    violations: List[Violation]


# ── Pattern builders ───────────────────────────────────────────────────────
# Each returns (List[Node], List[Edge]).
# Organized by pattern ID so test → builder traceability is direct.


def _build_d1_composition_root():
    """D1: Interface→persistence INSTANTIATION (composition root pattern).

    wire_services() in interface layer constructs UserStore and OrderStore
    directly — bypassing the service layer.
    Ref: Ontology validation Phase 3.1, violation #3-#7
    """
    nodes = [
        Node("d1_wire_services", "wire_services", "FUNCTION",
             "synth/src/server/composition_root.py"),
        Node("d1_user_store", "UserStore", "CLASS",
             "synth/src/storage/user_store.py"),
        Node("d1_order_store", "OrderStore", "CLASS",
             "synth/src/storage/order_store.py"),
    ]
    edges = [
        Edge("d1_wire_services", "d1_user_store", "INSTANTIATION"),
        Edge("d1_wire_services", "d1_order_store", "INSTANTIATION"),
    ]
    return nodes, edges


def _build_d2_law_of_demeter():
    """D2: Interface→persistence CALL (Law of Demeter violation).

    ToolHandler in interface reaches through service.store to call
    get_all() on persistence directly.
    Ref: Ontology validation Phase 3.4, violation #8
    """
    nodes = [
        Node("d2_tool_handler", "ToolHandler", "CLASS",
             "synth/src/server/tool_handler.py"),
        Node("d2_get_all", "get_all", "METHOD",
             "synth/src/storage/user_store.py"),
    ]
    edges = [
        Edge("d2_tool_handler", "d2_get_all", "CALL"),
    ]
    return nodes, edges


def _build_d3_schema_imports_service():
    """D3: Schema→service IMPORT + CALL.

    order_model.py in schema layer imports and calls format_order_name
    from service layer.
    Ref: Ontology validation Phase 3.2, violations #1-#2
    """
    nodes = [
        Node("d3_get_display_name", "get_display_name", "FUNCTION",
             "synth/src/models/order_model.py"),
        Node("d3_format_order_name", "format_order_name", "FUNCTION",
             "synth/src/services/order_service.py"),
    ]
    edges = [
        Edge("d3_get_display_name", "d3_format_order_name", "IMPORT"),
        Edge("d3_get_display_name", "d3_format_order_name", "CALL"),
    ]
    return nodes, edges


def _build_d8_observability_to_service():
    """D8: Observability→service CALL (warning severity).

    Telemetry collector calls into a service — telemetry should not
    drive business logic.
    Ref: Ontology validation Phase 3, deny rule #7
    """
    nodes = [
        Node("d8_collector", "collector", "MODULE",
             "synth/src/telemetry/collector.py"),
        Node("d8_some_service", "SomeService", "CLASS",
             "synth/src/services/some_service.py"),
    ]
    edges = [
        Edge("d8_collector", "d8_some_service", "CALL"),
    ]
    return nodes, edges


# ── Zero-cell patterns (forbidden directions with no edges) ────────────────


def _build_d4_persistence_clean():
    """D4: Persistence→service must be zero.

    UserStore in persistence has no outbound edges to service.
    The edge goes in the allowed direction (service→persistence).
    Ref: Ontology validation Phase 6.2
    """
    nodes = [
        Node("d4_user_store", "UserStore", "CLASS",
             "synth/src/storage/user_store.py"),
        Node("d4_user_service", "UserService", "CLASS",
             "synth/src/services/user_service.py"),
    ]
    edges = [
        # Allowed direction: service → persistence
        Edge("d4_user_service", "d4_user_store", "CALL"),
    ]
    return nodes, edges


def _build_d5_persistence_no_interface():
    """D5: Persistence→interface must be zero.

    OrderStore has no imports from server/.
    Ref: Ontology validation Phase 6.2
    """
    nodes = [
        Node("d5_order_store", "OrderStore", "CLASS",
             "synth/src/storage/order_store.py"),
    ]
    edges = []
    return nodes, edges


def _build_d6_integration_clean():
    """D6: Integration→interface must be zero.

    PaymentGateway has no imports from server/.
    Ref: Ontology validation Phase 6.2
    """
    nodes = [
        Node("d6_payment_gateway", "PaymentGateway", "CLASS",
             "synth/src/adapters/payment_gateway.py"),
    ]
    edges = []
    return nodes, edges


def _build_d7_schema_no_persistence():
    """D7: Schema→persistence must be zero.

    UserModel has no imports from storage/.
    Ref: Ontology validation Phase 6.2
    """
    nodes = [
        Node("d7_user_model", "UserModel", "CLASS",
             "synth/src/models/user_model.py"),
    ]
    edges = []
    return nodes, edges


# ── Allowed-flow patterns (should NOT produce violations) ──────────────────


def _build_a1_service_to_persistence():
    """A1: Service→persistence is normal flow.

    Covered by D4 (same nodes/edge, allowed direction).
    This builder adds nothing — D4's edge tests A1.
    """
    return [], []


def _build_a2_service_to_schema():
    """A2: Service→schema is normal flow.

    OrderService accesses OrderStatus enum — standard schema coupling.
    Ref: Ontology validation Phase 4.1
    """
    nodes = [
        Node("a2_order_service", "OrderService", "CLASS",
             "synth/src/services/order_service.py"),
        Node("a2_order_status", "OrderStatus", "CLASS",
             "synth/src/models/enums.py"),
    ]
    edges = [
        Edge("a2_order_service", "a2_order_status", "ATTRIBUTE_ACCESS"),
    ]
    return nodes, edges


def _build_a3_interface_to_service():
    """A3: Interface→service is normal flow.

    APIHandler calls UserService — standard request routing.
    Ref: Ontology validation Phase 4.1
    """
    nodes = [
        Node("a3_api_handler", "APIHandler", "CLASS",
             "synth/src/server/api_handler.py"),
        Node("a3_user_service", "UserService", "CLASS",
             "synth/src/services/user_service.py"),
    ]
    edges = [
        Edge("a3_api_handler", "a3_user_service", "CALL"),
    ]
    return nodes, edges


def _build_a4_interface_to_observability():
    """A4: Interface→observability is normal flow.

    APIHandler calls track_event — standard telemetry integration.
    Ref: Ontology validation Phase 4.1
    """
    nodes = [
        Node("a4_api_handler", "APIHandler", "CLASS",
             "synth/src/server/api_handler.py"),
        Node("a4_track_event", "track_event", "FUNCTION",
             "synth/src/telemetry/collector.py"),
    ]
    edges = [
        Edge("a4_api_handler", "a4_track_event", "CALL"),
    ]
    return nodes, edges


# ── Threshold patterns ─────────────────────────────────────────────────────


def _build_t1_enum_heavy_single_file():
    """T1: Enum-heavy file — high raw edge count, low fan-out.

    order_service MODULE has 6 ATTRIBUTE_ACCESS edges to 6 different
    enum CLASS nodes, but ALL target nodes share the same file_path
    (synth/src/models/enums.py).  Unique-file fan-out = 1, not 6.
    Should NOT fire threshold (max=3).

    Critical: every target must have identical file_path.
    Ref: Ontology validation Phase 4.3 (breaking_change_detector)
    """
    enum_file = "synth/src/models/enums.py"
    nodes = [
        Node("t1_order_svc_mod", "order_service", "MODULE",
             "synth/src/services/order_service.py"),
    ]
    edges = []
    for i in range(1, 7):
        nid = f"t1_enum{i}"
        nodes.append(Node(nid, f"Enum{i}", "CLASS", enum_file))
        edges.append(Edge("t1_order_svc_mod", nid, "ATTRIBUTE_ACCESS"))
    return nodes, edges


def _build_t2_high_fan_out():
    """T2: High cross-layer fan-out — should fire threshold.

    service MODULE with 4 CALL edges to 4 different files in different
    layers.  Fan-out = 4, exceeds max=3.
    Ref: Ontology validation Phase 4.3
    """
    nodes = [
        Node("t2_big_mod", "big_module", "MODULE",
             "synth/src/services/big_module.py"),
        Node("t2_target1", "Target1", "CLASS",
             "synth/src/storage/target1.py"),
        Node("t2_target2", "Target2", "CLASS",
             "synth/src/models/target2.py"),
        Node("t2_target3", "Target3", "CLASS",
             "synth/src/adapters/target3.py"),
        Node("t2_target4", "Target4", "CLASS",
             "synth/src/utils/target4.py"),
    ]
    edges = [
        Edge("t2_big_mod", "t2_target1", "CALL"),
        Edge("t2_big_mod", "t2_target2", "CALL"),
        Edge("t2_big_mod", "t2_target3", "CALL"),
        Edge("t2_big_mod", "t2_target4", "CALL"),
    ]
    return nodes, edges


def _build_t3_import_edges_excluded():
    """T3: IMPORTS edges excluded from fan-out counting.

    service MODULE with 4 IMPORTS edges to 4 different files.
    exclude_edge_types includes IMPORTS, so fan-out = 0.
    Should NOT fire threshold.
    Ref: Ontology validation Phase 4.3
    """
    nodes = [
        Node("t3_svc_mod", "import_heavy", "MODULE",
             "synth/src/services/import_heavy.py"),
        Node("t3_ext1", "ext1", "MODULE",
             "synth/src/models/ext1.py"),
        Node("t3_ext2", "ext2", "MODULE",
             "synth/src/storage/ext2.py"),
        Node("t3_ext3", "ext3", "MODULE",
             "synth/src/adapters/ext3.py"),
        Node("t3_ext4", "ext4", "MODULE",
             "synth/src/utils/ext4.py"),
    ]
    edges = [
        Edge("t3_svc_mod", "t3_ext1", "IMPORTS"),
        Edge("t3_svc_mod", "t3_ext2", "IMPORTS"),
        Edge("t3_svc_mod", "t3_ext3", "IMPORTS"),
        Edge("t3_svc_mod", "t3_ext4", "IMPORTS"),
    ]
    return nodes, edges


# ── Role classification patterns ───────────────────────────────────────────


def _build_r1_service_class():
    """R1: CLASS named 'UserService' should get core_domain role.

    Ref: Ontology validation Phase 5.2
    """
    nodes = [
        Node("r1_user_service", "UserService", "CLASS",
             "synth/src/services/user_service.py"),
    ]
    return nodes, []


def _build_r2_extractor_class():
    """R2: CLASS named 'DataExtractor' should get transformer role.

    Ref: Ontology validation Phase 5.3
    """
    nodes = [
        Node("r2_data_extractor", "DataExtractor", "CLASS",
             "synth/src/services/data_extractor.py"),
    ]
    return nodes, []


def _build_r3_test_class_named_service():
    """R3: Test CLASS named 'TestUserService' should NOT get role.

    Guard 2 (test layer exclusion) prevents role assignment.
    Name contains 'Service' which would match core_domain if not
    in test layer.
    Ref: Ontology validation Phase 5
    """
    nodes = [
        Node("r3_test_user_service", "TestUserService", "CLASS",
             "synth/tests/test_user_service.py"),
    ]
    return nodes, []


def _build_r4_module_node():
    """R4: MODULE node named 'user_service' should NOT get role.

    Guard 1 (kind: CLASS filter) prevents role assignment.
    Name contains 'service' but kind is MODULE.
    Ref: Ontology validation Phase 5
    """
    nodes = [
        Node("r4_user_service_mod", "user_service", "MODULE",
             "synth/src/services/user_service.py"),
    ]
    return nodes, []


def _build_r5_function_node():
    """R5: FUNCTION node should NOT get role.

    Guard 1 (kind: CLASS filter) prevents role assignment.
    Name contains 'service' but kind is FUNCTION.
    Ref: Ontology validation Phase 5
    """
    nodes = [
        Node("r5_format_service_name", "format_service_name", "FUNCTION",
             "synth/src/services/user_service.py"),
    ]
    return nodes, []


# ── Role expectation patterns ──────────────────────────────────────────────


def _build_re1_orchestrator_persistence():
    """RE1: Orchestrator calling persistence directly.

    TaskOrchestrator (name contains 'orchestrat' → orchestrator role)
    has a CALL edge to a persistence CLASS.
    max_direct_persistence_edges=0 should fire.

    Two-step dependency: classifier must assign role first, then
    evaluate checks the expectation.
    Ref: Ontology validation Phase 5.1
    """
    nodes = [
        Node("re1_task_orchestrator", "TaskOrchestrator", "CLASS",
             "synth/src/services/task_orchestrator.py"),
        Node("re1_data_store", "DataStore", "CLASS",
             "synth/src/storage/data_store.py"),
    ]
    edges = [
        Edge("re1_task_orchestrator", "re1_data_store", "CALL"),
    ]
    return nodes, edges


def _build_re2_utility_high_out_degree():
    """RE2: Utility with high outbound coupling.

    CacheUtil (name contains 'util' → utility role) in infrastructure
    has 4 outbound edges.  max_out_degree=3 should fire.

    Two-step dependency: classifier must assign role first.
    Ref: Ontology validation Phase 5
    """
    nodes = [
        Node("re2_cache_util", "CacheUtil", "CLASS",
             "synth/src/utils/cache_util.py"),
        Node("re2_target1", "Target1", "CLASS",
             "synth/src/services/re2_t1.py"),
        Node("re2_target2", "Target2", "CLASS",
             "synth/src/services/re2_t2.py"),
        Node("re2_target3", "Target3", "CLASS",
             "synth/src/services/re2_t3.py"),
        Node("re2_target4", "Target4", "CLASS",
             "synth/src/services/re2_t4.py"),
    ]
    edges = [
        Edge("re2_cache_util", "re2_target1", "CALL"),
        Edge("re2_cache_util", "re2_target2", "CALL"),
        Edge("re2_cache_util", "re2_target3", "CALL"),
        Edge("re2_cache_util", "re2_target4", "CALL"),
    ]
    return nodes, edges


# ── Same-file vs cross-file ────────────────────────────────────────────────


def _build_s1_same_file_calls():
    """S1: Same-file method calls (cohesion, not coupling).

    Two nodes in the same file — same-file edge should not count
    as cross-layer fan-out.
    Ref: Ontology validation Phase 6.1
    """
    shared_file = "synth/src/services/user_service.py"
    nodes = [
        Node("s1_user_service_cls", "UserService", "CLASS", shared_file),
        Node("s1_get_user", "get_user", "METHOD", shared_file),
    ]
    edges = [
        Edge("s1_user_service_cls", "s1_get_user", "CALL"),
    ]
    return nodes, edges


# ── Barrel re-export ───────────────────────────────────────────────────────


def _build_b1_same_layer_barrel():
    """B1: Same-layer barrel re-export — no violation.

    Edge from one service node to another, imported via
    services/__init__.py (same service layer).
    import_visible_file overrides the target layer check in deny
    evaluation, but since both are service layer, no rule fires.
    Ref: Ontology validation Phase 3.3
    """
    nodes = [
        Node("b1_consumer", "consumer_mod", "MODULE",
             "synth/src/server/api_handler.py"),
        Node("b1_user_service", "UserService", "CLASS",
             "synth/src/services/user_service.py"),
    ]
    edges = [
        # Target defined in service layer, imported via service barrel
        Edge("b1_consumer", "b1_user_service", "CALL",
             import_visible_file="synth/src/services/__init__.py"),
    ]
    return nodes, edges


# ── Aggregation ────────────────────────────────────────────────────────────

_ALL_BUILDERS = [
    _build_d1_composition_root,
    _build_d2_law_of_demeter,
    _build_d3_schema_imports_service,
    _build_d8_observability_to_service,
    _build_d4_persistence_clean,
    _build_d5_persistence_no_interface,
    _build_d6_integration_clean,
    _build_d7_schema_no_persistence,
    _build_a1_service_to_persistence,
    _build_a2_service_to_schema,
    _build_a3_interface_to_service,
    _build_a4_interface_to_observability,
    _build_t1_enum_heavy_single_file,
    _build_t2_high_fan_out,
    _build_t3_import_edges_excluded,
    _build_r1_service_class,
    _build_r2_extractor_class,
    _build_r3_test_class_named_service,
    _build_r4_module_node,
    _build_r5_function_node,
    _build_re1_orchestrator_persistence,
    _build_re2_utility_high_out_degree,
    _build_s1_same_file_calls,
    _build_b1_same_layer_barrel,
]


def _build_all() -> Tuple[List[Node], List[Edge]]:
    """Aggregate all pattern builders into a single graph."""
    all_nodes: List[Node] = []
    all_edges: List[Edge] = []
    for builder in _ALL_BUILDERS:
        nodes, edges = builder()
        all_nodes.extend(nodes)
        all_edges.extend(edges)
    return all_nodes, all_edges


# ── Fixture ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def analysis():
    """Run classify + evaluate on the synthetic graph.

    Cached at module scope — built once, shared across all tests.
    """
    config = load_config(FIXTURE_CONFIG)
    nodes, edges = _build_all()
    classified = classify_nodes(nodes, config)
    lookup = build_node_lookup(classified)
    violations = evaluate(edges, lookup, config)
    return SyntheticAnalysis(
        nodes=nodes,
        edges=edges,
        classified=classified,
        lookup=lookup,
        violations=violations,
    )
