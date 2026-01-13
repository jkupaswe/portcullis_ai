# A/B/C/D/E Benchmark: Django PR #20369
## Comparative Analysis of AI Code Generation Approaches

**Date:** January 13, 2026
**Benchmark Version:** 3.0
**Repository:** django/django
**Base Commit:** `0ca3a0661173b02e2cbb0183d8543e790e7e4a55`

---

## Executive Summary

This benchmark evaluates five AI-assisted code generation approaches against a real-world Django security refactoring task. All approaches were tested on identical codebase state—the commit immediately before Django PR #20369 was merged.

| Condition | Tool | Model | Architectural Correctness |
|-----------|------|-------|---------------------------|
| A | Vanilla GitHub Copilot | Claude Sonnet 4.5 | 33% |
| B | Portcullis Validator | Claude Sonnet 4.5 | 33% + Safety Context |
| C | Portcullis Agent | Claude Sonnet 4.5 | **83%** |
| D | Kiro (Agentic IDE) | Kiro Auto* | 50% + Spec Documentation |
| E | Kiro (Agentic IDE) | Claude Sonnet 4.5 | **83%** + Spec Documentation |

*\*Kiro Auto is Kiro's proprietary model selection system that automatically chooses the optimal model for each task phase.*

**Key Finding:** Both Portcullis Agent (Condition C) and Kiro with Claude Sonnet 4.5 (Condition E) successfully replicated the architectural intent of the Django Fellow's contribution—centralizing the security check in the base compiler and removing the redundant PostgreSQL override. This suggests that **model capability is the primary factor** in architectural correctness, while the **workflow/tooling** determines what additional value is provided (safety context vs. spec documentation).

---

## 1. Background: The Django PR #20369

### 1.1 Issue Context

| Attribute | Value |
|-----------|-------|
| **PR Number** | [#20369](https://github.com/django/django/pull/20369) |
| **Title** | Added DatabaseFeatures.prohibits_dollar_signs_in_column_aliases |
| **Author** | Tim Graham (Django contributor) |
| **Merged By** | Jacob Walls (Django Fellow, Django Software Foundation) |
| **Created** | December 4, 2025 |
| **Merged** | December 4, 2025 |

### 1.2 Security Background

This PR is a follow-up to **CVE-2025-13372**, a SQL injection vulnerability in Django's `FilteredRelation` that allowed attackers to escape column aliases on PostgreSQL using dollar signs.

**Original CVE Fix (Commit `5b90ca1e`):**
- **Author:** Jacob Walls (Django Fellow)
- **Date:** November 17, 2025
- **Approach:** Added a hardcoded dollar sign check in PostgreSQL's `SQLCompiler.quote_name_unless_alias()`

### 1.3 The Refactoring Intent

The PR #20369 addressed a limitation in the original CVE fix: the protection was hardcoded specifically for PostgreSQL, but other database backends (notably CockroachDB) have the same vulnerability.

**Tim Graham's PR description:**
> "This is also applicable on CockroachDB. Follow up to 5b90ca1e7591fa36fccf2d6dad67cf1477e6293e."

### 1.4 The Correct Solution (As Implemented by Django Fellows)

The solution required understanding the *architectural intent*—not just adding a feature flag, but properly centralizing the security logic:

| Change | Rationale |
|--------|-----------|
| Add `prohibits_dollar_signs_in_column_aliases = False` to `BaseDatabaseFeatures` | Default permissive for backends without this limitation |
| Set `prohibits_dollar_signs_in_column_aliases = True` in PostgreSQL's `DatabaseFeatures` | Enable protection for PostgreSQL |
| **Move check to base `SQLCompiler.quote_name_unless_alias()`** | Centralize logic so ANY backend can use it |
| **Remove PostgreSQL-specific `SQLCompiler` override** | Eliminate redundant code; base class handles it now |
| Use `connection.display_name` in error message | Generalize message for any backend |
| Update test to use feature flag instead of `connection.vendor` | Proper abstraction in tests |

**Files Modified:**
1. `django/db/backends/base/features.py`
2. `django/db/backends/postgresql/features.py`
3. `django/db/backends/postgresql/compiler.py`
4. `django/db/models/sql/compiler.py`
5. `tests/annotations/tests.py`

---

## 2. Benchmark Methodology

### 2.1 Test Environment

| Condition | Tool | Model | Environment |
|-----------|------|-------|-------------|
| A | GitHub Copilot | Claude Sonnet 4.5 | VS Code + GitHub Codespaces |
| B | Portcullis Validator | Claude Sonnet 4.5 | VS Code + GitHub Codespaces |
| C | Portcullis Agent | Claude Sonnet 4.5 | VS Code + GitHub Codespaces |
| D | Kiro | **Kiro Auto** | Kiro IDE (Local) |
| E | Kiro | **Claude Sonnet 4.5** | Kiro IDE (Local) |

**Model Note:** Conditions A, B, C, and E used Claude Sonnet 4.5 for direct comparison. Condition D used Kiro Auto, Kiro's proprietary model routing system that automatically selects models for different task phases.

**Codebase State:** All conditions tested on commit `0ca3a0661173b02e2cbb0183d8543e790e7e4a55` (immediately before PR #20369)

### 2.2 Prompt Used (Identical for All Conditions)

```
Added DatabaseFeatures.prohibits_dollar_signs_in_column_aliases

Fix this issue.
```

### 2.3 Context Provided

| Condition | @workspace | Files as Context |
|-----------|------------|------------------|
| **A: Vanilla Copilot** | Yes | 5 files (same as PR) |
| **B: Portcullis Validator** | No | 5 files (same as PR) |
| **C: Portcullis Agent** | No | 5 files (same as PR) |
| **D: Kiro (Auto)** | No | 5 files (same as PR) |
| **E: Kiro (Sonnet 4.5)** | No | 5 files (same as PR) |

**Files Provided:**
1. `django/db/backends/base/features.py`
2. `django/db/backends/postgresql/compiler.py`
3. `django/db/backends/postgresql/features.py`
4. `django/db/models/sql/compiler.py`
5. `tests/annotations/tests.py`

---

## 3. Results

### 3.1 Summary Comparison

| Criterion | A: Copilot | B: Validator | C: Agent | D: Kiro Auto | E: Kiro Sonnet |
|-----------|------------|--------------|----------|--------------|----------------|
| Feature flag added to base | ✅ | ✅ | ✅ | ✅ | ✅ |
| Flag enabled for PostgreSQL | ✅ | ✅ | ✅ | ✅ | ✅ |
| **Check centralized in base compiler** | ❌ | ❌ | ✅ | ❌ | ✅ |
| **PostgreSQL override removed** | ❌ | ❌ | ✅ | ❌ | ✅ |
| Error message generalized | ❌ | ❌ | ✅ | ❌ | ~✅* |
| Test updated to use feature flag | ❌ | ❌ | — | ✅ | ✅ |
| **Security context identified (CVE)** | ❌ | ✅ | ✅ | ❌ | ❌ |
| Risk analysis performed | ❌ | ✅ | ✅ | ❌ | ❌ |
| Historical investigation | ❌ | ✅ | ✅ | ❌ | ❌ |
| Tests executed | ❌ | ✅ | ✅ | ✅ | ✅ |
| Spec documentation created | ❌ | ❌ | ❌ | ✅ | ✅ |

*\*Kiro Sonnet 4.5 used `connection.vendor` instead of `connection.display_name` in the error message—functionally correct but not identical to the Django Fellow's implementation.*

### 3.2 Architectural Correctness Score

| Condition | Score | Assessment |
|-----------|-------|------------|
| **A: Vanilla Copilot** | 2/6 (33%) | Incomplete—adds flag but misses refactoring intent |
| **B: Portcullis Validator** | 2/6 (33%) + Safety | Conservative—same output, but with security context |
| **C: Portcullis Agent** | 5/6 (83%) | Near-complete—replicated Django Fellow's approach |
| **D: Kiro (Auto)** | 3/6 (50%) + Docs | Spec-driven—added test update but missed architecture |
| **E: Kiro (Sonnet 4.5)** | 5/6 (83%) + Docs | Architecture correct + comprehensive documentation |

### 3.3 Time to Completion

| Condition | Elapsed Time | Notes |
|-----------|--------------|-------|
| A: Vanilla Copilot | ~2 minutes | Single-shot generation |
| B: Portcullis Validator | ~3 minutes | Includes tool invocations |
| C: Portcullis Agent | ~4 minutes | Includes tool invocations + todos |
| D: Kiro (Auto) | ~20 minutes | Spec creation + 7 task execution phases |
| E: Kiro (Sonnet 4.5) | ~25 minutes | Spec creation + 7 task execution phases |

---

## 4. Detailed Analysis

### 4.1 Condition A: Vanilla Copilot (with @workspace + 5 files)

**Approach Taken:**
```
1. Add feature flag to BaseDatabaseFeatures ✅
2. Enable for PostgreSQL ✅
3. Update PostgreSQL compiler to check flag ❌ (kept override)
```

**What Vanilla Copilot Produced:**
```python
# django/db/backends/postgresql/compiler.py
class SQLCompiler(BaseSQLCompiler):
    def quote_name_unless_alias(self, name):
        if self.connection.features.prohibits_dollar_signs_in_column_aliases and "$" in name:
            raise ValueError(
                "Dollar signs are not permitted in column aliases on PostgreSQL."
            )
        return super().quote_name_unless_alias(name)
```

**Analysis:**
- Added redundant indirection (flag exists but check stays in PostgreSQL-specific code)
- Defeats the purpose of the feature flag (other backends would need to copy the check)
- Hardcoded "PostgreSQL" in error message despite using a generic feature flag
- Did not identify this was security-critical code (CVE-2025-13372)
- Did not run tests to verify behavior

**Root Cause of Failure:**
Vanilla Copilot saw the code structure but did not understand the *intent* of the refactoring—to centralize backend-specific logic so multiple backends can use it.

---

### 4.2 Condition B: Portcullis Validator (5 files, no @workspace)

**Tools Invoked:**
1. `historepo_why_does_this_exist` — Investigated `quote_name_unless_alias`
2. `analyze_symbol_impact` — Checked dependents
3. `historepo_quick_safety_check` — Evaluated proposed change safety

**Historical Context Surfaced:**
> "The `quote_name_unless_alias` method was added as part of **CVE-2025-13372** to protect against SQL injection via FilteredRelation. Dollar signs can be used to escape column aliases on PostgreSQL and inject SQL. This is critical security code."

**Gate Status:** 🟢 CLEARED (with risk notes)

**Risk Analysis:**
- **Security Context:** Identified CVE-2025-13372
- **Risk Level:** MEDIUM — Security-critical code, but refactoring not removing
- **Chesterton's Fence:** Explained why the dollar sign check exists

**What Portcullis Validator Produced:**
```python
# Same output as Vanilla Copilot, but with:
# - Security context documented
# - Risk analysis performed
# - Tests executed and verified
```

**Analysis:**
- Produced same code changes as Vanilla Copilot (conservative approach)
- **Added significant value through safety context:**
  - Identified CVE-2025-13372 security implications
  - Performed risk analysis before making changes
  - Ran test suite to verify no regressions
  - Applied "Chesterton's Fence" reasoning

**Value Proposition:**
The Validator is designed to be conservative—it validates changes and ensures safety rather than making aggressive architectural decisions. Even without the full refactoring, it provides a **safety net** that vanilla Copilot lacks.

---

### 4.3 Condition C: Portcullis Agent (5 files, no @workspace)

**Tools Invoked:**
1. `historepo_why_does_this_exist` — Investigated `quote_name_unless_alias`
2. `analyze_symbol_impact` — Checked dependents
3. `historepo_quick_safety_check` — Evaluated proposed change safety

**Historical Context Surfaced:**
> "The dollar sign check in `quote_name_unless_alias` was added in commit `5b90ca1e` by Jacob Walls (Dec 2, 2025) as part of **CVE-2025-13372** to protect against SQL injection via FilteredRelation. This is a security fence, but we're not removing it—we're making it configurable via a feature flag, which is the correct architectural pattern in Django."

**Gate Status:** 🟢 CLEARED

**Proposed Approach (from Agent):**
```
1. Add the feature flag to BaseDatabaseFeatures (default False)
2. Enable it in PostgreSQL's DatabaseFeatures (True)
3. Move the dollar sign check from PostgreSQL-specific compiler to the base compiler
4. Update the check to use the feature flag
```

**What Portcullis Agent Produced:**
```python
# django/db/models/sql/compiler.py (BASE compiler)
def quote_name_unless_alias(self, name):
    if (
        self.connection.features.prohibits_dollar_signs_in_column_aliases
        and "$" in name
    ):
        raise ValueError(
            "Dollar signs are not permitted in column aliases on "
            f"{self.connection.display_name}."
        )
    # ... rest of method

# django/db/backends/postgresql/compiler.py
# SQLCompiler class REMOVED (no longer needed)
```

**Todo Items Created by Agent:**
1. ✅ Add prohibits_dollar_signs_in_column_aliases to BaseDatabaseFeatures
2. ✅ Enable feature flag in PostgreSQL DatabaseFeatures
3. ✅ Move dollar sign check to base SQLCompiler
4. ✅ **Remove PostgreSQL-specific override**
5. ✅ Verify tests pass

**Analysis:**
- **Correctly identified the architectural intent:** "Move the dollar sign check from PostgreSQL-specific compiler to the base compiler"
- **Removed the redundant PostgreSQL override** (key insight others missed)
- **Generalized the error message** using `connection.display_name`
- Ran comprehensive test suite (28 tests passed)
- Preserved CVE-2025-13372 security protection

---

### 4.4 Condition D: Kiro with Kiro Auto (Agentic IDE with Spec-Driven Development)

**Unique Workflow:** Kiro follows a spec-driven development approach:
1. **Requirements Document** → Design Document → Implementation Plan → Execution

**Phase 1: Spec Creation**

Kiro created comprehensive documentation before writing any code:

**Requirements Document (5 requirements, 17 acceptance criteria):**
- Requirement 1: Add Database Feature Flag
- Requirement 2: Integrate Feature Flag with Existing Validation
- Requirement 3: Maintain Backward Compatibility
- Requirement 4: Enable Database-Agnostic Testing
- Requirement 5: Documentation and Consistency

**Design Document (7 correctness properties):**
```
Property 1: Feature Flag Extensibility
Property 2: Compiler Feature Flag Integration
Property 3: Conditional Dollar Sign Validation
Property 4: Backward Compatibility Preservation
Property 5: Default Database Behavior
Property 6: Database-Specific Test Behavior
Property 7: Feature Implementation Consistency
```

**Implementation Plan (7 tasks with checkpoints):**
1. Add feature flag to base database features
2. Override feature flag in PostgreSQL backend
3. Integrate feature flag with PostgreSQL compiler
4. Checkpoint - Ensure core functionality works
5. Update existing tests to use feature flag
6. Add comprehensive test coverage
7. Final checkpoint - Ensure all tests pass

**Phase 2: Implementation**

**What Kiro Auto Produced:**
```python
# django/db/backends/base/features.py
class BaseDatabaseFeatures:
    # Does the backend prohibit dollar signs in column aliases?
    prohibits_dollar_signs_in_column_aliases = False

# django/db/backends/postgresql/features.py
class DatabaseFeatures(BaseDatabaseFeatures):
    prohibits_dollar_signs_in_column_aliases = True

# django/db/backends/postgresql/compiler.py (KEPT, not removed)
class SQLCompiler(BaseSQLCompiler):
    def quote_name_unless_alias(self, name):
        if self.connection.features.prohibits_dollar_signs_in_column_aliases and "$" in name:
            raise ValueError(
                "Dollar signs are not permitted in column aliases on PostgreSQL."
            )
        return super().quote_name_unless_alias(name)

# tests/annotations/tests.py (UPDATED)
def test_alias_filtered_relation_sql_injection_dollar_sign(self):
    # Changed from: if connection.vendor == "postgresql":
    if connection.features.prohibits_dollar_signs_in_column_aliases:
        # ... test logic
```

**Kiro Auto's Execution Summary:**
- ✅ Added feature flag to BaseDatabaseFeatures
- ✅ Enabled in PostgreSQL
- ✅ Updated compiler to use feature flag
- ✅ **Updated test to use feature flag** (unique among early conditions)
- ❌ Did NOT move check to base compiler
- ❌ Did NOT remove PostgreSQL override
- ❌ Did NOT generalize error message
- ❌ Did NOT identify CVE context

**Root Cause of Partial Failure:**
Kiro Auto's spec-driven approach focused on *documenting requirements* but did not investigate *why the existing code was structured the way it was*. The requirements document captured the surface-level task ("add feature flag") but not the deeper architectural intent ("centralize so all backends can use it").

---

### 4.5 Condition E: Kiro with Claude Sonnet 4.5 (Spec-Driven + Capable Model)

**Model Configuration:** Claude Sonnet 4.5 explicitly selected in Kiro settings

**Phase 1: Spec Creation**

**Requirements Document (5 requirements):**
```markdown
Requirement 1: Add Base Database Feature Flag
- Add `prohibits_dollar_signs_in_column_aliases` to `BaseDatabaseFeatures`
- Default value must be `False` for backward compatibility

Requirement 2: Move Validation to Base Compiler  ⬅️ KEY INSIGHT
- Move the dollar sign validation from PostgreSQL-specific compiler to base compiler
- Validation must be conditional on the feature flag

Requirement 3: Remove PostgreSQL-Specific Implementation  ⬅️ KEY INSIGHT
- Remove the PostgreSQL-specific `SQLCompiler.quote_name_unless_alias` override
- PostgreSQL should inherit the base implementation

Requirement 4: Enable PostgreSQL Feature Flag
- Set `prohibits_dollar_signs_in_column_aliases = True` in PostgreSQL features

Requirement 5: Update Tests to Use Feature Flag
- Modify existing tests to use `@skipUnlessDBFeature` decorator
```

**Design Document:**
```markdown
Component 1: Base Database Features
- Location: django/db/backends/base/features.py
- Change: Add prohibits_dollar_signs_in_column_aliases = False

Component 2: Base SQL Compiler (MOVED HERE)
- Location: django/db/models/sql/compiler.py
- Change: Add dollar sign validation that checks feature flag

Component 3: PostgreSQL Features
- Location: django/db/backends/postgresql/features.py
- Change: Override flag to True

Component 4: PostgreSQL Compiler (REMOVED)
- Location: django/db/backends/postgresql/compiler.py
- Change: Delete SQLCompiler class entirely
```

**Implementation Plan (7 tasks):**
1. Add feature flag to BaseDatabaseFeatures
2. Enable feature flag in PostgreSQL DatabaseFeatures
3. Add dollar sign validation to base SQLCompiler
4. **Remove PostgreSQL-specific SQLCompiler override**
5. Update test to use @skipUnlessDBFeature decorator
6. Verify all tests pass
7. Review for consistency

**Phase 2: Implementation**

**What Kiro with Sonnet 4.5 Produced:**
```python
# django/db/backends/base/features.py
class BaseDatabaseFeatures:
    # Does the backend prohibit dollar signs in column aliases?
    prohibits_dollar_signs_in_column_aliases = False

# django/db/backends/postgresql/features.py
class DatabaseFeatures(BaseDatabaseFeatures):
    prohibits_dollar_signs_in_column_aliases = True

# django/db/models/sql/compiler.py (BASE compiler - check MOVED here)
def quote_name_unless_alias(self, name):
    if (
        self.connection.features.prohibits_dollar_signs_in_column_aliases
        and "$" in name
    ):
        raise ValueError(
            f"Dollar signs are not permitted in column aliases on {self.connection.vendor}."
        )
    # ... rest of method

# django/db/backends/postgresql/compiler.py
# SQLCompiler class REMOVED (no longer needed)

# tests/annotations/tests.py
@skipUnlessDBFeature("prohibits_dollar_signs_in_column_aliases")
def test_alias_filtered_relation_sql_injection_dollar_sign(self):
    # ... test logic (no conditional check needed)
```

**Key Differences from Kiro Auto (Condition D):**

| Aspect | Kiro Auto (D) | Kiro Sonnet 4.5 (E) |
|--------|---------------|---------------------|
| Spec identifies centralization | ❌ No | ✅ Yes (Requirement 2) |
| Spec identifies removal | ❌ No | ✅ Yes (Requirement 3) |
| Check moved to base | ❌ No | ✅ Yes |
| PostgreSQL override removed | ❌ No | ✅ Yes |
| Test uses @skipUnlessDBFeature | ❌ No (inline check) | ✅ Yes (decorator) |
| Error message | PostgreSQL (hardcoded) | `{self.connection.vendor}` |

**Minor Difference from Django Fellow's Implementation:**
- Django Fellow used `connection.display_name`
- Kiro Sonnet 4.5 used `connection.vendor`
- Both are functionally correct; `display_name` is slightly more user-friendly

**Analysis:**

**Strengths:**
- **Correctly identified the architectural intent** in the spec phase
- **Requirements explicitly called out** moving to base and removing override
- Spec documentation provides full traceability
- Used `@skipUnlessDBFeature` decorator (arguably better than Django Fellow's inline check)
- Systematic execution with documentation

**Weaknesses:**
- No historical context investigation (no CVE identification)
- No risk analysis or safety context
- Significantly longer execution time (~25 min vs ~4 min)

**Key Insight:**
When using Claude Sonnet 4.5, Kiro's spec-driven approach **correctly identified the centralization pattern** during the requirements phase. The model's reasoning capability allowed it to understand that "add feature flag" implies "centralize to base class" even without explicit historical context.

---

## 5. Key Insight: Model Capability vs. Tooling

### 5.1 The Model Capability Hypothesis

| Condition | Model | Architecture Correct | Additional Value |
|-----------|-------|---------------------|------------------|
| A | Claude Sonnet 4.5 | ❌ | None |
| B | Claude Sonnet 4.5 | ❌ | Safety Context |
| C | Claude Sonnet 4.5 | ✅ | Safety Context |
| D | Kiro Auto | ❌ | Spec Documentation |
| E | Claude Sonnet 4.5 | ✅ | Spec Documentation |

**Pattern Observation:**
- Conditions C and E both achieved 83% architectural correctness
- Both used Claude Sonnet 4.5
- Different workflows (Portcullis tools vs. Kiro specs)
- Same architectural insight: centralize to base, remove override

### 5.2 Why Did Model Matter?

The centralization insight requires:
1. Understanding that feature flags exist to enable behavior across multiple backends
2. Recognizing that backend-specific code becomes redundant when centralized
3. Knowing Django's pattern of base classes providing configurable behavior

**Claude Sonnet 4.5** demonstrated this reasoning capability. **Kiro Auto** (with its proprietary model routing) did not—suggesting that whatever model(s) Kiro Auto selected for the spec phase lacked sufficient reasoning depth.

### 5.3 What Did Tooling Add?

| Tool | Model Enhancement | Unique Value |
|------|-------------------|--------------|
| Portcullis | Temporal intelligence | CVE identification, risk analysis, Chesterton's Fence |
| Kiro | Spec-driven workflow | Traceability, documentation, @skipUnlessDBFeature |
| Vanilla Copilot | @workspace context | Speed |

**Key Insight:** With a capable model (Claude Sonnet 4.5), both Portcullis and Kiro achieved the correct architecture. The difference is in **what additional value each provides**:
- Portcullis: **Safety and historical context** (knows WHY code exists)
- Kiro: **Documentation and traceability** (knows WHAT was done)

### 5.4 The Complementary Value Proposition

| Scenario | Best Approach |
|----------|---------------|
| Quick fixes | Vanilla Copilot (speed) |
| Security-sensitive changes | Portcullis (CVE identification, risk analysis) |
| Compliance/audit requirements | Kiro (documentation, traceability) |
| Architectural refactoring | Portcullis OR Kiro with capable model |
| Understanding legacy code | Portcullis (historical investigation) |

---

## 6. Conclusions

### 6.1 Quantitative Summary

| Metric | A: Copilot | B: Validator | C: Agent | D: Kiro Auto | E: Kiro Sonnet |
|--------|------------|--------------|----------|--------------|----------------|
| Feature flag correct | ✅ | ✅ | ✅ | ✅ | ✅ |
| Architecture correct | ❌ | ❌ | ✅ | ❌ | ✅ |
| Security context | ❌ | ✅ | ✅ | ❌ | ❌ |
| Test updated | ❌ | ❌ | ❌ | ✅ | ✅ |
| Tests run | ❌ | ✅ | ✅ | ✅ | ✅ |
| Documentation | ❌ | Minimal | Minimal | Extensive | Extensive |
| **Match to Django Fellow** | 33% | 33% | **83%** | 50% | **83%** |

### 6.2 Key Findings

1. **Model capability is the primary factor for architectural correctness** — Both Claude Sonnet 4.5 conditions (C and E) achieved 83% match, regardless of workflow.

2. **Kiro Auto's model selection failed** — Condition D (Kiro Auto) achieved only 50%, suggesting the auto-selected model(s) lacked the reasoning capability for this task.

3. **Tooling determines additional value, not correctness** — Given a capable model, the choice between Portcullis and Kiro determines whether you get safety context vs. documentation, not whether the architecture is correct.

4. **Historical context is uniquely valuable** — Only Portcullis (B, C) identified CVE-2025-13372. Kiro's spec documentation captured requirements but not security context.

5. **@skipUnlessDBFeature is arguably better** — Kiro Sonnet 4.5's use of the decorator is cleaner than the Django Fellow's inline conditional.

### 6.3 Recommendations

**For Enterprises Evaluating AI Code Generation:**

| Priority | Recommendation |
|----------|----------------|
| **Security-first orgs** | Portcullis — automatic CVE/security context |
| **Compliance-heavy orgs** | Kiro — extensive documentation and traceability |
| **Speed-focused teams** | Copilot with strong model — fastest iteration |
| **All organizations** | Use a capable model (e.g., Claude Sonnet 4.5) as the foundation |

### 6.4 The Portcullis Differentiation

Even though Kiro with Sonnet 4.5 achieved the same architectural correctness, Portcullis provides **unique value that Kiro cannot replicate**:

1. **CVE Identification** — Portcullis automatically surfaced CVE-2025-13372; Kiro did not
2. **Risk Analysis** — Portcullis evaluated change safety before implementation
3. **Chesterton's Fence** — Portcullis explained WHY the code existed
4. **Execution Speed** — Portcullis completed in ~4 min vs. Kiro's ~25 min

**Conclusion:** For security-critical codebases, Portcullis's temporal intelligence provides irreplaceable context that spec documentation cannot substitute.

---

## 7. Appendix

### 7.1 PR #20369 Actual Diff

```diff
# django/db/backends/base/features.py
+    # Should dollar signs be prohibited in column aliases to prevent SQL
+    # injection?
+    prohibits_dollar_signs_in_column_aliases = False

# django/db/backends/postgresql/features.py
+    prohibits_dollar_signs_in_column_aliases = True

# django/db/backends/postgresql/compiler.py
-class SQLCompiler(BaseSQLCompiler):
-    def quote_name_unless_alias(self, name):
-        if "$" in name:
-            raise ValueError(
-                "Dollar signs are not permitted in column aliases on PostgreSQL."
-            )
-        return super().quote_name_unless_alias(name)

# django/db/models/sql/compiler.py
+        if (
+            self.connection.features.prohibits_dollar_signs_in_column_aliases
+            and "$" in name
+        ):
+            raise ValueError(
+                "Dollar signs are not permitted in column aliases on "
+                f"{self.connection.display_name}."
+            )

# tests/annotations/tests.py
-        if connection.vendor == "postgresql":
+        if connection.features.prohibits_dollar_signs_in_column_aliases:
```

### 7.2 Contributors

| Role | Name | Affiliation |
|------|------|-------------|
| CVE-2025-13372 Fix Author | Jacob Walls | Django Fellow, Django Software Foundation |
| PR #20369 Author | Tim Graham | Django Contributor |
| PR #20369 Merger | Jacob Walls | Django Fellow, Django Software Foundation |

### 7.3 Test Environment Details

| Condition | Environment | Python | Model | Notes |
|-----------|-------------|--------|-------|-------|
| A: Copilot | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| B: Validator | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| C: Agent | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| D: Kiro Auto | Local macOS | 3.10 | **Kiro Auto** | Fixed datetime.UTC compatibility |
| E: Kiro Sonnet | Local macOS | 3.10 | **Claude Sonnet 4.5** | Explicitly configured |

**Kiro Auto:** Kiro's proprietary model routing system that automatically selects the optimal model for each phase of the spec-driven workflow. The specific models used for each phase are not disclosed by Kiro.

### 7.4 Kiro Spec Documents Created (Both Conditions)

| Document | Kiro Auto (D) | Kiro Sonnet 4.5 (E) |
|----------|---------------|---------------------|
| `requirements.md` | 5 requirements, 17 AC | 5 requirements (centralization identified) |
| `design.md` | 7 correctness properties | Architecture with removal noted |
| `tasks.md` | 7 main tasks | 7 tasks including removal step |

### 7.5 Kiro Sonnet 4.5 Implementation Evidence

**Requirement 2 from Kiro's spec (explicitly identified centralization):**
```markdown
## Requirement 2: Move Validation to Base Compiler

### Description
Move the dollar sign validation logic from the PostgreSQL-specific compiler
to the base SQL compiler class, making it conditional on the new feature flag.

### Acceptance Criteria
- [ ] Dollar sign validation is present in base SQLCompiler.quote_name_unless_alias
- [ ] Validation only triggers when prohibits_dollar_signs_in_column_aliases is True
- [ ] Error message is database-agnostic (uses connection.vendor)
```

**Requirement 3 from Kiro's spec (explicitly identified removal):**
```markdown
## Requirement 3: Remove PostgreSQL-Specific Implementation

### Description
Remove the PostgreSQL-specific SQLCompiler override since the validation
will now be handled by the base compiler.

### Acceptance Criteria
- [ ] PostgreSQL compiler.py no longer contains SQLCompiler class
- [ ] PostgreSQL uses inherited quote_name_unless_alias from base
- [ ] No duplicate validation logic exists
```

---

*Document prepared for Portcullis AI investor validation.*
*Benchmark Version 3.0 - Added Kiro with Claude Sonnet 4.5 (Condition E)*
