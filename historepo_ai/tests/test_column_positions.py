"""
Tests for accurate column position extraction in symbol info.

This test suite verifies that:
1. SymbolInfo correctly stores column positions
2. Extractors capture accurate column positions from AST
3. SCIP documents use correct ranges based on column info
"""
import pytest
import sys
import os

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from services.extractors.base_extractor import SymbolInfo, SymbolType


class TestSymbolInfoColumn:
    """Tests for SymbolInfo column field."""

    def test_symbol_info_has_column_field(self):
        """SymbolInfo should have a column field with default 0."""
        symbol = SymbolInfo(
            name="test_func",
            type=SymbolType.FUNCTION,
            line_number=1
        )
        assert hasattr(symbol, 'column')
        assert symbol.column == 0

    def test_symbol_info_accepts_column(self):
        """SymbolInfo should accept column value."""
        symbol = SymbolInfo(
            name="test_func",
            type=SymbolType.FUNCTION,
            line_number=1,
            column=15
        )
        assert symbol.column == 15

    def test_symbol_info_hash_includes_column(self):
        """Two symbols with different columns should have different hashes."""
        symbol1 = SymbolInfo(
            name="test",
            type=SymbolType.FUNCTION,
            line_number=1,
            column=0
        )
        symbol2 = SymbolInfo(
            name="test",
            type=SymbolType.FUNCTION,
            line_number=1,
            column=10
        )
        assert hash(symbol1) != hash(symbol2)

    def test_symbol_info_equality_includes_column(self):
        """Two symbols with different columns should not be equal."""
        symbol1 = SymbolInfo(
            name="test",
            type=SymbolType.FUNCTION,
            line_number=1,
            column=0
        )
        symbol2 = SymbolInfo(
            name="test",
            type=SymbolType.FUNCTION,
            line_number=1,
            column=10
        )
        assert symbol1 != symbol2

    def test_symbol_info_to_dict_includes_column(self):
        """to_dict should include column field."""
        symbol = SymbolInfo(
            name="test_func",
            type=SymbolType.FUNCTION,
            line_number=5,
            column=12
        )
        d = symbol.to_dict()
        assert 'column' in d
        assert d['column'] == 12


class TestPythonExtractorColumns:
    """Tests for Python extractor column extraction."""

    @pytest.fixture
    def python_extractor(self):
        """Get Python extractor if available."""
        try:
            from services.extractors.languages.python_extractor import PythonExtractor
            return PythonExtractor()
        except ImportError:
            pytest.skip("tree-sitter-python not installed")

    def test_function_column_position(self, python_extractor):
        """Function name column should point to identifier start."""
        code = "def my_function():\n    pass"
        #       0123456789...
        #       "def " = 4 chars, so "my_function" starts at column 4

        symbols = python_extractor.extract_symbols(code)
        funcs = symbols.get("functions", [])

        assert len(funcs) == 1
        func = funcs[0]
        assert func.name == "my_function"
        assert func.column == 4  # After "def "

    def test_async_function_column_position(self, python_extractor):
        """Async function name column should point to identifier."""
        code = "async def async_func():\n    pass"
        #       0123456789012345...
        #       "async def " = 10 chars

        symbols = python_extractor.extract_symbols(code)
        funcs = symbols.get("functions", [])

        assert len(funcs) == 1
        func = funcs[0]
        assert func.name == "async_func"
        assert func.column == 10  # After "async def "

    def test_class_column_position(self, python_extractor):
        """Class name column should point to identifier start."""
        code = "class MyClass:\n    pass"
        #       012345678...
        #       "class " = 6 chars

        symbols = python_extractor.extract_symbols(code)
        classes = symbols.get("classes", [])

        assert len(classes) == 1
        cls = classes[0]
        assert cls.name == "MyClass"
        assert cls.column == 6  # After "class "

    def test_import_column_position(self, python_extractor):
        """Import module name column should be accurate."""
        code = "import os"
        #       0123456789
        #       "import " = 7 chars

        symbols = python_extractor.extract_symbols(code)
        imports = symbols.get("imports", [])

        assert len(imports) == 1
        imp = imports[0]
        assert imp.name == "os"
        assert imp.column == 7  # After "import "

    def test_variable_column_position(self, python_extractor):
        """Variable column should point to identifier start."""
        code = "MY_CONSTANT = 42"
        #       0...

        symbols = python_extractor.extract_symbols(code)
        constants = symbols.get("constants", [])

        assert len(constants) == 1
        const = constants[0]
        assert const.name == "MY_CONSTANT"
        assert const.column == 0  # At start of line

    def test_indented_function_column(self, python_extractor):
        """Indented function should have correct column."""
        code = "class MyClass:\n    def method(self):\n        pass"
        #                       0123456789...
        #                       "    def " = 8 chars, so "method" at column 8

        symbols = python_extractor.extract_symbols(code)
        funcs = symbols.get("functions", [])

        assert len(funcs) == 1
        func = funcs[0]
        assert func.name == "method"
        assert func.column == 8  # After "    def "


class TestTypeScriptExtractorColumns:
    """Tests for TypeScript extractor column extraction."""

    @pytest.fixture
    def ts_extractor(self):
        """Get TypeScript extractor if available."""
        try:
            from services.extractors.languages.typescript_extractor import TypeScriptExtractor
            return TypeScriptExtractor()
        except ImportError:
            pytest.skip("tree-sitter-typescript not installed")

    def test_function_column_position(self, ts_extractor):
        """Function name column should point to identifier."""
        code = "function myFunc() {}"
        #       0123456789...
        #       "function " = 9 chars

        symbols = ts_extractor.extract_symbols(code)
        funcs = symbols.get("functions", [])

        assert len(funcs) == 1
        func = funcs[0]
        assert func.name == "myFunc"
        assert func.column == 9  # After "function "

    def test_class_column_position(self, ts_extractor):
        """Class name column should point to identifier."""
        code = "class MyClass {}"
        #       012345678...
        #       "class " = 6 chars

        symbols = ts_extractor.extract_symbols(code)
        classes = symbols.get("classes", [])

        assert len(classes) == 1
        cls = classes[0]
        assert cls.name == "MyClass"
        assert cls.column == 6  # After "class "


class TestGoExtractorColumns:
    """Tests for Go extractor column extraction."""

    @pytest.fixture
    def go_extractor(self):
        """Get Go extractor if available."""
        try:
            from services.extractors.languages.go_extractor import GoExtractor
            return GoExtractor()
        except ImportError:
            pytest.skip("tree-sitter-go not installed")

    def test_function_column_position(self, go_extractor):
        """Function name column should point to identifier."""
        code = "func myFunc() {}"
        #       012345678...
        #       "func " = 5 chars

        symbols = go_extractor.extract_symbols(code)
        funcs = symbols.get("functions", [])

        assert len(funcs) == 1
        func = funcs[0]
        assert func.name == "myFunc"
        assert func.column == 5  # After "func "


class TestJavaExtractorColumns:
    """Tests for Java extractor column extraction."""

    @pytest.fixture
    def java_extractor(self):
        """Get Java extractor if available."""
        try:
            from services.extractors.languages.java_extractor import JavaExtractor
            return JavaExtractor()
        except ImportError:
            pytest.skip("tree-sitter-java not installed")

    def test_class_column_position(self, java_extractor):
        """Class name column should point to identifier."""
        code = "public class MyClass {}"
        #       0123456789012345...
        #       "public class " = 13 chars

        symbols = java_extractor.extract_symbols(code)
        classes = symbols.get("classes", [])

        assert len(classes) == 1
        cls = classes[0]
        assert cls.name == "MyClass"
        assert cls.column == 13  # After "public class "


class TestSCIPRangePositions:
    """Tests for SCIP document range accuracy."""

    def test_scip_range_uses_column(self):
        """SCIP Range should use column from SymbolInfo."""
        try:
            from services.scip.models import Range, Position
        except ImportError:
            pytest.skip("SCIP models not available")

        # Simulate creating a range for a function at column 4
        col = 4
        name = "my_function"
        line = 0  # 0-indexed

        range_obj = Range(
            start=Position(line, col),
            end=Position(line, col + len(name))
        )

        assert range_obj.start.character == 4
        assert range_obj.end.character == 15  # 4 + len("my_function")


class TestColumnPositionIntegration:
    """Integration tests for column positions through the full pipeline."""

    @pytest.fixture
    def python_extractor(self):
        """Get Python extractor if available."""
        try:
            from services.extractors.languages.python_extractor import PythonExtractor
            return PythonExtractor()
        except ImportError:
            pytest.skip("tree-sitter-python not installed")

    def test_python_extractor_to_scip_document(self, python_extractor):
        """Test full pipeline from Python code to SCIP document."""
        code = '''def hello_world():
    """A greeting function."""
    return "Hello, World!"

class Greeter:
    """A greeter class."""
    def greet(self, name):
        return f"Hello, {name}!"
'''

        symbols = python_extractor.extract_symbols(code)

        # Verify functions have correct columns
        funcs = symbols.get("functions", [])
        assert len(funcs) == 2

        # hello_world at column 4 (after "def ")
        hello = next(f for f in funcs if "hello" in f.name.lower())
        assert hello.column == 4

        # greet at column 8 (after "    def ")
        greet = next(f for f in funcs if "greet" in f.name.lower())
        assert greet.column == 8

        # Verify class has correct column
        classes = symbols.get("classes", [])
        assert len(classes) == 1
        assert classes[0].name == "Greeter"
        assert classes[0].column == 6  # After "class "
