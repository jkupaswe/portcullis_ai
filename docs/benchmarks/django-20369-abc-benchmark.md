# A/B/C Benchmark: Django PR #20369
## Portcullis Temporal Code Intelligence Validation Study

**Date:** January 10, 2026
**Benchmark Version:** 1.0
**Model Used:** Claude Sonnet 4.5 (all conditions)
**Repository:** django/django
**Base Commit:** `0ca3a0661173b02e2cbb0183d8543e790e7e4a55`

---

## Executive Summary

This benchmark evaluates three AI-assisted code generation approaches against a real-world Django security refactoring task. All approaches used the same underlying model (Claude Sonnet 4.5) and were tested on identical codebase state—the commit immediately before Django PR #20369 was merged.

**Key Finding:** The Portcullis Agent successfully replicated the architectural intent of a Django Fellow's contribution, while vanilla Copilot produced functionally incomplete solutions that missed the core refactoring objective.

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

All three conditions were tested on:
- **Codebase State:** Commit `0ca3a0661173b02e2cbb0183d8543e790e7e4a55` (immediately before PR #20369)
- **Model:** Claude Sonnet 4.5
- **IDE:** VS Code with GitHub Copilot
- **Environment:** GitHub Codespaces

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

**Files Provided:**
1. `django/db/backends/base/features.py`
2. `django/db/backends/postgresql/compiler.py`
3. `django/db/backends/postgresql/features.py`
4. `django/db/models/sql/compiler.py`
5. `tests/annotations/tests.py`

---

## 3. Results

### 3.1 Summary Comparison

| Criterion | A: Vanilla Copilot | B: Portcullis Validator | C: Portcullis Agent |
|-----------|-------------------|------------------------|---------------------|
| Feature flag added to base | ✅ | ✅ | ✅ |
| Flag enabled for PostgreSQL | ✅ | ✅ | ✅ |
| **Check centralized in base compiler** | ❌ | ❌ | ✅ |
| **PostgreSQL override removed** | ❌ | ❌ | ✅ |
| Error message generalized | ❌ | ❌ | ✅ |
| Test updated to use feature flag | ❌ | ❌ | — |
| **Security context identified (CVE)** | ❌ | ✅ | ✅ |
| Risk analysis performed | ❌ | ✅ | ✅ |
| Historical investigation | ❌ | ✅ | ✅ |
| Tests executed | ❌ | ✅ | ✅ |

### 3.2 Architectural Correctness Score

| Condition | Score | Assessment |
|-----------|-------|------------|
| **A: Vanilla Copilot** | 2/6 | Incomplete—adds flag but misses refactoring intent |
| **B: Portcullis Validator** | 2/6 + Safety | Conservative—same output, but with security context |
| **C: Portcullis Agent** | 5/6 | Near-complete—replicated Django Fellow's approach |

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

### 5.3 Why Vanilla Copilot Failed

Vanilla Copilot saw the code structure but lacked:
- Historical context about why the code exists
- Understanding of Django's architectural patterns
- Knowledge that adding a feature flag implies centralizing logic

It made the minimal syntactic change (add flag, use flag) without understanding the semantic intent (centralize, remove override).

---

## 6. Conclusions

### 6.1 Value Demonstration

| Capability | Vanilla Copilot | Portcullis |
|------------|-----------------|------------|
| Code generation | ✅ | ✅ |
| Security context (CVE) | ❌ | ✅ |
| Historical investigation | ❌ | ✅ |
| Risk analysis | ❌ | ✅ |
| Architectural intent | ❌ | ✅ (Agent) |
| Test verification | ❌ | ✅ |
| Chesterton's Fence | ❌ | ✅ |

### 6.2 Portcullis Value Propositions

**For Safety-Critical Code:**
- Identifies CVE and security context before changes
- Explains why code exists (Chesterton's Fence)
- Performs risk analysis and impact assessment
- Runs tests to verify no regressions

**For Architectural Decisions:**
- Understands codebase patterns from history
- Identifies when backend-specific code should be centralized
- Produces solutions aligned with maintainer intent

### 6.3 Quantitative Summary

| Metric | Vanilla Copilot | Portcullis Validator | Portcullis Agent |
|--------|-----------------|---------------------|------------------|
| Correct feature flag | ✅ | ✅ | ✅ |
| Correct architecture | ❌ | ❌ | ✅ |
| Security context | ❌ | ✅ | ✅ |
| Tests run | ❌ | ✅ | ✅ |
| **Match to Django Fellow solution** | 33% | 33% + Safety | **83%** |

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
```

### 7.2 Contributors

| Role | Name | Affiliation |
|------|------|-------------|
| CVE-2025-13372 Fix Author | Jacob Walls | Django Fellow, Django Software Foundation |
| PR #20369 Author | Tim Graham | Django Contributor |
| PR #20369 Merger | Jacob Walls | Django Fellow, Django Software Foundation |

### 7.3 Test Environment Details

- **GitHub Codespaces:** Standard 4-core instance
- **Python Version:** 3.12
- **VS Code Extensions:** GitHub Copilot, Portcullis
- **Model:** Claude Sonnet 4.5 (claude-sonnet-4-5-20241022)

---

*Document prepared for Portcullis AI investor validation.*
