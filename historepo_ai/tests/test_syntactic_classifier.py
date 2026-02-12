"""
Tests for the syntactic context classifier.

Validates that Tree-sitter AST analysis correctly classifies the syntactic
context of symbol references for Python and TypeScript.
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


# ─── Python Classification Tests ─────────────────────────────────────────────

class TestPythonClassification:
    """Test syntactic context classification for Python code."""

    PYTHON_CODE = """\
from models.user import User

class Admin(User):
    pass

def create_user(name: str) -> User:
    user = User(name=name)
    user.save()
    return user

def process(handler: User) -> None:
    result = handler

@my_decorator
def decorated():
    pass
"""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.cache = FileASTCache()
        self.parsed, self.temp_path = _parse_code(
            self.cache, self.PYTHON_CODE, ".py"
        )
        self.lines = self.PYTHON_CODE.split("\n")
        yield
        os.unlink(self.temp_path)

    def test_import(self):
        col = self.lines[0].index("User")
        ctx = classify_syntactic_context(self.parsed, 0, col)
        assert ctx == SyntacticContext.IMPORT_STATEMENT

    def test_inheritance(self):
        col = self.lines[2].index("User")
        ctx = classify_syntactic_context(self.parsed, 2, col)
        assert ctx == SyntacticContext.BASE_CLASS_LIST

    def test_return_type(self):
        col = self.lines[5].rindex("User")
        ctx = classify_syntactic_context(self.parsed, 5, col)
        assert ctx == SyntacticContext.RETURN_TYPE

    def test_call_expression(self):
        col = self.lines[6].index("User")
        ctx = classify_syntactic_context(self.parsed, 6, col)
        assert ctx == SyntacticContext.CALL_EXPRESSION

    def test_type_annotation(self):
        col = self.lines[10].index("User")
        ctx = classify_syntactic_context(self.parsed, 10, col)
        assert ctx == SyntacticContext.TYPE_ANNOTATION

    def test_decorator(self):
        col = self.lines[13].index("my_decorator")
        ctx = classify_syntactic_context(self.parsed, 13, col)
        assert ctx == SyntacticContext.DECORATOR


# ─── TypeScript Classification Tests ─────────────────────────────────────────

class TestTypeScriptClassification:
    """Test syntactic context classification for TypeScript code."""

    TS_CODE = """\
import { User } from "./models/user";

class Admin extends User {
    constructor() { super(); }
}

interface Serializable {
    serialize(): string;
}

class UserService implements Serializable {
    serialize(): string { return ""; }

    createUser(name: string): User {
        const user = new User(name);
        return user;
    }
}

function process(handler: User): void {
    const result = handler;
}
"""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.cache = FileASTCache()
        self.parsed, self.temp_path = _parse_code(
            self.cache, self.TS_CODE, ".ts"
        )
        self.lines = self.TS_CODE.split("\n")
        yield
        os.unlink(self.temp_path)

    def test_import(self):
        col = self.lines[0].index("User")
        ctx = classify_syntactic_context(self.parsed, 0, col)
        assert ctx == SyntacticContext.IMPORT_STATEMENT

    def test_extends(self):
        col = self.lines[2].index("User")
        ctx = classify_syntactic_context(self.parsed, 2, col)
        assert ctx == SyntacticContext.BASE_CLASS_LIST

    def test_implements(self):
        col = self.lines[10].index("Serializable")
        ctx = classify_syntactic_context(self.parsed, 10, col)
        assert ctx == SyntacticContext.IMPLEMENTS_CLAUSE

    def test_return_type(self):
        col = self.lines[13].rindex("User")
        ctx = classify_syntactic_context(self.parsed, 13, col)
        assert ctx == SyntacticContext.RETURN_TYPE

    def test_new_expression(self):
        col = self.lines[14].index("User")
        ctx = classify_syntactic_context(self.parsed, 14, col)
        assert ctx == SyntacticContext.CALL_EXPRESSION

    def test_param_type(self):
        col = self.lines[19].index("User")
        ctx = classify_syntactic_context(self.parsed, 19, col)
        assert ctx == SyntacticContext.TYPE_ANNOTATION


# ─── Edge Type Resolution Tests ──────────────────────────────────────────────

class TestEdgeTypeResolution:
    """Test that syntactic context + SCIP symbol kind produces correct edge types."""

    def test_call_expression_with_class_symbol(self):
        result = resolve_edge_type(
            SyntacticContext.CALL_EXPRESSION,
            "scip-python python . 1.0 `myapp.models`/User#",
            0,
        )
        assert result == EdgeType.INSTANTIATION

    def test_call_expression_with_function_symbol(self):
        result = resolve_edge_type(
            SyntacticContext.CALL_EXPRESSION,
            "scip-python python . 1.0 `myapp.utils`/process().",
            0,
        )
        assert result == EdgeType.CALL

    def test_base_class_list(self):
        result = resolve_edge_type(
            SyntacticContext.BASE_CLASS_LIST,
            "scip-python python . 1.0 `myapp.models`/BaseModel#",
            0,
        )
        assert result == EdgeType.INHERITANCE

    def test_implements_clause(self):
        result = resolve_edge_type(
            SyntacticContext.IMPLEMENTS_CLAUSE,
            "scip-python python . 1.0 `myapp.interfaces`/Serializable#",
            0,
        )
        assert result == EdgeType.IMPLEMENTATION

    def test_type_annotation(self):
        result = resolve_edge_type(
            SyntacticContext.TYPE_ANNOTATION,
            "scip-python python . 1.0 `myapp.models`/User#",
            0,
        )
        assert result == EdgeType.TYPE_REFERENCE

    def test_return_type(self):
        result = resolve_edge_type(
            SyntacticContext.RETURN_TYPE,
            "scip-python python . 1.0 `myapp.models`/User#",
            0,
        )
        assert result == EdgeType.RETURN_TYPE

    def test_import_role_overrides_context(self):
        # SCIP IMPORT role takes precedence over any syntactic context
        result = resolve_edge_type(
            SyntacticContext.GENERIC_REFERENCE,
            "scip-python python . 1.0 `myapp.models`/User#",
            2,  # IMPORT role bit
        )
        assert result == EdgeType.IMPORT

    def test_decorator(self):
        result = resolve_edge_type(
            SyntacticContext.DECORATOR,
            "scip-python python . 1.0 `myapp.decorators`/cached().",
            0,
        )
        assert result == EdgeType.CALL

    def test_argument(self):
        result = resolve_edge_type(
            SyntacticContext.ARGUMENT,
            "scip-python python . 1.0 `myapp.models`/User#",
            0,
        )
        assert result == EdgeType.ARGUMENT

    def test_generic_reference_class(self):
        result = resolve_edge_type(
            SyntacticContext.GENERIC_REFERENCE,
            "scip-python python . 1.0 `myapp.models`/User#",
            0,
        )
        assert result == EdgeType.TYPE_REFERENCE

    def test_generic_reference_function(self):
        result = resolve_edge_type(
            SyntacticContext.GENERIC_REFERENCE,
            "scip-python python . 1.0 `myapp.utils`/process().",
            0,
        )
        assert result == EdgeType.REFERENCE


# ─── Cache Tests ─────────────────────────────────────────────────────────────

class TestFileASTCache:
    """Test the AST parse cache."""

    def test_cache_hit(self):
        cache = FileASTCache(max_size=4)
        code = "x = 1\n"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, dir="/tmp"
        ) as f:
            f.write(code)
            path = f.name

        fname = os.path.basename(path)
        first = cache.get_or_parse(fname, "/tmp")
        second = cache.get_or_parse(fname, "/tmp")
        assert first is second  # Same object = cache hit
        os.unlink(path)

    def test_cache_eviction(self):
        cache = FileASTCache(max_size=2)
        paths = []
        for i in range(3):
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".py", delete=False, dir="/tmp"
            ) as f:
                f.write(f"x_{i} = {i}\n")
                paths.append(f.name)

        # Parse 3 files with max_size=2 -> first should be evicted
        for p in paths:
            cache.get_or_parse(os.path.basename(p), "/tmp")

        assert len(cache._cache) == 2
        assert os.path.basename(paths[0]) not in cache._cache

        for p in paths:
            os.unlink(p)

    def test_unsupported_language(self):
        cache = FileASTCache()
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xyz", delete=False, dir="/tmp"
        ) as f:
            f.write("unsupported\n")
            path = f.name

        result = cache.get_or_parse(os.path.basename(path), "/tmp")
        assert result is None
        os.unlink(path)

    def test_missing_file(self):
        cache = FileASTCache()
        result = cache.get_or_parse("nonexistent_file.py", "/tmp")
        assert result is None


# ─── EdgeType Constants Tests ────────────────────────────────────────────────

class TestEdgeTypeConstants:
    """Test EdgeType constant class."""

    def test_all_values_unique(self):
        values = [v for k, v in EdgeType.__dict__.items()
                  if isinstance(v, str) and not k.startswith("_")]
        assert len(values) == len(set(values))

    def test_is_valid(self):
        assert EdgeType.is_valid("call")
        assert EdgeType.is_valid("inheritance")
        assert EdgeType.is_valid("type_reference")
        assert not EdgeType.is_valid("nonexistent_type")
        assert not EdgeType.is_valid("")
