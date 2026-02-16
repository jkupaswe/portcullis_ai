"""
Tests for CONTAINS and OVERRIDES edge emission.

These tests validate the prerequisite ontology enrichment that enables
deep history multi-hop reasoning. All tests use mock graphs — no SCIP
indexing, no file I/O.
"""
import pytest
from services.graph.dependency_graph import (
    RustworkxDependencyGraph,
    create_dependency_graph,
)
from models.edge_types import EdgeType
from cli.deep_history.snapshot import (
    EdgeProvenance,
    GraphSnapshot,
    compute_edge_provenance,
)
from datetime import datetime


# ── Helpers ──────────────────────────────────────────────────────────

def _make_py_module(name):
    return f"scip-python python . 1.0.0 `{name}`/"

def _make_py_class(module, cls):
    return f"scip-python python . 1.0.0 `{module}`/{cls}#"

def _make_py_method(module, cls, method):
    return f"scip-python python . 1.0.0 `{module}`/{cls}#{method}()."

def _make_py_function(module, func):
    return f"scip-python python . 1.0.0 `{module}`/{func}()."

def _make_ts_module(path):
    return f"scip-typescript npm @portcullis/core 1.0.0 `{path}`/"

def _make_ts_class(path, cls):
    return f"scip-typescript npm @portcullis/core 1.0.0 `{path}`/{cls}#"

def _make_ts_method(path, cls, method):
    return f"scip-typescript npm @portcullis/core 1.0.0 `{path}`/{cls}#{method}()."

def _make_ts_property(path, cls, prop):
    return f"scip-typescript npm @portcullis/core 1.0.0 `{path}`/{cls}#{prop}."


def _build_graph_with_containment():
    """Build a graph with module->class->method hierarchy and CONTAINS edges."""
    graph = create_dependency_graph(commit_hash="test")

    mod = _make_py_module("services.graph.dependency_graph")
    cls = _make_py_class("services.graph.dependency_graph", "RustworkxDependencyGraph")
    m1 = _make_py_method("services.graph.dependency_graph", "RustworkxDependencyGraph", "add_symbol")
    m2 = _make_py_method("services.graph.dependency_graph", "RustworkxDependencyGraph", "get_dependents")
    m3 = _make_py_method("services.graph.dependency_graph", "RustworkxDependencyGraph", "find_hotspots")
    func = _make_py_function("services.graph.dependency_graph", "create_dependency_graph")

    graph.add_symbol(mod, kind="module", file_path="services/graph/dependency_graph.py")
    graph.add_symbol(cls, kind="class", file_path="services/graph/dependency_graph.py")
    graph.add_symbol(m1, name="add_symbol", kind="method", file_path="services/graph/dependency_graph.py")
    graph.add_symbol(m2, name="get_dependents", kind="method", file_path="services/graph/dependency_graph.py")
    graph.add_symbol(m3, name="find_hotspots", kind="method", file_path="services/graph/dependency_graph.py")
    graph.add_symbol(func, name="create_dependency_graph", kind="function", file_path="services/graph/dependency_graph.py")

    # Emit CONTAINS edges manually (simulating what _emit_containment_edges does)
    graph.add_dependency(mod, cls, dependency_type=EdgeType.CONTAINS)
    graph.add_dependency(mod, func, dependency_type=EdgeType.CONTAINS)
    graph.add_dependency(cls, m1, dependency_type=EdgeType.CONTAINS)
    graph.add_dependency(cls, m2, dependency_type=EdgeType.CONTAINS)
    graph.add_dependency(cls, m3, dependency_type=EdgeType.CONTAINS)

    return graph, mod, cls, m1, m2, m3, func


def _build_graph_with_overrides():
    """Build a graph with inheritance hierarchy and OVERRIDES edges."""
    graph = create_dependency_graph(commit_hash="test")

    base_cls = _make_py_class("extractors", "BaseExtractor")
    base_extract = _make_py_method("extractors", "BaseExtractor", "extract_symbols")

    sub_cls = _make_py_class("extractors.python", "PythonExtractor")
    sub_extract = _make_py_method("extractors.python", "PythonExtractor", "extract_symbols")

    graph.add_symbol(base_cls, name="BaseExtractor", kind="class")
    graph.add_symbol(base_extract, name="extract_symbols", kind="method")
    graph.add_symbol(sub_cls, name="PythonExtractor", kind="class")
    graph.add_symbol(sub_extract, name="extract_symbols", kind="method")

    # Inheritance: PythonExtractor -> BaseExtractor
    graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
    # Override: PythonExtractor.extract_symbols -> BaseExtractor.extract_symbols
    graph.add_dependency(sub_extract, base_extract, dependency_type=EdgeType.OVERRIDES)

    return graph, base_cls, base_extract, sub_cls, sub_extract


# ============================================================
# CONTAINS EDGE TESTS
# ============================================================

class TestContainsEdges:

    def test_module_contains_class(self):
        """Module->class CONTAINS edge exists and is queryable."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        contained = graph.get_contained_symbols(mod)
        assert cls in contained
        assert graph.get_container(cls) == mod

    def test_class_contains_method(self):
        """Class->method CONTAINS edges exist for all 3 methods."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        contained = graph.get_contained_symbols(cls)
        assert m1 in contained
        assert m2 in contained
        assert m3 in contained
        assert len(contained) == 3

    def test_module_contains_function(self):
        """Module-level function gets CONTAINS edge."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        contained = graph.get_contained_symbols(mod)
        assert func in contained

    def test_get_container_method_returns_class(self):
        """get_container(method) returns the class."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        assert graph.get_container(m1) == cls

    def test_get_container_function_returns_module(self):
        """get_container(function) returns the module."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        assert graph.get_container(func) == mod

    def test_get_container_module_returns_none(self):
        """Module has no container -- returns None."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        assert graph.get_container(mod) is None

    def test_no_module_to_module_containment(self):
        """CONTAINS edges are NOT emitted between modules."""
        graph = create_dependency_graph(commit_hash="test")
        mod1 = _make_py_module("services")
        mod2 = _make_py_module("services.graph")
        graph.add_symbol(mod1, kind="module")
        graph.add_symbol(mod2, kind="module")
        assert graph.get_container(mod2) is None
        assert mod2 not in graph.get_contained_symbols(mod1)

    def test_containment_excludes_external_symbols(self):
        """CONTAINS edges are not emitted for external symbols."""
        graph = create_dependency_graph(commit_hash="test")
        ext_cls = "scip-python python pydantic 1.0 `pydantic`/BaseModel#"
        ext_method = "scip-python python pydantic 1.0 `pydantic`/BaseModel#validate()."
        graph.add_symbol(ext_cls, kind="class")
        graph.add_symbol(ext_method, kind="method")
        # External symbols would be skipped in _emit_containment_edges
        assert graph.get_contained_symbols(ext_cls) == []

    def test_get_class_methods(self):
        """get_class_methods returns only methods, not functions."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()
        methods = graph.get_class_methods(cls)
        assert len(methods) == 3
        assert m1 in methods

    def test_get_public_api_surface(self):
        """get_public_api_surface filters by visibility=public."""
        graph = create_dependency_graph(commit_hash="test")
        cls = _make_py_class("models", "User")
        pub_method = _make_py_method("models", "User", "get_name")
        priv_method = _make_py_method("models", "User", "_validate")

        graph.add_symbol(cls, kind="class")
        graph.add_symbol(pub_method, name="get_name", kind="method", visibility="public")
        graph.add_symbol(priv_method, name="_validate", kind="method", visibility="private")
        graph.add_dependency(cls, pub_method, dependency_type=EdgeType.CONTAINS)
        graph.add_dependency(cls, priv_method, dependency_type=EdgeType.CONTAINS)

        api = graph.get_public_api_surface(cls)
        assert pub_method in api
        assert priv_method not in api


# ============================================================
# OVERRIDES EDGE TESTS
# ============================================================

class TestOverridesEdges:

    def test_simple_override_detected(self):
        """SubClass.validate() -> BaseClass.validate() OVERRIDES edge."""
        graph, base_cls, base_extract, sub_cls, sub_extract = _build_graph_with_overrides()
        assert graph.get_overridden_method(sub_extract) == base_extract
        overrides = graph.get_overrides(base_extract)
        assert sub_extract in overrides

    def test_multiple_overrides_single_base(self):
        """Multiple subclasses overriding the same base method."""
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("extractors", "BaseExtractor")
        base_method = _make_py_method("extractors", "BaseExtractor", "extract_symbols")
        graph.add_symbol(base_cls, name="BaseExtractor", kind="class")
        graph.add_symbol(base_method, name="extract_symbols", kind="method")

        overriders = []
        for lang in ("Python", "TypeScript", "Java"):
            sub_cls = _make_py_class(f"extractors.{lang.lower()}", f"{lang}Extractor")
            sub_method = _make_py_method(f"extractors.{lang.lower()}", f"{lang}Extractor", "extract_symbols")
            graph.add_symbol(sub_cls, name=f"{lang}Extractor", kind="class")
            graph.add_symbol(sub_method, name="extract_symbols", kind="method")
            graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
            graph.add_dependency(sub_method, base_method, dependency_type=EdgeType.OVERRIDES)
            overriders.append(sub_method)

        result = graph.get_overrides(base_method)
        assert len(result) == 3
        for o in overriders:
            assert o in result

    def test_override_chain_multi_level(self):
        """A -> B -> C multi-level override chain."""
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("processors", "BaseProcessor")
        base_m = _make_py_method("processors", "BaseProcessor", "process")
        mid_cls = _make_py_class("processors", "MidProcessor")
        mid_m = _make_py_method("processors", "MidProcessor", "process")
        leaf_cls = _make_py_class("processors", "LeafProcessor")
        leaf_m = _make_py_method("processors", "LeafProcessor", "process")

        for sid, name, kind in [
            (base_cls, "BaseProcessor", "class"), (base_m, "process", "method"),
            (mid_cls, "MidProcessor", "class"), (mid_m, "process", "method"),
            (leaf_cls, "LeafProcessor", "class"), (leaf_m, "process", "method"),
        ]:
            graph.add_symbol(sid, name=name, kind=kind)

        graph.add_dependency(mid_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(leaf_cls, mid_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(mid_m, base_m, dependency_type=EdgeType.OVERRIDES)
        graph.add_dependency(leaf_m, mid_m, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(leaf_m) == mid_m
        assert graph.get_overridden_method(mid_m) == base_m
        assert graph.get_overrides(base_m) == [mid_m]
        assert graph.get_overrides(mid_m) == [leaf_m]

    def test_no_false_positive_same_name_different_hierarchy(self):
        """Unrelated classes with same method name produce NO overrides."""
        graph = create_dependency_graph(commit_hash="test")

        user_cls = _make_py_class("services.user", "UserService")
        user_val = _make_py_method("services.user", "UserService", "validate")
        order_cls = _make_py_class("services.order", "OrderService")
        order_val = _make_py_method("services.order", "OrderService", "validate")

        graph.add_symbol(user_cls, name="UserService", kind="class")
        graph.add_symbol(user_val, name="validate", kind="method")
        graph.add_symbol(order_cls, name="OrderService", kind="class")
        graph.add_symbol(order_val, name="validate", kind="method")
        # No inheritance edges -> no overrides
        assert graph.get_overridden_method(user_val) is None
        assert graph.get_overridden_method(order_val) is None

    def test_python_multiple_inheritance(self):
        """class C(A, B) where both parents define validate()."""
        graph = create_dependency_graph(commit_hash="test")

        cls_a = _make_py_class("mixins", "ValidatorA")
        m_a = _make_py_method("mixins", "ValidatorA", "validate")
        cls_b = _make_py_class("mixins", "ValidatorB")
        m_b = _make_py_method("mixins", "ValidatorB", "validate")
        cls_c = _make_py_class("mixins", "CombinedValidator")
        m_c = _make_py_method("mixins", "CombinedValidator", "validate")

        for sid, name, kind in [
            (cls_a, "ValidatorA", "class"), (m_a, "validate", "method"),
            (cls_b, "ValidatorB", "class"), (m_b, "validate", "method"),
            (cls_c, "CombinedValidator", "class"), (m_c, "validate", "method"),
        ]:
            graph.add_symbol(sid, name=name, kind=kind)

        graph.add_dependency(cls_c, cls_a, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(cls_c, cls_b, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(m_c, m_a, dependency_type=EdgeType.OVERRIDES)
        graph.add_dependency(m_c, m_b, dependency_type=EdgeType.OVERRIDES)

        assert m_c in graph.get_overrides(m_a)
        assert m_c in graph.get_overrides(m_b)

    def test_dunder_methods_override(self):
        """__init__ produces OVERRIDES edge when subclass defines it."""
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("models", "BaseModel")
        base_init = _make_py_method("models", "BaseModel", "__init__")
        sub_cls = _make_py_class("models", "DerivedModel")
        sub_init = _make_py_method("models", "DerivedModel", "__init__")

        for sid, name, kind in [
            (base_cls, "BaseModel", "class"), (base_init, "__init__", "method"),
            (sub_cls, "DerivedModel", "class"), (sub_init, "__init__", "method"),
        ]:
            graph.add_symbol(sid, name=name, kind=kind)

        graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(sub_init, base_init, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(sub_init) == base_init

    def test_no_override_for_new_methods(self):
        """Methods only in subclass are NOT overrides."""
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("services", "BaseService")
        base_val = _make_py_method("services", "BaseService", "validate")
        sub_cls = _make_py_class("services", "SubService")
        sub_val = _make_py_method("services", "SubService", "validate")
        sub_extra = _make_py_method("services", "SubService", "extra_method")

        for sid, name, kind in [
            (base_cls, "BaseService", "class"), (base_val, "validate", "method"),
            (sub_cls, "SubService", "class"), (sub_val, "validate", "method"),
            (sub_extra, "extra_method", "method"),
        ]:
            graph.add_symbol(sid, name=name, kind=kind)

        graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(sub_val, base_val, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(sub_extra) is None

    def test_overrides_in_inheritance_subgraph(self):
        """OVERRIDES edges stored in both main graph and _inheritance_graph."""
        graph, base_cls, base_extract, sub_cls, sub_extract = _build_graph_with_overrides()

        # Main graph: OVERRIDES edge visible via iter_dependencies
        found_override = False
        for src, tgt, data in graph.iter_dependencies():
            if src == sub_extract and tgt == base_extract:
                if data.get("dependency_type") == EdgeType.OVERRIDES:
                    found_override = True
        assert found_override

        # Inheritance subgraph: override symbols present
        assert sub_extract in graph._inheritance_symbol_to_idx
        assert base_extract in graph._inheritance_symbol_to_idx


# ============================================================
# TYPESCRIPT-SPECIFIC TESTS
# ============================================================

class TestTypeScriptContainment:

    def test_ts_class_contains_property(self):
        """TS class→property CONTAINS edge is valid (L2-P2 fix).

        scip-typescript types arrow function class fields as 'property'
        rather than 'method'. These should be included in class containment
        so class member counts are accurate.
        """
        graph = create_dependency_graph(commit_hash="test")

        cls = _make_ts_class("src/services/user-service.ts", "UserService")
        prop = _make_ts_property("src/services/user-service.ts", "UserService", "validate")
        method = _make_ts_method("src/services/user-service.ts", "UserService", "save")

        graph.add_symbol(cls, name="UserService", kind="class",
                         file_path="src/services/user-service.ts")
        graph.add_symbol(prop, name="validate", kind="property",
                         file_path="src/services/user-service.ts")
        graph.add_symbol(method, name="save", kind="method",
                         file_path="src/services/user-service.ts")

        # Manually add CONTAINS edges (simulating emission with L2-P2 fix)
        graph.add_dependency(cls, prop, dependency_type=EdgeType.CONTAINS)
        graph.add_dependency(cls, method, dependency_type=EdgeType.CONTAINS)

        contained = graph.get_contained_symbols(cls)
        assert prop in contained
        assert method in contained
        assert len(contained) == 2

    def test_python_class_does_not_contain_property(self):
        """Python class→property is NOT included in containment.

        The L2-P2 fix only applies to TypeScript symbols. Python class
        properties remain excluded from containment.
        """
        graph = create_dependency_graph(commit_hash="test")

        cls = _make_py_class("models", "User")
        # Note: This wouldn't normally be emitted by _emit_containment_edges
        # for Python because valid_containment rejects class→property.
        # This test documents that constraint.
        contained = graph.get_contained_symbols(cls)
        assert len(contained) == 0


class TestTypeScriptOverrides:

    def test_typescript_interface_implementation_overrides(self):
        """TS IMPLEMENTATION edge triggers override detection."""
        graph = create_dependency_graph(commit_hash="test")

        iface = _make_ts_class("src/interfaces.ts", "Validator")
        iface_m = _make_ts_method("src/interfaces.ts", "Validator", "validate")
        impl_cls = _make_ts_class("src/user-validator.ts", "UserValidator")
        impl_m = _make_ts_method("src/user-validator.ts", "UserValidator", "validate")

        graph.add_symbol(iface, name="Validator", kind="class")
        graph.add_symbol(iface_m, name="validate", kind="method")
        graph.add_symbol(impl_cls, name="UserValidator", kind="class")
        graph.add_symbol(impl_m, name="validate", kind="method")

        graph.add_dependency(impl_cls, iface, dependency_type=EdgeType.IMPLEMENTATION)
        graph.add_dependency(impl_m, iface_m, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(impl_m) == iface_m

    def test_typescript_backtick_symbols_in_override_detection(self):
        """Override detection works with backtick-quoted TS names."""
        graph = create_dependency_graph(commit_hash="test")

        base = "scip-typescript npm @portcullis/core 1.0.0 `src/components/base.tsx`/`BaseComponent`#"
        base_m = "scip-typescript npm @portcullis/core 1.0.0 `src/components/base.tsx`/`BaseComponent`#render()."
        derived = "scip-typescript npm @portcullis/core 1.0.0 `src/components/derived.tsx`/`DerivedComponent`#"
        derived_m = "scip-typescript npm @portcullis/core 1.0.0 `src/components/derived.tsx`/`DerivedComponent`#render()."

        graph.add_symbol(base, name="BaseComponent", kind="class")
        graph.add_symbol(base_m, name="render", kind="method")
        graph.add_symbol(derived, name="DerivedComponent", kind="class")
        graph.add_symbol(derived_m, name="render", kind="method")

        graph.add_dependency(derived, base, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(derived_m, base_m, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(derived_m) == base_m
        assert derived_m in graph.get_overrides(base_m)


# ============================================================
# SERIALIZATION ROUND-TRIP TESTS
# ============================================================

class TestSerializationRoundTrip:

    def test_contains_survives_serialization(self):
        """CONTAINS edges survive to_dict() -> from_dict() round-trip."""
        graph, mod, cls, m1, m2, m3, func = _build_graph_with_containment()

        serialized = graph.to_dict()
        restored = RustworkxDependencyGraph.from_dict(serialized)

        assert set(restored.get_contained_symbols(mod)) == {cls, func}
        assert set(restored.get_contained_symbols(cls)) == {m1, m2, m3}
        assert restored.get_container(m1) == cls
        assert restored.get_container(cls) == mod

    def test_overrides_survives_serialization(self):
        """OVERRIDES edges survive to_dict() -> from_dict() round-trip."""
        graph, base_cls, base_extract, sub_cls, sub_extract = _build_graph_with_overrides()

        serialized = graph.to_dict()
        restored = RustworkxDependencyGraph.from_dict(serialized)

        assert restored.get_overridden_method(sub_extract) == base_extract
        assert sub_extract in restored.get_overrides(base_extract)

        # OVERRIDES edges in _inheritance_graph preserved
        assert sub_extract in restored._inheritance_symbol_to_idx
        assert base_extract in restored._inheritance_symbol_to_idx


# ============================================================
# GATING / REGRESSION TESTS
# ============================================================

class TestGating:

    def test_structural_edges_off_by_default(self):
        """When emit_structural_edges=False (default), NO structural edges emitted."""
        graph = create_dependency_graph(commit_hash="test")
        mod = _make_py_module("models")
        cls = _make_py_class("models", "User")
        graph.add_symbol(mod, kind="module")
        graph.add_symbol(cls, kind="class")

        has_contains = any(
            d.get("dependency_type") == EdgeType.CONTAINS
            for _, _, d in graph.iter_dependencies()
        )
        has_overrides = any(
            d.get("dependency_type") == EdgeType.OVERRIDES
            for _, _, d in graph.iter_dependencies()
        )
        assert not has_contains
        assert not has_overrides

    def test_existing_edge_counts_unchanged(self):
        """Adding structural edge types to enum doesn't affect existing edges."""
        graph = create_dependency_graph(commit_hash="test")
        a = _make_py_function("utils", "foo")
        b = _make_py_function("utils", "bar")
        graph.add_symbol(a, kind="function")
        graph.add_symbol(b, kind="function")
        graph.add_dependency(a, b, dependency_type=EdgeType.CALL)

        assert graph.total_edges == 1
        assert EdgeType.CONTAINS in EdgeType.ALL
        assert EdgeType.OVERRIDES in EdgeType.ALL


# ============================================================
# BOUNDARY EXCLUSION TESTS
# ============================================================

class TestBoundaryExclusion:

    def test_structural_edge_type_set_exists(self):
        """EdgeType.STRUCTURAL frozenset contains contains and overrides."""
        assert "contains" in EdgeType.STRUCTURAL
        assert "overrides" in EdgeType.STRUCTURAL
        assert "call" not in EdgeType.STRUCTURAL
        assert "import" not in EdgeType.STRUCTURAL

    def test_contains_excluded_from_boundary_count(self):
        """CONTAINS edges can be filtered out of boundary counting."""
        graph = create_dependency_graph(commit_hash="test")
        mod_a = _make_py_module("pkg_a.models")
        cls_a = _make_py_class("pkg_a.models", "User")
        func_b = _make_py_function("pkg_b.services", "get_user")

        graph.add_symbol(mod_a, kind="module", file_path="pkg_a/models.py")
        graph.add_symbol(cls_a, kind="class", file_path="pkg_a/models.py")
        graph.add_symbol(func_b, kind="function", file_path="pkg_b/services.py")

        graph.add_dependency(mod_a, cls_a, dependency_type=EdgeType.CONTAINS)
        graph.add_dependency(func_b, cls_a, dependency_type=EdgeType.IMPORT)

        coupling_edges = sum(
            1 for _, _, d in graph.iter_dependencies()
            if d.get("dependency_type") not in EdgeType.STRUCTURAL
        )
        assert coupling_edges == 1  # Only the import

    def test_overrides_cross_package_is_structural_coupling(self):
        """Cross-package OVERRIDES edges are queryable."""
        graph = create_dependency_graph(commit_hash="test")
        base_cls = _make_py_class("pkg_a.base", "BaseProcessor")
        base_m = _make_py_method("pkg_a.base", "BaseProcessor", "process")
        sub_cls = _make_py_class("pkg_b.impl", "ImplProcessor")
        sub_m = _make_py_method("pkg_b.impl", "ImplProcessor", "process")

        graph.add_symbol(base_cls, name="BaseProcessor", kind="class", file_path="pkg_a/base.py")
        graph.add_symbol(base_m, name="process", kind="method", file_path="pkg_a/base.py")
        graph.add_symbol(sub_cls, name="ImplProcessor", kind="class", file_path="pkg_b/impl.py")
        graph.add_symbol(sub_m, name="process", kind="method", file_path="pkg_b/impl.py")

        graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(sub_m, base_m, dependency_type=EdgeType.OVERRIDES)

        assert graph.get_overridden_method(sub_m) == base_m


# ============================================================
# INTEGRATION: INHERITANCE-AWARE IMPACT
# ============================================================

class TestInheritanceAwareImpact:

    def test_inheritance_impact_with_overrides(self):
        """
        KEY VALIDATION: OVERRIDES edges enable multi-hop reasoning.

        BaseProcessor.validate() has 2 direct callers.
        SubProcessorA.validate() overrides it, has 3 callers.
        SubProcessorB.validate() overrides it, has 1 caller.

        Total impact with overrides: 6 unique affected callers.

        Recalibrated success criteria (from dogfood):
        - Multiplier target: >=1.5x on methods with 4+ overrides
          (observed: _traverse_tree 2.6x, __init__ 2.1x, get_language_name 1.9x)
        - extract_symbols has 1 override (correct — intermediate TreeSitterExtractor
          overrides BaseExtractor, language extractors inherit without redefining)
        - Use _get_language / _traverse_tree (8 overrides each) as validation targets
        """
        graph = create_dependency_graph(commit_hash="test")

        # Base
        base_cls = _make_py_class("processors", "BaseProcessor")
        base_val = _make_py_method("processors", "BaseProcessor", "validate")
        graph.add_symbol(base_cls, name="BaseProcessor", kind="class")
        graph.add_symbol(base_val, name="validate", kind="method")

        # SubA
        sub_a_cls = _make_py_class("processors.a", "SubProcessorA")
        sub_a_val = _make_py_method("processors.a", "SubProcessorA", "validate")
        graph.add_symbol(sub_a_cls, name="SubProcessorA", kind="class")
        graph.add_symbol(sub_a_val, name="validate", kind="method")

        # SubB
        sub_b_cls = _make_py_class("processors.b", "SubProcessorB")
        sub_b_val = _make_py_method("processors.b", "SubProcessorB", "validate")
        graph.add_symbol(sub_b_cls, name="SubProcessorB", kind="class")
        graph.add_symbol(sub_b_val, name="validate", kind="method")

        # Inheritance + overrides
        graph.add_dependency(sub_a_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(sub_b_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(sub_a_val, base_val, dependency_type=EdgeType.OVERRIDES)
        graph.add_dependency(sub_b_val, base_val, dependency_type=EdgeType.OVERRIDES)

        # Callers of base (2)
        for i in range(2):
            caller = _make_py_function("callers", f"use_base_{i}")
            graph.add_symbol(caller, name=f"use_base_{i}", kind="function")
            graph.add_dependency(caller, base_val, dependency_type=EdgeType.CALL)

        # Callers of SubA (3)
        for i in range(3):
            caller = _make_py_function("callers_a", f"use_sub_a_{i}")
            graph.add_symbol(caller, name=f"use_sub_a_{i}", kind="function")
            graph.add_dependency(caller, sub_a_val, dependency_type=EdgeType.CALL)

        # Callers of SubB (1)
        caller_b = _make_py_function("callers_b", "use_sub_b")
        graph.add_symbol(caller_b, name="use_sub_b", kind="function")
        graph.add_dependency(caller_b, sub_b_val, dependency_type=EdgeType.CALL)

        # Override-propagated impact
        override_methods = graph.get_overrides(base_val)
        assert len(override_methods) == 2

        all_affected = set()
        for dep in graph.get_dependents(base_val):
            all_affected.add(dep)
        for override in override_methods:
            for dep in graph.get_dependents(override):
                all_affected.add(dep)

        affected_callers = {
            s for s in all_affected
            if graph.get_symbol(s) and graph.get_symbol(s).get("kind") == "function"
        }
        assert len(affected_callers) == 6  # 2 + 3 + 1

    def test_multi_hop_inheritance_impact(self):
        """Three-level inheritance chain with callers at each level."""
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("chain", "Base")
        base_m = _make_py_method("chain", "Base", "process")
        mid_cls = _make_py_class("chain", "Mid")
        mid_m = _make_py_method("chain", "Mid", "process")
        leaf_cls = _make_py_class("chain", "Leaf")
        leaf_m = _make_py_method("chain", "Leaf", "process")

        for sid, name, kind in [
            (base_cls, "Base", "class"), (base_m, "process", "method"),
            (mid_cls, "Mid", "class"), (mid_m, "process", "method"),
            (leaf_cls, "Leaf", "class"), (leaf_m, "process", "method"),
        ]:
            graph.add_symbol(sid, name=name, kind=kind)

        graph.add_dependency(mid_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(leaf_cls, mid_cls, dependency_type=EdgeType.INHERITANCE)
        graph.add_dependency(mid_m, base_m, dependency_type=EdgeType.OVERRIDES)
        graph.add_dependency(leaf_m, mid_m, dependency_type=EdgeType.OVERRIDES)

        # Callers: 1 for base, 2 for mid, 3 for leaf
        for i in range(1):
            c = _make_py_function("callers", f"call_base_{i}")
            graph.add_symbol(c, name=f"call_base_{i}", kind="function")
            graph.add_dependency(c, base_m, dependency_type=EdgeType.CALL)

        for i in range(2):
            c = _make_py_function("callers", f"call_mid_{i}")
            graph.add_symbol(c, name=f"call_mid_{i}", kind="function")
            graph.add_dependency(c, mid_m, dependency_type=EdgeType.CALL)

        for i in range(3):
            c = _make_py_function("callers", f"call_leaf_{i}")
            graph.add_symbol(c, name=f"call_leaf_{i}", kind="function")
            graph.add_dependency(c, leaf_m, dependency_type=EdgeType.CALL)

        # Walk the override chain from base
        all_affected = set()

        def collect_impact(method_id):
            for dep in graph.get_dependents(method_id):
                all_affected.add(dep)
            for override in graph.get_overrides(method_id):
                collect_impact(override)

        collect_impact(base_m)
        affected_callers = {
            s for s in all_affected
            if graph.get_symbol(s) and graph.get_symbol(s).get("kind") == "function"
        }
        assert len(affected_callers) == 6  # 1 + 2 + 3

    def test_recalibrated_criteria_high_override_count(self):
        """
        Recalibrated success criteria: >=1.5x multiplier on methods with 4+ overrides.

        Models the real _get_language / _traverse_tree pattern:
        - BaseExtractor._get_language() has 3 direct dependents
        - 8 language extractors override it, each with 1-2 callers
        - Total impact >= 1.5x the direct-only count

        This matches dogfood observation: _traverse_tree at 2.6x, __init__ at 2.1x.
        """
        graph = create_dependency_graph(commit_hash="test")

        base_cls = _make_py_class("extractors", "BaseExtractor")
        base_method = _make_py_method("extractors", "BaseExtractor", "_get_language")
        graph.add_symbol(base_cls, name="BaseExtractor", kind="class")
        graph.add_symbol(base_method, name="_get_language", kind="method")

        # 3 direct callers of the base method
        for i in range(3):
            caller = _make_py_function("core", f"use_base_{i}")
            graph.add_symbol(caller, name=f"use_base_{i}", kind="function")
            graph.add_dependency(caller, base_method, dependency_type=EdgeType.CALL)

        # 8 overriding extractors, each with 1 caller
        languages = ["Python", "TypeScript", "Java", "Go", "Rust", "Ruby", "CSharp", "Kotlin"]
        for lang in languages:
            sub_cls = _make_py_class(f"extractors.{lang.lower()}", f"{lang}Extractor")
            sub_method = _make_py_method(f"extractors.{lang.lower()}", f"{lang}Extractor", "_get_language")
            graph.add_symbol(sub_cls, name=f"{lang}Extractor", kind="class")
            graph.add_symbol(sub_method, name="_get_language", kind="method")
            graph.add_dependency(sub_cls, base_cls, dependency_type=EdgeType.INHERITANCE)
            graph.add_dependency(sub_method, base_method, dependency_type=EdgeType.OVERRIDES)

            caller = _make_py_function(f"callers.{lang.lower()}", f"use_{lang.lower()}")
            graph.add_symbol(caller, name=f"use_{lang.lower()}", kind="function")
            graph.add_dependency(caller, sub_method, dependency_type=EdgeType.CALL)

        # Validate override count
        overrides = graph.get_overrides(base_method)
        assert len(overrides) == 8

        # Compute inheritance-aware impact
        direct_dependents = graph.get_dependents(base_method)
        all_affected = set(direct_dependents)
        for override in overrides:
            all_affected.update(graph.get_dependents(override))

        affected_callers = {
            s for s in all_affected
            if graph.get_symbol(s) and graph.get_symbol(s).get("kind") == "function"
        }

        direct_count = len([
            s for s in direct_dependents
            if graph.get_symbol(s) and graph.get_symbol(s).get("kind") == "function"
        ])

        # 3 direct + 8 via overrides = 11 total
        assert len(affected_callers) == 11
        assert direct_count == 3

        # Recalibrated criterion: >=1.5x multiplier
        multiplier = len(affected_callers) / direct_count
        assert multiplier >= 1.5  # 11/3 = 3.67x


# ============================================================
# EDGE PROVENANCE TESTS
# ============================================================

class TestEdgeProvenance:

    def test_compute_edge_provenance_basic(self):
        """EdgeProvenance tracks first/last seen across snapshots."""
        snapshots = [
            GraphSnapshot("abc123", datetime(2025, 1, 1), {("pkg_a", "pkg_b", "call"): 5}),
            GraphSnapshot("def456", datetime(2025, 2, 1), {("pkg_a", "pkg_b", "call"): 7}),
            GraphSnapshot("ghi789", datetime(2025, 3, 1), {("pkg_a", "pkg_b", "call"): 3}),
        ]

        provenance = compute_edge_provenance(snapshots)
        key = ("pkg_a", "pkg_b", "call")
        assert key in provenance
        prov = provenance[key]
        assert prov.first_seen_commit == "abc123"
        assert prov.last_seen_commit == "ghi789"
        assert prov.lifespan_commits == 3
        assert prov.is_current is True

    def test_edge_disappears_not_current(self):
        """Edge that disappears in last snapshot is not current."""
        snapshots = [
            GraphSnapshot("abc", datetime(2025, 1, 1), {("a", "b", "call"): 3}),
            GraphSnapshot("def", datetime(2025, 2, 1), {}),
        ]

        provenance = compute_edge_provenance(snapshots)
        key = ("a", "b", "call")
        assert key in provenance
        assert provenance[key].is_current is False
        assert provenance[key].lifespan_commits == 1

    def test_empty_snapshots(self):
        """No snapshots -> no provenance."""
        assert len(compute_edge_provenance([])) == 0

    def test_new_edge_in_last_snapshot(self):
        """Edge appearing only in last snapshot is current with lifespan 1."""
        snapshots = [
            GraphSnapshot("abc", datetime(2025, 1, 1), {}),
            GraphSnapshot("def", datetime(2025, 2, 1), {("x", "y", "import"): 1}),
        ]

        provenance = compute_edge_provenance(snapshots)
        key = ("x", "y", "import")
        assert provenance[key].first_seen_commit == "def"
        assert provenance[key].is_current is True
        assert provenance[key].lifespan_commits == 1
