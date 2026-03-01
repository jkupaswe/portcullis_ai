"""Tests for the Tree-sitter parser module.

Validates:
- Parsing own source code (self-hosting / integration)
- Extraction of classes, functions, methods, imports
- Decorator, async, docstring, parameter, return-type extraction
- `_path_to_module()` path → module name conversion
- Edge cases (empty file, syntax errors, nested classes)
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from portcullis_engine.tree_sitter_parser import (
    CodeNode,
    ImportNode,
    TreeSitterParser,
    _is_test_file,
    _is_test_element,
)


# ---------------------------------------------------------------------------
# Integration: parse own source code
# ---------------------------------------------------------------------------

class TestSelfHosting:
    """Parse the portcullis_engine package with its own tree-sitter parser."""

    def test_parse_engine_directory_produces_nodes(self, engine_root: Path):
        """Parsing portcullis_engine/ should yield a significant number of code nodes."""
        parser = TreeSitterParser()
        code_nodes, import_nodes = parser.parse_directory(engine_root, engine_root)

        # We know the engine has ~10 Python files with many classes/functions
        assert len(code_nodes) >= 50, (
            f"Expected >=50 code nodes from the engine source, got {len(code_nodes)}"
        )
        assert len(import_nodes) >= 30, (
            f"Expected >=30 import records from the engine source, got {len(import_nodes)}"
        )

    def test_all_node_kinds_present(self, engine_root: Path):
        """The engine source should contain MODULE, CLASS, FUNCTION, and METHOD nodes."""
        parser = TreeSitterParser()
        code_nodes, _ = parser.parse_directory(engine_root, engine_root)
        kinds = {n.kind for n in code_nodes}
        for expected in ("MODULE", "CLASS", "FUNCTION", "METHOD"):
            assert expected in kinds, f"Expected kind {expected} in parsed nodes"

    def test_qualified_names_are_dotted(self, engine_root: Path):
        """Every non-MODULE node should have a dotted qualified name."""
        parser = TreeSitterParser()
        code_nodes, _ = parser.parse_directory(engine_root, engine_root)
        for n in code_nodes:
            if n.kind != "MODULE":
                assert "." in n.qualified_name, (
                    f"{n.name} ({n.kind}) has no dotted qualified_name: {n.qualified_name}"
                )


# ---------------------------------------------------------------------------
# Unit: parse a controlled sample file
# ---------------------------------------------------------------------------

class TestParseSampleFile:
    """Parse the sample file fixture and validate extraction details."""

    def test_module_node_created(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        modules = [n for n in nodes if n.kind == "MODULE"]
        assert len(modules) == 1
        assert modules[0].name == "sample"

    def test_module_docstring(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        mod = [n for n in nodes if n.kind == "MODULE"][0]
        assert mod.docstring is not None
        assert "Module docstring" in mod.docstring

    def test_classes_extracted(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "Animal" in class_names
        assert "Dog" in class_names

    def test_class_docstring(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        animal = [n for n in nodes if n.name == "Animal"][0]
        assert animal.docstring is not None
        assert "base animal" in animal.docstring

    def test_class_inheritance(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        dog = [n for n in nodes if n.name == "Dog"][0]
        assert "Animal" in dog.base_classes

    def test_methods_extracted(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        methods = [n for n in nodes if n.kind == "METHOD"]
        method_names = {m.name for m in methods}
        assert "__init__" in method_names
        assert "speak" in method_names

    def test_function_extracted(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        func_names = {f.name for f in funcs}
        assert "standalone_function" in func_names

    def test_function_parameters(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        fn = [n for n in nodes if n.name == "standalone_function"][0]
        assert "x" in fn.parameters
        assert "y" in fn.parameters

    def test_function_return_type(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        fn = [n for n in nodes if n.name == "standalone_function"][0]
        assert fn.return_type == "int"

    def test_function_docstring(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        fn = [n for n in nodes if n.name == "standalone_function"][0]
        assert fn.docstring is not None
        assert "Add two numbers" in fn.docstring

    def test_async_function_detected(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        async_fn = [n for n in nodes if n.name == "async_helper"][0]
        assert async_fn.is_async is True

    def test_async_method_detected(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        fetch = [n for n in nodes if n.name == "fetch"][0]
        assert fetch.is_async is True

    def test_decorator_extracted(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        breed = [n for n in nodes if n.name == "breed"][0]
        assert "property" in breed.decorators

    def test_imports_extracted(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        _, imports = parser.parse_file(sample_py_file, tmp_path)
        assert len(imports) >= 2  # At least bare imports
        modules_imported = {imp.module for imp in imports}
        assert "os" in modules_imported
        assert "sys" in modules_imported

    def test_from_import_captures_names(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        _, imports = parser.parse_file(sample_py_file, tmp_path)
        # Verify the imported names appear somewhere in the import records
        all_modules = {imp.module for imp in imports}
        all_names = set()
        for imp in imports:
            all_names.update(imp.names)
            all_names.add(imp.module)
        # Path and List/Optional should appear either as module or in names
        assert "Path" in all_names or "pathlib" in all_modules
        assert "Optional" in all_names or "typing" in all_modules


# ---------------------------------------------------------------------------
# Unit: _path_to_module()
# ---------------------------------------------------------------------------

class TestPathToModule:
    """Test the static helper that converts file paths to Python module names."""

    @pytest.mark.parametrize(
        "rel_path, expected",
        [
            ("foo.py", "foo"),
            ("src/foo/bar.py", "src.foo.bar"),
            ("src/foo/__init__.py", "src.foo"),
            ("a/b/c/d.py", "a.b.c.d"),
            ("single.py", "single"),
            ("pkg/__init__.py", "pkg"),
        ],
    )
    def test_conversion(self, rel_path: str, expected: str):
        assert TreeSitterParser._path_to_module(rel_path) == expected


# ---------------------------------------------------------------------------
# Unit: _clean_docstring()
# ---------------------------------------------------------------------------

class TestCleanDocstring:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ('"""hello"""', "hello"),
            ("'''hello'''", "hello"),
            ('"""  spaced  """', "spaced"),
            ("no quotes", "no quotes"),
        ],
    )
    def test_clean(self, raw: str, expected: str):
        assert TreeSitterParser._clean_docstring(raw) == expected


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_file(self, tmp_path: Path):
        p = tmp_path / "empty.py"
        p.write_text("")
        parser = TreeSitterParser()
        nodes, imports = parser.parse_file(p, tmp_path)
        # Should still have a MODULE node
        assert len(nodes) == 1
        assert nodes[0].kind == "MODULE"
        assert len(imports) == 0

    def test_syntax_error_file(self, tmp_path: Path):
        p = tmp_path / "bad.py"
        p.write_text("def broken(\n")
        parser = TreeSitterParser()
        # tree-sitter is error-tolerant; should not crash
        nodes, imports = parser.parse_file(p, tmp_path)
        assert isinstance(nodes, list)

    def test_binary_file_skipped(self, tmp_path: Path):
        p = tmp_path / "binary.py"
        p.write_bytes(b"\x00\x01\x02\x03")
        parser = TreeSitterParser()
        nodes, imports = parser.parse_file(p, tmp_path)
        # Should return something (possibly MODULE only or empty)
        assert isinstance(nodes, list)

    def test_nested_class(self, tmp_path: Path):
        code = textwrap.dedent("""\
            class Outer:
                class Inner:
                    def method(self):
                        pass
        """)
        p = tmp_path / "nested.py"
        p.write_text(code)
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(p, tmp_path)
        names = {n.name for n in nodes}
        assert "Outer" in names
        assert "Inner" in names
        assert "method" in names

    def test_no_python_files_in_empty_dir(self, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, imports = parser.parse_directory(tmp_path, tmp_path)
        assert nodes == []
        assert imports == []

    def test_line_numbers_reasonable(self, sample_py_file: Path, tmp_path: Path):
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        for n in nodes:
            assert n.start_line >= 0
            assert n.end_line >= n.start_line


# ---------------------------------------------------------------------------
# is_test detection
# ---------------------------------------------------------------------------

class TestIsTestDetection:
    """Validate that test files and test elements are correctly detected."""

    @pytest.mark.parametrize(
        "path, expected",
        [
            ("tests/test_foo.py", True),
            ("tests/conftest.py", True),
            ("test/test_bar.py", True),
            ("src/testing/helpers.py", True),
            ("foo_test.py", True),
            ("src/module.py", False),
            ("src/utils/helpers.py", False),
            ("tests_not_a_dir.py", False),
        ],
    )
    def test_is_test_file(self, path: str, expected: bool):
        assert _is_test_file(path) is expected

    @pytest.mark.parametrize(
        "name, kind, parent_is_test, expected",
        [
            ("test_something", "FUNCTION", False, True),
            ("test_method", "METHOD", False, True),
            ("TestMyClass", "CLASS", False, True),
            ("helper", "FUNCTION", True, True),
            ("MyClass", "CLASS", True, True),
            ("helper", "FUNCTION", False, False),
            ("MyClass", "CLASS", False, False),
        ],
    )
    def test_is_test_element(self, name: str, kind: str, parent_is_test: bool, expected: bool):
        assert _is_test_element(name, kind, parent_is_test) is expected

    def test_test_file_nodes_marked(self, tmp_path: Path):
        """Nodes from a test file should have is_test=True."""
        code = textwrap.dedent("""\
            import pytest

            class TestWidget:
                def test_create(self):
                    pass

                def helper(self):
                    pass

            def test_standalone():
                pass
        """)
        test_dir = tmp_path / "tests"
        test_dir.mkdir()
        p = test_dir / "test_widget.py"
        p.write_text(code)
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(p, tmp_path)
        for n in nodes:
            assert n.is_test is True, f"{n.name} ({n.kind}) should be is_test=True"

    def test_non_test_file_nodes_not_marked(self, sample_py_file: Path, tmp_path: Path):
        """Nodes from a regular file should have is_test=False."""
        parser = TreeSitterParser()
        nodes, _ = parser.parse_file(sample_py_file, tmp_path)
        for n in nodes:
            assert n.is_test is False, f"{n.name} ({n.kind}) should be is_test=False"
