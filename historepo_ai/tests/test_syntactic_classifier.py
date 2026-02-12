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
        # Line 10: `def process(handler: User) -> None:` — User is a parameter type
        col = self.lines[10].index("User")
        ctx = classify_syntactic_context(self.parsed, 10, col)
        assert ctx == SyntacticContext.PARAMETER_TYPE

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
        # Line 19 has a param type annotation — now correctly classified as PARAMETER_TYPE
        col = self.lines[19].index("User")
        ctx = classify_syntactic_context(self.parsed, 19, col)
        assert ctx == SyntacticContext.PARAMETER_TYPE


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


# ─── Regression Tests: Misclassification Patterns ─────────────────────────────

class TestIsinstanceNotInstantiation:
    """
    Regression: isinstance(x, ClassName) must NOT classify ClassName as INSTANTIATION.

    Root cause: "argument_list" in Python CALL_PARENTS caused _is_callee_position()
    to receive the argument_list node as the "call node", find no nested argument_list
    child, and return True (callee). This made class arguments inside isinstance()
    appear as CALL_EXPRESSION → INSTANTIATION.

    Fix: Remove "argument_list" from Python CALL_PARENTS so only "call" is matched.
    _is_callee_position then correctly identifies the class as an argument.
    """

    ISINSTANCE_CODE = """\
class Position:
    pass

class Velocity:
    pass

def check(obj):
    if isinstance(obj, Position):
        return True
    if isinstance(obj, (Position, Velocity)):
        return True
    if issubclass(type(obj), Position):
        return True
    return False
"""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.cache = FileASTCache()
        self.parsed, self.temp_path = _parse_code(
            self.cache, self.ISINSTANCE_CODE, ".py"
        )
        self.lines = self.ISINSTANCE_CODE.split("\n")
        yield
        os.unlink(self.temp_path)

    def test_isinstance_single_class_is_argument(self):
        """isinstance(obj, Position) → Position is ARGUMENT, not CALL_EXPRESSION."""
        # Line 7: "    if isinstance(obj, Position):"
        col = self.lines[7].index("Position")
        ctx = classify_syntactic_context(self.parsed, 7, col)
        assert ctx == SyntacticContext.ARGUMENT, (
            f"isinstance(obj, Position): expected ARGUMENT, got {ctx.value}"
        )

    def test_isinstance_tuple_class_is_argument(self):
        """isinstance(obj, (Position, Velocity)) → Position is ARGUMENT."""
        # Line 9: "    if isinstance(obj, (Position, Velocity)):"
        col = self.lines[9].index("Position")
        ctx = classify_syntactic_context(self.parsed, 9, col)
        assert ctx == SyntacticContext.ARGUMENT, (
            f"isinstance tuple Position: expected ARGUMENT, got {ctx.value}"
        )

    def test_isinstance_tuple_second_class_is_argument(self):
        """isinstance(obj, (Position, Velocity)) → Velocity is ARGUMENT."""
        col = self.lines[9].index("Velocity")
        ctx = classify_syntactic_context(self.parsed, 9, col)
        assert ctx == SyntacticContext.ARGUMENT, (
            f"isinstance tuple Velocity: expected ARGUMENT, got {ctx.value}"
        )

    def test_issubclass_class_is_argument(self):
        """issubclass(type(obj), Position) → Position is ARGUMENT."""
        # Line 11: "    if issubclass(type(obj), Position):"
        col = self.lines[11].index("Position")
        ctx = classify_syntactic_context(self.parsed, 11, col)
        assert ctx == SyntacticContext.ARGUMENT, (
            f"issubclass Position: expected ARGUMENT, got {ctx.value}"
        )

    def test_isinstance_class_edge_type_is_argument(self):
        """End-to-end: isinstance class ref → EdgeType.ARGUMENT (not INSTANTIATION)."""
        col = self.lines[7].index("Position")
        ctx = classify_syntactic_context(self.parsed, 7, col)
        edge = resolve_edge_type(
            ctx,
            "scip-python python . 1.0 `myapp.models`/Position#",
            0,
        )
        assert edge == EdgeType.ARGUMENT, (
            f"isinstance end-to-end: expected argument, got {edge}"
        )


class TestEnumAttributeNotInstantiation:
    """
    Regression: MyEnum.VALUE must NOT classify MyEnum as INSTANTIATION.

    The class reference is used as a namespace for attribute access, not as a
    constructor call.
    """

    ENUM_CODE = """\
from enum import Enum

class ChangeStatus(Enum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"

def summarize(changes):
    added = sum(1 for c in changes if c.status == ChangeStatus.ADDED)
    deleted = sum(1 for c in changes if c.status == ChangeStatus.DELETED)
    return {"added": added, "deleted": deleted}

result = ChangeStatus.MODIFIED
"""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.cache = FileASTCache()
        self.parsed, self.temp_path = _parse_code(
            self.cache, self.ENUM_CODE, ".py"
        )
        self.lines = self.ENUM_CODE.split("\n")
        yield
        os.unlink(self.temp_path)

    def test_enum_member_access_is_attribute(self):
        """ChangeStatus.ADDED → ChangeStatus is ATTRIBUTE_ACCESS or ARGUMENT."""
        # Line 8: "    added = sum(1 for c in changes if c.status == ChangeStatus.ADDED)"
        col = self.lines[8].index("ChangeStatus")
        ctx = classify_syntactic_context(self.parsed, 8, col)
        assert ctx in (SyntacticContext.ATTRIBUTE_ACCESS, SyntacticContext.ARGUMENT), (
            f"ChangeStatus.ADDED: expected ATTRIBUTE_ACCESS or ARGUMENT, got {ctx.value}"
        )
        assert ctx != SyntacticContext.CALL_EXPRESSION, (
            "ChangeStatus.ADDED must NOT be classified as CALL_EXPRESSION"
        )

    def test_enum_member_simple_access(self):
        """ChangeStatus.MODIFIED (outside call) → ATTRIBUTE_ACCESS."""
        # Line 12: "result = ChangeStatus.MODIFIED"
        col = self.lines[12].index("ChangeStatus")
        ctx = classify_syntactic_context(self.parsed, 12, col)
        assert ctx == SyntacticContext.ATTRIBUTE_ACCESS, (
            f"ChangeStatus.MODIFIED: expected ATTRIBUTE_ACCESS, got {ctx.value}"
        )

    def test_enum_edge_type_not_instantiation(self):
        """End-to-end: enum member access → NOT EdgeType.INSTANTIATION."""
        col = self.lines[12].index("ChangeStatus")
        ctx = classify_syntactic_context(self.parsed, 12, col)
        edge = resolve_edge_type(
            ctx,
            "scip-python python . 1.0 `myapp.models`/ChangeStatus#",
            0,
        )
        assert edge != EdgeType.INSTANTIATION, (
            f"ChangeStatus.MODIFIED end-to-end: got instantiation, expected attribute_access"
        )
        assert edge == EdgeType.ATTRIBUTE_ACCESS


class TestClassMethodCallNotInstantiation:
    """
    Regression: ClassName.classmethod() must NOT classify ClassName as INSTANTIATION.

    The class reference is used as a namespace for a static/class method call.
    """

    CLASSMETHOD_CODE = """\
class Config:
    @classmethod
    def from_dict(cls, data):
        return cls(**data)

    @staticmethod
    def default():
        return Config()

def process(data):
    cfg = Config.from_dict(data)
    default = Config.default()
    instance = Config()
    return cfg, default, instance
"""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.cache = FileASTCache()
        self.parsed, self.temp_path = _parse_code(
            self.cache, self.CLASSMETHOD_CODE, ".py"
        )
        self.lines = self.CLASSMETHOD_CODE.split("\n")
        yield
        os.unlink(self.temp_path)

    def test_classmethod_call_is_attribute_access(self):
        """Config.from_dict(data) → Config is ATTRIBUTE_ACCESS."""
        # Line 10: "    cfg = Config.from_dict(data)"
        col = self.lines[10].index("Config")
        ctx = classify_syntactic_context(self.parsed, 10, col)
        assert ctx == SyntacticContext.ATTRIBUTE_ACCESS, (
            f"Config.from_dict: expected ATTRIBUTE_ACCESS, got {ctx.value}"
        )

    def test_staticmethod_call_is_attribute_access(self):
        """Config.default() → Config is ATTRIBUTE_ACCESS."""
        # Line 11: "    default = Config.default()"
        col = self.lines[11].index("Config")
        ctx = classify_syntactic_context(self.parsed, 11, col)
        assert ctx == SyntacticContext.ATTRIBUTE_ACCESS, (
            f"Config.default: expected ATTRIBUTE_ACCESS, got {ctx.value}"
        )

    def test_direct_constructor_still_call_expression(self):
        """Config() → Config is CALL_EXPRESSION (genuine instantiation)."""
        # Line 12: "    instance = Config()"
        col = self.lines[12].index("Config")
        ctx = classify_syntactic_context(self.parsed, 12, col)
        assert ctx == SyntacticContext.CALL_EXPRESSION, (
            f"Config(): expected CALL_EXPRESSION, got {ctx.value}"
        )

    def test_direct_constructor_edge_type_is_instantiation(self):
        """End-to-end: Config() → EdgeType.INSTANTIATION (still correct)."""
        col = self.lines[12].index("Config")
        ctx = classify_syntactic_context(self.parsed, 12, col)
        edge = resolve_edge_type(
            ctx,
            "scip-python python . 1.0 `myapp.config`/Config#",
            0,
        )
        assert edge == EdgeType.INSTANTIATION

    def test_classmethod_edge_type_not_instantiation(self):
        """End-to-end: Config.from_dict() → NOT INSTANTIATION."""
        col = self.lines[10].index("Config")
        ctx = classify_syntactic_context(self.parsed, 10, col)
        edge = resolve_edge_type(
            ctx,
            "scip-python python . 1.0 `myapp.config`/Config#",
            0,
        )
        assert edge == EdgeType.ATTRIBUTE_ACCESS, (
            f"Config.from_dict end-to-end: expected attribute_access, got {edge}"
        )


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
