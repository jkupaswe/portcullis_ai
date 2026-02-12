"""
Grammar Canary Tests

Verify that Tree-sitter grammar packages produce the exact AST node
types that syntactic_context_classifier.py depends on. If a grammar update
changes a node type name, these tests fail BEFORE silent classification
degradation occurs.

Run after ANY tree-sitter dependency upgrade:
    python -m pytest tests/test_grammar_canaries.py -v
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from tree_sitter import Language, Parser
import tree_sitter_python
import tree_sitter_typescript


def _get_node_at(tree, line: int, col: int):
    """Get the deepest node at a specific position."""
    return tree.root_node.descendant_for_point_range((line, col), (line, col))


def _get_ancestor_types(tree, line: int, col: int, depth: int = 6) -> list:
    """Get the ancestor type chain for the node at a position."""
    node = _get_node_at(tree, line, col)
    types = []
    current = node.parent if node else None
    for _ in range(depth):
        if current is None:
            break
        types.append(current.type)
        current = current.parent
    return types


def _find_node_type_in_tree(tree, target_type: str) -> bool:
    """Walk the entire AST and return True if any node has the given type."""
    def walk(node):
        if node.type == target_type:
            return True
        for child in node.children:
            if walk(child):
                return True
        return False
    return walk(tree.root_node)


# ─── Python Grammar Canaries ────────────────────────────────────────────────

class TestPythonGrammarCanaries:
    """Verify tree-sitter-python produces expected node types."""

    parser = Parser()
    parser.language = Language(tree_sitter_python.language())

    def test_class_inheritance_uses_argument_list(self):
        """
        Python class bases appear inside 'argument_list' child of 'class_definition'.
        Classifier depends on: ("argument_list", "class_definition") pattern.
        """
        code = b"class Child(Parent): pass"
        tree = self.parser.parse(code)

        parent_col = code.index(b"Parent")
        ancestors = _get_ancestor_types(tree, 0, parent_col)

        assert "argument_list" in ancestors, (
            f"Python grammar no longer uses 'argument_list' for class bases. "
            f"Got ancestors: {ancestors}. Update INHERITANCE_ANCESTOR_PATTERNS['py']."
        )
        assert "class_definition" in ancestors

    def test_function_call_uses_call_node(self):
        """Classifier depends on: CALL_PARENTS["py"] containing "call"."""
        code = b"result = foo(x)"
        tree = self.parser.parse(code)

        foo_col = code.index(b"foo")
        ancestors = _get_ancestor_types(tree, 0, foo_col)

        assert "call" in ancestors, (
            f"Python grammar no longer uses 'call' for function calls. "
            f"Got ancestors: {ancestors}. Update CALL_PARENTS['py']."
        )

    def test_type_annotation_uses_type_node(self):
        """Classifier depends on: TYPE_ANNOTATION_PARENTS["py"] containing "type"."""
        code = b"def foo(x: MyType): pass"
        tree = self.parser.parse(code)

        type_col = code.index(b"MyType")
        ancestors = _get_ancestor_types(tree, 0, type_col)

        assert "type" in ancestors, (
            f"Python grammar no longer uses 'type' for annotations. "
            f"Got ancestors: {ancestors}. Update TYPE_ANNOTATION_PARENTS['py']."
        )

    def test_return_type_field_name(self):
        """
        Python return type: 'type' node is child of function_definition
        with field name 'return_type'.
        """
        code = b"def foo() -> MyType: pass"
        tree = self.parser.parse(code)

        func_node = tree.root_node.children[0]
        assert func_node.type == "function_definition"

        ret_field = func_node.child_by_field_name("return_type")
        assert ret_field is not None, (
            "Python grammar no longer has 'return_type' field on function_definition. "
            "Update return type detection in classify_syntactic_context()."
        )
        assert ret_field.type == "type"

    def test_decorator_uses_decorator_node(self):
        """Classifier depends on: DECORATOR_PARENTS["py"] containing "decorator"."""
        code = b"@my_decorator\ndef foo(): pass"
        tree = self.parser.parse(code)

        dec_col = code.index(b"my_decorator")
        ancestors = _get_ancestor_types(tree, 0, dec_col)

        assert "decorator" in ancestors, (
            f"Python grammar no longer uses 'decorator'. "
            f"Got ancestors: {ancestors}. Update DECORATOR_PARENTS['py']."
        )

    def test_import_uses_import_from_statement(self):
        """Classifier depends on import_node_types containing "import_from_statement"."""
        code = b"from models import User"
        tree = self.parser.parse(code)
        assert _find_node_type_in_tree(tree, "import_from_statement"), (
            "Python grammar no longer uses 'import_from_statement'."
        )


# ─── TypeScript Grammar Canaries ─────────────────────────────────────────────

class TestTypeScriptGrammarCanaries:
    """Verify tree-sitter-typescript produces expected node types."""

    parser = Parser()
    parser.language = Language(tree_sitter_typescript.language_typescript())

    def test_class_extends_uses_extends_clause(self):
        """
        TS class inheritance uses 'extends_clause'.
        Classifier depends on: INHERITANCE_ANCESTOR_PATTERNS["ts"] = [("extends_clause",)]
        """
        code = b"class Child extends Parent {}"
        tree = self.parser.parse(code)

        parent_col = code.index(b"Parent")
        ancestors = _get_ancestor_types(tree, 0, parent_col)

        assert "extends_clause" in ancestors, (
            f"TypeScript grammar no longer uses 'extends_clause' for extends. "
            f"Got ancestors: {ancestors}. Update INHERITANCE_ANCESTOR_PATTERNS['ts']."
        )

    def test_implements_uses_implements_clause(self):
        """Classifier depends on: IMPLEMENTS_ANCESTOR_PATTERNS["ts"] = [("implements_clause",)]"""
        code = b"class Foo implements Bar {}"
        tree = self.parser.parse(code)

        bar_col = code.index(b"Bar")
        ancestors = _get_ancestor_types(tree, 0, bar_col)

        assert "implements_clause" in ancestors, (
            f"TypeScript grammar no longer uses 'implements_clause' for implements. "
            f"Got ancestors: {ancestors}."
        )

    def test_call_uses_call_expression(self):
        """Classifier depends on: CALL_PARENTS["ts"] containing "call_expression"."""
        code = b"const x = foo(y);"
        tree = self.parser.parse(code)

        foo_col = code.index(b"foo")
        ancestors = _get_ancestor_types(tree, 0, foo_col)

        assert "call_expression" in ancestors, (
            f"TypeScript grammar no longer uses 'call_expression'. "
            f"Got ancestors: {ancestors}. Update CALL_PARENTS['ts']."
        )

    def test_type_annotation_uses_type_annotation(self):
        """Classifier depends on: TYPE_ANNOTATION_PARENTS["ts"] containing "type_annotation"."""
        code = b"function foo(x: MyType): void {}"
        tree = self.parser.parse(code)

        type_col = code.index(b"MyType")
        ancestors = _get_ancestor_types(tree, 0, type_col)

        assert "type_annotation" in ancestors, (
            f"TypeScript grammar no longer uses 'type_annotation'. "
            f"Got ancestors: {ancestors}. Update TYPE_ANNOTATION_PARENTS['ts']."
        )

    def test_new_expression_exists(self):
        """TypeScript uses 'new_expression' for constructor calls."""
        code = b"const x = new Foo();"
        tree = self.parser.parse(code)
        assert _find_node_type_in_tree(tree, "new_expression"), (
            "TypeScript grammar no longer uses 'new_expression'."
        )

    def test_return_type_field_name(self):
        """TS return type: type_annotation is child of function_declaration with field 'return_type'."""
        code = b"function foo(): User {}"
        tree = self.parser.parse(code)

        func_node = tree.root_node.children[0]
        assert func_node.type == "function_declaration"

        ret_field = func_node.child_by_field_name("return_type")
        assert ret_field is not None, (
            "TypeScript grammar no longer has 'return_type' field on function_declaration."
        )
        assert ret_field.type == "type_annotation"
