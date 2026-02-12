"""
Tree-sitter Node Type Constants -- Scope Container Mappings

Maps language keys to sets of Tree-sitter AST node types used by the graph
construction pipeline. This module is the single source of truth for
language-specific node type strings.

Consumed by:
  - dependency_tracker.py (Pass 1): CONTAINER_NODE_TYPES for range hydration --
    determining where a function/class definition ends by walking up the AST
    to the nearest container node.
  - syntactic_context_classifier.py (Pass 2): May reference for edge
    classification context.

This module intentionally contains ONLY data (mappings, constants). It has NO
logic and NO imports from other Portcullis modules. This prevents circular
import chains between dependency_tracker.py and syntactic_context_classifier.py.

Grammar Verification:
  All node type strings in this module are verified by canary tests in
  tests/test_grammar_containers.py. If any grammar package renames a node
  type, the canary test will fail BEFORE hydration or classification silently
  degrades.

To add a new language:
  1. pip install tree-sitter-<language>
  2. Parse a sample file with Tree-sitter
  3. Print tree.root_node.sexp() to inspect the actual node types
  4. Add the container types to CONTAINER_NODE_TYPES below
  5. Add canary tests in tests/test_grammar_containers.py
  Do NOT guess -- incorrect node types cause silent hydration failure.
"""

CONTAINER_NODE_TYPES: dict[str, set[str]] = {
    "py": {"function_definition", "class_definition"},
    "ts": {"function_declaration", "method_definition", "class_declaration", "arrow_function"},
    "tsx": {"function_declaration", "method_definition", "class_declaration", "arrow_function"},
    "js": {"function_declaration", "method_definition", "class_declaration", "arrow_function"},
    "jsx": {"function_declaration", "method_definition", "class_declaration", "arrow_function"},
    "java": {"method_declaration", "constructor_declaration", "class_declaration", "interface_declaration"},
    "go": {"function_declaration", "method_declaration", "type_declaration"},
    "rs": {"function_item", "impl_item", "struct_item", "enum_item", "trait_item"},
    "c": {"function_definition", "struct_specifier"},
    "cpp": {"function_definition", "class_specifier", "struct_specifier"},
    "cs": {"method_declaration", "class_declaration", "interface_declaration"},
}


# ─── Contract Surface Constants ──────────────────────────────────────────────
#
# Tree-sitter node types used by syntactic_context_classifier.py (Pass 2) to
# distinguish parameter type annotations and return type annotations from
# body-internal type references. Together, parameter types + return types form
# the "contract surface" of a method — the set of types whose changes break
# downstream callers.
#
# All node type strings are verified against actual grammar output. See
# tests/test_grammar_containers.py for canary tests.


# Tree-sitter node types that represent parameter declarations.
# When a type reference's AST ancestor chain passes through one of these
# nodes, the reference is a parameter type annotation (contract surface).
#
# Verified against:
#   Python:     tree-sitter-python   → typed_parameter, typed_default_parameter
#   TypeScript: tree-sitter-typescript → required_parameter, optional_parameter
#   Java:       tree-sitter-java     → formal_parameter
#   Go:         tree-sitter-go       → parameter_declaration
#   Rust:       tree-sitter-rust     → parameter, self_parameter
#
PARAMETER_NODE_TYPES: dict[str, set[str]] = {
    "py": {
        "typed_parameter",          # def foo(x: int) → wraps "x: int"
        "typed_default_parameter",  # def foo(x: int = 5) → wraps "x: int = 5"
    },
    "ts": {
        "required_parameter",       # constructor(public readonly job: TrackedJob)
        "optional_parameter",       # getChildren(element?: JobTreeItem)
    },
    "tsx": {
        "required_parameter",
        "optional_parameter",
    },
    "js": set(),   # JS has no type annotations
    "jsx": set(),  # JSX has no type annotations
    "java": {
        "formal_parameter",         # void foo(String x)
        "spread_parameter",         # void foo(String... args)
    },
    "go": {
        "parameter_declaration",    # func foo(x int)
    },
    "rs": {
        "parameter",                # fn foo(x: i32)
        "self_parameter",           # fn foo(&self)
    },
    "c": {
        "parameter_declaration",    # void foo(int x)
    },
    "cpp": {
        "parameter_declaration",    # void foo(int x)
        "optional_parameter_declaration",
    },
    "cs": {
        "parameter",                # void Foo(string x)
    },
}


# Tree-sitter node types that represent return type annotations.
# When a type reference's AST ancestor chain passes through one of these
# nodes, the reference is a return type annotation (contract surface).
#
# Note: Java, C#, and C++ return types are positional (type node before method
# name), not wrapped in a dedicated AST node. Detection for those languages
# is deferred to V2 with positional heuristics.
#
RETURN_TYPE_NODE_TYPES: dict[str, set[str]] = {
    "py": set(),   # Python uses "type" node — handled via field name check in classifier
    "ts": set(),   # TS uses "type_annotation" — handled via parent check in classifier
    "tsx": set(),  # Same as TS
    "java": set(), # Positional — deferred to V2
    "go": set(),   # Go return type is direct child of function_declaration — no wrapper
    "rs": set(),   # Rust uses → primitive_type directly — handled via field name in grammar
    "c": set(),    # Positional — deferred to V2
    "cpp": set(),  # Positional — deferred to V2
    "cs": set(),   # Positional — deferred to V2
}


# Function-like node types per language.
# Used by the return type disambiguator: if a type_annotation's direct parent
# is one of these nodes, the annotation is the return type (not a parameter type).
#
FUNCTION_LIKE_NODES: dict[str, set[str]] = {
    "py": {
        "function_definition",
        "async_function_definition",
    },
    "ts": {
        "function_declaration",
        "method_definition",
        "arrow_function",
        "function_signature",
        "method_signature",
        "abstract_method_signature",
    },
    "tsx": {
        "function_declaration",
        "method_definition",
        "arrow_function",
        "function_signature",
        "method_signature",
        "abstract_method_signature",
    },
    "js": {
        "function_declaration",
        "method_definition",
        "arrow_function",
    },
    "jsx": {
        "function_declaration",
        "method_definition",
        "arrow_function",
    },
    "java": {
        "method_declaration",
        "constructor_declaration",
    },
    "go": {
        "function_declaration",
        "method_declaration",
        "func_literal",
    },
    "rs": {
        "function_item",
    },
    "c": {
        "function_definition",
    },
    "cpp": {
        "function_definition",
        "function_declarator",
        "template_declaration",
    },
    "cs": {
        "method_declaration",
        "constructor_declaration",
        "local_function_statement",
    },
}


# Generic type argument/parameter nodes.
# When the ancestor walk hits one of these, BREAK immediately.
# Anything inside a generic (e.g., String in List<String>) is TYPE_REFERENCE
# regardless of whether the generic itself sits in a parameter, return type, or body.
#
# CRITICAL: Do NOT add "generic_type" here. In Tree-sitter, generic_type wraps
# the ENTIRE expression (e.g., List<String>), while type_arguments wraps only
# the angle-bracket portion (<String>). Adding generic_type would cause the
# base type (List) to be misclassified as TYPE_REFERENCE instead of
# PARAMETER_TYPE when it appears as a parameter type.
#
# Verified: type_arguments wraps <String>, NOT List<String>.
#
GENERIC_ARGUMENT_NODES: frozenset[str] = frozenset({
    "type_arguments",   # List<String> → the <String> part (TS, Java, C#, C++)
    "type_parameters",  # class Foo<T> → the <T> part (TS, Java, C#, C++, Rust)
})
