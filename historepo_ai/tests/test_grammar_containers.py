"""
Grammar Container Canary Tests -- Verify Tree-sitter Scope Boundaries

These tests verify that Tree-sitter grammar packages produce the exact node
type strings that CONTAINER_NODE_TYPES depends on for range hydration. If a
grammar package updates and renames a node type, these tests break LOUDLY
rather than allowing hydration to silently degrade.

MUST be run after ANY tree-sitter-* dependency version bump.
MUST be run as part of the standard test suite (not just manually).

These tests are intentionally simple and fast. Each one parses a minimal code
snippet and asserts the presence of specific node types in the AST. If a test
fails, update the corresponding entry in CONTAINER_NODE_TYPES to match the new
grammar, then update the test.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


# -- Python ----------------------------------------------------------------


class TestPythonContainerNodes:
    """Verify tree-sitter-python produces expected container node types."""

    def test_function_definition_node_exists(self):
        """Parse a simple function, verify 'function_definition' is the node type."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = b"def foo():\n    pass\n"
        tree = parser.parse(source)

        func_node = tree.root_node.children[0]
        assert func_node.type == "function_definition", (
            f"Expected 'function_definition', got '{func_node.type}'. "
            f"tree-sitter-python grammar may have changed. "
            f"Update CONTAINER_NODE_TYPES['py'] and this test."
        )

    def test_class_definition_node_exists(self):
        """Parse a simple class, verify 'class_definition' is the node type."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = b"class Foo:\n    pass\n"
        tree = parser.parse(source)

        class_node = tree.root_node.children[0]
        assert class_node.type == "class_definition", (
            f"Expected 'class_definition', got '{class_node.type}'. "
            f"tree-sitter-python grammar may have changed. "
            f"Update CONTAINER_NODE_TYPES['py'] and this test."
        )

    def test_function_end_point_is_accurate(self):
        """Verify that function_definition.end_point gives the last line of the body."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = b"def foo():\n    x = 1\n    y = 2\n    return x + y\n"
        tree = parser.parse(source)

        func_node = tree.root_node.children[0]
        assert func_node.type == "function_definition"
        # Function spans lines 0-3 (0-indexed). end_point row should be 3.
        assert func_node.end_point[0] == 3, (
            f"Expected end_point row 3, got {func_node.end_point[0]}. "
            f"Scope hydration depends on accurate end_point values."
        )

    def test_nested_function_has_own_scope(self):
        """Verify nested function_definition is found before outer when walking up."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = (
            b"def outer():\n"
            b"    def inner():\n"
            b"        return 42\n"
            b"    return inner()\n"
        )
        tree = parser.parse(source)

        # Find the "42" literal inside inner()
        # Line 2, column 15 should be inside "42"
        node = tree.root_node.descendant_for_point_range((2, 15), (2, 15))

        # Walk up -- should hit inner's function_definition before outer's
        container = node
        while container is not None:
            if container.type == "function_definition":
                break
            container = container.parent

        assert container is not None, "Failed to find any function_definition ancestor"
        # The container should be inner(), which starts at line 1
        assert container.start_point[0] == 1, (
            f"Expected inner function at line 1, got line {container.start_point[0]}. "
            f"Walk-up found the outer function instead of the inner one."
        )

    def test_class_method_has_function_scope(self):
        """Verify method inside class hits function_definition before class_definition."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = (
            b"class Foo:\n"
            b"    def bar(self):\n"
            b"        return 42\n"
        )
        tree = parser.parse(source)

        # Find "42" inside bar() -- line 2, col 15
        node = tree.root_node.descendant_for_point_range((2, 15), (2, 15))

        # Walk up -- should hit function_definition (bar) before class_definition (Foo)
        container = node
        while container is not None:
            if container.type in ("function_definition", "class_definition"):
                break
            container = container.parent

        assert container is not None
        assert container.type == "function_definition", (
            f"Expected 'function_definition' (the method), got '{container.type}'. "
            f"Walk-up should find the method before the class."
        )
        assert container.start_point[0] == 1, (
            f"Expected method at line 1, got line {container.start_point[0]}"
        )

    def test_class_body_scope_includes_all_methods(self):
        """Verify class_definition.end_point encompasses the full class body."""
        import tree_sitter_python
        from tree_sitter import Language, Parser

        parser = Parser()
        parser.language = Language(tree_sitter_python.language())

        source = (
            b"class Foo:\n"
            b"    def bar(self):\n"
            b"        pass\n"
            b"    def baz(self):\n"
            b"        pass\n"
        )
        tree = parser.parse(source)

        class_node = tree.root_node.children[0]
        assert class_node.type == "class_definition"
        # Class spans lines 0-4 (0-indexed). end_point row should be 4.
        assert class_node.end_point[0] == 4, (
            f"Expected class end_point row 4, got {class_node.end_point[0]}. "
            f"Class scope must encompass all methods."
        )


# -- Cross-Language Consistency --------------------------------------------


class TestContainerNodeTypesConsistency:
    """Verify CONTAINER_NODE_TYPES mapping is consistent with what's tested."""

    def test_python_container_types_match_test_coverage(self):
        """Ensure every Python container type has a canary test above."""
        from models.node_types import CONTAINER_NODE_TYPES

        expected_py_types = {"function_definition", "class_definition"}
        actual_py_types = CONTAINER_NODE_TYPES.get("py", set())

        assert actual_py_types == expected_py_types, (
            f"CONTAINER_NODE_TYPES['py'] is {actual_py_types}, expected {expected_py_types}. "
            f"If you added new Python container types to src/models/node_types.py, "
            f"add corresponding canary tests in TestPythonContainerNodes above."
        )
