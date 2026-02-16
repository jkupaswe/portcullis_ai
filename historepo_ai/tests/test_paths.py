"""Tests for cli.paths — idempotent, deterministic path normalization."""
import pytest

from cli.paths import (
    RepoLayout,
    detect_layout,
    git_path,
    normalize,
    package_path,
)


# ── normalize() tests ────────────────────────────────────────────────


def test_normalize_strips_whitespace():
    assert normalize("  src/foo.py  ") == "src/foo.py"


def test_normalize_converts_backslashes():
    assert normalize("src\\models\\foo.py") == "src/models/foo.py"


def test_normalize_removes_leading_dot_slash():
    assert normalize("./src/foo.py") == "src/foo.py"


def test_normalize_removes_leading_slash():
    assert normalize("/src/foo.py") == "src/foo.py"


def test_normalize_collapses_double_slashes():
    assert normalize("src//models///foo.py") == "src/models/foo.py"


def test_normalize_resolves_dot_components():
    assert normalize("src/./models/../models/foo.py") == "src/models/foo.py"


def test_normalize_removes_trailing_slash():
    assert normalize("src/models/") == "src/models"


def test_normalize_empty_string():
    assert normalize("") == ""


def test_normalize_idempotent():
    """Core contract: calling normalize twice gives same result."""
    paths = [
        "historepo_ai/src/models/edge_types.py",
        "./src/foo.py",
        "src\\bar.py",
        "  src/baz.py  ",
        "a//b///c/d.py",
    ]
    for p in paths:
        once = normalize(p)
        twice = normalize(once)
        assert once == twice, (
            f"Not idempotent: normalize({p!r}) = {once!r}, "
            f"normalize again = {twice!r}"
        )


# ── detect_layout() tests ───────────────────────────────────────────


def test_detect_standard_repo(tmp_path):
    """Repo with src/ at root → no prefix."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").touch()
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix is None
    assert layout.src_root == "src"
    assert not layout.is_monorepo


def test_detect_monorepo(tmp_path):
    """Repo with myproject/src/ → prefix is 'myproject'."""
    (tmp_path / "myproject" / "src").mkdir(parents=True)
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix == "myproject"
    assert layout.src_root == "myproject/src"
    assert layout.is_monorepo


def test_detect_ambiguous_defaults_to_standard(tmp_path):
    """Multiple subdirs with src/ → default to standard (no prefix)."""
    (tmp_path / "project_a" / "src").mkdir(parents=True)
    (tmp_path / "project_b" / "src").mkdir(parents=True)
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix is None


def test_detect_empty_repo(tmp_path):
    """No src/ anywhere → default to standard."""
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix is None
    assert layout.src_root is None


# ── package_path() tests ────────────────────────────────────────────


def test_package_path_strips_prefix_monorepo():
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert (
        package_path("historepo_ai/src/models/edge_types.py", layout)
        == "src/models/edge_types.py"
    )


def test_package_path_already_stripped_monorepo():
    """Idempotent — already stripped path stays stripped."""
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert (
        package_path("src/models/edge_types.py", layout)
        == "src/models/edge_types.py"
    )


def test_package_path_standard_repo():
    layout = RepoLayout(git_root="/repo", project_prefix=None, src_root="src")
    assert (
        package_path("src/models/edge_types.py", layout)
        == "src/models/edge_types.py"
    )


def test_package_path_tests_monorepo():
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert (
        package_path("historepo_ai/tests/test_foo.py", layout)
        == "tests/test_foo.py"
    )


# ── git_path() tests ────────────────────────────────────────────────


def test_git_path_adds_prefix_monorepo():
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert (
        git_path("src/models/edge_types.py", layout)
        == "historepo_ai/src/models/edge_types.py"
    )


def test_git_path_already_prefixed_monorepo():
    """Idempotent — already prefixed path stays prefixed."""
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert (
        git_path("historepo_ai/src/models/edge_types.py", layout)
        == "historepo_ai/src/models/edge_types.py"
    )


def test_git_path_standard_repo():
    layout = RepoLayout(git_root="/repo", project_prefix=None, src_root="src")
    assert (
        git_path("src/models/edge_types.py", layout)
        == "src/models/edge_types.py"
    )


def test_git_path_idempotent():
    """Core contract: git_path(git_path(x)) == git_path(x)."""
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    paths = ["src/foo.py", "historepo_ai/src/foo.py", "tests/test_bar.py"]
    for p in paths:
        once = git_path(p, layout)
        twice = git_path(once, layout)
        assert once == twice, (
            f"Not idempotent: git_path({p!r}) = {once!r}, "
            f"git_path again = {twice!r}"
        )


# ── Root-level file edge cases ──────────────────────────────────────


def test_package_path_root_level_file_monorepo():
    """Root-level files (setup.py, README.md) should not crash package detection."""
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    assert package_path("setup.py", layout) == "setup.py"
    assert package_path("historepo_ai/setup.py", layout) == "setup.py"


def test_package_path_root_level_file_standard():
    """Root-level files in standard repo."""
    layout = RepoLayout(git_root="/repo", project_prefix=None, src_root="src")
    assert package_path("setup.py", layout) == "setup.py"
    assert package_path("README.md", layout) == "README.md"


def test_git_path_root_level_file_monorepo():
    """Root-level file should NOT get prefix added — it's genuinely at the repo root."""
    layout = RepoLayout(
        git_root="/repo",
        project_prefix="historepo_ai",
        src_root="historepo_ai/src",
    )
    # historepo_ai/setup.py should stay historepo_ai/setup.py
    assert (
        git_path("historepo_ai/setup.py", layout)
        == "historepo_ai/setup.py"
    )


# ── Multi-project monorepo fallback ─────────────────────────────────


def test_detect_multi_project_monorepo_falls_back(tmp_path):
    """Multiple subdirs with src/ and no distinguishing markers → standard repo.

    In a multi-project monorepo like:
        backend/src/
        frontend/src/
    with no pyproject.toml to disambiguate, the fallback means package names
    become 'backend.src.models' instead of 'src.models', which is actually
    correct — it disambiguates the projects.
    """
    (tmp_path / "backend" / "src").mkdir(parents=True)
    (tmp_path / "frontend" / "src").mkdir(parents=True)
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix is None
    assert not layout.is_monorepo


def test_detect_multi_project_disambiguated_by_pyproject(tmp_path):
    """Multiple subdirs with src/ but only one has pyproject.toml → monorepo.

    This is the portcullis_ai case: historepo_ai/src + historepo-vscode/src,
    but only historepo_ai has pyproject.toml.
    """
    (tmp_path / "historepo_ai" / "src").mkdir(parents=True)
    (tmp_path / "historepo_ai" / "pyproject.toml").touch()
    (tmp_path / "historepo-vscode" / "src").mkdir(parents=True)
    layout = detect_layout(str(tmp_path))
    assert layout.project_prefix == "historepo_ai"
    assert layout.is_monorepo
