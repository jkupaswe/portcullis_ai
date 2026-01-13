# Portcullis GitHub Action PR Review - Implementation Plan

**Version:** 1.0
**Based on Spec:** v3.2 (Hidden Iceberg Fix + Intent-Risk Sync)
**Author:** Claude (Principal Engineer Analysis)
**Date:** 2026-01-13

---

## Executive Summary

This document outlines the implementation plan for integrating the GitHub Action PR Review feature into Portcullis. The plan leverages the existing codebase extensively, reusing ~70% of the analysis logic while building new PR-specific components.

---

## 1. Architecture Overview

### 1.1 Current Portcullis Architecture

```
historepo_ai/
├── src/
│   ├── models/           # Data structures (sentinel_schemas, temporal_schemas)
│   ├── server/           # MCP tool handlers (sentinel_tools, temporal_tools)
│   ├── services/         # Core logic
│   │   ├── sentinel/     # Risk assessment, zombie detection, oscillation
│   │   ├── temporal/     # Breaking change detection, dependency tracking
│   │   ├── breaking_change/  # Breaking change schemas and detection
│   │   └── scip/         # SCIP extractors for multiple languages
│   ├── storage/          # Persistence layer
│   └── tools/            # External integrations (github_tools.py - minimal)
├── tests/                # Pytest test suite
└── .github/              # GitHub workflows
```

### 1.2 Proposed PR Review Addition

```
historepo_ai/
├── src/
│   ├── models/
│   │   ├── sentinel_schemas.py      # EXISTING: RiskLevel, RiskAssessment
│   │   ├── pr_review_models.py      # NEW: InlineComment, TruncationInfo, ReviewSubmission
│   │   └── pr_summary_models.py     # NEW: PRRiskSummary, PRVerdict, FileRiskSummary
│   ├── server/
│   │   ├── sentinel_tools.py        # EXISTING: analyze_patch_risk, etc.
│   │   └── pr_review_tools.py       # NEW: MCP tools for PR review
│   ├── services/
│   │   ├── sentinel/                # EXISTING: Heavily reused
│   │   ├── pr_review/               # NEW: PR review service module
│   │   │   ├── __init__.py
│   │   │   ├── pr_analyzer.py       # Orchestrates analysis
│   │   │   ├── github_client.py     # GitHub API operations
│   │   │   ├── comment_generator.py # Generates inline comments
│   │   │   ├── risk_aggregator.py   # Aggregates findings (spec Component 4)
│   │   │   └── summary_renderer.py  # Renders markdown summaries (spec Component 3)
│   │   └── tools/
│   │       └── github_tools.py      # EXTEND: Add PR comment posting
│   └── storage/
│       └── pr_review_store.py       # NEW: Cache for PR analysis results
├── tests/
│   └── test_pr_review.py            # NEW: Comprehensive tests
└── .github/
    └── actions/
        └── portcullis-review/       # NEW: GitHub Action
            ├── action.yml
            └── entrypoint.py
```

---

## 2. Component Mapping: Spec to Implementation

### 2.1 Models (Spec Components 1-2)

| Spec Component | New File | Reuses From |
|----------------|----------|-------------|
| `CommentType` enum | `pr_review_models.py` | New (but mirrors `sentinel_schemas.py` patterns) |
| `Severity` enum | `pr_review_models.py` | Maps to `RiskLevel` in `sentinel_schemas.py` |
| `InlineComment` | `pr_review_models.py` | New |
| `TruncationInfo` | `pr_review_models.py` | New |
| `ReviewSubmission` | `pr_review_models.py` | New |
| `PRRiskLevel` enum | `pr_summary_models.py` | Maps to `RiskLevel` in `sentinel_schemas.py` |
| `PRVerdict` enum | `pr_summary_models.py` | New |
| `FileRiskSummary` | `pr_summary_models.py` | New |
| `PRRiskSummary` | `pr_summary_models.py` | Aggregates `RiskAssessment` from sentinel |

**Key Reuse Opportunity:**
```python
# pr_review_models.py can directly import and extend:
from models.sentinel_schemas import RiskLevel, RiskAssessment
from services.breaking_change.schemas import BreakingChangeAssessment

# Map existing RiskLevel to Severity:
SENTINEL_TO_SEVERITY = {
    RiskLevel.CRITICAL: Severity.CRITICAL,
    RiskLevel.HIGH: Severity.HIGH,
    RiskLevel.MEDIUM: Severity.MEDIUM,
    RiskLevel.LOW: Severity.LOW,
    RiskLevel.NONE: Severity.INFO,
}
```

### 2.2 Services (Spec Components 3-4)

| Spec Component | Implementation | Reuses |
|----------------|----------------|--------|
| `PRSummaryRenderer` | `services/pr_review/summary_renderer.py` | Markdown patterns from `sentinel_tools.py:391-760` |
| `RiskAggregator` | `services/pr_review/risk_aggregator.py` | Risk scoring formulas from `HistoricalSentinelService` |

**Existing Code to Leverage:**

1. **Risk Scoring Formula** (from `sentinel_service.py`):
   ```python
   # Already implemented in sentinel service:
   total_risk = revert*0.35 + oscillation*0.25 + zombie*0.20 + graph*0.20
   # Score thresholds: ≥0.8→CRITICAL, ≥0.6→HIGH, ≥0.4→MEDIUM, ≥0.2→LOW
   ```

2. **Breaking Change Detection** (from `temporal/breaking_change_detector.py`):
   ```python
   # Risk = log₁₀(total_dependents + 1) × InteractionMultiplier × HistoryMultiplier
   # Already computes: direct_dependents, transitive_dependents, subclass_count
   ```

3. **Markdown Formatting** (from `sentinel_tools.py:391-760`):
   - `_format_risk_assessment()` - Risk level headers and emojis
   - `_format_symbol_risk_profile()` - Metric tables
   - `_format_zombie_check()` - Zombie pattern formatting
   - `_format_chestertons_fences()` - Fence detection output

---

## 3. Detailed File Specifications

### 3.1 `src/models/pr_review_models.py`

```python
"""
PR Review Models - v3.2: Impact-sorted comments with truncation awareness.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Literal, Dict
from enum import Enum

# REUSE existing enums
from models.sentinel_schemas import RiskLevel as SentinelRiskLevel


class CommentType(Enum):
    """Types of inline comments Portcullis can generate."""
    BREAKING_CHANGE = "breaking_change"      # Maps to BreakingChangeAssessment
    INTENT_DRIFT = "intent_drift"            # Maps to Sentinel intent analysis
    BLAST_RADIUS = "blast_radius"            # Maps to dependency graph analysis
    CHESTERTONS_FENCE = "chestertons_fence"  # Maps to find_chestertons_fences()
    HIGH_OSCILLATION = "high_oscillation"    # Maps to OscillationMetrics
    ZOMBIE_PATTERN = "zombie_pattern"        # Maps to zombie detection
    SECURITY_CONCERN = "security_concern"    # NEW: LLM-detected security issues


class Severity(Enum):
    """Severity levels aligned with existing RiskLevel."""
    INFO = "info"       # Maps to RiskLevel.NONE
    LOW = "low"         # Maps to RiskLevel.LOW
    MEDIUM = "medium"   # Maps to RiskLevel.MEDIUM
    HIGH = "high"       # Maps to RiskLevel.HIGH
    CRITICAL = "critical"  # Maps to RiskLevel.CRITICAL

    @classmethod
    def from_sentinel_risk(cls, risk: SentinelRiskLevel) -> "Severity":
        """Convert Sentinel RiskLevel to Severity."""
        mapping = {
            SentinelRiskLevel.CRITICAL: cls.CRITICAL,
            SentinelRiskLevel.HIGH: cls.HIGH,
            SentinelRiskLevel.MEDIUM: cls.MEDIUM,
            SentinelRiskLevel.LOW: cls.LOW,
            SentinelRiskLevel.NONE: cls.INFO,
        }
        return mapping.get(risk, cls.INFO)

    @property
    def weight(self) -> int:
        """Numeric weight for sorting."""
        return {"info": 1, "low": 2, "medium": 3, "high": 4, "critical": 5}[self.value]


@dataclass
class InlineComment:
    """A single inline comment to post on a PR."""
    # ... (as per spec, with impact_score property)

    @classmethod
    def from_risk_assessment(cls, assessment: "RiskAssessment", file_path: str, line: int) -> "InlineComment":
        """Factory: Create InlineComment from existing Sentinel RiskAssessment."""
        # REUSE existing assessment data
        ...


@dataclass
class TruncationInfo:
    """v3.2: Hidden Iceberg problem solution."""
    # ... (as per spec)


@dataclass
class ReviewSubmission:
    """Complete PR review payload."""
    # ... (as per spec)
```

### 3.2 `src/services/pr_review/pr_analyzer.py`

```python
"""
PR Analyzer - Orchestrates Portcullis analysis for a PR.

HEAVILY REUSES:
- HistoricalSentinelService for risk analysis
- TemporalSCIPService for breaking changes
- Dependency graph for blast radius
"""
from typing import List, Tuple, Optional
import asyncio

# REUSE existing services
from services.sentinel import HistoricalSentinelService
from services.temporal import TemporalSCIPService

# NEW models
from models.pr_review_models import InlineComment, CommentType, Severity
from models.pr_summary_models import PRRiskSummary, PRVerdict


class PRAnalyzer:
    """
    Analyzes a PR by delegating to existing Portcullis services.
    """

    def __init__(
        self,
        sentinel_service: HistoricalSentinelService,
        temporal_service: TemporalSCIPService,
    ):
        self._sentinel = sentinel_service
        self._temporal = temporal_service

    async def analyze_pr(
        self,
        base_sha: str,
        head_sha: str,
        changed_files: List[str],
    ) -> Tuple[PRRiskSummary, List[InlineComment]]:
        """
        Analyze a PR and return summary + inline comments.

        REUSES:
        - sentinel.analyze_patch_risk() for each file
        - temporal.get_breaking_changes() for breaking change detection
        - sentinel.find_chestertons_fences() for fence detection
        - sentinel.check_zombie_pattern() for zombie detection
        """
        all_comments: List[InlineComment] = []
        total_blast_radius = 0

        # Analyze each changed file using EXISTING sentinel service
        for file_path in changed_files:
            # Get diff for file
            diff = await self._get_file_diff(base_sha, head_sha, file_path)

            # REUSE: Sentinel risk analysis
            risk_assessment = await self._sentinel.analyze_patch_risk(
                file_path=file_path,
                diff_content=diff,
            )

            # Convert to InlineComment
            if risk_assessment.risk_level != RiskLevel.NONE:
                comment = InlineComment.from_risk_assessment(
                    risk_assessment, file_path, line=1  # TODO: Extract from diff
                )
                all_comments.append(comment)

            # REUSE: Breaking change detection
            breaking_changes = await self._temporal.get_breaking_changes(
                file_path=file_path,
                since_commit=base_sha,
            )
            for bc in breaking_changes:
                comment = self._breaking_change_to_comment(bc, file_path)
                all_comments.append(comment)
                total_blast_radius += bc.transitive_dependents_count

            # REUSE: Chesterton's Fence detection
            fences = await self._sentinel.find_chestertons_fences(file_path)
            for fence in fences:
                if self._fence_affected_by_diff(fence, diff):
                    comment = self._fence_to_comment(fence, file_path)
                    all_comments.append(comment)

            # REUSE: Zombie pattern detection
            zombie_result = await self._sentinel.check_zombie_pattern(
                file_path=file_path,
                diff_content=diff,
            )
            if zombie_result.get("is_zombie"):
                comment = self._zombie_to_comment(zombie_result, file_path)
                all_comments.append(comment)

        # Aggregate using new RiskAggregator (spec Component 4)
        from services.pr_review.risk_aggregator import RiskAggregator

        aggregator = RiskAggregator(max_inline_comments=25)
        for comment in all_comments:
            aggregator.add_comment(comment)

        summary, filtered_comments = aggregator.aggregate(
            pr_number=0,  # Will be set by caller
            head_sha=head_sha,
            files_analyzed=len(changed_files),
            total_blast_radius=total_blast_radius,
        )

        return summary, filtered_comments
```

### 3.3 `src/services/pr_review/risk_aggregator.py`

This is almost exactly as specified in the spec (Component 4), with these integration points:

```python
"""
Risk Aggregator - v3.2: Intent-gated verdicts and impact-sorted truncation.

REUSES:
- Risk scoring thresholds from HistoricalSentinelService
- Score calculations match sentinel patterns
"""

# Key integration: Use same thresholds as Sentinel
RISK_SCORE_THRESHOLDS = {
    "critical": 0.8,  # Same as sentinel_service.py
    "high": 0.6,
    "medium": 0.4,
    "low": 0.2,
}

# v3.2 NEW: Intent alignment threshold
INTENT_ALIGNMENT_THRESHOLD = 0.5
```

### 3.4 `src/services/pr_review/github_client.py`

```python
"""
GitHub Client - Extends existing github_tools.py with write operations.
"""
from github import Github
from typing import List, Optional

# EXTEND existing client
from tools.github_tools import GitHubTools


class PRReviewClient(GitHubTools):
    """
    Extended GitHub client for PR review operations.

    INHERITS:
    - get_repo()
    - fetch_commit_data()
    - fetch_pull_requests()
    - fetch_issues()

    ADDS:
    - submit_review()
    - post_comment()
    - get_pr_diff()
    """

    def get_pr_diff(self, repo_name: str, pr_number: int) -> str:
        """Get the unified diff for a PR."""
        repo = self.get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        # PyGithub provides diff via pr.get_files()
        ...

    def submit_review(
        self,
        repo_name: str,
        pr_number: int,
        commit_sha: str,
        event: str,  # "APPROVE", "REQUEST_CHANGES", "COMMENT"
        body: str,
        comments: List[dict],
    ) -> dict:
        """
        Submit a PR review with inline comments.

        Uses: repo.get_pull(pr_number).create_review()
        """
        repo = self.get_repo(repo_name)
        pr = repo.get_pull(pr_number)

        review = pr.create_review(
            commit=repo.get_commit(commit_sha),
            body=body,
            event=event,
            comments=comments,
        )
        return {"id": review.id, "state": review.state}
```

### 3.5 `src/server/pr_review_tools.py`

```python
"""
PR Review MCP Tools - Following sentinel_tools.py pattern.
"""
from typing import Dict, List, Any
from mcp.types import Tool, TextContent


def get_pr_review_tools() -> List[Tool]:
    """Return PR review MCP tools."""
    return [
        Tool(
            name="analyze_pr_risk",
            description="""Analyze a GitHub PR for temporal and intent-based risks.

Returns:
- Overall risk assessment with verdict (APPROVE, NEEDS_REVIEW, REQUEST_CHANGES)
- Inline comments for each finding, sorted by impact
- Truncation info if findings exceed limit

This is the main entry point for PR review analysis.""",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_name": {"type": "string", "description": "GitHub repo (owner/name)"},
                    "pr_number": {"type": "integer", "description": "PR number"},
                    "submit_review": {"type": "boolean", "default": False},
                    "max_comments": {"type": "integer", "default": 25},
                },
                "required": ["repo_name", "pr_number"]
            }
        ),
        Tool(
            name="get_pr_risk_summary",
            description="Get just the risk summary without inline comments.",
            inputSchema={...}
        ),
    ]


async def handle_pr_review_tool(
    name: str,
    arguments: Dict[str, Any],
    pr_analyzer: "PRAnalyzer",
    github_client: "PRReviewClient",
) -> List[TextContent]:
    """Handle PR review tool invocations."""
    # Pattern from sentinel_tools.py
    ...
```

---

## 4. Integration with MCP Server

### 4.1 Changes to `src/server/mcp_server.py`

```python
# Add to imports
from server.pr_review_tools import get_pr_review_tools, handle_pr_review_tool
from services.pr_review import create_pr_review_service

# Add to get_services()
def get_services(repo_path: str = None):
    ...
    # Add PR Review service (depends on sentinel + temporal)
    try:
        from services.pr_review import create_pr_review_service

        pr_review_service = create_pr_review_service(
            sentinel_service=services_dict.get("sentinel"),
            temporal_service=services_dict.get("temporal"),
            github_token=os.environ.get("GITHUB_TOKEN"),
        )
        services_dict["pr_review"] = pr_review_service
        print(f"[MCP] PR Review service initialized", file=sys.stderr)
    except Exception as e:
        print(f"[MCP] PR Review service not available: {e}", file=sys.stderr)
        services_dict["pr_review"] = None

# Add to list_tools()
@server.list_tools()
async def list_tools():
    tools = [...]
    tools.extend(get_pr_review_tools())  # Add PR review tools
    return tools

# Add to call_tool()
@server.call_tool()
async def call_tool(name: str, arguments: dict):
    ...
    # Check if it's a PR review tool
    pr_review_tool_names = [t.name for t in get_pr_review_tools()]
    if name in pr_review_tool_names:
        services = get_services(repo_path)
        if services.get("pr_review") is None:
            return [TextContent(
                type="text",
                text="PR Review service not available. Set GITHUB_TOKEN."
            )]
        result = await handle_pr_review_tool(name, arguments, services["pr_review"])
        return result
```

---

## 5. GitHub Action Implementation

### 5.1 `.github/actions/portcullis-review/action.yml`

```yaml
name: 'Portcullis PR Review'
description: 'AI-powered temporal code review'
author: 'Portcullis AI'

inputs:
  github-token:
    description: 'GitHub token for API access'
    required: true
  max-comments:
    description: 'Maximum inline comments to post'
    default: '25'
  fail-on-critical:
    description: 'Fail the action if critical issues found'
    default: 'false'

runs:
  using: 'composite'
  steps:
    - name: Setup Python
      uses: actions/setup-python@v4
      with:
        python-version: '3.11'

    - name: Install Portcullis
      shell: bash
      run: |
        pip install -e ./historepo_ai

    - name: Run Analysis
      shell: bash
      env:
        GITHUB_TOKEN: ${{ inputs.github-token }}
        PR_NUMBER: ${{ github.event.pull_request.number }}
        REPO_NAME: ${{ github.repository }}
      run: |
        python .github/actions/portcullis-review/entrypoint.py
```

### 5.2 `.github/actions/portcullis-review/entrypoint.py`

```python
#!/usr/bin/env python3
"""
Portcullis GitHub Action entrypoint.

Uses the PR Review service to analyze and comment on PRs.
"""
import os
import sys
import asyncio

# Add historepo_ai to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', '..', 'historepo_ai', 'src'))

from services.pr_review import create_pr_review_service
from services.git_service import GitService


async def main():
    repo_name = os.environ["REPO_NAME"]
    pr_number = int(os.environ["PR_NUMBER"])
    github_token = os.environ["GITHUB_TOKEN"]
    max_comments = int(os.environ.get("MAX_COMMENTS", "25"))

    # Initialize services
    git_service = GitService(".")

    # Create PR review service
    pr_service = await create_pr_review_service(
        git_service=git_service,
        github_token=github_token,
    )

    # Analyze PR
    summary, comments = await pr_service.analyze_pr(
        repo_name=repo_name,
        pr_number=pr_number,
        max_comments=max_comments,
    )

    # Submit review
    await pr_service.submit_review(
        repo_name=repo_name,
        pr_number=pr_number,
        summary=summary,
        comments=comments,
    )

    # Exit with error if critical and configured to fail
    if os.environ.get("FAIL_ON_CRITICAL") == "true":
        if summary.verdict.name == "BLOCK":
            sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
```

---

## 6. Reuse Summary

### 6.1 Code Reuse by Component

| Component | Reuse % | From |
|-----------|---------|------|
| Risk Scoring | 90% | `HistoricalSentinelService._calculate_risk_score()` |
| Breaking Change Detection | 100% | `TemporalSCIPService.get_breaking_changes()` |
| Zombie Detection | 100% | `HistoricalSentinelService.check_zombie_pattern()` |
| Oscillation Analysis | 100% | `HistoricalSentinelService.get_oscillation_metrics()` |
| Chesterton's Fence | 100% | `HistoricalSentinelService.find_chestertons_fences()` |
| Dependency Graph | 100% | `TemporalSCIPService.get_dependents()` |
| Markdown Formatting | 70% | `sentinel_tools.py` formatting helpers |
| GitHub API (Read) | 100% | `GitHubTools` class |
| GitHub API (Write) | 0% | NEW |
| Intent Alignment | 60% | Extends sentinel intent analysis |
| Truncation Logic | 0% | NEW (v3.2 feature) |
| Verdict Determination | 40% | Extends sentinel risk thresholds |

### 6.2 New Code Required

1. **Models** (~400 LOC):
   - `pr_review_models.py`: InlineComment, TruncationInfo, ReviewSubmission
   - `pr_summary_models.py`: PRRiskSummary, PRVerdict, FileRiskSummary

2. **Services** (~800 LOC):
   - `pr_analyzer.py`: Orchestration (~200 LOC)
   - `risk_aggregator.py`: Aggregation + v3.2 features (~350 LOC)
   - `summary_renderer.py`: Markdown rendering (~150 LOC)
   - `github_client.py`: Write operations (~100 LOC)

3. **MCP Tools** (~200 LOC):
   - `pr_review_tools.py`: Tool definitions and handlers

4. **GitHub Action** (~100 LOC):
   - `action.yml` + `entrypoint.py`

5. **Tests** (~600 LOC):
   - `test_pr_review.py`: Comprehensive tests

**Total New Code:** ~2,100 LOC
**Reused Code:** ~4,000+ LOC (existing services)

---

## 7. Testing Strategy

### 7.1 Test Categories

```python
# tests/test_pr_review.py

class TestInlineComment:
    """Unit tests for InlineComment model."""
    def test_impact_score_calculation(self): ...
    def test_from_risk_assessment_factory(self): ...
    def test_to_github_comment_format(self): ...

class TestTruncationInfo:
    """Unit tests for Hidden Iceberg fix."""
    def test_hidden_critical_detection(self): ...
    def test_truncation_markdown_rendering(self): ...

class TestRiskAggregator:
    """Unit tests for aggregation logic."""
    def test_impact_sorting(self): ...
    def test_intent_gating_verdict(self): ...  # v3.2
    def test_truncation_at_limit(self): ...

class TestPRAnalyzer:
    """Integration tests with mocked services."""
    def test_full_pr_analysis(self): ...
    def test_reuses_sentinel_service(self): ...
    def test_reuses_temporal_service(self): ...

class TestIntentRiskSync:
    """v3.2: Intent alignment verdict capping."""
    def test_low_intent_caps_verdict(self): ...
    def test_high_intent_allows_approve(self): ...
```

### 7.2 Test Data

Reuse existing test fixtures from:
- `tests/test_history_sentinel.py` - Risk assessment fixtures
- `tests/test_breaking_change_module.py` - Breaking change fixtures
- `tests/test_pr_comment_fixes.py` - PR comment patterns

---

## 8. Implementation Order

### Phase 1: Models (Day 1)
1. Create `pr_review_models.py` with core dataclasses
2. Create `pr_summary_models.py` with summary models
3. Add unit tests for models

### Phase 2: Core Services (Day 2-3)
1. Implement `risk_aggregator.py` with v3.2 features
2. Implement `summary_renderer.py`
3. Implement `pr_analyzer.py` (orchestration)
4. Add integration tests

### Phase 3: GitHub Integration (Day 4)
1. Extend `github_tools.py` with write operations
2. Create `github_client.py`
3. Add GitHub API tests (mocked)

### Phase 4: MCP Integration (Day 5)
1. Create `pr_review_tools.py`
2. Integrate into `mcp_server.py`
3. Add MCP tool tests

### Phase 5: GitHub Action (Day 6)
1. Create `action.yml`
2. Create `entrypoint.py`
3. Test in a real PR

---

## 9. Configuration

### 9.1 Environment Variables

```bash
# Required for PR Review
GITHUB_TOKEN=ghp_xxxxx              # GitHub PAT with PR read/write

# Optional
PORTCULLIS_MAX_COMMENTS=25          # Max inline comments
PORTCULLIS_INTENT_THRESHOLD=0.5     # Intent alignment threshold (v3.2)
PORTCULLIS_FAIL_ON_CRITICAL=false   # Fail CI on critical issues
```

### 9.2 VS Code Settings (Future)

```json
{
  "portcullis.prReview.enabled": true,
  "portcullis.prReview.maxComments": 25,
  "portcullis.prReview.autoSubmit": false
}
```

---

## 10. Risks and Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| GitHub API rate limits | Medium | Implement caching, batch requests |
| Large PRs (100+ files) | High | Progressive analysis, timeout handling |
| Sentinel service unavailable | High | Graceful fallback to basic analysis |
| Intent alignment false positives | Medium | Tune threshold, allow override |

---

## 11. Success Criteria

1. **Functional**: PR review posts correctly formatted comments
2. **Performance**: Analysis completes in <60s for typical PRs
3. **Accuracy**: v3.2 features work as specified (truncation, intent-gating)
4. **Integration**: Seamlessly reuses existing Sentinel/Temporal services
5. **Testability**: >80% test coverage on new code

---

## Appendix A: File-by-File Checklist

```
[ ] src/models/pr_review_models.py
[ ] src/models/pr_summary_models.py
[ ] src/services/pr_review/__init__.py
[ ] src/services/pr_review/pr_analyzer.py
[ ] src/services/pr_review/risk_aggregator.py
[ ] src/services/pr_review/summary_renderer.py
[ ] src/services/pr_review/github_client.py
[ ] src/server/pr_review_tools.py
[ ] src/server/mcp_server.py (modify)
[ ] tests/test_pr_review.py
[ ] .github/actions/portcullis-review/action.yml
[ ] .github/actions/portcullis-review/entrypoint.py
```

---

*Document Version: 1.0*
*Ready for Review*
