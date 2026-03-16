"""Synthetic fixture graph for TypeScript ontology rule testing.

Mirrors the Python synthetic fixture (conftest.py) but uses TypeScript
file paths (.ts, .tsx) and TypeScript-specific constructs:
  - interface → CLASS (design decision D1)
  - enum → CLASS (design decision D1)
  - arrow function → FUNCTION
  - index.ts barrel files

Validates that the ontology pipeline (classification + deny/threshold/
role rules) works identically for TypeScript codebases.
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

FIXTURE_CONFIG_TS = Path(__file__).parent / "synthetic_codebase_ts" / "ontology.yaml"


# ── Analysis result container ──────────────────────────────────────────────


@dataclasses.dataclass
class SyntheticAnalysisTS:
    """Cached pipeline result for the TypeScript synthetic graph."""

    nodes: List[Node]
    edges: List[Edge]
    classified: List[ClassifiedNode]
    lookup: Dict[str, ClassifiedNode]
    violations: List[Violation]


# ── Pattern builders ───────────────────────────────────────────────────────
# TS-specific patterns exercising TypeScript constructs mapped into
# the CodeNode kind system.


def _build_ts_d1_interface_to_persistence():
    """TS-D1: Interface→persistence INSTANTIATION.

    React component (in server/routes) instantiates UserStore directly.
    Uses .tsx file extension for the interface layer component.
    """
    nodes = [
        Node("ts_d1_route_handler", "routeHandler", "FUNCTION",
             "synth_ts/src/server/routes.tsx"),
        Node("ts_d1_user_store", "UserStore", "CLASS",
             "synth_ts/src/storage/userStore.ts"),
    ]
    edges = [
        Edge("ts_d1_route_handler", "ts_d1_user_store", "INSTANTIATION"),
    ]
    return nodes, edges


def _build_ts_d2_schema_imports_service():
    """TS-D2: Schema→service IMPORT + CALL.

    TypeScript interface model file imports and calls service function.
    Tests that interface-as-CLASS (kind=CLASS) in schema layer triggers
    deny rule when it has edges to service layer.
    """
    nodes = [
        # Interface mapped to CLASS (per D1)
        Node("ts_d2_order_dto", "OrderDTO", "CLASS",
             "synth_ts/src/models/orderDto.ts"),
        Node("ts_d2_format_order", "formatOrder", "FUNCTION",
             "synth_ts/src/services/orderService.ts"),
    ]
    edges = [
        Edge("ts_d2_order_dto", "ts_d2_format_order", "IMPORT"),
        Edge("ts_d2_order_dto", "ts_d2_format_order", "CALL"),
    ]
    return nodes, edges


def _build_ts_d3_observability_warning():
    """TS-D3: Observability→service warning.

    Telemetry module calls service — warning severity.
    """
    nodes = [
        Node("ts_d3_metrics", "metrics", "MODULE",
             "synth_ts/src/telemetry/metrics.ts"),
        Node("ts_d3_analytics_service", "AnalyticsService", "CLASS",
             "synth_ts/src/services/analyticsService.ts"),
    ]
    edges = [
        Edge("ts_d3_metrics", "ts_d3_analytics_service", "CALL"),
    ]
    return nodes, edges


# ── TS-specific construct tests ──────────────────────────────────────────


def _build_ts_interface_as_class():
    """TS interface mapped to CLASS gets correct role.

    'UserService' interface → kind=CLASS → should get core_domain role.
    This is the TS-specific equivalent of R1.
    """
    nodes = [
        # This represents a TypeScript `interface UserService { ... }`
        # which the TS parser maps to kind=CLASS
        Node("ts_r1_user_service", "UserService", "CLASS",
             "synth_ts/src/services/userService.ts"),
    ]
    return nodes, []


def _build_ts_enum_as_class():
    """TS enum mapped to CLASS.

    Enum 'Status' → kind=CLASS. Should NOT get a role (no role rule
    matches 'Status').
    """
    nodes = [
        Node("ts_r2_status", "Status", "CLASS",
             "synth_ts/src/models/status.ts"),
    ]
    return nodes, []


def _build_ts_arrow_function():
    """Arrow function mapped to FUNCTION.

    Arrow function 'formatServiceName' → kind=FUNCTION.
    Guard 1 (kind: CLASS filter) prevents role assignment despite
    name containing 'service'.
    """
    nodes = [
        Node("ts_r3_format_service_name", "formatServiceName", "FUNCTION",
             "synth_ts/src/services/formatters.ts"),
    ]
    return nodes, []


def _build_ts_test_class_jest():
    """Test CLASS in __tests__/ directory — no role.

    Name contains 'Service' but test layer exclusion (Guard 2) prevents
    role assignment.  Uses __tests__/ convention (TS/Jest pattern).
    """
    nodes = [
        Node("ts_r4_test_service", "TestUserService", "CLASS",
             "synth_ts/__tests__/userService.test.ts"),
    ]
    return nodes, []


def _build_ts_test_class_spec():
    """Test CLASS in file matching .spec.ts — test layer by convention.

    Uses synth_ts/tests/ directory (matches layer_rule).
    """
    nodes = [
        Node("ts_r5_describe_block", "TestAnalytics", "CLASS",
             "synth_ts/tests/analytics.spec.ts"),
    ]
    return nodes, []


# ── Allowed flows (no violations expected) ───────────────────────────────


def _build_ts_allowed_service_to_schema():
    """Service→schema is allowed flow.

    Service CLASS accesses enum attribute (ATTRIBUTE_ACCESS).
    """
    nodes = [
        Node("ts_a1_order_service", "OrderService", "CLASS",
             "synth_ts/src/services/orderService.ts"),
        # Enum mapped to CLASS
        Node("ts_a1_order_status", "OrderStatus", "CLASS",
             "synth_ts/src/models/enums.ts"),
    ]
    edges = [
        Edge("ts_a1_order_service", "ts_a1_order_status", "ATTRIBUTE_ACCESS"),
    ]
    return nodes, edges


def _build_ts_allowed_interface_to_service():
    """Interface→service is allowed flow.

    Route handler calls service — standard request routing.
    """
    nodes = [
        Node("ts_a2_api_route", "apiRoute", "FUNCTION",
             "synth_ts/src/server/apiRoute.ts"),
        Node("ts_a2_user_service", "UserService", "CLASS",
             "synth_ts/src/services/userService.ts"),
    ]
    edges = [
        Edge("ts_a2_api_route", "ts_a2_user_service", "CALL"),
    ]
    return nodes, edges


# ── Threshold patterns ───────────────────────────────────────────────────


def _build_ts_threshold_enum_heavy():
    """TS-T1: Enum-heavy single file — fan-out = 1, not 6.

    Service MODULE has 6 ATTRIBUTE_ACCESS edges to 6 enum CLASS nodes,
    but all target nodes share the same file (enums.ts).
    """
    enum_file = "synth_ts/src/models/enums.ts"
    nodes = [
        Node("ts_t1_svc_mod", "orderService", "MODULE",
             "synth_ts/src/services/orderService.ts"),
    ]
    edges = []
    for i in range(1, 7):
        nid = f"ts_t1_enum{i}"
        nodes.append(Node(nid, f"Enum{i}", "CLASS", enum_file))
        edges.append(Edge("ts_t1_svc_mod", nid, "ATTRIBUTE_ACCESS"))
    return nodes, edges


def _build_ts_threshold_high_fan_out():
    """TS-T2: High fan-out — 4 files, exceeds max=3.

    Service MODULE calls 4 different files across layers.
    """
    nodes = [
        Node("ts_t2_big_mod", "bigModule", "MODULE",
             "synth_ts/src/services/bigModule.ts"),
        Node("ts_t2_target1", "Target1", "CLASS",
             "synth_ts/src/storage/target1.ts"),
        Node("ts_t2_target2", "Target2", "CLASS",
             "synth_ts/src/models/target2.ts"),
        Node("ts_t2_target3", "Target3", "CLASS",
             "synth_ts/src/adapters/target3.ts"),
        Node("ts_t2_target4", "Target4", "CLASS",
             "synth_ts/src/utils/target4.ts"),
    ]
    edges = [
        Edge("ts_t2_big_mod", "ts_t2_target1", "CALL"),
        Edge("ts_t2_big_mod", "ts_t2_target2", "CALL"),
        Edge("ts_t2_big_mod", "ts_t2_target3", "CALL"),
        Edge("ts_t2_big_mod", "ts_t2_target4", "CALL"),
    ]
    return nodes, edges


# ── Role expectation patterns ────────────────────────────────────────────


def _build_ts_orchestrator_persistence():
    """TS-RE1: Orchestrator calling persistence directly.

    TaskOrchestrator CLASS has CALL to persistence CLASS.
    max_direct_persistence_edges=0 should fire.
    """
    nodes = [
        Node("ts_re1_task_orchestrator", "TaskOrchestrator", "CLASS",
             "synth_ts/src/services/taskOrchestrator.ts"),
        Node("ts_re1_data_store", "DataStore", "CLASS",
             "synth_ts/src/storage/dataStore.ts"),
    ]
    edges = [
        Edge("ts_re1_task_orchestrator", "ts_re1_data_store", "CALL"),
    ]
    return nodes, edges


def _build_ts_utility_high_out_degree():
    """TS-RE2: Utility with high outbound coupling.

    CacheUtil CLASS has 4 outbound edges, max_out_degree=3.
    """
    nodes = [
        Node("ts_re2_cache_util", "CacheUtil", "CLASS",
             "synth_ts/src/utils/cacheUtil.ts"),
        Node("ts_re2_target1", "Target1", "CLASS",
             "synth_ts/src/services/re2_t1.ts"),
        Node("ts_re2_target2", "Target2", "CLASS",
             "synth_ts/src/services/re2_t2.ts"),
        Node("ts_re2_target3", "Target3", "CLASS",
             "synth_ts/src/services/re2_t3.ts"),
        Node("ts_re2_target4", "Target4", "CLASS",
             "synth_ts/src/services/re2_t4.ts"),
    ]
    edges = [
        Edge("ts_re2_cache_util", "ts_re2_target1", "CALL"),
        Edge("ts_re2_cache_util", "ts_re2_target2", "CALL"),
        Edge("ts_re2_cache_util", "ts_re2_target3", "CALL"),
        Edge("ts_re2_cache_util", "ts_re2_target4", "CALL"),
    ]
    return nodes, edges


# ── Barrel re-export (index.ts) ──────────────────────────────────────────


def _build_ts_barrel_reexport():
    """TS-B1: Barrel re-export through index.ts — no violation.

    Edge from interface to service, imported via services/index.ts.
    import_visible_file overrides target to service layer (same layer
    as definition), so no deny rule fires.
    """
    nodes = [
        Node("ts_b1_consumer", "consumerRoute", "MODULE",
             "synth_ts/src/server/apiRoute.ts"),
        Node("ts_b1_user_service", "UserService", "CLASS",
             "synth_ts/src/services/userService.ts"),
    ]
    edges = [
        Edge("ts_b1_consumer", "ts_b1_user_service", "CALL",
             import_visible_file="synth_ts/src/services/index.ts"),
    ]
    return nodes, edges


# ── Same-file pattern ────────────────────────────────────────────────────


def _build_ts_same_file():
    """TS-S1: Same-file edge (cohesion, not coupling).

    CLASS and METHOD in the same .ts file — should not produce
    cross-layer fan-out.
    """
    shared_file = "synth_ts/src/services/userService.ts"
    nodes = [
        Node("ts_s1_user_service_cls", "UserService", "CLASS", shared_file),
        Node("ts_s1_get_user", "getUser", "METHOD", shared_file),
    ]
    edges = [
        Edge("ts_s1_user_service_cls", "ts_s1_get_user", "CALL"),
    ]
    return nodes, edges


# ── Zero-cell guard patterns ─────────────────────────────────────────────


def _build_ts_persistence_clean():
    """Persistence→service must be zero.

    Edge goes in allowed direction only (service→persistence).
    """
    nodes = [
        Node("ts_zc_user_store", "UserStore", "CLASS",
             "synth_ts/src/storage/userStore.ts"),
        Node("ts_zc_user_service", "UserService", "CLASS",
             "synth_ts/src/services/userService.ts"),
    ]
    edges = [
        Edge("ts_zc_user_service", "ts_zc_user_store", "CALL"),
    ]
    return nodes, edges


# ── Aggregation ────────────────────────────────────────────────────────────

_ALL_TS_BUILDERS = [
    # Deny rules
    _build_ts_d1_interface_to_persistence,
    _build_ts_d2_schema_imports_service,
    _build_ts_d3_observability_warning,
    # TS-specific constructs
    _build_ts_interface_as_class,
    _build_ts_enum_as_class,
    _build_ts_arrow_function,
    _build_ts_test_class_jest,
    _build_ts_test_class_spec,
    # Allowed flows
    _build_ts_allowed_service_to_schema,
    _build_ts_allowed_interface_to_service,
    # Thresholds
    _build_ts_threshold_enum_heavy,
    _build_ts_threshold_high_fan_out,
    # Role expectations
    _build_ts_orchestrator_persistence,
    _build_ts_utility_high_out_degree,
    # Barrel re-export
    _build_ts_barrel_reexport,
    # Same-file
    _build_ts_same_file,
    # Zero-cell guards
    _build_ts_persistence_clean,
]


def _build_all_ts() -> Tuple[List[Node], List[Edge]]:
    """Aggregate all TS pattern builders into a single graph."""
    all_nodes: List[Node] = []
    all_edges: List[Edge] = []
    for builder in _ALL_TS_BUILDERS:
        nodes, edges = builder()
        all_nodes.extend(nodes)
        all_edges.extend(edges)
    return all_nodes, all_edges


# ── Fixture ────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def ts_analysis():
    """Run classify + evaluate on the TypeScript synthetic graph.

    Cached at module scope — built once, shared across all tests.
    """
    config = load_config(FIXTURE_CONFIG_TS)
    nodes, edges = _build_all_ts()
    classified = classify_nodes(nodes, config)
    lookup = build_node_lookup(classified)
    violations = evaluate(edges, lookup, config)
    return SyntheticAnalysisTS(
        nodes=nodes,
        edges=edges,
        classified=classified,
        lookup=lookup,
        violations=violations,
    )
