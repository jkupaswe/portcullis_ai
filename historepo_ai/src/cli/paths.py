"""
Idempotent, deterministic path normalization for CLI pipeline.

Canonical form: git-root-relative, forward slashes, no leading/trailing
slashes, no double slashes, no . or .. components.

Calling normalize() on an already-normalized path returns the same path.
"""
import logging
import os
import posixpath
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

# Subdirectories that live directly under a project prefix.
# If git_path() sees a stripped path starting with one of these,
# it re-adds the monorepo prefix.
PROJECT_SUBDIRS = {"src", "tests", "scripts", "docs", "config", "migrations"}


@dataclass(frozen=True)
class RepoLayout:
    """Detected repository layout — computed once, reused everywhere."""

    git_root: str  # Absolute path to git root
    project_prefix: Optional[str]  # e.g. "historepo_ai" for monorepo, None for standard
    src_root: Optional[str]  # e.g. "historepo_ai/src" or "src"

    @property
    def is_monorepo(self) -> bool:
        return self.project_prefix is not None


def normalize(path: str) -> str:
    """Normalize a file path to canonical git-root-relative form.

    Idempotent: normalize(normalize(x)) == normalize(x)
    Deterministic: same input always produces same output.

    Operations:
    1. Strip leading/trailing whitespace
    2. Convert backslashes to forward slashes
    3. Remove leading ./ or /
    4. Collapse double slashes
    5. Resolve . and .. components
    6. Remove trailing slash

    Does NOT strip repo prefixes — that's the job of package_path().
    """
    if not path:
        return path

    path = path.strip()
    path = path.replace("\\", "/")

    while path.startswith("./"):
        path = path[2:]

    path = path.lstrip("/")

    # posixpath.normpath resolves . and .. and collapses separators
    resolved = posixpath.normpath(path)

    # normpath('.') returns '.', we want ''
    if resolved == ".":
        return ""

    resolved = resolved.rstrip("/")
    return resolved


def detect_layout(repo_path: str) -> RepoLayout:
    """Detect repository layout by examining directory structure.

    Run ONCE at pipeline startup.  Determines whether this is a monorepo
    (git root contains a single project subdirectory with src/) or a
    standard repo (src/ at git root).

    Heuristic:
    1. If repo_path/src/ exists → standard repo, no prefix
    2. If repo_path/<name>/src/ exists for exactly one <name> → monorepo
    3. Otherwise → standard repo, no prefix (safe default)
    """
    repo = os.path.abspath(repo_path)

    # Check for src/ at root
    if os.path.isdir(os.path.join(repo, "src")):
        return RepoLayout(git_root=repo, project_prefix=None, src_root="src")

    # Check for <name>/src/ one level down
    candidates = []
    try:
        for entry in os.scandir(repo):
            if entry.is_dir() and not entry.name.startswith("."):
                if os.path.isdir(os.path.join(entry.path, "src")):
                    candidates.append(entry.name)
    except OSError:
        pass

    if len(candidates) == 1:
        prefix = candidates[0]
    elif len(candidates) > 1:
        # Multiple subdirs with src/ — disambiguate by looking for Python
        # project markers (pyproject.toml, setup.py, setup.cfg).
        _PROJECT_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg")
        python_candidates = [
            c for c in candidates
            if any(
                os.path.isfile(os.path.join(repo, c, m))
                for m in _PROJECT_MARKERS
            )
        ]
        prefix = python_candidates[0] if len(python_candidates) == 1 else None
    else:
        prefix = None

    if prefix is not None:
        logger.debug(
            "Detected layout: prefix=%r, src_root=%r, is_monorepo=True",
            prefix,
            f"{prefix}/src",
        )
        return RepoLayout(
            git_root=repo,
            project_prefix=prefix,
            src_root=f"{prefix}/src",
        )

    # Default: standard repo
    logger.debug(
        "Detected layout: prefix=None, src_root=None, is_monorepo=False"
    )
    return RepoLayout(git_root=repo, project_prefix=None, src_root=None)


def package_path(file_path: str, layout: RepoLayout) -> str:
    """Convert a git-root-relative file path to a package-detection-ready path.

    Strips the project prefix (if monorepo) so package detection works
    uniformly regardless of repo structure.

    Examples:
        # Monorepo (prefix="historepo_ai"):
        package_path("historepo_ai/src/models/edge_types.py", layout)
        → "src/models/edge_types.py"

        # Standard repo (prefix=None):
        package_path("src/models/edge_types.py", layout)
        → "src/models/edge_types.py"

        # Idempotent — already stripped:
        package_path("src/models/edge_types.py", monorepo_layout)
        → "src/models/edge_types.py"
    """
    path = normalize(file_path)

    if layout.project_prefix and path.startswith(layout.project_prefix + "/"):
        path = path[len(layout.project_prefix) + 1 :]

    return path


def git_path(file_path: str, layout: RepoLayout) -> str:
    """Ensure a path is in git-root-relative form for git commands.

    If given a stripped path (e.g. "src/models/edge_types.py" in a monorepo),
    adds the prefix back.  If already prefixed, returns as-is.

    Idempotent: git_path(git_path(x)) == git_path(x)

    Examples:
        # Monorepo — needs prefix:
        git_path("src/models/edge_types.py", layout)
        → "historepo_ai/src/models/edge_types.py"

        # Monorepo — already has prefix:
        git_path("historepo_ai/src/models/edge_types.py", layout)
        → "historepo_ai/src/models/edge_types.py"

        # Standard repo — no prefix needed:
        git_path("src/models/edge_types.py", layout)
        → "src/models/edge_types.py"
    """
    path = normalize(file_path)

    if layout.project_prefix:
        if not path.startswith(layout.project_prefix + "/"):
            # Only add prefix if the path starts with a known project subdirectory.
            # Root-level files (setup.py, README.md) should NOT get prefixed.
            first_component = path.split("/")[0] if "/" in path else ""
            if first_component in PROJECT_SUBDIRS:
                path = f"{layout.project_prefix}/{path}"

    return path
