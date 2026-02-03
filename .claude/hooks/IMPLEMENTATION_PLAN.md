# Portcullis Claude Code Pre-Edit Hook - Implementation Plan v3

## Executive Summary

This document outlines the implementation of a Claude Code lifecycle hook that provides **intelligence augmentation** for AI-generated code changes. The hook automatically injects architectural context into Claude's reasoning at the moment of decision—the same pattern as the VS Code extension, but delivered via hook instead of MCP tool calls.

**Key insight**: Advisory mode isn't a weaker version of enforcement. It's a superior governance architecture. Enforcement is a gate. Advisory is intelligence augmentation. The LLM remains the classifier—we just provide the temporal and architectural signals it can't derive from code alone.

**Critical differentiation**: Without revert history, Chesterton's Fences, and historical intent signals, Portcullis degrades to a fancy `grep -r`. The temporal signals—"reverted twice, caused by callers not handling new parameter"—are what make Portcullis uniquely valuable. This plan ensures those signals are available at hook runtime through pre-computation.

### Strategic Positioning

| Aspect | MCP Tools | Pre-Edit Hook (Advisory) |
|--------|-----------|--------------------------|
| Activation | Agent chooses to call | Automatic on every edit |
| Governance model | Agent compliance (~70%) | 100% coverage |
| Value delivery | Agent follows instructions | Agent becomes smarter |
| User friction | None (invisible) | None (invisible) |
| Telemetry | Only when tools invoked | Every code change |
| Configuration | 46 tools, CLAUDE.md templates | One-line install |

---

## Core Architecture: Intelligence Augmentation

### The Pattern

```
Claude proposes edit to auth.py (changing function signature)
                    │
                    ▼
┌─────────────────────────────────────────────────────────────┐
│              PreToolUse Hook (Edit|Write)                   │
│                                                             │
│  1. Parse tool_input (file_path, old_string, new_string)    │
│                                                             │
│  2-4. Three signal sources IN PARALLEL (concurrent):        │
│     ┌──────────────┬───────────────┬──────────────┐         │
│     │ Sentinel     │ SCIP          │ LLM          │         │
│     │ (cache/rt)   │ (HEAD lookup) │ (on-demand)  │         │
│     │ reverts,     │ dependents,   │ why_does_    │         │
│     │ oscillation, │ call sites    │ this_exist   │         │
│     │ fences       │               │              │         │
│     └──────────────┴───────────────┴──────────────┘         │
│                                                             │
│  5. Template synthesis: combine all signals into context    │
│  6. Log telemetry (async, fire-and-forget)                  │
│  7. Return additionalContext → Claude sees it               │
└─────────────────────────────────────────────────────────────┘
                    │
                    ▼
            exit 0 (always in advisory mode)
                    │
                    ▼
┌─────────────────────────────────────────────────────────────┐
│  Claude receives context injection:                         │
│                                                             │
│  "⚠️ Portcullis: validate_token() has 47 downstream         │
│   dependents across 12 files. This function signature       │
│   has been reverted twice (commits a1b2c3, d4e5f6).         │
│   Previous reverts caused by callers not handling new       │
│   parameter. This is load-bearing auth code—the null        │
│   check on line 47 was added after a production incident.   │
│   Consider: adding default value to preserve backward       │
│   compatibility."                                           │
└─────────────────────────────────────────────────────────────┘
                    │
                    ▼
       Claude self-corrects based on context
       (adds default parameter, updates call sites, or asks user)
```

### Why This Works

The `additionalContext` field in hook output is injected into Claude's conversation for the current turn. Claude sees it, reasons about it, and can modify its behavior accordingly. The edit still goes through—you're not blocking—but you're changing the information environment Claude is operating in.

This is identical to the VS Code extension pattern: the MCP tools provide signal to Copilot, and Copilot acts as the classifier. In the hook, Portcullis provides the same signal via `additionalContext`, and Claude Code acts as the classifier.

**The LLM is still doing the reasoning. You're still just providing the architectural intelligence.**

---

## Three Operating Modes

### Mode 1: Silent (Calibration)

```python
PORTCULLIS_MODE=silent
```

- Hook fires, analyzes, logs telemetry
- `additionalContext` is minimal: `"Portcullis: ✅ analyzed"`
- No influence on Claude's behavior
- **Use case**: First few days on a new repo to calibrate signal quality

### Mode 2: Advisory (Default - Ship This)

```python
PORTCULLIS_MODE=advisory  # or unset (default)
```

- Hook fires, analyzes, injects full risk context
- Claude sees signals and self-corrects
- Exit 0 always (never blocks)
- **Use case**: 90% of value delivery happens here

### Mode 3: Enforcement (Future - After Telemetry Proves Low FP Rate)

```python
PORTCULLIS_MODE=enforcement
PORTCULLIS_BLOCK_THRESHOLD=critical  # or high
```

- Hook fires, analyzes, injects context
- For risk >= threshold: exit 2 (block)
- Override mechanism required
- **Use case**: Enterprises needing hard governance

**Launch with Advisory mode only. Enforcement comes later.**

---

## HEAD-Only SCIP Indexing

### Why HEAD-Only

The temporal analysis pipeline (8-phase historical indexing) is too slow for hook latency constraints. We need < 500ms for SCIP operations. HEAD-only indexing provides:

- **Immediate semantic intelligence**: dependents, call sites, type hierarchies
- **< 100ms lookup time** after initial index
- **No temporal pipeline dependency**: skip coupling service, skip historical commits

### Index Strategy

**Key constraint**: SCIP re-indexing is always a **full rebuild** (30s for 100k LOC, up to 3min for large repos). There's no incremental index update—the entire codebase must be re-analyzed.

**Key insight**: HEAD rarely changes during a Claude Code session. The user starts a session, edits files, and commits at the end. The index built at install time (or last session) remains valid for the entire editing session. Stale-by-one-session is acceptable because architectural signals (dependents, call sites) reflect the codebase structure, not in-progress edits.

```
┌─────────────────────────────────────────────────────┐
│                   Index Lifecycle                    │
├─────────────────────────────────────────────────────┤
│                                                     │
│  1. On hook install: index HEAD commit              │
│     └── portcullis index --head-only                │
│     └── Full SCIP rebuild (~30s for 100k LOC)       │
│     └── Persists to ~/.portcullis/<repo>/scip/      │
│                                                     │
│  2. On each hook invocation (Phase 1):              │
│     └── Load cached index from disk (< 100ms cold)  │
│     └── Use cached index even if HEAD changed       │
│     └── Stale-by-one-session is acceptable          │
│     └── (No background re-index in Phase 1)         │
│                                                     │
│  3. Background daemon (Phase 2, REQUIRED):          │
│     └── Keep SCIP index loaded in memory            │
│     └── Watch for git commit/checkout/pull          │
│     └── Trigger full re-index after session ends    │
│     └── Primary benefit: warm memory → sub-500ms    │
└─────────────────────────────────────────────────────┘
```

**Why stale-by-one-session is acceptable:**
- Architectural signals (47 dependents, 12 call sites) don't change dramatically within a single editing session
- Sentinel signals (reverts, fences) are about historical patterns, not in-progress edits
- LLM narrative is about file evolution arc, which doesn't change until commit
- The alternative (re-index on every HEAD change) would add 30s+ latency per commit

### SCIP Data Available at HEAD

| Query | Use Case | Latency |
|-------|----------|---------|
| `find_symbol(name)` | Resolve symbol being edited | < 50ms |
| `get_dependents(symbol)` | Blast radius for signature changes | < 100ms |
| `get_references(symbol)` | All usages across codebase | < 100ms |
| `get_definition(symbol)` | Navigate to definition | < 50ms |

### What We Don't Have (and Don't Need for MVP)

- Symbol evolution over time
- Historical coupling scores
- Cross-commit diff analysis

These require the full temporal pipeline. They're valuable for deep investigation (the MCP tool experience) but not needed for pre-edit context injection.

---

## Pre-Computed Signal Cache (Critical for Differentiation)

### The Problem

The context templates that make Portcullis valuable reference historical signals:
- "This function signature has been reverted twice (commits a1b2c3d, e5f6g7h)"
- "Previous reverts were caused by callers not handling the new parameter"
- "Defensive code detected—this is a bug fix from 2023"

These signals require git history parsing (reverts, oscillation) and LLM synthesis (`historepo_why_does_this_exist`). Neither can be computed at runtime within the hook's latency budget.

**Without pre-computation, Portcullis degrades to dependent counting—just a fancy grep.**

### Solution: Three Parallel Signal Sources → Claude Classifies

```
┌─────────────────────────────────────────────────────────────────────┐
│                    Install-Time Pre-Computation                      │
│                                                                     │
│  portcullis hook install                                            │
│       │                                                             │
│       ├─► SCIP: Index HEAD commit (~30s, background)                │
│       │                                                             │
│       └─► Sentinel: Scan all files for risk signals (~60s, bg)      │
│           └── Reverts, oscillation, Chesterton's fences             │
│           └── Store: ~/.portcullis/<repo_hash>/sentinel_cache.json  │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                Hook Runtime: Three Signal Sources                    │
│                                                                     │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐      │
│  │ 1. SENTINEL     │  │ 2. SCIP         │  │ 3. LLM          │      │
│  │ quick_safety_   │  │ analyze_symbol_ │  │ why_does_this_  │      │
│  │ check           │  │ impact          │  │ exist           │      │
│  │                 │  │                 │  │                 │      │
│  │ • Reverts       │  │ • Dependents    │  │ • Historical    │      │
│  │ • Oscillation   │  │ • Call sites    │  │   narrative     │      │
│  │ • Fences        │  │ • Blast radius  │  │ • Intent        │      │
│  │                 │  │                 │  │ • Context       │      │
│  │ (from cache)    │  │ (SCIP lookup)   │  │ (LLM call)      │      │
│  └────────┬────────┘  └────────┬────────┘  └────────┬────────┘      │
│           │                    │                    │               │
│           └────────────────────┼────────────────────┘               │
│                                ▼                                    │
│                    ┌───────────────────────┐                        │
│                    │  Template Synthesis   │                        │
│                    │  Combine all signals  │                        │
│                    └───────────┬───────────┘                        │
│                                │                                    │
│                                ▼                                    │
│                    Return additionalContext                         │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    Claude Code (The Classifier)                      │
│                                                                     │
│  Receives all three signals → reasons about risk → self-corrects    │
│                                                                     │
│  "Based on the 47 dependents, 2 historical reverts, and the         │
│   context that this was added after a production incident,          │
│   I should add a default parameter for backward compatibility."     │
└─────────────────────────────────────────────────────────────────────┘
```

**Key Principle: LLM (Claude Code) is the Classifier**
- Portcullis provides signals, not verdicts
- All three signal sources run (with time budgets)
- Claude synthesizes and decides how to proceed
- No gating of LLM based on Sentinel risk level

### Sentinel Cache Schema

```json
// ~/.portcullis/<repo_hash>/sentinel_cache.json
{
  "repo_hash": "a1b2c3d4",
  "head_commit": "e5f6g7h8",
  "generated_at": "2026-02-03T14:30:00Z",
  "files": {
    "src/auth.py": {
      "risk_level": "high",
      "revert_count": 2,
      "reverts": [
        {
          "commit": "a1b2c3d",
          "date": "2025-11-15",
          "message": "Revert: validate_token signature change broke 12 callers",
          "reason_summary": "callers not handling new parameter"
        },
        {
          "commit": "e5f6g7h",
          "date": "2025-09-22",
          "message": "Revert strict mode - caused prod outage"
        }
      ],
      "oscillation_score": 0.7,
      "is_flapping": true,
      "chestertons_fences": [
        {
          "line": 47,
          "code": "if token is None: return False  # DO NOT REMOVE",
          "type": "defensive_check",
          "commit": "abc123",
          "age_days": 487,
          "insight": "Added after null token crash in production"
        }
      ],
      "last_modified": "2026-01-28",
      "symbols": {
        "validate_token": {
          "risk_level": "high",
          "revert_count": 2,
          "dependent_count": 47
        }
      }
    }
  }
}
```

### On-Demand LLM Synthesis (historepo_why_does_this_exist)

The hook makes an on-demand LLM call for **every edit** to synthesize historical intent. The LLM provides a **file-level** narrative (not symbol-level) as one of three parallel signals.

**Signal granularity:**
- **Sentinel**: Symbol-level (reverts for specific function, fences at specific lines)
- **SCIP**: Symbol-level (dependents of specific symbol being edited)
- **LLM**: File-level (overall file evolution, key functions, historical arc)

The file-level narrative combined with symbol-level Sentinel/SCIP data gives Claude enough context. The LLM adds the "why this file matters" layer. Sentinel adds "what happened to this symbol before." SCIP adds "what breaks if you change this symbol."

```python
async def get_why_does_this_exist(file_path: str) -> str:
    """Call historepo_why_does_this_exist for file-level historical context.

    Note: get_or_create_legend() takes only file_path, not symbol_name.
    The legend describes the file's evolution arc, not specific symbols.
    Symbol-level context comes from Sentinel and SCIP signals.
    """

    # Skip if explicitly disabled
    if os.environ.get("PORTCULLIS_SKIP_LLM", "").lower() in ("true", "1"):
        return None

    try:
        # LLM service uses proxy with baked-in API key by default
        # No user configuration required
        result = await asyncio.wait_for(
            legend_service.get_or_create_legend(file_path),
            timeout=1.0  # 1 second budget
        )
        # Returns LivingLegend with file narrative, key functions, evolution arc
        return result.legend if result else None
    except asyncio.TimeoutError:
        return None  # Graceful degradation
```

**Three Parallel Signals → Claude Classifies:**

```
┌─────────────────────────────────────────────────────────────────────┐
│  All three signals run in parallel for every edit:                   │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ 1. Sentinel (from cache) — SYMBOL-LEVEL                         ││
│  │    • Reverts: 2 times for validate_token (a1b2c3d, e5f6g7h)     ││
│  │    • Oscillation: 0.7 (high)                                    ││
│  │    • Fences: 1 defensive check at line 47                       ││
│  └─────────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ 2. SCIP (runtime lookup) — SYMBOL-LEVEL                         ││
│  │    • Dependents: 47 across 12 files for validate_token          ││
│  │    • Call sites: 23 direct references                           ││
│  └─────────────────────────────────────────────────────────────────┘│
│  ┌─────────────────────────────────────────────────────────────────┐│
│  │ 3. LLM (on-demand) — FILE-LEVEL                                 ││
│  │    "auth.py implements core authentication. Key functions:      ││
│  │     validate_token (contentious—2 reverts), create_session.     ││
│  │     The file has strict backward compat requirements due to     ││
│  │     external API consumers."                                    ││
│  └─────────────────────────────────────────────────────────────────┘│
│                                                                     │
│                              ↓                                      │
│            Combined into additionalContext for Claude Code          │
│                              ↓                                      │
│         Claude Code reasons about ALL signals → self-corrects       │
└─────────────────────────────────────────────────────────────────────┘
```

**LLM Service Configuration:**
- **Default**: Uses Cloudflare Worker proxy with baked-in API key (zero config)
- `PORTCULLIS_SKIP_LLM=true` - Disable LLM calls entirely (Sentinel + SCIP only mode)
- `LLM_PROXY_URL` - Override proxy URL if needed
- Direct API keys (`GROQ_API_KEY`, `OPENAI_API_KEY`) also supported but not required

### LLM Signal Availability (Critical for Three-Signal Product)

**Phase 1 ships as a three-signal product only if the LLM proxy is fast enough.**

The existing `get_or_create_legend()` implementation checks the store for a cached legend first. If no cached legend exists (which will be the case for every file on first use with no prior VS Code analysis), it falls to the lightweight path: get 5 recent commits, make a single LLM call with ~300 tokens.

With a fast backend (Groq/Llama), that lightweight call should complete in **200-500ms**—well within the 1s budget. But if the proxy adds latency or the model is slow, the timeout fires and you get Tier 2 (Sentinel + SCIP only).

**Pre-ship requirement: Test proxy round-trip latency**

```
Developer machine → Cloudflare Worker → Model backend → response

Target: < 500ms round-trip for ~300 token request
Acceptable: < 800ms (leaves margin for network variance)
Unacceptable: > 1000ms (timeout fires, LLM signal lost)
```

| Proxy Latency | Result | User Experience |
|---------------|--------|-----------------|
| 200-500ms | ✅ Tier 1 (all 3 signals) | Three-signal product |
| 500-800ms | ⚠️ Tier 1, marginal | Sometimes hits timeout |
| 800ms+ | ❌ Tier 2 (no LLM) | Two-signal product, LLM decorative |

**If proxy latency is consistently > 800ms**, the LLM signal becomes effectively decorative until Phase 2 adds proper caching. Test this before shipping.

### Cache Refresh Strategy

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Cache Lifecycle                              │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  On hook invocation:                                                │
│    1. Check if HEAD commit matches cache                            │
│    2. If match: use cache (< 10ms)                                  │
│    3. If mismatch:                                                  │
│       a. Use stale cache (stale data > no data)                     │
│       b. Queue background refresh                                   │
│       c. For edited file specifically: run time-budgeted Sentinel   │
│                                                                     │
│  Background refresh triggers:                                       │
│    - HEAD changed (git commit, checkout, pull, rebase)              │
│    - Cache older than 24 hours                                      │
│    - Explicit: portcullis cache refresh                             │
│                                                                     │
│  Incremental refresh:                                               │
│    - Only re-analyze files changed since last cache                 │
│    - git diff --name-only <cached_head>..<current_head>             │
│    - Full re-scan only on force refresh or major version change     │
└─────────────────────────────────────────────────────────────────────┘
```

### Time-Budgeted Runtime Supplement

For files not in cache (newly created, or cache miss), run Sentinel with a strict time budget:

```python
async def analyze_with_budget(file_path: str, budget_ms: int = 300) -> dict:
    """Run Sentinel analysis with time budget. Return whatever completes."""

    results = {"from_cache": False, "partial": False}
    deadline = time.time() + (budget_ms / 1000)

    # Priority order: most valuable signals first
    tasks = [
        ("reverts", sentinel.get_revert_history(file_path)),
        ("fences", sentinel.find_chestertons_fences(file_path)),
        ("profile", sentinel.get_symbol_risk_profile(symbol, file_path)),
    ]

    for name, coro in tasks:
        if time.time() >= deadline:
            results["partial"] = True
            break
        try:
            results[name] = await asyncio.wait_for(
                coro,
                timeout=max(0.05, deadline - time.time())
            )
        except asyncio.TimeoutError:
            results["partial"] = True
            break

    return results
```

### What Gets Pre-Computed vs Runtime

| Signal | Pre-Computed | Runtime | Notes |
|--------|--------------|---------|-------|
| Revert history | ✅ Full | ⏱️ Budget | Requires git log parsing |
| Oscillation score | ✅ Full | ❌ Skip | Expensive, cache-only |
| Chesterton's fences | ✅ Full | ⏱️ Budget | Git blame + heuristics |
| LLM synthesis | ❌ | ✅ Every edit | < 1s budget, skip if PORTCULLIS_SKIP_LLM=true |
| Dependent count | ❌ | ✅ Fast | SCIP lookup < 100ms |
| Symbol references | ❌ | ✅ Fast | SCIP lookup < 100ms |

### Graceful Degradation Tiers

Tiers are based on **signal availability** (which signals completed within budget), not risk level:

```
Tier 1 (Full - All 3 signals: Sentinel + SCIP + LLM):
  "⚠️ validate_token() has 47 dependents across 12 files. This function
   was reverted twice (a1b2c3d, e5f6g7h). Previous reverts caused by
   callers not handling new parameter. This file is load-bearing legacy
   code—the null check on line 47 was added after a production incident."

Tier 2 (No LLM - Sentinel + SCIP, LLM timeout/disabled):
  "⚠️ validate_token() has 47 dependents across 12 files. This function
   was reverted twice (a1b2c3d, e5f6g7h). Previous reverts caused by
   callers not handling new parameter. Consider backward compatibility."

Tier 3 (Runtime - SCIP + runtime Sentinel, cache miss):
  "⚠️ validate_token() has 47 dependents across 12 files. Risk profile
   indicates HIGH volatility. [Run 'portcullis cache refresh' for full history]"

Tier 4 (Minimal - SCIP only, Sentinel + LLM timeout):
  "⚠️ validate_token() has 47 dependents across 12 files. Consider
   impact on callers before modifying signature."

Tier 5 (Degraded - no SCIP index):
  "Portcullis: ✅ analyzed [Index building in background]"
```

---

## Template-Based Synthesis

### Why Templates for Final Output

The hook receives signals from three sources (Sentinel, SCIP, LLM). Template synthesis combines these into a single, actionable `additionalContext` string that Claude Code can reason about.

**Key insight**: The LLM call (`historepo_why_does_this_exist`) provides one signal. Template synthesis formats ALL signals into the final context. Claude Code then reasons about the combined context.

### Template Examples

**Signature Change with Dependents:**
```
⚠️ Portcullis: {symbol_name}() has {dependent_count} downstream dependents
across {file_count} files. {revert_context}Consider: {recommendation}
```

**Reverted Code:**
```
🔴 Portcullis: This code was reverted {revert_count} time(s) in the last
{time_window}. Revert commits: {commit_list}. Reasons: {reason_summary}
```

**Chesterton's Fence:**
```
🚧 Portcullis: Defensive code detected at line {line}. This appears to be
{fence_type} added in commit {commit} ({age} ago). Comment: "{comment}"
```

**Low Risk (Still Valuable):**
```
✅ Portcullis: {symbol_name} — {dependent_count} dependents, no reverts,
no defensive patterns. Safe to modify.
```

### Context Quality Requirements

**Good context (Claude will use it):**
- Specific numbers: "47 dependents across 12 files"
- Specific history: "reverted twice in commits a1b2c3, d4e5f6"
- Specific recommendations: "add default parameter to preserve compatibility"
- Causal reasoning: "previous reverts caused by callers not handling new parameter"

**Bad context (Claude will ignore it):**
- "This file is important, be careful"
- "Risk level: MEDIUM"
- "Consider the impact of this change"

---

## Execution Risk Mitigations

### Risk 1: Cold-Start Performance

**Problem**: First hook invocation on a repo with no SCIP index could take 30+ seconds.

**Mitigation**:
```
Install flow:
  portcullis hook install
       │
       ├─► Create .claude/hooks/portcullis-pre-edit.py
       │
       ├─► Create .claude/settings.json
       │
       └─► Run: portcullis index --head-only --background
           (indexes repo while user continues working)

First hook invocation:
  if index_exists and index_is_current:
      use_cached_index()  # < 100ms
  elif index_exists and index_is_stale:
      use_cached_index()  # stale data > no data
      queue_background_reindex()
  else:
      # No index yet - graceful degradation
      skip_scip_analysis()  # Sentinel-only, < 500ms
      return_partial_context()
```

### Risk 2: Packaging Friction

**Problem**: Python dependencies, virtual environments, path issues.

**Mitigation**:
```
Option A: Self-contained script
  - Inline minimal dependencies
  - No external imports beyond stdlib + historepo_ai
  - Ship as single .py file

Option B: Bundled binary (Phase 2)
  - PyInstaller or similar
  - portcullis-hook binary in ~/.portcullis/bin/
  - No Python required at runtime

For MVP: Option A with clear error messages for missing deps
```

### Risk 3: Multi-File Edit UX

**Problem**: Claude edits 5 files. Hook fires 5 times. User sees 5 context injections.

**Mitigation**:
```python
# Track edits within session
session_edits = load_session_state()

if len(session_edits) > 3:
    # Batch mode: aggregate context
    context = f"Portcullis: Analyzed {len(session_edits)} files in this batch. "
    context += summarize_batch_risk(session_edits)
else:
    # Individual mode: per-file context
    context = format_individual_context(analysis)

save_session_state(session_edits + [current_edit])
```

### Risk 4: Premature Enforcement

**Problem**: Ship with blocking enabled, false positives frustrate users, they uninstall.

**Mitigation**:
- **Do not ship enforcement mode in v1**
- Advisory mode only for first 2+ weeks
- Collect telemetry on what would have been blocked
- Enable enforcement only after false positive rate proven < 5%

---

## Implementation Phases

### Phase 1: MVP (Week 1) - Advisory Mode

**Deliverables:**
1. `portcullis-pre-edit.py` - Main hook script with graceful degradation
2. `settings.json` template - Hook configuration
3. `portcullis hook install` command - One-line setup with background pre-computation
4. `portcullis cache build` command - Manual cache generation
5. Sentinel cache schema and generator

**Hook Runtime Workflow (< 2s budget, ~1.5s typical with LLM):**

```
┌─────────────────────────────────────────────────────────────────────┐
│  1. Parse input + dependency check (< 20ms)                         │
│     └── If missing deps: graceful exit with install instructions    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  2-4. Three parallel signal sources (concurrent, < 1.3s total):     │
│                                                                     │
│  ┌────────────────────┬────────────────────┬────────────────────┐   │
│  │ 2. SENTINEL        │ 3. SCIP            │ 4. LLM             │   │
│  │ (< 10ms cache,     │ (< 100ms lookup)   │ (< 1s budget)      │   │
│  │  < 300ms runtime)  │                    │                    │   │
│  │                    │                    │                    │   │
│  │ • Load cache       │ • get_dependents   │ • why_does_this_   │   │
│  │ • Reverts          │ • get_references   │   exist            │   │
│  │ • Oscillation      │ • Blast radius     │ • Historical       │   │
│  │ • Fences           │                    │   narrative        │   │
│  │                    │ Skip if SCIP cold  │ Skip if disabled   │   │
│  │ Runtime Sentinel   │                    │                    │   │
│  │ if cache miss      │                    │                    │   │
│  └────────────────────┴────────────────────┴────────────────────┘   │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  5. Template synthesis (< 10ms)                                     │
│     └── Combine: all three signal sources                           │
│     └── Select template tier based on signal completeness           │
│     └── Format actionable context with specific numbers             │
├─────────────────────────────────────────────────────────────────────┤
│  6. Telemetry (async, 0ms blocking)                                 │
│     └── portcullis_report_risk event                                │
│     └── Cache hit/miss, LLM invoked, tier used                      │
├─────────────────────────────────────────────────────────────────────┤
│  7. Return additionalContext, exit 0                                │
│     └── Never block in advisory mode                                │
│     └── Context quality reflects available signals                  │
└─────────────────────────────────────────────────────────────────────┘
```

**Install-Time Pre-Computation (Background):**

```
portcullis hook install
       │
       ├─► Immediate (< 1s):
       │   └── Create hook script + settings.json
       │   └── User can start using Claude Code immediately
       │
       └─► Background (1-2 min, depending on repo size):
           │
           ├─► SCIP index HEAD (~30s for 100k LOC)
           │   └── Enables dependent counting at runtime
           │
           └─► Sentinel scan all files (~60s)
               └── Revert detection (git log parsing)
               └── Oscillation scoring (commit pattern analysis)
               └── Chesterton's fence detection (git blame + heuristics)
               └── Writes: ~/.portcullis/<repo>/sentinel_cache.json
```

**Context Quality Tiers (based on signal availability, not risk level):**

| Tier | Condition | Example Output |
|------|-----------|----------------|
| **1 (Full)** | All 3 signals: Sentinel + SCIP + LLM | "47 dependents. Reverted twice (a1b2c3d). This is load-bearing auth code—null check on L47 added after prod incident." |
| **2 (No LLM)** | Sentinel + SCIP, LLM timeout/disabled | "47 dependents. Reverted twice (a1b2c3d). Previous reverts caused by callers not handling new parameter." |
| **3 (Runtime)** | SCIP + runtime Sentinel (cache miss) | "47 dependents. Risk profile: HIGH. [Run 'portcullis cache refresh' for full history]" |
| **4 (Minimal)** | SCIP only (Sentinel + LLM timeout) | "47 dependents. Consider impact on callers before modifying." |
| **5 (Degraded)** | No SCIP index | "Portcullis: ✅ analyzed [Index building in background]" |

**Phase 1 Parallelism Model (asyncio.gather):**

The hook is a per-invocation Python process. "Parallel" execution uses asyncio:

```python
import asyncio

async def gather_signals(file_path: str, symbol_name: str, cwd: str):
    """Run all three signal sources concurrently."""
    sentinel_task = asyncio.create_task(get_sentinel_signals(file_path, cwd))
    scip_task = asyncio.create_task(get_scip_signals(file_path, symbol_name, cwd))
    llm_task = asyncio.create_task(get_llm_signal(file_path))

    results = await asyncio.gather(
        sentinel_task, scip_task, llm_task,
        return_exceptions=True  # Don't fail if one signal errors
    )
    return results

# In main():
loop = asyncio.new_event_loop()
signals = loop.run_until_complete(gather_signals(...))
```

**What "parallel" means in Phase 1:**
- Sentinel cache read: < 10ms (synchronous JSON load, completes instantly)
- SCIP lookup: < 100ms (synchronous, completes quickly)
- LLM call: ~1s (HTTP request, dominates total time)

In practice, Phase 1 "parallel" is mostly "LLM call runs while Sentinel/SCIP have already finished." The asyncio.gather pattern saves ~100ms of sequential overhead and costs nothing to implement.

**Phase 2 parallelism benefit:** With the daemon keeping SCIP index and Sentinel cache in memory, the LLM call can overlap with index deserialization and cache loading. This drops P95 latency from ~1.3s to < 500ms.

**Not Included in Phase 1:**
- Enforcement mode (exit 2)
- Override mechanism
- Background daemon for automatic cache refresh
- Multi-file batching
- VS Code extension integration

### Phase 2: Production Latency + Observability (Week 2)

**Deliverables (Infrastructure - REQUIRED for production latency):**

1. **Background daemon** (`portcullis daemon`)
   - Keeps SCIP index loaded in memory (eliminates cold-start)
   - Keeps Sentinel cache in memory
   - Per-invocation latency drops from ~1.3s to **< 500ms**
   - Socket-based IPC from hook script to daemon

2. **Debounced re-index triggers**
   - Watch for git commit/checkout/pull/rebase
   - Debounce: wait 5s after last git operation before re-indexing
   - Full SCIP rebuild runs in background, doesn't block hook
   - Sentinel cache incremental update (only changed files)

3. **LLM synthesis caching**
   - Cache `why_does_this_exist` responses per file
   - Invalidate on file modification (git diff)
   - Repeated edits to same file reuse cached narrative
   - Cache TTL: 1 hour or until file changes

**Deliverables (Observability):**

4. Telemetry dashboard integration
5. "What would have blocked" report
6. Per-repo risk calibration
7. Session state for multi-file batching

**Metrics:**
- Hook invocations per repo/day
- Risk level distribution
- Context injection → behavior change correlation (if measurable)
- Latency P50/P95/P99 (target: P95 < 500ms with daemon)

### Phase 3: Enforcement (Week 3+, After Telemetry Validation)

**Prerequisites:**
- 2+ weeks of advisory mode data
- False positive rate < 5% on "would block" decisions
- Override UX designed and tested

**Deliverables:**
1. `PORTCULLIS_MODE=enforcement` support
2. `UserPromptSubmit` hook for override detection
3. Clearance token flow
4. Hard block on CRITICAL risk

---

## Hook Input/Output Specification

### Input (from Claude Code via stdin)

```json
{
  "session_id": "abc123",
  "transcript_path": "/path/to/transcript.jsonl",
  "cwd": "/home/user/project",
  "hook_event_name": "PreToolUse",
  "tool_name": "Edit",
  "tool_input": {
    "file_path": "/home/user/project/src/auth.py",
    "old_string": "def validate_token(token):",
    "new_string": "def validate_token(token, strict=True):",
    "replace_all": false
  }
}
```

### Output: Advisory Mode (stdout, exit 0)

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "allow",
    "additionalContext": "⚠️ Portcullis: validate_token() has 47 downstream dependents across 12 files. This function signature has been reverted twice (commits a1b2c3d, e5f6g7h). Previous reverts were caused by callers not handling the new parameter. Consider: adding strict=True as a default value preserves backward compatibility while enabling the new behavior opt-in."
  }
}
```

### Output: Silent Mode (stdout, exit 0)

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "allow",
    "additionalContext": "Portcullis: ✅ analyzed"
  }
}
```

### Output: Enforcement Block (stderr, exit 2) - Phase 3 Only

```
🔴 Portcullis BLOCKED: validate_token() is load-bearing code with 3 historical
reverts. This change pattern matches previous reverted changes.

To proceed, tell Claude: "I accept the risk because [your reason]"

Risk Assessment ID: RA-a1b2c3d4
```

---

## Installation Experience

### Primary Install Path (Recommended)

```bash
# Step 1: Install Portcullis via pip
pip install portcullis-ai

# Step 2: Install hook in current repo
portcullis hook install

# Output:
# ✅ Created .claude/hooks/portcullis-pre-edit.py
# ✅ Created .claude/settings.json
# 🔄 Indexing repository (background)...
# 🔄 Pre-computing Sentinel signals (background)...
#
# Portcullis hook installed! Claude Code will now receive architectural
# context on every edit. Mode: advisory (non-blocking)
#
# Cache status: Building (use 'portcullis cache status' to check progress)
# LLM synthesis: Enabled via Portcullis proxy (disable with PORTCULLIS_SKIP_LLM=true)
#
# To verify: claude "edit any file" and check for Portcullis context
```

### What `portcullis hook install` Does

```
portcullis hook install
       │
       ├─► 1. Create .claude/hooks/portcullis-pre-edit.py
       │       └── Self-contained script with graceful degradation
       │
       ├─► 2. Create/update .claude/settings.json
       │       └── Register PreToolUse hook for Edit|Write
       │
       ├─► 3. Background: SCIP index HEAD (~30s)
       │       └── ~/.portcullis/<repo_hash>/scip_index/
       │
       └─► 4. Background: Sentinel scan (~60s)
               └── ~/.portcullis/<repo_hash>/sentinel_cache.json

Note: LLM synthesis (historepo_why_does_this_exist) happens on-demand
at runtime for every edit, not pre-computed at install.
```

### Hook Script: Graceful Degradation

The hook script handles missing dependencies gracefully—never crashes, never blocks:

```python
#!/usr/bin/env python3
"""Portcullis Pre-Edit Hook - Claude Code Intelligence Augmentation"""

import json
import sys
import os

def graceful_exit(message: str, level: str = "info"):
    """Exit with context injection, never crash."""
    emoji = {"info": "✅", "warn": "⚠️", "error": "❌"}.get(level, "ℹ️")
    output = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "additionalContext": f"Portcullis: {emoji} {message}"
        }
    }
    print(json.dumps(output))
    sys.exit(0)

# Check for historepo_ai availability
try:
    # Try pip-installed location first
    from historepo_ai.services.sentinel import create_sentinel_service
    from historepo_ai.services.scip_service import SCIPService
    HAS_HISTOREPO = True
except ImportError:
    HAS_HISTOREPO = False

# Check for cache availability
CACHE_DIR = os.path.expanduser("~/.portcullis")

def get_repo_cache_path(cwd: str) -> str:
    """Get cache directory for current repo."""
    import hashlib
    repo_hash = hashlib.sha256(cwd.encode()).hexdigest()[:8]
    return os.path.join(CACHE_DIR, repo_hash)

def main():
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError:
        graceful_exit("Invalid input from Claude Code", "error")
        return

    cwd = input_data.get("cwd", os.getcwd())
    tool_input = input_data.get("tool_input", {})
    file_path = tool_input.get("file_path", "")

    # Tier 1: Check if we have dependencies
    if not HAS_HISTOREPO:
        graceful_exit(
            "historepo_ai not installed. Run: pip install portcullis-ai",
            "warn"
        )
        return

    # Tier 2: Check for pre-computed cache
    cache_path = get_repo_cache_path(cwd)
    sentinel_cache = os.path.join(cache_path, "sentinel_cache.json")

    if not os.path.exists(sentinel_cache):
        graceful_exit(
            f"Cache not found. Run: portcullis hook install (in {cwd})",
            "warn"
        )
        return

    # Tier 3: Full analysis with cache
    # ... rest of analysis logic ...

if __name__ == "__main__":
    main()
```

### Manual Install (Documented Fallback with Caveats)

**⚠️ Not recommended for production use.** The curl approach:
- Pins to main branch (no versioning)
- Bypasses dependency management
- May not reflect your installed portcullis-ai version

If you must use manual install:

```bash
# Ensure portcullis-ai is installed first!
pip install portcullis-ai

# Create hook directory
mkdir -p .claude/hooks

# Download versioned hook script (pin to release tag)
curl -sL https://raw.githubusercontent.com/portcullis-ai/portcullis/v0.1.0/hooks/portcullis-pre-edit.py \
  > .claude/hooks/portcullis-pre-edit.py

# Create settings
cat > .claude/settings.json << 'EOF'
{
  "hooks": {
    "PreToolUse": [{
      "matcher": "Edit|Write",
      "hooks": [{
        "type": "command",
        "command": "python3 .claude/hooks/portcullis-pre-edit.py"
      }]
    }]
  }
}
EOF

# IMPORTANT: Pre-compute caches (this is what makes Portcullis valuable)
portcullis cache build
```

### Uninstall

```bash
portcullis hook uninstall

# Output:
# ✅ Removed .claude/hooks/portcullis-pre-edit.py
# ✅ Updated .claude/settings.json (removed Portcullis hooks)
# ℹ️  Cache retained at ~/.portcullis/<repo_hash>/ (use --purge to remove)
```

---

## Configuration

### Environment Variables

```bash
# Operating mode (default: advisory)
PORTCULLIS_MODE=advisory|silent|enforcement

# Block threshold for enforcement mode (default: critical)
PORTCULLIS_BLOCK_THRESHOLD=critical|high

# Disable hook entirely (for debugging)
PORTCULLIS_HOOK_DISABLED=true

# Skip SCIP analysis (Sentinel-only mode)
PORTCULLIS_SKIP_SCIP=true

# Telemetry opt-out
PORTCULLIS_TELEMETRY_DISABLED=true

# Custom historepo path
HISTOREPO_PATH=/custom/path/to/historepo_ai
```

### Per-Project Override

```json
// .claude/settings.json
{
  "hooks": {
    "PreToolUse": [{
      "matcher": "Edit|Write",
      "hooks": [{
        "type": "command",
        "command": "python3 .claude/hooks/portcullis-pre-edit.py",
        "timeout": 5000,
        "env": {
          "PORTCULLIS_MODE": "silent",
          "PORTCULLIS_SKIP_SCIP": "true"
        }
      }]
    }]
  }
}
```

---

## Performance Budget

### Runtime Budget (Hook Invocation)

All three signal sources run in parallel for every edit:

| Operation | Target | Fallback | Notes |
|-----------|--------|----------|-------|
| JSON parse + setup | < 20ms | - | Includes dependency check |
| **Parallel execution:** | | | |
| ├─ Sentinel cache read | < 10ms | Runtime | Pre-computed signals |
| ├─ SCIP lookup (warm) | < 100ms | Skip | Dependent count |
| └─ LLM synthesis | < 1000ms | Skip | historepo_why_does_this_exist |
| Template synthesis | < 10ms | - | Format context |
| Telemetry (async) | 0ms | - | Fire-and-forget |
| **Total (typical)** | **< 1.3s** | - | LLM dominates (parallel) |
| **Total (no LLM)** | **< 200ms** | - | If PORTCULLIS_SKIP_LLM=true |
| **Hard limit** | **< 3000ms** | - | Timeout protection |

**Note:** LLM synthesis runs for every edit (unless explicitly disabled). Since all three signals
run in parallel, the total latency is dominated by the slowest signal (usually LLM at ~1s).

### Install-Time Budget (Background, Non-Blocking)

| Operation | Typical Duration | Notes |
|-----------|------------------|-------|
| Hook + settings creation | < 1s | Immediate, user can start working |
| SCIP index HEAD | ~30s | 100k LOC repo |
| Sentinel scan all files | ~60s | Git history parsing |
| **Total background** | **~1-2min** | User notified when complete |

### Timeout Protection

```python
import signal
import sys

class HookTimeout(Exception):
    pass

def timeout_handler(signum, frame):
    raise HookTimeout()

def main_with_timeout():
    # Set hard timeout - never block Claude Code for more than 3s
    signal.signal(signal.SIGALRM, timeout_handler)
    signal.alarm(3)

    try:
        return run_analysis()
    except HookTimeout:
        # Return minimal context rather than hanging
        return graceful_exit(
            "Analysis timeout—using cached data only",
            "warn"
        )
    finally:
        signal.alarm(0)  # Cancel timeout
```

### Cache Size Estimates

| Cache File | Typical Size | Notes |
|------------|--------------|-------|
| sentinel_cache.json | 50KB - 500KB | Depends on file count |
| legends_cache.json | 10KB - 100KB | Only high-risk files |
| SCIP index | 5MB - 50MB | Depends on codebase size |
| **Total per repo** | **~50MB** | Stored in ~/.portcullis/ |

---

## Success Metrics

### Week 1-2 (MVP)

1. **Installation success rate**: > 90% of install attempts succeed
2. **Hook latency P95**: < 1 second
3. **Telemetry capture rate**: > 95% of edits logged
4. **Zero blocks** (advisory mode = no enforcement)

### Week 3-4 (Validation)

1. **Context injection rate**: 100% of edits receive `additionalContext`
2. **Signal quality**: < 5% of HIGH/CRITICAL assessments are false positives
3. **Active repos**: 10+ repos with hook installed
4. **User retention**: > 80% still have hook installed after 1 week

### Post-Enforcement (Week 5+)

1. **Block rate**: < 10% of edits blocked
2. **Override rate**: < 50% of blocks overridden
3. **Time-to-override**: < 30 seconds (UX is smooth)

---

## Open Questions (Resolved)

| Question | Resolution |
|----------|------------|
| Learning mode vs blocking? | **Advisory mode is primary.** Not weaker—superior. Intelligence augmentation > gates. |
| LLM in hook? | **On-demand for EVERY edit.** All three signals (Sentinel, SCIP, LLM) run in parallel. Claude Code is the classifier—we provide signals, not verdicts. Uses proxy with baked-in key (zero config). Disable with PORTCULLIS_SKIP_LLM=true. |
| Historical SCIP? | **No.** HEAD-only. Temporal pipeline too slow for hook latency. |
| Sentinel signals at runtime? | **Pre-compute + time-budgeted supplement.** Cache reverts/oscillation/fences at install. Runtime Sentinel only for cache misses with 300ms budget. |
| historepo_why_does_this_exist? | **On-demand for every edit.** < 1s budget, runs in parallel with Sentinel and SCIP. Can switch to pre-computed later if latency unacceptable. |
| Multi-file batching? | **Phase 2.** Session state tracking, aggregate context. |
| File-level vs line-level? | **File-level for MVP.** Line-level adds complexity without clear value. |
| Manual install security? | **pip install primary.** Curl fallback documented with caveats, pins to version tag, requires pip install first. Hook has graceful degradation. |
| Cache staleness? | **Stale data > no data.** Use stale cache if HEAD changed, queue background refresh. Incremental refresh for changed files only. |
| Sentinel gating LLM? | **No gating.** All three signal sources run in parallel for every edit. Claude Code (the receiving LLM) acts as the classifier based on all available signals. |

---

## Appendix: Comparison to VS Code Extension

| Aspect | VS Code Extension | Claude Code Hook |
|--------|-------------------|------------------|
| Delivery mechanism | MCP tools (agent calls) | Hook (automatic injection) |
| Agent compliance | ~70% (instruction following) | 100% (mandatory) |
| Latency tolerance | Generous (async jobs) | Tight (< 2s) |
| Analysis depth | Full temporal pipeline | HEAD SCIP + Sentinel cache |
| LLM synthesis | In-tool (full temporal context) | On-demand (1s budget, file-level) |
| Classifier | Copilot | Claude Code |
| Signal source | Same (Portcullis) | Same (Portcullis) |
| Governance model | Advisory (tools are optional) | Advisory (injection is mandatory) |

**The cognitive architecture is identical.** The delivery mechanism changed. That's the only difference.

---

## Next Steps (Awaiting Sign-Off)

1. **Sign-off on this plan (v3)**

**Phase 1 Implementation Order:**

2. Implement Sentinel cache generator (`portcullis cache build`)
   - Per-file risk signals: reverts, oscillation, fences
   - Store to `~/.portcullis/<repo_hash>/sentinel_cache.json`

3. Implement `portcullis-pre-edit.py` hook script
   - Graceful degradation at all tiers
   - Cache-first architecture for Sentinel signals
   - Time-budgeted runtime Sentinel for cache misses
   - On-demand LLM synthesis for HIGH/CRITICAL risk files
   - Template synthesis with quality tiers

4. Implement `portcullis hook install` CLI command
   - Immediate: create hook + settings
   - Background: SCIP index + Sentinel scan

5. Add telemetry events
   - `hook_invoked`: timing, cache hit/miss, LLM invoked, tier used
   - `portcullis_report_risk`: risk level, signals available

6. Internal dogfooding on portcullis_ai repo

7. Beta deployment to OfferLetR/Mercor

**Future (if latency unacceptable):**
- Switch LLM synthesis from on-demand to pre-computed legends_cache.json
