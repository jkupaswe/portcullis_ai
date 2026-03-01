"""Tests for the Markdown report writer.

Validates:
- Report generation with full mock data
- All expected sections present
- Report generation with empty results (edge case)
- _short() helper for qualified name truncation
- _centrality_table() table formatting
"""

from __future__ import annotations

from pathlib import Path

import pytest

from portcullis_engine.report_writer import write_report, _short, _centrality_table
from portcullis_engine.graph_analyzer import AnalysisResults, CentralityResult

from tests.conftest import make_centrality


# ---------------------------------------------------------------------------
# Full report generation
# ---------------------------------------------------------------------------

class TestWriteReport:

    def test_report_written_to_disk(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        result = write_report(mock_analysis_results, output, "owner/repo", "main")
        assert result == output
        assert output.exists()
        assert output.stat().st_size > 0

    def test_report_has_header(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "owner/test-repo", "main")
        content = output.read_text()
        assert "# Portcullis Code Analysis Report" in content
        assert "owner/test-repo" in content
        assert "main" in content

    def test_report_executive_summary(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Executive Summary" in content
        assert "100" in content  # node_count
        assert "250" in content  # edge_count

    def test_report_betweenness_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Betweenness Centrality" in content
        assert "bridge_fn" in content

    def test_report_pagerank_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "PageRank" in content

    def test_report_communities_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Architectural Communities" in content
        assert "well-modularised" in content  # 3 communities >= 3

    def test_report_cycles_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Dependency Cycles" in content
        assert "pkg.a" in content

    def test_report_drift_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Architectural Drift" in content

    def test_report_hub_nodes_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Hub Nodes" in content

    def test_report_graph_properties_section(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Graph Properties" in content
        assert "density" in content

    def test_report_recommendations(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Recommendations Summary" in content

    def test_report_footer(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Portcullis Code Analysis Engine" in content

    def test_report_length_reasonable(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert len(content) > 1000, f"Report too short: {len(content)} chars"

    def test_report_creates_parent_dirs(self, mock_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "nested" / "dir" / "report.md"
        write_report(mock_analysis_results, output, "repo", "main")
        assert output.exists()


# ---------------------------------------------------------------------------
# Empty results edge case
# ---------------------------------------------------------------------------

class TestEmptyReport:

    def test_empty_results_produces_valid_report(self, empty_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "empty.md"
        write_report(empty_analysis_results, output, "empty/repo", "main")
        content = output.read_text()
        assert "# Portcullis Code Analysis Report" in content
        assert "0" in content  # node_count

    def test_empty_report_has_recommendations(self, empty_analysis_results: AnalysisResults, tmp_path: Path):
        output = tmp_path / "empty.md"
        write_report(empty_analysis_results, output, "repo", "main")
        content = output.read_text()
        assert "Recommendations Summary" in content
        assert "well-structured" in content  # no critical issues


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

class TestShort:

    def test_short_name_unchanged(self):
        assert _short("foo.bar") == "foo.bar"

    def test_long_name_truncated(self):
        long_name = "a" * 100
        result = _short(long_name, max_len=50)
        assert len(result) == 50
        assert result.startswith("…")

    def test_exact_length_unchanged(self):
        name = "x" * 50
        assert _short(name, max_len=50) == name


class TestCentralityTable:

    def test_table_has_header(self):
        items = [make_centrality("fn1", 0.5)]
        table = _centrality_table(items)
        assert "| Rank | Name |" in table
        assert "|------|------|" in table

    def test_table_rows(self):
        items = [
            make_centrality("fn1", 0.5),
            make_centrality("fn2", 0.3),
        ]
        table = _centrality_table(items)
        assert "fn1" in table
        assert "fn2" in table
        # Rank numbers
        assert "| 1 |" in table
        assert "| 2 |" in table

    def test_table_single_item(self):
        items = [make_centrality("solo", 1.0)]
        table = _centrality_table(items)
        assert "solo" in table
