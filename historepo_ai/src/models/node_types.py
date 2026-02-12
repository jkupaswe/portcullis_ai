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
