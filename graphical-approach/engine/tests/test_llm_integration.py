"""Tests for LLM integration (ontology generation + report synthesis).

All tests are unit-level — no real API calls. The Anthropic client is
mocked throughout. Tests verify:
- Correct API client configuration
- Prompt content (structural metadata, not source code)
- File I/O (YAML + summary written)
- Security boundary (analysis pipeline makes zero API calls)
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest


# ---------------------------------------------------------------------------
# TestClient
# ---------------------------------------------------------------------------

class TestClient:

    def test_get_client_raises_without_key(self, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        from portcullis_engine.llm.client import get_client
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            get_client()

    @patch("portcullis_engine.llm.client.Anthropic")
    def test_get_client_with_key(self, mock_anthropic, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
        from portcullis_engine.llm.client import get_client
        client = get_client()
        mock_anthropic.assert_called_once_with(api_key="sk-ant-test-key", timeout=120)

    @patch("portcullis_engine.llm.client.Anthropic")
    def test_call_claude_sends_correct_params(self, mock_anthropic, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-key")
        mock_message = MagicMock()
        mock_message.content = [MagicMock(text="response text")]
        mock_message.stop_reason = "end_turn"
        mock_anthropic.return_value.messages.create.return_value = mock_message

        from portcullis_engine.llm.client import call_claude
        result = call_claude("test prompt", system="test system", max_tokens=1024)

        assert result == "response text"
        mock_anthropic.return_value.messages.create.assert_called_once_with(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            temperature=0.3,
            system="test system",
            messages=[{"role": "user", "content": "test prompt"}],
        )


# ---------------------------------------------------------------------------
# TestOntologyGenerator
# ---------------------------------------------------------------------------

def _create_test_repo(tmp_path: Path) -> Path:
    """Create a minimal Python repo structure for testing."""
    repo = tmp_path / "test_repo"
    repo.mkdir()
    (repo / ".git").mkdir()

    # Package with __init__ and modules
    pkg = repo / "src" / "myapp"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("from myapp.service import UserService\n")
    (pkg / "service.py").write_text(
        "import os\nfrom myapp.models import User\n\n"
        "class UserService:\n    pass\n"
    )
    (pkg / "models.py").write_text(
        "from dataclasses import dataclass\n\n"
        "@dataclass\nclass User:\n    name: str\n"
    )

    # Test directory
    tests = repo / "tests"
    tests.mkdir()
    (tests / "__init__.py").write_text("")
    (tests / "test_service.py").write_text(
        "import pytest\nfrom myapp.service import UserService\n\n"
        "def test_user_service():\n    pass\n"
    )

    # Excluded directories
    (repo / "__pycache__").mkdir()
    (repo / "__pycache__" / "junk.pyc").write_text("binary")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "lib.py").write_text("venv stuff")

    return repo


class TestOntologyGenerator:

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_raises_if_ontology_exists(self, mock_claude, tmp_path):
        repo = _create_test_repo(tmp_path)
        (repo / "portcullis.ontology.yaml").write_text("project: test\n")

        from portcullis_engine.llm.ontology_generator import generate_ontology
        with pytest.raises(FileExistsError, match="already exists"):
            generate_ontology(str(repo))

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_scans_directory_not_source(self, mock_claude, tmp_path):
        repo = _create_test_repo(tmp_path)
        mock_claude.side_effect = [
            "project: test\nlayer_rules:\n  - pattern: src/\n    layer: core\n",
            "# Summary\nThis ontology proposes one layer.",
        ]

        from portcullis_engine.llm.ontology_generator import generate_ontology
        generate_ontology(str(repo), auto_approve=True)

        # Inspect the prompt sent to Claude
        user_prompt = mock_claude.call_args_list[0][0][0]

        # Should contain directory paths
        assert "src/myapp" in user_prompt or "src" in user_prompt
        assert "tests" in user_prompt

        # Should NOT contain full source code (more than structural lines)
        assert "binary" not in user_prompt  # __pycache__ content
        assert "venv stuff" not in user_prompt  # .venv content

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_samples_headers_max_20_lines(self, mock_claude, tmp_path):
        repo = _create_test_repo(tmp_path)

        # Create a file with >20 lines
        long_file = repo / "src" / "myapp" / "long_module.py"
        lines = [f"import mod_{i}" for i in range(10)]
        lines += [f"# comment line {i}" for i in range(30)]
        lines += ["class BigClass:", "    pass"]
        long_file.write_text("\n".join(lines))

        mock_claude.side_effect = [
            "project: test\nlayer_rules:\n  - pattern: src/\n    layer: core\n",
            "# Summary\nOne layer.",
        ]

        from portcullis_engine.llm.ontology_generator import generate_ontology
        generate_ontology(str(repo), auto_approve=True)

        user_prompt = mock_claude.call_args_list[0][0][0]

        # The sampled header section should not contain comment lines
        # beyond line 20 of any file
        assert "comment line 25" not in user_prompt

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_writes_yaml_and_summary(self, mock_claude, tmp_path):
        repo = _create_test_repo(tmp_path)
        mock_claude.side_effect = [
            "project: test\nlayer_rules:\n  - pattern: src/\n    layer: core\n",
            "# Summary\nThis ontology proposes one layer.",
        ]

        from portcullis_engine.llm.ontology_generator import generate_ontology
        result = generate_ontology(str(repo), auto_approve=True)

        yaml_path = repo / "portcullis.ontology.yaml"
        summary_path = repo / "portcullis.ontology.summary.md"

        assert yaml_path.exists()
        assert summary_path.exists()
        assert "layer_rules" in yaml_path.read_text()
        assert "Summary" in summary_path.read_text()
        assert result == str(yaml_path)

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_excludes_dotfiles(self, mock_claude, tmp_path):
        repo = _create_test_repo(tmp_path)
        mock_claude.side_effect = [
            "project: test\nlayer_rules:\n  - pattern: src/\n    layer: core\n",
            "# Summary\nOne layer.",
        ]

        from portcullis_engine.llm.ontology_generator import generate_ontology
        generate_ontology(str(repo), auto_approve=True)

        user_prompt = mock_claude.call_args_list[0][0][0]

        # Excluded directories should not appear
        assert "__pycache__" not in user_prompt
        assert ".venv" not in user_prompt
        assert ".git" not in user_prompt


# ---------------------------------------------------------------------------
# TestReportGenerator
# ---------------------------------------------------------------------------

class TestReportGenerator:

    def _sample_violations(self, count: int = 3) -> list[dict]:
        return [
            {
                "source_name": f"func_{i}",
                "target_name": f"target_{i}",
                "edge_type": "CALL",
                "source_layer": "interface",
                "target_layer": "persistence",
                "severity": "error" if i % 2 == 0 else "warning",
                "line": 10 + i,
                "message": f"Test violation {i}",
            }
            for i in range(count)
        ]

    @patch("portcullis_engine.llm.report_generator.call_claude")
    def test_sends_violations_not_source(self, mock_claude, tmp_path):
        mock_claude.return_value = "# Report\nClean codebase."

        from portcullis_engine.llm.report_generator import generate_report
        generate_report(
            project_name="test",
            violations=self._sample_violations(),
            coupling_matrix={("interface", "persistence"): 5},
            metrics={"total_nodes": 100, "classified_nodes": 95,
                     "enriched_edges": 200, "clean_rate": 98.5},
        )

        prompt = mock_claude.call_args[0][0]
        assert "func_0" in prompt  # violation data present
        assert "CALL" in prompt
        # No source code markers
        assert "def " not in prompt
        assert "class " not in prompt
        assert "import " not in prompt

    @patch("portcullis_engine.llm.report_generator.call_claude")
    def test_handles_empty_violations(self, mock_claude):
        mock_claude.return_value = "# Report\nClean codebase."

        from portcullis_engine.llm.report_generator import generate_report
        result = generate_report(
            project_name="test",
            violations=[],
            coupling_matrix={},
            metrics={"total_nodes": 50, "classified_nodes": 50,
                     "enriched_edges": 100, "clean_rate": 100.0},
        )

        assert result == "# Report\nClean codebase."

    @patch("portcullis_engine.llm.report_generator.call_claude")
    def test_handles_large_violation_list(self, mock_claude):
        mock_claude.return_value = "# Report\nMany violations."

        from portcullis_engine.llm.report_generator import generate_report
        generate_report(
            project_name="test",
            violations=self._sample_violations(150),
            coupling_matrix={},
            metrics={"total_nodes": 1000, "classified_nodes": 950,
                     "enriched_edges": 5000, "clean_rate": 97.0},
        )

        prompt = mock_claude.call_args[0][0]
        assert "Showing first 100 of 150 violations" in prompt

    @patch("portcullis_engine.llm.report_generator.call_claude")
    def test_writes_to_file(self, mock_claude, tmp_path):
        mock_claude.return_value = "# Test Report\nContent here."

        from portcullis_engine.llm.report_generator import generate_report
        out = tmp_path / "report.md"
        result = generate_report(
            project_name="test",
            violations=[],
            coupling_matrix={},
            metrics={"total_nodes": 10, "classified_nodes": 10,
                     "enriched_edges": 20, "clean_rate": 100.0},
            output_path=str(out),
        )

        assert out.exists()
        assert out.read_text() == "# Test Report\nContent here."
        assert result == "# Test Report\nContent here."


# ---------------------------------------------------------------------------
# TestSecurityBoundary
# ---------------------------------------------------------------------------

class TestSecurityBoundary:

    @patch("portcullis_engine.llm.ontology_generator.call_claude")
    def test_no_file_content_beyond_headers(self, mock_claude, tmp_path):
        """No file contributes more than 20 lines to the prompt."""
        repo = _create_test_repo(tmp_path)

        # Add a large file
        large = repo / "src" / "myapp" / "big.py"
        large.write_text("\n".join(
            [f"import pkg_{i}" for i in range(50)]
            + [f"class Cls{i}: pass" for i in range(50)]
        ))

        mock_claude.side_effect = [
            "project: test\nlayer_rules:\n  - pattern: src/\n    layer: core\n",
            "# Summary\nOne layer.",
        ]

        from portcullis_engine.llm.ontology_generator import generate_ontology
        generate_ontology(str(repo), auto_approve=True)

        prompt = mock_claude.call_args_list[0][0][0]

        # The prompt should not contain import_49 (line 50 of big.py)
        # because we only read the first 20 lines
        assert "pkg_49" not in prompt
        # But should contain early imports
        assert "pkg_0" in prompt

    def test_analysis_pipeline_zero_api_calls(self, tmp_path):
        """classify_nodes + evaluate never instantiate the Anthropic client."""
        from ontology.schema import Node, Edge
        from ontology.classifier import classify_nodes, build_node_lookup
        from ontology.rules import evaluate

        # Minimal config
        from ontology.schema import OntologyConfig, LayerRule
        config = OntologyConfig(
            project="test",
            description="test",
            layer_rules=[LayerRule(pattern="src/", layer="core")],
            role_rules=[],
        )

        nodes = [Node("n1", "MyClass", "CLASS", "src/mod.py")]
        edges = [Edge("n1", "n2", "CALL")]

        with patch("portcullis_engine.llm.client.Anthropic") as mock_api:
            classified = classify_nodes(nodes, config)
            lookup = build_node_lookup(classified)
            evaluate(edges, lookup, config)

            # The Anthropic client should NEVER be instantiated
            mock_api.assert_not_called()


# ---------------------------------------------------------------------------
# TestOntologyValidation
# ---------------------------------------------------------------------------

class TestOntologyValidation:

    def test_valid_ontology(self, tmp_path):
        yaml_content = (
            "project: test\n"
            "layer_rules:\n"
            "  - pattern: src/\n"
            "    layer: core\n"
            "  - pattern: tests/\n"
            "    layer: test\n"
            "deny_rules:\n"
            "  - from_layer: test\n"
            "    to_layer: core\n"
            "    severity: warning\n"
            "    message: Test depends on core\n"
        )
        yaml_path = tmp_path / "ontology.yaml"
        yaml_path.write_text(yaml_content)

        from portcullis_engine.llm.ontology_generator import validate_ontology
        errors = validate_ontology(yaml_path)
        assert errors == []

    def test_empty_layer_rules(self, tmp_path):
        yaml_path = tmp_path / "ontology.yaml"
        yaml_path.write_text("project: test\nlayer_rules: []\n")

        from portcullis_engine.llm.ontology_generator import validate_ontology
        errors = validate_ontology(yaml_path)
        assert any("layer_rules is empty" in e for e in errors)

    def test_deny_rule_references_missing_layer(self, tmp_path):
        yaml_content = (
            "project: test\n"
            "layer_rules:\n"
            "  - pattern: src/\n"
            "    layer: core\n"
            "deny_rules:\n"
            "  - from_layer: nonexistent\n"
            "    to_layer: core\n"
            "    severity: error\n"
            "    message: Bad rule\n"
        )
        yaml_path = tmp_path / "ontology.yaml"
        yaml_path.write_text(yaml_content)

        from portcullis_engine.llm.ontology_generator import validate_ontology
        errors = validate_ontology(yaml_path)
        assert any("nonexistent" in e for e in errors)

    def test_invalid_yaml_syntax(self, tmp_path):
        yaml_path = tmp_path / "ontology.yaml"
        yaml_path.write_text("project: test\n  bad indent: [")

        from portcullis_engine.llm.ontology_generator import validate_ontology
        errors = validate_ontology(yaml_path)
        assert any("YAML parse error" in e for e in errors)
