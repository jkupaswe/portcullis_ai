# A/B/C/D Benchmark: Django PR #20369
## Comparative Analysis of AI Code Generation Approaches

**Date:** January 13, 2026
**Benchmark Version:** 2.0
**Repository:** django/django
**Base Commit:** `0ca3a0661173b02e2cbb0183d8543e790e7e4a55`

---

## Executive Summary

This benchmark evaluates four AI-assisted code generation approaches against a real-world Django security refactoring task. All approaches were tested on identical codebase state—the commit immediately before Django PR #20369 was merged.

| Condition | Tool | Model | Architectural Correctness |
|-----------|------|-------|---------------------------|
| A | Vanilla GitHub Copilot | Claude Sonnet 4.5 | 33% |
| B | Portcullis Validator | Claude Sonnet 4.5 | 33% + Safety Context |
| C | Portcullis Agent | Claude Sonnet 4.5 | **83%** |
| D | Kiro (Agentic IDE) | Kiro Auto* | 50% + Spec Documentation |

*\*Kiro Auto is Kiro's proprietary model selection system that automatically chooses the optimal model for each task phase.*

**Key Finding:** The Portcullis Agent (Condition C) was the only approach that successfully replicated the architectural intent of the Django Fellow's contribution—centralizing the security check in the base compiler and removing the redundant PostgreSQL override.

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

**Model Note:** Conditions A, B, and C used Claude Sonnet 4.5 for direct comparison. Condition D used Kiro Auto, Kiro's proprietary model routing system that automatically selects models for different task phases (spec creation, code generation, verification).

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
| **D: Kiro** | No | 5 files (same as PR) |

**Files Provided:**
1. `django/db/backends/base/features.py`
2. `django/db/backends/postgresql/compiler.py`
3. `django/db/backends/postgresql/features.py`
4. `django/db/models/sql/compiler.py`
5. `tests/annotations/tests.py`

---

## 3. Results

### 3.1 Summary Comparison

| Criterion | A: Vanilla Copilot | B: Portcullis Validator | C: Portcullis Agent | D: Kiro |
|-----------|-------------------|------------------------|---------------------|---------|
| Feature flag added to base | ✅ | ✅ | ✅ | ✅ |
| Flag enabled for PostgreSQL | ✅ | ✅ | ✅ | ✅ |
| **Check centralized in base compiler** | ❌ | ❌ | ✅ | ❌ |
| **PostgreSQL override removed** | ❌ | ❌ | ✅ | ❌ |
| Error message generalized | ❌ | ❌ | ✅ | ❌ |
| Test updated to use feature flag | ❌ | ❌ | — | ✅ |
| **Security context identified (CVE)** | ❌ | ✅ | ✅ | ❌ |
| Risk analysis performed | ❌ | ✅ | ✅ | ❌ |
| Historical investigation | ❌ | ✅ | ✅ | ❌ |
| Tests executed | ❌ | ✅ | ✅ | ✅ |
| Spec documentation created | ❌ | ❌ | ❌ | ✅ |

### 3.2 Architectural Correctness Score

| Condition | Score | Assessment |
|-----------|-------|------------|
| **A: Vanilla Copilot** | 2/6 (33%) | Incomplete—adds flag but misses refactoring intent |
| **B: Portcullis Validator** | 2/6 (33%) + Safety | Conservative—same output, but with security context |
| **C: Portcullis Agent** | 5/6 (83%) | Near-complete—replicated Django Fellow's approach |
| **D: Kiro** | 3/6 (50%) + Docs | Spec-driven—added test update but missed architecture |

### 3.3 Time to Completion

| Condition | Elapsed Time | Notes |
|-----------|--------------|-------|
| A: Vanilla Copilot | ~2 minutes | Single-shot generation |
| B: Portcullis Validator | ~3 minutes | Includes tool invocations |
| C: Portcullis Agent | ~4 minutes | Includes tool invocations + todos |
| D: Kiro | ~20 minutes | Spec creation + 7 task execution phases |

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

### 4.4 Condition D: Kiro (Agentic IDE with Spec-Driven Development)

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

**What Kiro Produced:**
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

**Kiro's Execution Summary:**
- ✅ Added feature flag to BaseDatabaseFeatures
- ✅ Enabled in PostgreSQL
- ✅ Updated compiler to use feature flag
- ✅ **Updated test to use feature flag** (unique among conditions)
- ❌ Did NOT move check to base compiler
- ❌ Did NOT remove PostgreSQL override
- ❌ Did NOT generalize error message
- ❌ Did NOT identify CVE context

**Additional Work Performed:**
- Fixed Python 3.10 compatibility issue (`datetime.UTC` → `datetime.timezone.utc`)
- Created unit tests for feature flag accessibility
- Ran multiple test verification passes

**Analysis:**

**Strengths:**
- Most thorough documentation of all conditions
- Only condition to update the test file to use the feature flag
- Systematic execution with checkpoints
- Caught and fixed environment compatibility issue

**Weaknesses:**
- **Same architectural mistake as Vanilla Copilot** — kept check in PostgreSQL compiler
- No historical context investigation (no CVE identification)
- No understanding of Django's centralization pattern
- Significantly longer execution time (~20 min vs ~2-4 min)
- Spec documentation didn't prevent architectural error

**Root Cause of Partial Failure:**
Kiro's spec-driven approach focused on *documenting requirements* but did not investigate *why the existing code was structured the way it was*. The requirements document captured the surface-level task ("add feature flag") but not the deeper architectural intent ("centralize so all backends can use it").

The design document defined correctness properties but they were based on the spec, not on understanding Django's patterns. Property 2 ("Compiler Feature Flag Integration") was satisfied by adding the flag check to PostgreSQL's compiler—technically correct per the spec, but architecturally wrong per Django's patterns.

---

## 5. Key Insight: Replicating Django Fellow Intent

### 5.1 What Made PR #20369 Correct

Jacob Walls (Django Fellow) merged Tim Graham's PR because it followed Django's established architectural patterns:

1. **Feature flags enable backend-agnostic behavior** — The point of adding a flag is to move logic to the base class
2. **Backend-specific overrides become dead code** — Once centralized, the PostgreSQL override serves no purpose
3. **Error messages should be generic** — Using `display_name` allows any backend to use the protection

### 5.2 Why Portcullis Agent Succeeded

The Portcullis Agent's historical context tools surfaced:
- The code was added for **CVE-2025-13372** (security fence)
- The method was added by **Jacob Walls** (Django Fellow)
- The pattern in Django is to **centralize backend-specific behavior**

With this context, the Agent understood that:
> "We're not removing [the security protection]—we're making it configurable via a feature flag, **which is the correct architectural pattern in Django**."

This allowed it to infer the correct refactoring: centralize the check and remove the override.

### 5.3 Why Vanilla Copilot and Kiro Failed Similarly

Both Vanilla Copilot and Kiro saw the code structure but lacked:
- Historical context about why the code exists
- Understanding of Django's architectural patterns
- Knowledge that adding a feature flag implies centralizing logic

They made syntactically correct changes (add flag, use flag) without understanding the semantic intent (centralize, remove override).

### 5.4 The Spec Documentation Trap

Kiro's comprehensive spec documentation **did not prevent the architectural error** because:

1. **Specs captured the task, not the context** — "Add feature flag" vs "Centralize backend-specific logic"
2. **Correctness properties were self-referential** — Validated against the spec, not against Django's patterns
3. **No historical investigation** — Requirements were derived from the prompt, not from codebase archaeology

**Key Lesson:** Documentation and formal specifications cannot substitute for understanding *why* existing code is structured the way it is.

---

## 6. Comparative Analysis

### 6.1 Approaches to Understanding

| Aspect | Vanilla Copilot | Portcullis | Kiro |
|--------|-----------------|------------|------|
| **How it understands code** | Pattern matching from training | Historical investigation | Spec derivation from prompt |
| **Source of truth** | Training data | Git history + symbols | User requirements |
| **Architectural patterns** | Implicit (may hallucinate) | Explicit (from history) | Explicit (from spec) |
| **CVE/Security context** | None | Surfaced automatically | None |

### 6.2 Value Propositions

| Capability | Vanilla Copilot | Portcullis Validator | Portcullis Agent | Kiro |
|------------|-----------------|---------------------|------------------|------|
| Speed | ⭐⭐⭐ | ⭐⭐ | ⭐⭐ | ⭐ |
| Documentation | ❌ | Risk notes | Risk notes | ⭐⭐⭐ |
| Security context | ❌ | ✅ | ✅ | ❌ |
| Architectural correctness | ❌ | ❌ | ✅ | ❌ |
| Test updates | ❌ | ❌ | ❌ | ✅ |
| Traceability | ❌ | ❌ | ❌ | ✅ |

### 6.3 When to Use Each Approach

| Scenario | Recommended Approach |
|----------|---------------------|
| Quick fixes with clear scope | Vanilla Copilot |
| Security-sensitive changes | Portcullis Validator |
| Architectural refactoring | Portcullis Agent |
| Compliance/audit requirements | Kiro (for documentation) |
| Understanding legacy code | Portcullis (any mode) |

---

## 7. Conclusions

### 7.1 Quantitative Summary

| Metric | A: Copilot | B: Validator | C: Agent | D: Kiro |
|--------|------------|--------------|----------|---------|
| Feature flag correct | ✅ | ✅ | ✅ | ✅ |
| Architecture correct | ❌ | ❌ | ✅ | ❌ |
| Security context | ❌ | ✅ | ✅ | ❌ |
| Test updated | ❌ | ❌ | ❌ | ✅ |
| Tests run | ❌ | ✅ | ✅ | ✅ |
| Documentation | ❌ | Minimal | Minimal | Extensive |
| **Match to Django Fellow** | 33% | 33% | **83%** | 50% |

### 7.2 Key Findings

1. **Historical context is critical** — Only Portcullis (both modes) identified CVE-2025-13372 and understood the security implications.

2. **Specs don't replace understanding** — Kiro's extensive documentation didn't prevent the same architectural error as Vanilla Copilot.

3. **Centralization requires pattern knowledge** — Understanding that "add feature flag" implies "centralize to base class" requires knowing Django's patterns, which only Portcullis Agent inferred.

4. **Different tools excel at different tasks:**
   - Copilot: Speed
   - Portcullis Validator: Safety
   - Portcullis Agent: Architectural correctness
   - Kiro: Documentation and traceability

### 7.3 The Portcullis Advantage

Portcullis's temporal intelligence provided unique value:
- **Chesterton's Fence:** Explained why the dollar sign check exists before modifying it
- **CVE Context:** Identified security implications that other tools missed
- **Pattern Recognition:** The Agent recognized Django's centralization pattern from historical context

This allowed the Portcullis Agent to produce a solution that matched 83% of the Django Fellow's implementation—significantly higher than any other approach.

---

## 8. Appendix

### 8.1 PR #20369 Actual Diff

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

### 8.2 Contributors

| Role | Name | Affiliation |
|------|------|-------------|
| CVE-2025-13372 Fix Author | Jacob Walls | Django Fellow, Django Software Foundation |
| PR #20369 Author | Tim Graham | Django Contributor |
| PR #20369 Merger | Jacob Walls | Django Fellow, Django Software Foundation |

### 8.3 Test Environment Details

| Condition | Environment | Python | Model | Notes |
|-----------|-------------|--------|-------|-------|
| A: Copilot | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| B: Validator | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| C: Agent | GitHub Codespaces | 3.12 | Claude Sonnet 4.5 | Standard 4-core instance |
| D: Kiro | Local macOS | 3.10 | **Kiro Auto** | Fixed datetime.UTC compatibility |

**Kiro Auto:** Kiro's proprietary model routing system that automatically selects the optimal model for each phase of the spec-driven workflow. The specific models used for each phase are not disclosed by Kiro.

### 8.4 Kiro Spec Documents Created

| Document | Content |
|----------|---------|
| `requirements.md` | 5 requirements, 17 acceptance criteria |
| `design.md` | Architecture, components, 7 correctness properties |
| `tasks.md` | 7 main tasks, 12 optional sub-tasks |

---

*Document prepared for Portcullis AI investor validation.*
*Benchmark Version 2.0 - Added Kiro (Condition D)*
