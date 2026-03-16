"""Tests for the TypeScript/JavaScript tree-sitter parser.

Validates:
- Extraction of classes, interfaces, enums, functions, methods, arrow functions
- Import statement extraction (named, default, namespace, side-effect)
- Heritage (extends/implements) extraction
- Async detection, parameter extraction, return type extraction
- `_path_to_module()` path → dotted module conversion
- `_is_test_file()` test file detection for TS/JS paths
- TSX grammar selection for .tsx/.jsx files
- Export statement unwrapping
- Edge cases (empty file, syntax errors, directory scanning)
- Language field = "typescript" on all output nodes
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from portcullis_engine.tree_sitter_parser_ts import (
    TreeSitterParserTS,
    _is_test_file,
    _is_test_element,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_ts_dir() -> Path:
    """Path to the sample TypeScript fixture directory."""
    return Path(__file__).resolve().parent / "fixtures" / "sample_ts"


@pytest.fixture
def sample_ts_file(sample_ts_dir: Path) -> Path:
    """Path to the main sample TS file."""
    return sample_ts_dir / "models.ts"


@pytest.fixture
def sample_tsx_file(sample_ts_dir: Path) -> Path:
    """Path to the sample TSX file."""
    return sample_ts_dir / "component.tsx"


# ---------------------------------------------------------------------------
# Integration: parse sample directory
# ---------------------------------------------------------------------------

class TestParseDirectory:
    """Parse the fixture directory and validate overall output."""

    def test_directory_produces_nodes(self, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        code_nodes, import_nodes = parser.parse_directory(sample_ts_dir, sample_ts_dir)
        # 4 files → at least 4 MODULE nodes + classes/functions/etc.
        assert len(code_nodes) >= 10, (
            f"Expected >=10 code nodes from TS fixtures, got {len(code_nodes)}"
        )
        assert len(import_nodes) >= 2, (
            f"Expected >=2 import records, got {len(import_nodes)}"
        )

    def test_all_node_kinds_present(self, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        code_nodes, _ = parser.parse_directory(sample_ts_dir, sample_ts_dir)
        kinds = {n.kind for n in code_nodes}
        for expected in ("MODULE", "CLASS", "FUNCTION", "METHOD"):
            assert expected in kinds, f"Expected kind {expected} in parsed nodes"

    def test_all_nodes_have_typescript_language(self, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        code_nodes, import_nodes = parser.parse_directory(sample_ts_dir, sample_ts_dir)
        for n in code_nodes:
            assert n.language == "typescript", (
                f"CodeNode {n.name} has language={n.language!r}, expected 'typescript'"
            )
        for imp in import_nodes:
            assert imp.language == "typescript", (
                f"ImportNode {imp.module} has language={imp.language!r}, expected 'typescript'"
            )


# ---------------------------------------------------------------------------
# Unit: parse models.ts — structural extraction
# ---------------------------------------------------------------------------

class TestParseModelsFile:
    """Parse models.ts and validate individual extraction details."""

    def test_module_node_created(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        modules = [n for n in nodes if n.kind == "MODULE"]
        assert len(modules) == 1
        assert modules[0].name == "models"
        assert modules[0].qualified_name == "models"

    def test_classes_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "BaseEntity" in class_names
        assert "User" in class_names

    def test_interfaces_extracted_as_class(self, sample_ts_file: Path, sample_ts_dir: Path):
        """Interfaces should be extracted with kind=CLASS (per design D1)."""
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "Serializable" in class_names
        assert "Repository" in class_names

    def test_enum_extracted_as_class(self, sample_ts_file: Path, sample_ts_dir: Path):
        """Enums should be extracted with kind=CLASS (per design D1)."""
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "Status" in class_names

    def test_class_inheritance(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        user = [n for n in nodes if n.name == "User" and n.kind == "CLASS"][0]
        assert "BaseEntity" in user.base_classes
        assert "Serializable" in user.base_classes

    def test_interface_extends(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        repo = [n for n in nodes if n.name == "Repository" and n.kind == "CLASS"][0]
        assert "Serializable" in repo.base_classes

    def test_methods_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        methods = [n for n in nodes if n.kind == "METHOD"]
        method_names = {m.name for m in methods}
        assert "getId" in method_names
        assert "serialize" in method_names
        assert "fetchProfile" in method_names

    def test_functions_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        func_names = {f.name for f in funcs}
        assert "createUser" in func_names
        assert "loadUsers" in func_names

    def test_arrow_functions_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        """Arrow functions assigned to const/let should be extracted as FUNCTION."""
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        func_names = {f.name for f in funcs}
        assert "processUser" in func_names
        assert "fetchAndProcess" in func_names
        assert "internalHelper" in func_names

    def test_generator_function_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        func_names = {f.name for f in funcs}
        assert "generateIds" in func_names

    def test_async_function_detected(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        load = [n for n in nodes if n.name == "loadUsers"][0]
        assert load.is_async is True

    def test_async_method_detected(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fetch = [n for n in nodes if n.name == "fetchProfile"][0]
        assert fetch.is_async is True

    def test_async_arrow_function_detected(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "fetchAndProcess"][0]
        assert fn.is_async is True

    def test_non_async_function_not_flagged(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "createUser"][0]
        assert fn.is_async is False

    def test_function_parameters(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "createUser"][0]
        assert "name" in fn.parameters
        assert "id" in fn.parameters

    def test_method_parameters(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "fetchProfile"][0]
        assert "url" in fn.parameters

    def test_rest_parameters(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "fetchAndProcess"][0]
        assert any(p.startswith("...") for p in fn.parameters), (
            f"Expected rest parameter in {fn.parameters}"
        )

    def test_return_type_extracted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        fn = [n for n in nodes if n.name == "createUser"][0]
        assert fn.return_type is not None
        assert "User" in fn.return_type

    def test_qualified_names_are_dotted(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        for n in nodes:
            if n.kind != "MODULE":
                assert "." in n.qualified_name, (
                    f"{n.name} ({n.kind}) has no dotted qualified_name: {n.qualified_name}"
                )

    def test_line_numbers_reasonable(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_ts_file, sample_ts_dir)
        for n in nodes:
            assert n.start_line >= 0
            assert n.end_line >= n.start_line


# ---------------------------------------------------------------------------
# Unit: import extraction
# ---------------------------------------------------------------------------

class TestImportExtraction:
    """Validate import node creation from models.ts."""

    def test_named_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        events_imports = [i for i in imports if i.module == "events"]
        assert len(events_imports) == 1
        assert "EventEmitter" in events_imports[0].names

    def test_namespace_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        path_imports = [i for i in imports if i.module == "path"]
        assert len(path_imports) == 1
        assert path_imports[0].alias == "path"

    def test_default_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        helper_imports = [i for i in imports if i.module == "./utils/helpers"]
        assert len(helper_imports) == 1
        assert "defaultExport" in helper_imports[0].names

    def test_multi_named_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        fs_imports = [i for i in imports if i.module == "fs/promises"]
        assert len(fs_imports) == 1
        assert "readFile" in fs_imports[0].names
        assert "writeFile" in fs_imports[0].names

    def test_type_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        """Type-only imports are still import statements in the AST."""
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        config_imports = [i for i in imports if i.module == "./config"]
        assert len(config_imports) == 1
        assert "Config" in config_imports[0].names

    def test_side_effect_import(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        side_imports = [i for i in imports if i.module == "./side-effect-module"]
        assert len(side_imports) == 1
        assert side_imports[0].names == []

    def test_all_imports_have_typescript_language(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        for imp in imports:
            assert imp.language == "typescript"

    def test_import_count(self, sample_ts_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        _, imports = parser.parse_file(sample_ts_file, sample_ts_dir)
        # 6 import statements in models.ts
        assert len(imports) == 6, f"Expected 6 imports, got {len(imports)}: {[i.module for i in imports]}"


# ---------------------------------------------------------------------------
# Unit: TSX file parsing
# ---------------------------------------------------------------------------

class TestTSXParsing:
    """Validate that .tsx files use the TSX grammar."""

    def test_tsx_file_parses(self, sample_tsx_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, imports = parser.parse_file(sample_tsx_file, sample_ts_dir)
        assert len(nodes) >= 3  # MODULE + UserCard class + UserBadge arrow fn

    def test_tsx_class_extracted(self, sample_tsx_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_tsx_file, sample_ts_dir)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "UserCard" in class_names

    def test_tsx_interface_extracted(self, sample_tsx_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_tsx_file, sample_ts_dir)
        classes = [n for n in nodes if n.kind == "CLASS"]
        class_names = {c.name for c in classes}
        assert "Props" in class_names

    def test_tsx_arrow_function_extracted(self, sample_tsx_file: Path, sample_ts_dir: Path):
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(sample_tsx_file, sample_ts_dir)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        func_names = {f.name for f in funcs}
        assert "UserBadge" in func_names


# ---------------------------------------------------------------------------
# Unit: _path_to_module()
# ---------------------------------------------------------------------------

class TestPathToModule:
    """Test the static helper that converts TS file paths to dotted module names."""

    @pytest.mark.parametrize(
        "rel_path, expected",
        [
            ("src/utils/logger.ts", "src.utils.logger"),
            ("src/components/index.tsx", "src.components"),
            ("lib/helpers.js", "lib.helpers"),
            ("app.mts", "app"),
            ("worker.mjs", "worker"),
            ("models.ts", "models"),
            ("src/utils/index.ts", "src.utils"),
            ("api/routes/users.tsx", "api.routes.users"),
        ],
    )
    def test_conversion(self, rel_path: str, expected: str):
        assert TreeSitterParserTS._path_to_module(rel_path) == expected


# ---------------------------------------------------------------------------
# Unit: _is_test_file() / _is_test_element()
# ---------------------------------------------------------------------------

class TestIsTestDetection:
    """Validate test file/element detection for TS/JS paths."""

    @pytest.mark.parametrize(
        "path, expected",
        [
            ("src/utils/logger.test.ts", True),
            ("src/utils/logger.spec.ts", True),
            ("__tests__/logger.ts", True),
            ("tests/integration/api.ts", True),
            ("test/unit/service.tsx", True),
            ("test_something.ts", True),
            ("src/utils/logger.ts", False),
            ("src/components/Button.tsx", False),
            ("lib/helpers.js", False),
        ],
    )
    def test_is_test_file(self, path: str, expected: bool):
        assert _is_test_file(path) is expected

    @pytest.mark.parametrize(
        "name, kind, parent_is_test, expected",
        [
            ("describe", "FUNCTION", False, True),
            ("it", "FUNCTION", False, True),
            ("test", "FUNCTION", False, True),
            ("beforeEach", "FUNCTION", False, True),
            ("afterAll", "FUNCTION", False, True),
            ("testSomething", "FUNCTION", False, True),
            ("TestWidget", "CLASS", False, True),
            ("helper", "FUNCTION", True, True),  # parent is test
            ("MyClass", "CLASS", True, True),     # parent is test
            ("helper", "FUNCTION", False, False),
            ("MyClass", "CLASS", False, False),
        ],
    )
    def test_is_test_element(self, name, kind, parent_is_test, expected):
        assert _is_test_element(name, kind, parent_is_test) is expected


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_ts_file(self, tmp_path: Path):
        p = tmp_path / "empty.ts"
        p.write_text("")
        parser = TreeSitterParserTS()
        nodes, imports = parser.parse_file(p, tmp_path)
        assert len(nodes) == 1
        assert nodes[0].kind == "MODULE"
        assert len(imports) == 0

    def test_syntax_error_file(self, tmp_path: Path):
        p = tmp_path / "bad.ts"
        p.write_text("export function broken(\n")
        parser = TreeSitterParserTS()
        nodes, imports = parser.parse_file(p, tmp_path)
        assert isinstance(nodes, list)

    def test_no_ts_files_in_empty_dir(self, tmp_path: Path):
        parser = TreeSitterParserTS()
        nodes, imports = parser.parse_directory(tmp_path, tmp_path)
        assert nodes == []
        assert imports == []

    def test_node_modules_skipped(self, tmp_path: Path):
        """Files inside node_modules/ should be skipped."""
        nm = tmp_path / "node_modules" / "lodash"
        nm.mkdir(parents=True)
        (nm / "lodash.js").write_text("export function identity(x) { return x; }")
        # Also create a real file outside node_modules
        (tmp_path / "app.ts").write_text("export function main(): void {}")
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_directory(tmp_path, tmp_path)
        # Should only have nodes from app.ts, not lodash
        file_paths = {n.file_path for n in nodes}
        assert not any("node_modules" in fp for fp in file_paths)
        assert any("app.ts" in fp for fp in file_paths)

    def test_jsx_uses_tsx_grammar(self, tmp_path: Path):
        """JSX files should use the TSX grammar (not crash on JSX syntax)."""
        p = tmp_path / "component.jsx"
        p.write_text(textwrap.dedent("""\
            import { useState } from 'react';

            export function Counter() {
                return null;
            }
        """))
        parser = TreeSitterParserTS()
        nodes, imports = parser.parse_file(p, tmp_path)
        func_names = {n.name for n in nodes if n.kind == "FUNCTION"}
        assert "Counter" in func_names

    def test_mts_extension_parsed(self, tmp_path: Path):
        """ES module .mts files should be parsed."""
        p = tmp_path / "config.mts"
        p.write_text("export const PORT = 3000;\n")
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(p, tmp_path)
        modules = [n for n in nodes if n.kind == "MODULE"]
        assert len(modules) == 1
        assert modules[0].name == "config"

    def test_export_default_class(self, tmp_path: Path):
        """export default class Name {} should be extracted."""
        p = tmp_path / "service.ts"
        p.write_text(textwrap.dedent("""\
            export default class ApiService {
                fetch(url: string): Promise<void> {
                    return Promise.resolve();
                }
            }
        """))
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(p, tmp_path)
        classes = [n for n in nodes if n.kind == "CLASS"]
        assert any(c.name == "ApiService" for c in classes)

    def test_export_default_function(self, tmp_path: Path):
        """export default function name() {} should be extracted."""
        p = tmp_path / "handler.ts"
        p.write_text(textwrap.dedent("""\
            export default function handleRequest(req: Request): Response {
                return new Response('ok');
            }
        """))
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(p, tmp_path)
        funcs = [n for n in nodes if n.kind == "FUNCTION"]
        assert any(f.name == "handleRequest" for f in funcs)

    def test_interface_method_signatures(self, tmp_path: Path):
        """Interface method signatures should be extractable."""
        p = tmp_path / "contracts.ts"
        p.write_text(textwrap.dedent("""\
            export interface Logger {
                log(message: string): void;
                error(message: string, err?: Error): void;
            }
        """))
        parser = TreeSitterParserTS()
        nodes, _ = parser.parse_file(p, tmp_path)
        classes = [n for n in nodes if n.kind == "CLASS"]
        assert any(c.name == "Logger" for c in classes)
