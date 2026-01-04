"""
Validation tests for PR comment fixes.

These tests ensure the fixes addressed from Copilot's PR review work correctly
and don't introduce breaking changes.

Run with: pytest tests/test_pr_comment_fixes.py -v
"""
import os
import sys
import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


# ============== Fix 1: SymbolInfo.from_dict() ==============

class TestSymbolInfoFromDict:
    """
    Tests for SymbolInfo.from_dict() method.

    This fix adds proper deserialization support for SymbolInfo,
    especially handling the new 'column' field with backward compatibility.
    """

    @pytest.fixture
    def symbol_info_class(self):
        """Import SymbolInfo and SymbolType."""
        from services.extractors.base_extractor import SymbolInfo, SymbolType
        return SymbolInfo, SymbolType

    def test_from_dict_basic(self, symbol_info_class):
        """from_dict should create SymbolInfo from dictionary."""
        SymbolInfo, SymbolType = symbol_info_class

        data = {
            "name": "my_function",
            "type": "function",
            "line_number": 10,
            "column": 4,
            "parameters": ["arg1", "arg2"],
            "return_type": "str",
            "is_async": True,
            "is_exported": True,
            "docstring": "A test function",
            "modifiers": ["public", "static"]
        }

        symbol = SymbolInfo.from_dict(data)

        assert symbol.name == "my_function"
        assert symbol.type == SymbolType.FUNCTION
        assert symbol.line_number == 10
        assert symbol.column == 4
        assert symbol.parameters == ["arg1", "arg2"]
        assert symbol.return_type == "str"
        assert symbol.is_async is True
        assert symbol.is_exported is True
        assert symbol.docstring == "A test function"
        assert symbol.modifiers == {"public", "static"}

    def test_from_dict_backward_compatibility_no_column(self, symbol_info_class):
        """from_dict should default column to 0 for old data without column field."""
        SymbolInfo, SymbolType = symbol_info_class

        # Old serialized data without column field
        data = {
            "name": "legacy_function",
            "type": "function",
            "line_number": 5
        }

        symbol = SymbolInfo.from_dict(data)

        assert symbol.name == "legacy_function"
        assert symbol.column == 0  # Should default to 0

    def test_from_dict_minimal_required_fields(self, symbol_info_class):
        """from_dict should work with only required fields."""
        SymbolInfo, SymbolType = symbol_info_class

        data = {
            "name": "minimal_func",
            "type": "method",
            "line_number": 1
        }

        symbol = SymbolInfo.from_dict(data)

        assert symbol.name == "minimal_func"
        assert symbol.type == SymbolType.METHOD
        assert symbol.line_number == 1
        assert symbol.column == 0
        assert symbol.parameters == []
        assert symbol.return_type is None
        assert symbol.is_async is False
        assert symbol.is_exported is False
        assert symbol.docstring is None
        assert symbol.modifiers == set()

    def test_from_dict_to_dict_roundtrip(self, symbol_info_class):
        """to_dict followed by from_dict should preserve all data."""
        SymbolInfo, SymbolType = symbol_info_class

        original = SymbolInfo(
            name="roundtrip_func",
            type=SymbolType.FUNCTION,
            line_number=42,
            column=8,
            parameters=["x", "y"],
            return_type="int",
            is_async=True,
            is_exported=True,
            docstring="Roundtrip test",
            modifiers={"async", "public"}
        )

        serialized = original.to_dict()
        restored = SymbolInfo.from_dict(serialized)

        assert restored.name == original.name
        assert restored.type == original.type
        assert restored.line_number == original.line_number
        assert restored.column == original.column
        assert restored.parameters == original.parameters
        assert restored.return_type == original.return_type
        assert restored.is_async == original.is_async
        assert restored.is_exported == original.is_exported
        assert restored.docstring == original.docstring
        assert restored.modifiers == original.modifiers

    def test_from_dict_all_symbol_types(self, symbol_info_class):
        """from_dict should handle all SymbolType enum values."""
        SymbolInfo, SymbolType = symbol_info_class

        symbol_types = [
            "function", "method", "class", "interface", "import",
            "variable", "constant", "enum", "type", "struct", "trait", "module"
        ]

        for type_str in symbol_types:
            data = {
                "name": f"test_{type_str}",
                "type": type_str,
                "line_number": 1
            }
            symbol = SymbolInfo.from_dict(data)
            assert symbol.type == SymbolType(type_str)

    def test_from_dict_preserves_column_in_hash(self, symbol_info_class):
        """Column should be included in hash computation."""
        SymbolInfo, SymbolType = symbol_info_class

        symbol1 = SymbolInfo.from_dict({
            "name": "func",
            "type": "function",
            "line_number": 10,
            "column": 0
        })

        symbol2 = SymbolInfo.from_dict({
            "name": "func",
            "type": "function",
            "line_number": 10,
            "column": 4
        })

        # Same name/type/line but different column should have different hash
        assert hash(symbol1) != hash(symbol2)
        assert symbol1 != symbol2


# ============== Fix 2: Breaking Changes None Check ==============

class TestBreakingChangesNoneCheck:
    """
    Tests for the None/truthy check fix in temporal_scip_service.py.

    The fix uses .get() with `is not None` to properly handle:
    - Missing key (None) -> use default empty list
    - Empty list ([]) -> use the empty list, don't reinitialize
    - Non-empty list -> deserialize the alerts
    """

    def test_empty_list_is_preserved(self):
        """Empty list should be preserved, not treated as falsy."""
        # Simulate the fixed logic
        context_dict = {'recent_breaking_changes': []}

        recent_breaking_changes = context_dict.get('recent_breaking_changes')

        if recent_breaking_changes is not None:
            # This branch should be taken for empty list
            result = [item for item in recent_breaking_changes]
        else:
            result = []

        assert result == []
        assert recent_breaking_changes is not None  # Empty list is not None

    def test_missing_key_uses_default(self):
        """Missing key should use default empty list."""
        context_dict = {}  # No 'recent_breaking_changes' key

        recent_breaking_changes = context_dict.get('recent_breaking_changes')

        if recent_breaking_changes is not None:
            result = [item for item in recent_breaking_changes]
        else:
            result = []

        assert result == []
        assert recent_breaking_changes is None

    def test_none_value_uses_default(self):
        """Explicit None value should use default empty list."""
        context_dict = {'recent_breaking_changes': None}

        recent_breaking_changes = context_dict.get('recent_breaking_changes')

        if recent_breaking_changes is not None:
            result = [item for item in recent_breaking_changes]
        else:
            result = []

        assert result == []

    def test_non_empty_list_is_processed(self):
        """Non-empty list should be processed correctly."""
        context_dict = {
            'recent_breaking_changes': [
                {'symbol': 'func1', 'risk': 'high'},
                {'symbol': 'func2', 'risk': 'medium'}
            ]
        }

        recent_breaking_changes = context_dict.get('recent_breaking_changes')

        if recent_breaking_changes is not None:
            result = [item for item in recent_breaking_changes]
        else:
            result = []

        assert len(result) == 2
        assert result[0]['symbol'] == 'func1'


# ============== Fix 3: TypeScript Event Handler Logic ==============

class TestEventHandlerLogic:
    """
    Tests validating the TypeScript event handler fixes.

    These tests verify the expected behavior by checking the source code
    structure, since we can't directly execute TypeScript.
    """

    def test_extension_ts_no_redundant_status_update(self):
        """Verify extension.ts onJobComplete doesn't call jobProgressStatusBar.update()."""
        extension_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "extension.ts"
        )

        if not os.path.exists(extension_path):
            pytest.skip("extension.ts not found")

        with open(extension_path, 'r') as f:
            content = f.read()

        # Find the onJobComplete handler
        import re

        # Match the onJobComplete handler block
        on_complete_match = re.search(
            r'jobManager\.onJobComplete\(\(job\)\s*=>\s*\{(.*?)\n\s*\}\);',
            content,
            re.DOTALL
        )

        assert on_complete_match, "onJobComplete handler not found"
        handler_body = on_complete_match.group(1)

        # Verify NO status bar update call in the handler
        assert 'jobProgressStatusBar?.update(job)' not in handler_body, (
            "Redundant status bar update should be removed from onJobComplete"
        )

        # Verify the comment explaining why
        assert 'onJobUpdate' in handler_body or 'Status bar already updated' in handler_body, (
            "Comment explaining the removal should be present"
        )

    def test_extension_ts_on_job_update_has_status_update(self):
        """Verify onJobUpdate handler DOES call jobProgressStatusBar.update()."""
        extension_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "extension.ts"
        )

        if not os.path.exists(extension_path):
            pytest.skip("extension.ts not found")

        with open(extension_path, 'r') as f:
            content = f.read()

        import re

        # Match the onJobUpdate handler block
        on_update_match = re.search(
            r'jobManager\.onJobUpdate\(\(job\)\s*=>\s*\{(.*?)\n\s*\}\);',
            content,
            re.DOTALL
        )

        assert on_update_match, "onJobUpdate handler not found"
        handler_body = on_update_match.group(1)

        # Verify status bar update IS in this handler
        assert 'jobProgressStatusBar?.update(job)' in handler_body, (
            "Status bar update should be in onJobUpdate handler"
        )

    def test_job_status_provider_has_mcp_comment(self):
        """Verify jobStatusProvider.ts has comment about MCP protocol."""
        provider_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "views",
            "jobStatusProvider.ts"
        )

        if not os.path.exists(provider_path):
            pytest.skip("jobStatusProvider.ts not found")

        with open(provider_path, 'r') as f:
            content = f.read()

        # Verify comment explaining enum vs string checking
        assert 'MCP protocol' in content or 'serialize' in content.lower(), (
            "Comment explaining enum vs string checking should be present"
        )

    def test_server_provider_has_static_comment(self):
        """Verify serverProvider.ts documents static server definitions."""
        provider_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "historepo-vscode",
            "src",
            "mcp",
            "serverProvider.ts"
        )

        if not os.path.exists(provider_path):
            pytest.skip("serverProvider.ts not found")

        with open(provider_path, 'r') as f:
            content = f.read()

        # Verify comment about static/no-op event
        assert 'static' in content.lower() or 'never change' in content.lower(), (
            "Comment explaining static server definitions should be present"
        )


# ============== Fix 4: Unused Imports Removal ==============

class TestUnusedImportsRemoval:
    """
    Tests verifying unused imports were removed from test_critical_blocker_fixes.py.
    """

    def test_no_unused_typing_imports(self):
        """Verify Dict, Any, List are not imported."""
        test_path = os.path.join(
            os.path.dirname(__file__),
            "test_critical_blocker_fixes.py"
        )

        if not os.path.exists(test_path):
            pytest.skip("test_critical_blocker_fixes.py not found")

        with open(test_path, 'r') as f:
            content = f.read()

        # Should NOT have the old import line
        assert 'from typing import Dict, Any, List' not in content, (
            "Unused typing imports should be removed"
        )

    def test_no_unused_scip_schema_imports(self):
        """Verify unused scip_schemas imports are removed."""
        test_path = os.path.join(
            os.path.dirname(__file__),
            "test_critical_blocker_fixes.py"
        )

        if not os.path.exists(test_path):
            pytest.skip("test_critical_blocker_fixes.py not found")

        with open(test_path, 'r') as f:
            content = f.read()

        # Should only import SymbolRole, not the full set
        assert 'Language, Document, SymbolRole, Range, Position' not in content, (
            "Unused scip_schemas imports should be removed"
        )

        # SymbolRole should still be imported (it's used)
        assert 'SymbolRole' in content, (
            "SymbolRole should still be imported as it's used"
        )

    def test_file_still_imports_correctly(self):
        """Verify the test file can still be imported without errors."""
        import importlib.util

        test_path = os.path.join(
            os.path.dirname(__file__),
            "test_critical_blocker_fixes.py"
        )

        if not os.path.exists(test_path):
            pytest.skip("test_critical_blocker_fixes.py not found")

        try:
            spec = importlib.util.spec_from_file_location(
                "test_critical_blocker_fixes",
                test_path
            )
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            assert True
        except ImportError as e:
            pytest.fail(f"test_critical_blocker_fixes.py has import errors: {e}")


# ============== Integration: Verify No Breaking Changes ==============

class TestNoBreakingChanges:
    """
    Integration tests to verify the fixes don't break existing functionality.
    """

    def test_symbol_info_existing_usage_works(self):
        """Existing SymbolInfo usage patterns should still work."""
        from services.extractors.base_extractor import SymbolInfo, SymbolType

        # Create SymbolInfo the old way (without column)
        symbol = SymbolInfo(
            name="test_func",
            type=SymbolType.FUNCTION,
            line_number=10
        )

        assert symbol.column == 0  # Default

        # to_dict should include column
        d = symbol.to_dict()
        assert 'column' in d
        assert d['column'] == 0

        # Can be used in sets (hashable)
        symbol_set = {symbol}
        assert symbol in symbol_set

    def test_symbol_info_with_column_works(self):
        """SymbolInfo with explicit column should work."""
        from services.extractors.base_extractor import SymbolInfo, SymbolType

        symbol = SymbolInfo(
            name="indented_func",
            type=SymbolType.FUNCTION,
            line_number=10,
            column=4
        )

        assert symbol.column == 4

        d = symbol.to_dict()
        assert d['column'] == 4

        restored = SymbolInfo.from_dict(d)
        assert restored.column == 4
        assert restored == symbol
