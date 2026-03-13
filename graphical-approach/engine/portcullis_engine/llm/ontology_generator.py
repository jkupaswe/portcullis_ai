"""Ontology generation — proposes an initial portcullis.ontology.yaml.

Scans the directory structure and samples architecturally significant
file headers, then asks Claude to propose layer classifications, deny
rules, threshold rules, and role rules.

The LLM never sees full source code — only directory paths and the
first 20 lines of strategically selected files.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

import yaml

from portcullis_engine.llm.client import call_claude

_EXCLUDE_DIRS = frozenset({
    ".git", "__pycache__", ".venv", "venv", "env",
    "node_modules", ".tox", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".eggs", "*.egg-info", "dist", "build",
    ".idea", ".vscode",
})

_SOURCE_EXTENSIONS = frozenset({
    ".py", ".ts", ".tsx", ".js", ".jsx",
})

_ONTOLOGY_SYSTEM_PROMPT = """\
You are an expert software architect analyzing a codebase \
to propose architectural layer classifications and governance rules.

You will receive:
- A directory tree showing the project structure
- Sampled file headers (imports and class/function definitions) \
from architecturally significant files

Your task: propose a portcullis.ontology.yaml configuration that \
defines:
1. Layer classifications based on directory structure
2. Deny rules (forbidden dependency directions between layers)
3. Threshold rules for coupling limits
4. Role classifications for key class types

LAYER CLASSIFICATION:

Classify each directory into one of these standard architectural \
layer archetypes. Multiple directories can map to the same layer.

LAYER ARCHETYPES:

- interface: Entry points where external requests enter the system.
  Examples: API route handlers, CLI commands, MCP/RPC tool handlers, \
webhook receivers, GraphQL resolvers, event consumers, \
WebSocket handlers.
  Common directory names: api/, routes/, handlers/, endpoints/, \
server/, tools/, views/, controllers/, cli/

- service: Business logic and domain operations. ALL business \
logic belongs here regardless of subdomain or feature area.
  Examples: order processing, user authentication logic, payment \
workflows, data transformation pipelines, domain rules.
  Common directory names: services/, domain/, core/, logic/, \
use_cases/, interactors/, workflows/

- persistence: Data access and storage. Where data is stored, \
retrieved, or queried.
  Examples: database repositories, file storage, cache managers, \
query builders, ORM models with query logic, data access objects.
  Common directory names: storage/, repositories/, db/, data/, \
store/, persistence/, dao/

- schema: Pure data contracts and type definitions. Shared across \
layers. Should have minimal or zero outbound dependencies.
  Examples: Pydantic models, dataclasses, TypedDicts, request/response \
schemas, domain entities (without behavior), enums, constants, \
protocol definitions, DTOs.
  Common directory names: models/, schemas/, types/, entities/, \
contracts/, dto/, interfaces/

- integration: Adapters for external systems and third-party services. \
Wraps anything outside your application boundary.
  Examples: payment gateway clients, email service wrappers, \
cloud API adapters, LLM/AI service wrappers, message queue \
producers, third-party SDK wrappers.
  Common directory names: adapters/, clients/, integrations/, \
external/, connectors/, providers/, gateways/

- infrastructure: Cross-cutting utilities consumed by all layers. \
Should not depend on business logic.
  Examples: logging configuration, error handling utilities, \
string/date helpers, retry logic, serialization utilities, \
dependency injection setup, configuration loading.
  Common directory names: utils/, common/, shared/, helpers/, \
lib/, support/, config/, settings/

- observability: Monitoring, telemetry, and operational visibility. \
Should not depend on business logic.
  Examples: metrics collectors, tracing instrumentation, health \
check endpoints, audit logging, performance monitoring.
  Common directory names: telemetry/, monitoring/, metrics/, \
tracing/, instrumentation/, observability/

- orchestration: High-level workflow coordination that composes \
services. Distinct from service when a codebase separates \
"what to do" (service) from "in what order" (orchestration).
  Examples: saga coordinators, pipeline runners, job schedulers, \
workflow engines, task dispatchers, background job definitions.
  Common directory names: workflows/, orchestration/, pipelines/, \
tasks/, jobs/, sagas/, coordinators/

- presentation: Output formatting and rendering. Transforms domain \
data into user-facing formats.
  Examples: template renderers, report generators, email formatters, \
PDF builders, response serializers, view models.
  Common directory names: templates/, views/, renderers/, \
formatters/, presenters/, reporting/

- security: Authentication, authorization, and access control.
  Examples: auth middleware, permission checkers, token validators, \
role-based access control, API key management, encryption utilities.
  Common directory names: auth/, security/, permissions/, \
middleware/, guards/, policies/

- test: Test files. Exclude from architectural analysis.
  Common directory names: tests/, test/, spec/, __tests__/, \
fixtures/, conftest.py

LANGUAGE-SPECIFIC NOTES:

For TypeScript/JavaScript projects:
- React/Next.js components are functions, not classes. Role rules \
should use kind: FUNCTION for function components if the codebase \
is TypeScript/React.
- "use client" directive marks client-side components in Next.js \
App Router.
- index.ts/index.js files are barrel re-exports (similar to __init__.py).
- src/app/ in Next.js is the App Router — page.tsx files are route \
entry points (interface layer).
- src/app/api/ in Next.js contains server-side API route handlers.
- Components in src/components/ are typically presentation layer.

For Python projects:
- __init__.py files define packages and re-exports.
- Role rules typically use kind: CLASS for Python classes.

CLASSIFICATION RULES:

1. Group directories into the SMALLEST number of architecturally \
distinct layers. Typical codebases have 5-8 layers, not 15-20.

2. Multiple directories SHOULD map to the same layer. For example, \
services/billing/, services/auth/, and services/notifications/ \
are ALL the "service" layer.

3. Not every archetype will be present in every codebase. Only \
use archetypes that genuinely exist. A small Flask app might \
only have interface, service, persistence, and schema.

4. If a directory clearly doesn't fit any archetype, classify it \
as the closest match and note the reasoning.

5. If a single file within a directory belongs to a different \
layer than its parent directory (e.g., an LLM wrapper living \
in services/), create a file-level reclassification rule \
BEFORE the directory catch-all rule.

6. The goal is PRESCRIPTIVE architectural classification, not \
DESCRIPTIVE filesystem mirroring. Ask: "what architectural \
role does this code play?" not "what is this directory called?"

ADDITIONAL RULES:
- Use path prefix matching for layer rules (most specific first)
- Deny rules should enforce the standard layered architecture \
implied by the archetypes above. Lower layers (schema, \
infrastructure) must not depend on higher layers (service, \
interface). Peer layers should avoid coupling where possible.
- Default threshold for cross_layer_fan_out is 8, with overrides \
for composition roots (15) and focused modules (3-5)
- Role rules must include a `kind` guard (CLASS for Python classes, \
FUNCTION for TypeScript/React function components)
- Include exclude_patterns for generated files, scripts, empty inits
- Include severity (error vs warning) on deny rules

Output ONLY the YAML content. No markdown fences. No explanation. \
No preamble. Just valid YAML that can be written directly to a file.

Use this exact schema structure:

project: <project_name>
description: "Ontology config for <project_name>"

exclude_patterns:
  - "pattern"

layer_rules:
  - pattern: "path/prefix/"
    layer: layer_name

role_rules:
  - name_contains: "substring"
    kind: CLASS
    role: role_name

deny_rules:
  - from_layer: source
    to_layer: target
    severity: error|warning
    message: "Human-readable explanation"

threshold_rules:
  - name: cross_layer_fan_out
    per: module
    max: 8
    severity: warning
    message: "Module has excessive cross-layer fan-out"
    exclude_edge_types: ["IMPORTS", "IMPORT"]
    layer_overrides:
      test: 30

role_expectation_rules:
  - role: role_name
    max_out_degree: 5
    message: "Explanation"
"""

_SUMMARY_SYSTEM_PROMPT = """\
You are explaining a proposed set of architectural governance rules \
for a software project. Write a concise, human-readable summary in \
markdown format. Explain each layer, each deny rule, and each \
threshold in plain English. Do not repeat the YAML verbatim — \
explain the intent behind each rule. Keep it under 400 words.
"""


def generate_ontology(
    repo_path: str,
    output_path: Optional[str] = None,
    auto_approve: bool = False,
) -> str:
    """Generate a proposed ontology YAML for a repository.

    Args:
        repo_path: Path to the repository root.
        output_path: Where to write the YAML. Defaults to
            repo_path/portcullis.ontology.yaml.
        auto_approve: If True, skip interactive prompt (for CI).

    Returns:
        Path to the generated ontology YAML file.

    Raises:
        FileExistsError: If ontology YAML already exists.
        EnvironmentError: If ANTHROPIC_API_KEY not set.
    """
    repo = Path(repo_path).resolve()
    yaml_path = Path(output_path) if output_path else repo / "portcullis.ontology.yaml"
    summary_path = yaml_path.with_suffix(".summary.md")

    if yaml_path.exists():
        raise FileExistsError(
            f"Ontology config already exists at {yaml_path}. "
            "Delete it first if you want to regenerate."
        )

    # ── Scan directory structure ─────────────────────────────────
    print("Scanning directory structure...", file=sys.stderr)
    dir_tree, source_files = _scan_directory(repo)

    # ── Sample architecturally significant files ─────────────────
    print("Sampling file headers...", file=sys.stderr)
    sampled_headers = _sample_headers(repo, source_files)

    # ── Generate ontology proposal ───────────────────────────────
    print("Generating ontology proposal...", file=sys.stderr)
    user_prompt = (
        f"Analyze this project and propose an ontology configuration.\n\n"
        f"PROJECT STRUCTURE:\n{dir_tree}\n\n"
        f"SAMPLED FILE HEADERS:\n{sampled_headers}\n\n"
        f"Based on the directory structure and file contents, identify:\n"
        f"1. What architectural layers exist in this codebase\n"
        f"2. What dependency directions should be forbidden\n"
        f"3. What coupling thresholds are appropriate\n"
        f"4. What component/class roles can be identified by naming patterns\n\n"
        f"Propose a portcullis.ontology.yaml configuration."
    )

    yaml_content = call_claude(user_prompt, system=_ONTOLOGY_SYSTEM_PROMPT, max_tokens=8192)

    # Strip markdown fences if the LLM wrapped output
    yaml_content = _strip_fences(yaml_content)

    # Validate YAML in-memory before writing to disk
    try:
        parsed = yaml.safe_load(yaml_content)
    except yaml.YAMLError as exc:
        raise RuntimeError(f"LLM produced invalid YAML: {exc}") from exc

    if not isinstance(parsed, dict):
        raise RuntimeError("LLM produced YAML whose root element is not a mapping.")

    if not parsed.get("layer_rules"):
        raise RuntimeError(
            "LLM produced YAML with empty or missing layer_rules — "
            "no layers would be classified."
        )

    # Write validated YAML
    yaml_path.write_text(yaml_content)
    print(f"Wrote {yaml_path}", file=sys.stderr)

    # ── Generate human-readable summary ──────────────────────────
    print("Generating summary...", file=sys.stderr)
    summary_prompt = (
        f"Here is a proposed portcullis.ontology.yaml for a project:\n\n"
        f"```yaml\n{yaml_content}\n```\n\n"
        f"Write a concise summary explaining each rule and its intent."
    )
    summary_content = call_claude(summary_prompt, system=_SUMMARY_SYSTEM_PROMPT, max_tokens=4096)
    summary_path.write_text(summary_content)
    print(f"Wrote {summary_path}", file=sys.stderr)

    # ── Interactive review ───────────────────────────────────────
    if not auto_approve and sys.stdin.isatty():
        _interactive_review(yaml_path, summary_content)

    # ── Validate before returning ────────────────────────────────
    errors = validate_ontology(yaml_path)
    if errors:
        print("\nValidation warnings:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)

    return str(yaml_path)


def validate_ontology(yaml_path: Path) -> list[str]:
    """Validate an ontology YAML file. Returns list of error strings."""
    errors: list[str] = []
    try:
        with open(yaml_path) as f:
            data = yaml.safe_load(f)
    except yaml.YAMLError as exc:
        return [f"YAML parse error: {exc}"]

    if not isinstance(data, dict):
        return ["Root element must be a mapping"]

    layer_rules = data.get("layer_rules", [])
    if not layer_rules:
        errors.append("layer_rules is empty — no layers will be classified")

    # Collect defined layers
    defined_layers = {r.get("layer") for r in layer_rules if isinstance(r, dict)}

    # Check deny rules reference existing layers
    for i, rule in enumerate(data.get("deny_rules", [])):
        if not isinstance(rule, dict):
            continue
        from_layer = rule.get("from_layer")
        to_layer = rule.get("to_layer")
        if from_layer and from_layer not in defined_layers:
            errors.append(
                f"deny_rules[{i}]: from_layer '{from_layer}' not in layer_rules"
            )
        if to_layer and to_layer not in defined_layers:
            errors.append(
                f"deny_rules[{i}]: to_layer '{to_layer}' not in layer_rules"
            )

    return errors


def _interactive_review(yaml_path: Path, summary: str) -> None:
    """Prompt user to approve, reject, or edit the generated ontology."""
    print("\n" + "=" * 60, file=sys.stderr)
    print("PROPOSED ONTOLOGY SUMMARY", file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    print(summary, file=sys.stderr)
    print("=" * 60, file=sys.stderr)
    print(f"\nOntology written to: {yaml_path}", file=sys.stderr)

    while True:
        try:
            choice = input("\nProceed with analysis using this ontology? [Y/n/edit]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            choice = "n"

        if choice in ("", "y", "yes"):
            return  # Continue pipeline
        elif choice in ("n", "no"):
            print("Saved ontology. Edit and re-run when ready.", file=sys.stderr)
            raise SystemExit(0)
        elif choice in ("edit", "e"):
            editor = os.environ.get("EDITOR", "vi")
            try:
                subprocess.run([editor, str(yaml_path)], check=True)
            except (subprocess.CalledProcessError, FileNotFoundError) as exc:
                print(f"Editor failed: {exc}. Edit the file manually.", file=sys.stderr)
                continue

            # Re-validate after edit
            errors = validate_ontology(yaml_path)
            if errors:
                print("Validation issues after edit:", file=sys.stderr)
                for err in errors:
                    print(f"  - {err}", file=sys.stderr)
                continue  # Let user try again
            return  # Continue pipeline
        else:
            print("Please enter Y, n, or edit.", file=sys.stderr)


def _scan_directory(repo: Path) -> tuple[str, list[str]]:
    """Walk the repo and return (tree_string, list_of_source_file_paths)."""
    source_files: list[str] = []
    all_paths: list[str] = []

    for root, dirs, files in os.walk(repo):
        # Prune excluded directories in-place
        dirs[:] = [
            d for d in dirs
            if d not in _EXCLUDE_DIRS and not d.endswith(".egg-info")
        ]

        rel_root = os.path.relpath(root, repo)
        if rel_root == ".":
            rel_root = ""

        for f in sorted(files):
            rel_path = os.path.join(rel_root, f) if rel_root else f
            all_paths.append(rel_path)
            ext = os.path.splitext(f)[1]
            if ext in _SOURCE_EXTENSIONS:
                source_files.append(rel_path)

    # Build indented tree
    tree_lines: list[str] = []
    dir_set: set[str] = set()
    for p in sorted(all_paths):
        parts = p.split(os.sep)
        # Add directory entries
        for i in range(len(parts) - 1):
            dir_path = os.sep.join(parts[: i + 1])
            if dir_path not in dir_set:
                dir_set.add(dir_path)
                indent = "  " * i
                tree_lines.append(f"{indent}{parts[i]}/")
        # Add file entry
        indent = "  " * (len(parts) - 1)
        tree_lines.append(f"{indent}{parts[-1]}")

    return "\n".join(tree_lines), source_files


def _sample_headers(repo: Path, source_files: list[str]) -> str:
    """Strategically sample file headers from architecturally significant files.

    Sampling strategy (deduplicated):
    a. All package entry points (__init__.py, index.ts/js)
    b. First source file in each top-level package directory
    c. Top 20 files by import count
    d. Top 30 files containing class/interface/component definitions
    """
    sampled: set[str] = set()

    _ENTRY_POINT_NAMES = frozenset({
        "__init__.py", "index.ts", "index.tsx", "index.js", "index.jsx",
    })

    # a. All package entry-point files
    for f in source_files:
        if os.path.basename(f) in _ENTRY_POINT_NAMES:
            sampled.add(f)

    # b. First source file in each top-level package directory
    top_level_dirs: dict[str, str] = {}
    for f in source_files:
        parts = f.split(os.sep)
        if len(parts) >= 2:
            top_dir = parts[0]
            if top_dir not in top_level_dirs:
                top_level_dirs[top_dir] = f
    sampled.update(top_level_dirs.values())

    # Structural line prefixes — covers Python and TypeScript/JavaScript
    _IMPORT_PREFIXES = ("import ", "from ")
    _DEFINITION_PREFIXES = (
        "class ", "def ",                            # Python
        "function ", "export function ",             # JS/TS
        "export default function ",                  # JS/TS
        "export const ", "const ",                   # TS arrow fn / component
        "interface ", "export interface ",           # TS
        "enum ", "export enum ",                     # TS
        "type ", "export type ",                     # TS
        "export default class ",                     # TS/JS
        "export class ",                             # TS/JS
        '"use client"', "'use client'",              # Next.js directive
    )

    # c & d. Scan all files for import counts and class/component definitions
    import_counts: Counter = Counter()
    definition_files: list[str] = []

    for f in source_files:
        full_path = repo / f
        try:
            lines = full_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except (OSError, UnicodeDecodeError):
            continue

        import_count = 0
        has_definition = False
        for line in lines:
            stripped = line.lstrip()
            if stripped.startswith(_IMPORT_PREFIXES):
                import_count += 1
            if stripped.startswith(_DEFINITION_PREFIXES):
                has_definition = True

        if import_count > 0:
            import_counts[f] = import_count
        if has_definition:
            definition_files.append(f)

    # Top 20 by import count
    for f, _ in import_counts.most_common(20):
        sampled.add(f)

    # Top 30 with definitions (sorted by path for stability)
    for f in sorted(definition_files)[:30]:
        sampled.add(f)

    # Read first 20 lines from each sampled file
    _STRUCTURAL_PREFIXES = _IMPORT_PREFIXES + _DEFINITION_PREFIXES

    header_blocks: list[str] = []
    for f in sorted(sampled):
        full_path = repo / f
        try:
            lines = full_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:20]
        except (OSError, UnicodeDecodeError):
            continue

        # Keep only structural lines
        structural: list[str] = []
        for line in lines:
            stripped = line.lstrip()
            if stripped.startswith(_STRUCTURAL_PREFIXES):
                structural.append(line)

        if structural:
            header_blocks.append(f"# {f}\n" + "\n".join(structural))

    return "\n\n".join(header_blocks)


def _strip_fences(content: str) -> str:
    """Strip markdown code fences if present."""
    lines = content.strip().splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines) + "\n"
