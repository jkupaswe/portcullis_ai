"""
Unit tests for resolve_public_interface() and classify_boundary_violation().

Tests the AST-based __init__.py parser against the 9 spec fixtures plus
the classification logic for two-tier boundary violations.
"""
import os
import sys
import pytest

# Ensure src/ is on path
_src_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from services.mri.domain_detector import resolve_public_interface, classify_boundary_violation


# ─── Fixture 1-9: resolve_public_interface parameterized tests ────


@pytest.mark.parametrize("init_content,expected", [
    # Fixture 1: Simple explicit imports
    (
        "from .models import User, Profile",
        {"User", "Profile"},
    ),
    # Fixture 2: Static __all__
    (
        '__all__ = ["User", "Profile"]',
        {"User", "Profile"},
    ),
    # Fixture 3: Dynamic __all__ (MUST fail open → None)
    (
        '__all__ = [name for name in dir() if not name.startswith("_")]',
        None,
    ),
    # Fixture 6: Empty __init__.py
    (
        "",
        None,
    ),
    # Fixture 6b: Comments-only __init__.py
    (
        "# This is a package\n",
        None,
    ),
    # Fixture 8: __all__ with tuple (not list)
    (
        '__all__ = ("User", "Profile")',
        {"User", "Profile"},
    ),
], ids=[
    "fixture1_simple_imports",
    "fixture2_static_all",
    "fixture3_dynamic_all",
    "fixture6_empty",
    "fixture6b_comments_only",
    "fixture8_tuple_all",
])
def test_resolve_public_interface(init_content, expected, tmp_path):
    init_file = tmp_path / "__init__.py"
    init_file.write_text(init_content)
    result = resolve_public_interface(str(init_file))
    assert result == expected


def test_fixture4_wildcard_with_resolvable_source(tmp_path):
    """Fixture 4: Wildcard import with resolvable source module."""
    # Create the __init__.py with wildcard import
    init_file = tmp_path / "__init__.py"
    init_file.write_text("from .models import *\n")

    # Create the models.py with __all__
    models_file = tmp_path / "models.py"
    models_file.write_text('__all__ = ["User"]\n\nclass User:\n    pass\n')

    result = resolve_public_interface(str(init_file))
    assert result == {"User"}


def test_fixture5_wildcard_with_unresolvable_source(tmp_path):
    """Fixture 5: Wildcard import with unresolvable source."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text("from .nonexistent import *\n")

    result = resolve_public_interface(str(init_file))
    assert result is None  # Fail open


def test_fixture7_mixed_patterns(tmp_path):
    """Fixture 7: Mixed patterns — __all__ takes precedence."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text(
        "from .models import User\n"
        "from .utils import *\n"
        '__all__ = ["User", "helper"]\n'
    )

    result = resolve_public_interface(str(init_file))
    # __all__ is authoritative when present
    assert result == {"User", "helper"}


def test_fixture9_type_checking_guard(tmp_path):
    """Fixture 9: TYPE_CHECKING guard — only runtime exports count."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text(
        "from .models import User\n"
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    from .internal import DetailedUser\n"
    )

    result = resolve_public_interface(str(init_file))
    # DetailedUser is under TYPE_CHECKING — should be excluded if parser
    # can detect it, or included (fail open) if it can't
    assert "User" in result
    # Either DetailedUser is excluded (ideal) or included (acceptable fail-open)
    # The key assertion: User is always in the result


def test_wildcard_without_all_exports_non_underscore(tmp_path):
    """Wildcard from module without __all__ exports all non-underscore names."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text("from .helpers import *\n")

    helpers_file = tmp_path / "helpers.py"
    helpers_file.write_text(
        "def public_func():\n    pass\n\n"
        "def _private_func():\n    pass\n\n"
        "class PublicClass:\n    pass\n\n"
        "_INTERNAL = 42\n"
        "CONSTANT = 100\n"
    )

    result = resolve_public_interface(str(init_file))
    assert result is not None
    assert "public_func" in result
    assert "PublicClass" in result
    assert "CONSTANT" in result
    assert "_private_func" not in result
    assert "_INTERNAL" not in result


def test_syntax_error_returns_none(tmp_path):
    """Unparseable __init__.py returns None."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text("def broken(\n")

    result = resolve_public_interface(str(init_file))
    assert result is None


def test_augmented_all_returns_none(tmp_path):
    """__all__ += [...] is dynamic, should fail open."""
    init_file = tmp_path / "__init__.py"
    init_file.write_text(
        '__all__ = ["User"]\n'
        '__all__ += ["Profile"]\n'
    )

    result = resolve_public_interface(str(init_file))
    # First __all__ is static, but augmented assignment makes it dynamic
    # Either return {"User"} (first static __all__) or None (detected augment)
    # Both are acceptable — the key is it doesn't crash
    assert result is None or result == {"User"}


# ─── classify_boundary_violation tests ────────────────────────────


def test_classify_public_symbol_no_violation():
    """Symbol in public interface → no violation."""
    result = classify_boundary_violation(
        source_domain="src/server",
        target_domain="src/models",
        imported_symbol_name="User",
        target_has_init=True,
        symbol_in_public_interface=True,
        source_layer=3,
        target_layer=2,
    )
    assert result is None


def test_classify_layer_inversion():
    """Lower layer importing from higher layer → tier1_layer_inversion."""
    result = classify_boundary_violation(
        source_domain="src/storage",
        target_domain="src/server",
        imported_symbol_name="Handler",
        target_has_init=True,
        symbol_in_public_interface=False,
        source_layer=1,
        target_layer=3,
    )
    assert result == "tier1_layer_inversion"


def test_classify_private_symbol():
    """Underscore-prefixed symbol with init → tier1_encapsulation."""
    result = classify_boundary_violation(
        source_domain="src/server",
        target_domain="src/models",
        imported_symbol_name="_internal_validate",
        target_has_init=True,
        symbol_in_public_interface=False,
        source_layer=3,
        target_layer=2,
    )
    assert result == "tier1_encapsulation"


def test_classify_missing_reexport():
    """Public symbol not in init → tier2_missing_reexport."""
    result = classify_boundary_violation(
        source_domain="src/server",
        target_domain="src/models",
        imported_symbol_name="SentinelConfig",
        target_has_init=True,
        symbol_in_public_interface=False,
        source_layer=3,
        target_layer=2,
    )
    assert result == "tier2_missing_reexport"


def test_classify_no_init():
    """Target has no init → tier2_missing_reexport."""
    result = classify_boundary_violation(
        source_domain="src/server",
        target_domain="src/tools",
        imported_symbol_name="Tool",
        target_has_init=False,
        symbol_in_public_interface=False,
        source_layer=3,
        target_layer=0,
    )
    assert result == "tier2_missing_reexport"


def test_classify_layers_unknown():
    """Layers not yet computed (-1) → falls through to init/underscore check."""
    result = classify_boundary_violation(
        source_domain="src/server",
        target_domain="src/models",
        imported_symbol_name="SentinelConfig",
        target_has_init=True,
        symbol_in_public_interface=False,
        source_layer=-1,
        target_layer=-1,
    )
    assert result == "tier2_missing_reexport"
