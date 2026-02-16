"""
Resolution accuracy tests for the tree-sitter + SCIP symbol mapping pipeline.

Run with: python -m pytest src/cli/test_resolution.py -v

These tests verify the core invariant:
  Given a file and a line number, the resolution pipeline returns
  either the CORRECT symbol that owns that line, or None.
  It must NEVER return the WRONG symbol.
"""
import os
import sys
import pytest

# Ensure src is on path
_src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from cli.symbol_mapper import extract_spans_from_content, find_enclosing_span
from cli.diff_parser import parse_unified_diff
from cli.formatters import Finding, GateReport
from cli.analyzers import (
    extract_ignore_directives_from_content,
    apply_suppressions,
    collapse_greenfield_boundaries,
    filter_established_package_boundaries,
    _identify_greenfield_packages,
)
from cli.formatters import format_json, format_text


# ============================================================
# Layer 1: Python tree-sitter span accuracy
# ============================================================

class TestPythonFunctionSpans:
    """Basic function spans resolve correctly."""

    def test_simple_functions(self):
        code = '''
def func_a():
    x = 1
    return x

def func_b():
    y = 2
    return y
'''
        spans = extract_spans_from_content(code, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # Line 2 (def func_a) -> func_a
        assert find_enclosing_span(spans, 2).name == "func_a"
        # Line 3 (x = 1) -> func_a
        assert find_enclosing_span(spans, 3).name == "func_a"
        # Line 6 (def func_b) -> func_b
        assert find_enclosing_span(spans, 6).name == "func_b"
        # Line 1 (blank) -> None
        assert find_enclosing_span(spans, 1) is None

    def test_class_method_spans(self):
        """Methods within classes resolve to the method, not the class."""
        code = '''
class MyClass:
    def method_a(self):
        return 1

    def method_b(self):
        return 2
'''
        spans = extract_spans_from_content(code, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # Line 3 (def method_a) -> method_a with parent MyClass
        span = find_enclosing_span(spans, 3)
        assert span.name == "method_a"
        assert span.parent_class == "MyClass"

        # Line 4 (return 1) -> method_a
        assert find_enclosing_span(spans, 4).name == "method_a"

    def test_nested_functions(self):
        """Inner functions resolve to the inner function, not outer."""
        code = '''
def outer():
    x = 1
    def inner():
        return x
    return inner()
'''
        spans = extract_spans_from_content(code, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # Line 3 (x = 1) -> outer
        assert find_enclosing_span(spans, 3).name == "outer"
        # Line 5 (return x inside inner) -> inner
        assert find_enclosing_span(spans, 5).name == "inner"

    def test_multiline_signature(self):
        """Multi-line function signatures are handled."""
        code = '''
def complex_function(
    param_a: str,
    param_b: int,
    param_c: float = 0.0
):
    return param_a
'''
        spans = extract_spans_from_content(code, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # The function name is on line 2, body on line 7
        span = find_enclosing_span(spans, 7)
        assert span is not None
        assert span.name == "complex_function"

    def test_decorated_function(self):
        """Decorated functions resolve at the def line."""
        code = '''
@staticmethod
@lru_cache(maxsize=128)
def cached_lookup(key):
    return db[key]
'''
        spans = extract_spans_from_content(code, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # Line 4 (def cached_lookup) -> cached_lookup
        assert find_enclosing_span(spans, 4).name == "cached_lookup"
        # Line 5 (return db[key]) -> cached_lookup
        assert find_enclosing_span(spans, 5).name == "cached_lookup"


# ============================================================
# Layer 1b: TypeScript tree-sitter span accuracy
# ============================================================

class TestTypeScriptFunctionSpans:

    def test_basic_functions(self):
        code = '''
function handleRequest(req: Request): Response {
    const data = parse(req.body);
    return new Response(data);
}

export function validateToken(token: string): boolean {
    if (!token) throw new Error("empty");
    return true;
}
'''
        spans = extract_spans_from_content(code, "typescript")
        if not spans:
            pytest.skip("TypeScript tree-sitter extractor not available")

        # Line 2 (function handleRequest)
        assert find_enclosing_span(spans, 2).name == "handleRequest"
        # Line 3 (const data = ...)
        assert find_enclosing_span(spans, 3).name == "handleRequest"
        # Line 7 (export function validateToken)
        assert find_enclosing_span(spans, 7).name == "validateToken"

    def test_class_methods(self):
        code = '''
export class AuthService {
    private token: string;

    constructor(config: Config) {
        this.token = config.secret;
    }

    async validate(input: string): Promise<boolean> {
        return this.token === input;
    }
}
'''
        spans = extract_spans_from_content(code, "typescript")
        if not spans:
            pytest.skip("TypeScript tree-sitter extractor not available")

        # At least the class should be found
        class_span = find_enclosing_span(spans, 2)
        assert class_span is not None

    def test_default_export_name_resolution(self):
        """Default exports with a name must resolve, not become 'default'."""
        code = '''
export default class Handler {
    handle(req: Request): Response {
        return new Response("ok");
    }
}
'''
        spans = extract_spans_from_content(
            code, "typescript", file_path="src/auth/Handler.ts"
        )
        if not spans:
            pytest.skip("TypeScript tree-sitter extractor not available")

        # Named default exports should use the actual class name
        class_spans = [s for s in spans if s.kind == "class"]
        assert len(class_spans) >= 1
        assert class_spans[0].name == "Handler"

        # No span should be named "default"
        default_spans = [s for s in spans if s.name == "default"]
        assert len(default_spans) == 0, \
            "Default export was not resolved! Got 'default' instead of actual name"

    def test_default_export_anonymous_skipped(self):
        """Anonymous default exports (no name node) produce no spans — this is expected."""
        code = '''
export default function() {
    return { status: "ok" };
}
'''
        spans = extract_spans_from_content(
            code, "typescript", file_path="src/utils/index.ts"
        )
        # Anonymous exports may produce 0 spans (extractor can't find name node).
        # If they DO produce spans, verify no "default" names remain.
        default_spans = [s for s in spans if s.name == "default"]
        assert len(default_spans) == 0, "Anonymous default export should not produce 'default' spans"


# ============================================================
# Layer 2: Diff parser
# ============================================================

class TestDiffParser:

    def test_simple_modification(self):
        diff = '''diff --git a/src/foo.py b/src/foo.py
--- a/src/foo.py
+++ b/src/foo.py
@@ -10,3 +10,4 @@ def existing():
     x = 1
-    y = 2
+    y = 3
+    z = 4
'''
        result = parse_unified_diff(diff)
        assert len(result) == 1
        fd = result[0]
        assert fd.status == "modified"
        assert fd.old_path == "src/foo.py"
        assert fd.new_path == "src/foo.py"
        assert len(fd.hunks) == 1
        h = fd.hunks[0]
        assert len(h.removed_lines) == 1
        assert len(h.added_lines) == 2

    def test_new_file(self):
        diff = '''diff --git a/src/new.py b/src/new.py
--- /dev/null
+++ b/src/new.py
@@ -0,0 +1,3 @@
+def hello():
+    pass
+
'''
        result = parse_unified_diff(diff)
        assert len(result) == 1
        fd = result[0]
        assert fd.status == "added"
        assert fd.old_path is None
        assert fd.new_path == "src/new.py"

    def test_deleted_file(self):
        diff = '''diff --git a/src/old.py b/src/old.py
--- a/src/old.py
+++ /dev/null
@@ -1,3 +0,0 @@
-def hello():
-    pass
-
'''
        result = parse_unified_diff(diff)
        assert len(result) == 1
        fd = result[0]
        assert fd.status == "deleted"
        assert fd.new_path is None

    def test_renamed_file(self):
        diff = '''diff --git a/src/old.py b/src/new.py
rename from src/old.py
rename to src/new.py
--- a/src/old.py
+++ b/src/new.py
@@ -1,3 +1,3 @@
 def hello():
-    pass
+    return 1
'''
        result = parse_unified_diff(diff)
        assert len(result) == 1
        fd = result[0]
        assert fd.status == "renamed"
        assert fd.old_path == "src/old.py"
        assert fd.new_path == "src/new.py"

    def test_multiple_files(self):
        diff = '''diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,1 +1,1 @@
-x = 1
+x = 2
diff --git a/b.py b/b.py
--- a/b.py
+++ b/b.py
@@ -1,1 +1,1 @@
-y = 1
+y = 2
'''
        result = parse_unified_diff(diff)
        assert len(result) == 2

    def test_line_numbering(self):
        """Verify line numbers are correct for added and removed lines."""
        diff = '''diff --git a/test.py b/test.py
--- a/test.py
+++ b/test.py
@@ -8,7 +8,8 @@ class Foo:
     def method(self):
         pass

-    old_line = 1
+    new_line_a = 1
+    new_line_b = 2

     def other(self):
         pass
'''
        result = parse_unified_diff(diff)
        assert len(result) == 1
        h = result[0].hunks[0]

        # Removed line should be at line 11 in old file
        assert h.removed_lines[0][0] == 11

        # Added lines should be at lines 11 and 12 in new file
        assert h.added_lines[0][0] == 11
        assert h.added_lines[1][0] == 12


# ============================================================
# Layer 3: Old-side resolution
# ============================================================

class TestOldSideResolution:

    def test_deleted_function(self):
        """Deleted function resolves via old-content tree-sitter parsing."""
        old_content = '''
def keep_me():
    return 1

def delete_me():
    return 2
'''
        spans = extract_spans_from_content(old_content, "python")
        if not spans:
            pytest.skip("Python tree-sitter extractor not available")

        # Line 5 in old file -> delete_me
        assert find_enclosing_span(spans, 5).name == "delete_me"

    def test_line_shift(self):
        """Old-side must use old content, not HEAD content."""
        old_content = '''
def func_a():
    return 1

def func_b():
    return 2
'''
        new_content = '''
def func_a():
    x = compute()
    y = transform(x)
    z = validate(y)
    return z

def func_b():
    return 2
'''
        old_spans = extract_spans_from_content(old_content, "python")
        new_spans = extract_spans_from_content(new_content, "python")
        if not old_spans:
            pytest.skip("Python tree-sitter extractor not available")

        # In old file, func_b starts at line 5
        assert find_enclosing_span(old_spans, 5).name == "func_b"

        # In new file, line 5 is inside func_a (because func_a expanded)
        assert find_enclosing_span(new_spans, 5).name == "func_a"


# ============================================================
# Layer 5: Suppression engine
# ============================================================

class TestSuppressionEngine:

    def test_inline_ignore_suppresses_finding(self):
        """Inline portcullis:ignore comment suppresses matching finding."""
        file_content = 'from services.sentinel import RevertEvent  # portcullis:ignore boundary_violation \u2014 intentional refactor per #432\n'
        directives = extract_ignore_directives_from_content(
            "src/models/foo.py", file_content
        )
        assert len(directives) == 1
        assert directives[0].finding_type == "boundary_violation"
        assert "intentional refactor" in (directives[0].reason or "")

        finding = Finding(
            finding_type="boundary_violation",
            severity="medium",
            title="New cross-package dependency",
            description="...",
            file_path="src/models/foo.py",
            line_number=1,
        )

        active, suppressed = apply_suppressions([finding], directives)
        assert len(active) == 0
        assert len(suppressed) == 1
        assert suppressed[0].suppressed is True
        assert "intentional refactor" in (suppressed[0].suppression_reason or "")

    def test_above_line_ignore_suppresses_next_line(self):
        """Comment on line above suppresses finding on next line."""
        file_content = '# portcullis:ignore breaking \u2014 approved in design review\ndef validate_token(strict=True):\n    pass\n'
        directives = extract_ignore_directives_from_content(
            "src/auth.py", file_content
        )

        finding = Finding(
            finding_type="breaking",
            severity="high",
            title="Breaking change",
            description="...",
            file_path="src/auth.py",
            line_number=2,  # the def line, one below the comment
        )

        active, suppressed = apply_suppressions([finding], directives)
        assert len(suppressed) == 1

    def test_bare_ignore_suppresses_all_types(self):
        """portcullis:ignore without a type suppresses all finding types."""
        file_content = 'from services.sentinel import X  # portcullis:ignore \u2014 tech debt sprint\n'
        directives = extract_ignore_directives_from_content(
            "src/models/foo.py", file_content
        )
        assert directives[0].finding_type is None  # None = suppress all types

        boundary_finding = Finding(
            finding_type="boundary_violation", severity="medium",
            title="...", description="...",
            file_path="src/models/foo.py", line_number=1,
        )
        hotspot_finding = Finding(
            finding_type="hotspot", severity="high",
            title="...", description="...",
            file_path="src/models/foo.py", line_number=1,
        )

        active, suppressed = apply_suppressions(
            [boundary_finding, hotspot_finding], directives
        )
        assert len(active) == 0
        assert len(suppressed) == 2

    def test_type_mismatch_does_not_suppress(self):
        """portcullis:ignore boundary_violation does NOT suppress a hotspot finding."""
        file_content = 'some_function()  # portcullis:ignore boundary_violation\n'
        directives = extract_ignore_directives_from_content(
            "src/foo.py", file_content
        )

        finding = Finding(
            finding_type="hotspot", severity="high",
            title="...", description="...",
            file_path="src/foo.py", line_number=1,
        )

        active, suppressed = apply_suppressions([finding], directives)
        assert len(active) == 1
        assert len(suppressed) == 0

    def test_suppressed_findings_excluded_from_exit_code(self):
        """GateReport.should_fail ignores suppressed findings."""
        active = [Finding(
            finding_type="hotspot", severity="low",
            title="...", description="...",
        )]
        suppressed = [Finding(
            finding_type="breaking", severity="critical",
            title="...", description="...",
            suppressed=True, suppression_reason="approved",
        )]

        report = GateReport(
            findings=active,
            suppressed_findings=suppressed,
            drift={}, metadata={},
        )

        # Should NOT fail on "high" — active finding is only "low"
        assert report.should_fail("high") is False
        # Should fail on "low" — active finding matches
        assert report.should_fail("low") is True

    def test_typescript_ignore_comment(self):
        """TypeScript // comment style works for ignore directives."""
        file_content = "import { RevertEvent } from '../services/sentinel';  // portcullis:ignore boundary_violation \u2014 TS refactor\n"
        directives = extract_ignore_directives_from_content(
            "src/models/foo.ts", file_content
        )
        assert len(directives) == 1
        assert directives[0].finding_type == "boundary_violation"

    def test_python_hash_comment(self):
        """Python # comment style works."""
        file_content = 'x = 1  # portcullis:ignore hotspot -- routine update\n'
        directives = extract_ignore_directives_from_content(
            "src/foo.py", file_content
        )
        assert len(directives) == 1
        assert directives[0].finding_type == "hotspot"
        assert directives[0].reason is not None
        assert "routine update" in directives[0].reason


# ============================================================
# Layer 6: Formatter
# ============================================================

class TestFormatters:

    def test_json_format(self):
        """JSON output is valid and contains expected keys."""
        from cli.formatters import format_json

        report = GateReport(
            findings=[Finding(
                finding_type="hotspot", severity="high",
                title="Test", description="Desc",
            )],
            suppressed_findings=[],
            drift={"symbols_modified": 1},
            metadata={"repo_path": "/tmp"},
        )

        import json
        output = format_json(report)
        data = json.loads(output)
        assert "findings" in data
        assert "suppressed" in data
        assert "drift" in data
        assert "metadata" in data
        assert "summary" in data
        assert data["summary"]["active"] == 1
        assert data["summary"]["max_severity"] == "high"

    def test_text_format(self):
        """Text output contains finding type and severity."""
        from cli.formatters import format_text

        report = GateReport(
            findings=[Finding(
                finding_type="hotspot", severity="high",
                title="Hotspot modified", description="You modified X",
                file_path="src/foo.py",
            )],
            suppressed_findings=[],
            drift={},
            metadata={},
        )

        output = format_text(report)
        assert "HOTSPOT" in output
        assert "HIGH" in output
        assert "src/foo.py" in output
        assert "1 finding" in output


# ============================================================
# Layer 7: GateReport severity logic
# ============================================================

class TestGateReport:

    def test_max_severity_no_findings(self):
        report = GateReport(findings=[], suppressed_findings=[], drift={}, metadata={})
        assert report.max_severity == "info"

    def test_max_severity_multiple(self):
        report = GateReport(
            findings=[
                Finding(finding_type="hotspot", severity="medium", title="", description=""),
                Finding(finding_type="breaking", severity="critical", title="", description=""),
                Finding(finding_type="boundary_violation", severity="low", title="", description=""),
            ],
            suppressed_findings=[],
            drift={}, metadata={},
        )
        assert report.max_severity == "critical"

    def test_should_fail_threshold(self):
        report = GateReport(
            findings=[
                Finding(finding_type="hotspot", severity="medium", title="", description=""),
            ],
            suppressed_findings=[],
            drift={}, metadata={},
        )
        assert report.should_fail("medium") is True
        assert report.should_fail("low") is True
        assert report.should_fail("high") is False
        assert report.should_fail("critical") is False


# ============================================================
# Layer 8: Greenfield boundary collapse
# ============================================================

class TestGreenfieldCollapse:

    def test_greenfield_package_boundaries_collapse(self):
        """26 boundary findings from a new package collapse into 1 INFO summary."""
        raw_findings = []
        targets = (
            ["cli"] * 15
            + ["services.graph"] * 2
            + ["models"] * 2
            + ["services.scip"] * 2
            + ["services.extractors.languages"] * 2
            + ["services"] * 1
            + ["services.git"] * 1
            + ["config"] * 1
        )
        for i, tgt in enumerate(targets):
            raw_findings.append(Finding(
                finding_type="boundary_violation",
                severity="medium",
                title=f"New cross-package dependency: historepo_ai.src.cli -> {tgt}",
                description=f"New cross-package dependency.",
                file_path=f"src/cli/file{i}.py",
                line_number=i + 1,
                evidence={
                    "source_package": "historepo_ai.src.cli",
                    "target_package": tgt,
                    "forward_edges": 0,
                    "reverse_edges": 0,
                    "import_line": f"from {tgt} import something",
                },
            ))

        # Edge matrix with NO outgoing edges from "historepo_ai.src.cli" (greenfield)
        edge_matrix = {
            ("services", "models"): 47,
            ("models", "services.graph"): 12,
        }

        result = collapse_greenfield_boundaries(raw_findings, edge_matrix)
        assert len(result) == 1
        assert result[0].severity == "info"
        assert result[0].evidence["greenfield_collapse"] is True
        assert result[0].evidence["total_imports"] == 26
        assert "historepo_ai.src.cli" in result[0].title

    def test_established_package_boundaries_not_collapsed(self):
        """Boundary findings from established packages keep original severity."""
        raw_findings = [
            Finding(
                finding_type="boundary_violation",
                severity="medium",
                title="New cross-package dependency: models -> cli",
                description="...",
                evidence={
                    "source_package": "models",
                    "target_package": "cli",
                    "forward_edges": 0,
                    "reverse_edges": 0,
                },
            ),
        ]

        # Edge matrix WHERE "models" has existing outgoing edges (established)
        edge_matrix = {
            ("models", "services.graph"): 12,
            ("models", "services.scip"): 8,
        }

        result = collapse_greenfield_boundaries(raw_findings, edge_matrix)
        assert len(result) == 1
        assert result[0].severity == "medium"  # NOT collapsed

    def test_high_severity_never_collapses(self):
        """Reverse direction findings from greenfield packages stay HIGH."""
        raw_findings = [
            Finding(
                finding_type="boundary_violation",
                severity="high",
                title="Reverse dependency",
                description="...",
                evidence={"source_package": "cli", "target_package": "models"},
            ),
            Finding(
                finding_type="boundary_violation",
                severity="medium",
                title="New cross-package dependency",
                description="...",
                evidence={
                    "source_package": "cli",
                    "target_package": "models",
                    "forward_edges": 0,
                    "reverse_edges": 0,
                },
            ),
        ]

        edge_matrix = {}  # cli is greenfield

        result = collapse_greenfield_boundaries(raw_findings, edge_matrix)
        # HIGH finding passes through, MEDIUM collapses
        assert len(result) == 2
        high_findings = [f for f in result if f.severity == "high"]
        info_findings = [f for f in result if f.severity == "info"]
        assert len(high_findings) == 1
        assert len(info_findings) == 1

    def test_format_text_greenfield_collapse(self):
        """Collapsed greenfield finding renders as compact summary, not 26 blocks."""
        finding = Finding(
            finding_type="boundary_violation",
            severity="info",
            title="New package `cli` established 26 cross-package dependencies",
            description="across 5 target packages",
            evidence={
                "greenfield_collapse": True,
                "source_package": "cli",
                "total_imports": 26,
                "target_packages": {
                    "cli": 15, "services.graph": 2, "models": 2,
                    "services.scip": 2, "services.extractors.languages": 2,
                    "services": 1,
                },
            },
        )
        report = GateReport(findings=[finding], suppressed_findings=[], drift={}, metadata={})
        output = format_text(report)

        assert "NEW PACKAGE DEPENDENCIES" in output
        assert "26 cross-package dependencies" in output
        assert "services.graph" in output
        # Should NOT contain 26 separate finding blocks
        assert output.count("BOUNDARY VIOLATION") == 0

    def test_renamed_package_not_greenfield(self):
        """A package renamed in the same PR should NOT collapse — it has history."""
        raw_findings = [
            Finding(
                finding_type="boundary_violation",
                severity="medium",
                title="New cross-package dependency",
                description="...",
                evidence={
                    "source_package": "cli_utils",
                    "target_package": "models",
                    "forward_edges": 0,
                    "reverse_edges": 0,
                },
            ),
            Finding(
                finding_type="boundary_violation",
                severity="medium",
                title="New cross-package dependency",
                description="...",
                evidence={
                    "source_package": "cli_utils",
                    "target_package": "services",
                    "forward_edges": 0,
                    "reverse_edges": 0,
                },
            ),
        ]

        # Edge matrix has edges from the OLD package name "utils" (pre-rename)
        # but nothing from "cli_utils" (new name)
        edge_matrix = {
            ("utils", "models"): 15,
            ("utils", "services"): 8,
        }

        # Rename mapping: new_name -> old_name
        renamed_packages = {"cli_utils": "utils"}

        result = collapse_greenfield_boundaries(raw_findings, edge_matrix, renamed_packages)
        # Should NOT collapse — "cli_utils" is really "utils" renamed, which has edges
        assert len(result) == 2
        assert all(f.severity == "medium" for f in result)

    def test_format_text_caps_target_packages_at_5(self):
        """When a greenfield package imports from >5 targets, cap the list."""
        finding = Finding(
            finding_type="boundary_violation",
            severity="info",
            title="New package `sdk` established 40 cross-package dependencies",
            description="across 8 target packages",
            evidence={
                "greenfield_collapse": True,
                "source_package": "sdk",
                "total_imports": 40,
                "target_packages": {
                    "services.graph": 12, "models": 8, "services.scip": 4,
                    "utils": 3, "config": 2, "services.temporal": 2,
                    "services.git": 1, "server": 1,
                },
            },
        )
        report = GateReport(findings=[finding], suppressed_findings=[], drift={}, metadata={})
        output = format_text(report)

        # Top 5 by count should appear
        assert "services.graph (12)" in output
        assert "models (8)" in output
        assert "services.scip (4)" in output
        assert "utils (3)" in output
        assert "config (2)" in output
        # Remaining 3 should be collapsed
        assert "and 3 others" in output
        # These should NOT appear as individual entries
        assert "server (1)" not in output
