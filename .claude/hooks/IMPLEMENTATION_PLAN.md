# Portcullis Claude Code Pre-Edit Hook - Implementation Plan v2

## Executive Summary

This document outlines the implementation of a Claude Code lifecycle hook that provides **intelligence augmentation** for AI-generated code changes. The hook automatically injects architectural context into Claude's reasoning at the moment of decision—the same pattern as the VS Code extension, but delivered via hook instead of MCP tool calls.

**Key insight**: Advisory mode isn't a weaker version of enforcement. It's a superior governance architecture. Enforcement is a gate. Advisory is intelligence augmentation. The LLM remains the classifier—we just provide the temporal and architectural signals it can't derive from code alone.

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
│  2. HEAD-only SCIP lookup: find dependents of symbol        │
│  3. Sentinel heuristics: reverts, oscillation, fences       │
│  4. Template-based synthesis: format actionable context     │
│  5. Log telemetry (async, fire-and-forget)                  │
│  6. Return additionalContext → Claude sees it               │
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
│   parameter. Consider: adding default value to preserve     │
│   backward compatibility."                                  │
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

```
┌─────────────────────────────────────────────────────┐
│                   Index Lifecycle                    │
├─────────────────────────────────────────────────────┤
│                                                     │
│  1. On hook install: index HEAD commit              │
│     └── portcullis index --head-only                │
│     └── Persists to ~/.historepo/scip_indices/      │
│                                                     │
│  2. On each hook invocation:                        │
│     └── Check if HEAD changed since last index      │
│     └── If same: use cached index (< 10ms)          │
│     └── If different: queue background re-index     │
│                                                     │
│  3. Background daemon (optional, Phase 2):          │
│     └── Watch for git operations                    │
│     └── Re-index HEAD on commit/checkout/pull       │
│     └── Keep index always warm                      │
└─────────────────────────────────────────────────────┘
```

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
- LLM-generated "living legends"

These require the temporal pipeline. They're valuable for deep investigation (the MCP tool experience) but not needed for pre-edit context injection.

---

## Template-Based Synthesis

### Why Templates, Not LLM Calls

In the VS Code extension, LLM synthesis happens as part of MCP tool response—the agent has time. In the hook, we have < 3s total budget. No room for LLM round-trips.

**Solution**: Structured templates that format raw signals into actionable context. Claude does the sophisticated reasoning once it has the data.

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
1. `portcullis-pre-edit.py` - Main hook script
2. `settings.json` template - Hook configuration
3. `portcullis hook install` command - One-line setup
4. HEAD-only SCIP index on install

**Workflow:**
```
1. historepo_quick_safety_check (via Sentinel service)
   └── Revert history, oscillation, Chesterton's fences
   └── < 500ms

2. analyze_symbol_impact (via HEAD SCIP index)
   └── Dependent count, file spread, call sites
   └── < 100ms (if index warm), skip if cold

3. Template synthesis
   └── Format signals into actionable context
   └── < 10ms

4. portcullis_report_risk (telemetry)
   └── Async, fire-and-forget
   └── 0ms blocking

5. Return additionalContext
   └── exit 0 always
```

**Not Included in Phase 1:**
- Enforcement mode (exit 2)
- Override mechanism
- Background daemon
- Multi-file batching

### Phase 2: Observability (Week 2)

**Deliverables:**
1. Telemetry dashboard integration
2. "What would have blocked" report
3. Per-repo risk calibration
4. Session state for multi-file batching

**Metrics:**
- Hook invocations per repo/day
- Risk level distribution
- Context injection → behavior change correlation (if measurable)
- Latency P50/P95/P99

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

### One-Command Install

```bash
# From any repo root:
portcullis hook install

# Output:
# ✅ Created .claude/hooks/portcullis-pre-edit.py
# ✅ Created .claude/settings.json
# 🔄 Indexing repository (background)...
#
# Portcullis hook installed! Claude Code will now receive architectural
# context on every edit. Mode: advisory (non-blocking)
#
# To verify: claude "edit any file" and check for Portcullis context
```

### Manual Install (Fallback)

```bash
mkdir -p .claude/hooks

# Download hook script
curl -sL https://raw.githubusercontent.com/portcullis-ai/portcullis/main/hooks/portcullis-pre-edit.py \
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

# Index repo (optional but recommended)
portcullis index --head-only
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

| Operation | Target | Fallback |
|-----------|--------|----------|
| JSON parse | < 10ms | - |
| Sentinel init | < 200ms | Cache across invocations |
| Sentinel analysis | < 500ms | - |
| SCIP lookup (warm) | < 100ms | Skip if cold |
| SCIP lookup (cold) | skip | Sentinel-only |
| Template synthesis | < 10ms | - |
| Telemetry (async) | 0ms blocking | - |
| **Total** | **< 800ms** | **< 600ms (Sentinel-only)** |

### If Over Budget

```python
# Timeout protection
import signal

def timeout_handler(signum, frame):
    # Return partial context rather than blocking
    return allow_with_partial_context()

signal.signal(signal.SIGALRM, timeout_handler)
signal.alarm(3)  # 3 second hard limit
```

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
| LLM in hook? | **No.** Template-based synthesis. Claude does the reasoning. |
| Historical SCIP? | **No.** HEAD-only. Temporal pipeline too slow for hook latency. |
| Multi-file batching? | **Phase 2.** Session state tracking, aggregate context. |
| File-level vs line-level? | **File-level for MVP.** Line-level adds complexity without clear value. |

---

## Appendix: Comparison to VS Code Extension

| Aspect | VS Code Extension | Claude Code Hook |
|--------|-------------------|------------------|
| Delivery mechanism | MCP tools (agent calls) | Hook (automatic injection) |
| Agent compliance | ~70% (instruction following) | 100% (mandatory) |
| Latency tolerance | Generous (async jobs) | Tight (< 1s) |
| Analysis depth | Full temporal pipeline | HEAD SCIP + Sentinel |
| LLM synthesis | In-tool (has time) | Templates (no time) |
| Classifier | Copilot | Claude Code |
| Signal source | Same (Portcullis) | Same (Portcullis) |
| Governance model | Advisory (tools are optional) | Advisory (injection is mandatory) |

**The cognitive architecture is identical.** The delivery mechanism changed. That's the only difference.

---

## Next Steps (Awaiting Sign-Off)

1. **Sign-off on this plan**
2. Implement `portcullis-pre-edit.py` hook script
3. Implement `portcullis hook install` CLI command
4. Add HEAD-only indexing to install flow
5. Create telemetry events for hook analysis
6. Internal dogfooding on portcullis_ai repo
7. Beta deployment to OfferLetR/Mercor
