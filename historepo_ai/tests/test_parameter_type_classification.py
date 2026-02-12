"""
Tests for PARAMETER_TYPE and RETURN_TYPE edge classification.

Validates that the syntactic context classifier correctly distinguishes:
- Parameter type annotations → PARAMETER_TYPE
- Return type annotations → RETURN_TYPE
- Body-internal type references → TYPE_REFERENCE / TYPE_ANNOTATION
- Generic type arguments (List<String>) → TYPE_REFERENCE (not PARAMETER_TYPE)
- Arguments passed to calls → ARGUMENT

Uses real Tree-sitter parsing against known code patterns.
"""

import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from services.graph.syntactic_context_classifier import (
    FileASTCache,
    SyntacticContext,
    classify_syntactic_context,
    resolve_edge_type,
)
from models.edge_types import EdgeType


# ─── Helper ──────────────────────────────────────────────────────────────────


def _parse_code(cache: FileASTCache, code: str, suffix: str = ".py"):
    """Write code to a temp file and parse it."""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=suffix, delete=False, dir="/tmp"
    ) as f:
        f.write(code)
        temp_path = f.name
    parsed = cache.get_or_parse(os.path.basename(temp_path), "/tmp")
    return parsed, temp_path


def _classify(cache, code, line, column, suffix=".py"):
    """Parse code and classify the context at (line, column). 0-indexed."""
    parsed, path = _parse_code(cache, code, suffix=suffix)
    assert parsed is not None, f"Failed to parse {suffix} code"
    ctx = classify_syntactic_context(parsed, line, column)
    os.unlink(path)
    return ctx


# ─── Python Parameter Type Tests ─────────────────────────────────────────────


class TestPythonParameterTypes:
    """Python parameter type classification."""

    def test_typed_parameter_produces_parameter_type(self):
        """def foo(x: MyClass) → MyClass should be PARAMETER_TYPE, not TYPE_ANNOTATION."""
        code = "def foo(x: MyClass): pass\n"
        # MyClass is at line 0, column 11
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 11)
        assert ctx == SyntacticContext.PARAMETER_TYPE

    def test_typed_default_parameter_produces_parameter_type(self):
        """def foo(x: MyClass = None) → MyClass should be PARAMETER_TYPE."""
        code = 'def foo(x: MyClass = None): pass\n'
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 11)
        assert ctx == SyntacticContext.PARAMETER_TYPE

    def test_return_type_annotation_produces_return_type(self):
        """def foo() -> MyClass → MyClass should be RETURN_TYPE."""
        code = "def foo() -> MyClass: pass\n"
        # MyClass starts at column 13
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 13)
        assert ctx == SyntacticContext.RETURN_TYPE

    def test_body_type_reference_not_parameter_type(self):
        """x: MyClass = something inside function body → should NOT be PARAMETER_TYPE."""
        code = "def foo():\n    x: MyClass = bar()\n"
        # MyClass is at line 1, column 7
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 1, 7)
        # Should be TYPE_ANNOTATION (body-internal), not PARAMETER_TYPE
        assert ctx != SyntacticContext.PARAMETER_TYPE
        assert ctx == SyntacticContext.TYPE_ANNOTATION

    def test_default_parameter_value_not_parameter_type(self):
        """def foo(x=MyClass()) → MyClass is CALL/INSTANTIATION, not PARAMETER_TYPE."""
        code = "def foo(x=MyClass()): pass\n"
        # MyClass starts at column 10
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 10)
        # Should be CALL_EXPRESSION (instantiation), not PARAMETER_TYPE
        assert ctx != SyntacticContext.PARAMETER_TYPE
        assert ctx == SyntacticContext.CALL_EXPRESSION

    def test_isinstance_argument_not_parameter_type(self):
        """isinstance(x, MyClass) → MyClass should be ARGUMENT, not PARAMETER_TYPE."""
        code = "isinstance(x, MyClass)\n"
        # MyClass starts at column 14
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 14)
        assert ctx == SyntacticContext.ARGUMENT

    def test_multiple_typed_parameters(self):
        """def foo(a: int, b: str) → both int and str should be PARAMETER_TYPE."""
        code = "def foo(a: int, b: str): pass\n"
        cache = FileASTCache(max_size=4)
        # "int" at column 11
        ctx_int = _classify(cache, code, 0, 11)
        assert ctx_int == SyntacticContext.PARAMETER_TYPE
        # "str" at column 19
        ctx_str = _classify(cache, code, 0, 19)
        assert ctx_str == SyntacticContext.PARAMETER_TYPE

    def test_async_function_parameter_type(self):
        """async def foo(x: MyClass) → MyClass should be PARAMETER_TYPE."""
        code = "async def foo(x: MyClass): pass\n"
        # MyClass at column 17
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 17)
        assert ctx == SyntacticContext.PARAMETER_TYPE

    def test_async_function_return_type(self):
        """async def foo() -> MyClass → MyClass should be RETURN_TYPE."""
        code = "async def foo() -> MyClass: pass\n"
        # MyClass at column 19
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 19)
        assert ctx == SyntacticContext.RETURN_TYPE


# ─── TypeScript Parameter Type Tests ─────────────────────────────────────────


class TestTypeScriptParameterTypes:
    """TypeScript parameter type classification."""

    def test_required_parameter_type(self):
        """constructor(private jobManager: JobManager) → JobManager is PARAMETER_TYPE."""
        code = "class Foo {\n  constructor(private jobManager: JobManager) {}\n}\n"
        # JobManager is at line 1, column 34
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 1, 34, suffix=".ts")
        assert ctx == SyntacticContext.PARAMETER_TYPE

    def test_optional_parameter_type(self):
        """getChildren(element?: JobTreeItem) → JobTreeItem is PARAMETER_TYPE."""
        code = "function getChildren(element?: JobTreeItem): JobTreeItem[] {\n  return [];\n}\n"
        # JobTreeItem (param) is at line 0, column 31
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 31, suffix=".ts")
        assert ctx == SyntacticContext.PARAMETER_TYPE

    def test_return_type_not_confused_with_parameter_type(self):
        """getChildren(): JobTreeItem[] → JobTreeItem is RETURN_TYPE (not PARAMETER_TYPE).

        CRITICAL: In TypeScript, both parameter types and return types use
        type_annotation nodes. The classifier must use positional analysis.
        """
        code = "function getChildren(element?: JobTreeItem): JobTreeItem[] {\n  return [];\n}\n"
        # Return type JobTreeItem is at line 0, column 45
        cache = FileASTCache(max_size=4)
        ctx = _classify(cache, code, 0, 45, suffix=".ts")
        assert ctx == SyntacticContext.RETURN_TYPE

    def test_method_with_both_param_and_return_type(self):
        """getTreeItem(element: JobTreeItem): TreeItem

        → JobTreeItem should be PARAMETER_TYPE
        → TreeItem should be RETURN_TYPE
        Both in the same method signature.
        """
        code = (
            "class Foo {\n"
            "  getTreeItem(element: JobTreeItem): TreeItem {\n"
            "    return element;\n"
            "  }\n"
            "}\n"
        )
        cache = FileASTCache(max_size=4)
        # JobTreeItem (param) at line 1, col 24
        ctx_param = _classify(cache, code, 1, 24, suffix=".ts")
        assert ctx_param == SyntacticContext.PARAMETER_TYPE
        # TreeItem (return) at line 1, col 38
        ctx_return = _classify(cache, code, 1, 38, suffix=".ts")
        assert ctx_return == SyntacticContext.RETURN_TYPE

    def test_generic_type_argument_in_parameter_position(self):
        """function foo(x: List<String>)

        List   → PARAMETER_TYPE  (direct type of parameter x)
        String → TYPE_ANNOTATION  (generic argument — exclusion guard breaks ancestor walk)

        CRITICAL: Without the GENERIC_ARGUMENT_NODES exclusion guard, String
        walks up through type_arguments → generic_type → type_annotation →
        required_parameter and incorrectly gets PARAMETER_TYPE. The break on
        type_arguments prevents this.
        """
        code = "function foo(x: List<String>): void {}\n"
        cache = FileASTCache(max_size=4)

        # "List" at column 16 — direct type of parameter x → PARAMETER_TYPE
        ctx_list = _classify(cache, code, 0, 16, suffix=".ts")
        assert ctx_list == SyntacticContext.PARAMETER_TYPE

        # "String" at column 21 — inside type_arguments → NOT PARAMETER_TYPE
        ctx_string = _classify(cache, code, 0, 21, suffix=".ts")
        assert ctx_string != SyntacticContext.PARAMETER_TYPE
        assert ctx_string == SyntacticContext.TYPE_ANNOTATION

    def test_generic_type_argument_in_return_position(self):
        """function foo(): Map<String, Int>

        Map    → RETURN_TYPE     (direct return type)
        String → TYPE_ANNOTATION (generic argument, NOT return type)
        Int    → TYPE_ANNOTATION (generic argument, NOT return type)
        """
        code = "function foo(): Map<String, Int> { return {} as any; }\n"
        cache = FileASTCache(max_size=4)

        # "Map" at column 16 — direct return type
        ctx_map = _classify(cache, code, 0, 16, suffix=".ts")
        assert ctx_map == SyntacticContext.RETURN_TYPE

        # "String" at column 20 — inside type_arguments of return type
        ctx_string = _classify(cache, code, 0, 20, suffix=".ts")
        assert ctx_string != SyntacticContext.RETURN_TYPE
        assert ctx_string == SyntacticContext.TYPE_ANNOTATION

        # "Int" at column 28 — inside type_arguments of return type
        ctx_int = _classify(cache, code, 0, 28, suffix=".ts")
        assert ctx_int != SyntacticContext.RETURN_TYPE
        assert ctx_int == SyntacticContext.TYPE_ANNOTATION

    def test_generic_type_argument_in_body(self):
        """let x: List<String> = ... (inside function body)

        List   → TYPE_ANNOTATION  (body-internal)
        String → TYPE_ANNOTATION  (generic argument AND body-internal)
        """
        code = "function foo() {\n  let x: List<String> = [];\n}\n"
        cache = FileASTCache(max_size=4)

        # "List" at line 1, column 9 — body-internal type
        ctx_list = _classify(cache, code, 1, 9, suffix=".ts")
        assert ctx_list != SyntacticContext.PARAMETER_TYPE
        assert ctx_list == SyntacticContext.TYPE_ANNOTATION

        # "String" at line 1, column 14 — body-internal + generic argument
        ctx_string = _classify(cache, code, 1, 14, suffix=".ts")
        assert ctx_string != SyntacticContext.PARAMETER_TYPE
        assert ctx_string == SyntacticContext.TYPE_ANNOTATION


# ─── Edge Type Resolution Tests ──────────────────────────────────────────────


class TestEdgeTypeResolution:
    """Verify SyntacticContext → EdgeType mapping for contract surface."""

    def test_parameter_type_resolves_to_parameter_type_edge(self):
        """PARAMETER_TYPE context → EdgeType.PARAMETER_TYPE."""
        edge = resolve_edge_type(
            SyntacticContext.PARAMETER_TYPE,
            target_symbol="scip-python python foo/MyClass#",
            symbol_roles=0,
        )
        assert edge == EdgeType.PARAMETER_TYPE

    def test_return_type_resolves_to_return_type_edge(self):
        """RETURN_TYPE context → EdgeType.RETURN_TYPE."""
        edge = resolve_edge_type(
            SyntacticContext.RETURN_TYPE,
            target_symbol="scip-python python foo/MyClass#",
            symbol_roles=0,
        )
        assert edge == EdgeType.RETURN_TYPE

    def test_type_annotation_resolves_to_type_reference_edge(self):
        """TYPE_ANNOTATION context → EdgeType.TYPE_REFERENCE."""
        edge = resolve_edge_type(
            SyntacticContext.TYPE_ANNOTATION,
            target_symbol="scip-python python foo/MyClass#",
            symbol_roles=0,
        )
        assert edge == EdgeType.TYPE_REFERENCE

    def test_parameter_type_edge_is_valid(self):
        """Verify PARAMETER_TYPE is in the EdgeType.ALL set."""
        assert EdgeType.PARAMETER_TYPE in EdgeType.ALL
        assert EdgeType.is_valid("parameter_type")


# ─── Enum Consistency Tests ──────────────────────────────────────────────────


class TestEnumConsistency:
    """Verify PARAMETER_TYPE appears in all related enums."""

    def test_edge_type_has_parameter_type(self):
        assert hasattr(EdgeType, "PARAMETER_TYPE")
        assert EdgeType.PARAMETER_TYPE == "parameter_type"

    def test_syntactic_context_has_parameter_type(self):
        assert hasattr(SyntacticContext, "PARAMETER_TYPE")
        assert SyntacticContext.PARAMETER_TYPE.value == "parameter_type"

    def test_interaction_type_has_parameter_type(self):
        from models.semantic_anchor import InteractionType
        assert hasattr(InteractionType, "PARAMETER_TYPE")
        assert InteractionType.PARAMETER_TYPE.value == "parameter_type"

    def test_temporal_dependency_type_has_parameter_type(self):
        from models.temporal_schemas import DependencyType
        assert hasattr(DependencyType, "PARAMETER_TYPE")
        assert DependencyType.PARAMETER_TYPE.value == "parameter_type"

    def test_breaking_change_dependency_type_has_parameter_type(self):
        from services.breaking_change.schemas import (
            DependencyType as BCDependencyType,
        )
        assert hasattr(BCDependencyType, "PARAMETER_TYPE")
        assert BCDependencyType.PARAMETER_TYPE.value == "parameter_type"
