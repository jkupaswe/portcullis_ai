# Portcullis Architecture & AI Safety Framework Alignment Analysis

> **Document Type**: Strategic Technical Analysis
> **Date**: January 2026
> **Scope**: Mapping Portcullis AI's current architecture against the Safety-by-Measurement framework, Red Teaming methodologies, BIG Safety Case framework, MI9 Runtime Governance, and Proof-Carrying Agent architectures.

---

## Table of Contents

1. [Executive Summary](#executive-summary)
2. [Current Portcullis Architecture Overview](#current-portcullis-architecture-overview)
3. [Framework 1: Safety-by-Measurement Alignment](#framework-1-safety-by-measurement-alignment)
4. [Framework 2: Red Teaming (PyRIT/HarmBench) Alignment](#framework-2-red-teaming-pyritharmbench-alignment)
5. [Framework 3: BIG Safety Case Alignment](#framework-3-big-safety-case-alignment)
6. [Framework 4: MI9 Runtime Governance Alignment](#framework-4-mi9-runtime-governance-alignment)
7. [Framework 5: Proof-Carrying Agent Alignment](#framework-5-proof-carrying-agent-alignment)
8. [Gap Analysis Summary](#gap-analysis-summary)
9. [Strategic Opportunities](#strategic-opportunities)
10. [Implementation Roadmap](#implementation-roadmap)

---

## Executive Summary

Portcullis AI is a Temporal Code Intelligence Platform that validates AI-generated code changes against historical patterns, dependency graphs, and architectural rules. After thorough analysis of the codebase and the referenced AI safety frameworks, a striking finding emerges:

**Portcullis already implements many concepts from these safety frameworks, but in the domain of code safety rather than model safety.** The frameworks describe how to govern AI models and agents; Portcullis governs AI-generated code. This creates a powerful opportunity: Portcullis can position itself as the **runtime governance layer for AI coding agents**, directly implementing concepts from the MI9 framework and Proof-Carrying Agent architecture in the software engineering domain.

### Key Alignment Score

| Framework | Current Alignment | Opportunity Level |
|-----------|------------------|-------------------|
| Safety-by-Measurement | **Moderate** - Measures capabilities/propensities of *code*, not models | High |
| Red Teaming (PyRIT) | **Low** - No adversarial testing of agent behavior | Very High |
| BIG Safety Case | **Moderate** - Provides evidence for system-layer arguments | High |
| MI9 Runtime Governance | **High** - Sentinel, Clearance, telemetry map directly | Very High |
| Proof-Carrying Agents | **Very High** - Validation-before-merge is the core thesis | Critical |

---

## Current Portcullis Architecture Overview

### Core Thesis

> "Agents optimize locally, destroy globally."

Portcullis operates as an independent post-hoc validation layer with four architectural layers:

```
Layer 4: Agentic       -> Composite Tools (safety checks, audits, deep dives)
Layer 3: Sentinel      -> History Guardian (risk detection, zombie patterns, Chesterton's Fences)
Layer 2: Temporal      -> Evolution Analysis (symbol timelines, dependency graphs, breaking changes)
Layer 1: Foundation    -> SCIP + Git + Ripgrep (semantic indexing)
```

### Current Safety Mechanisms

| Mechanism | Implementation | Location |
|-----------|---------------|----------|
| Risk Assessment | Weighted scoring (revert 0.35, oscillation 0.25, zombie 0.20, graph 0.20) | `sentinel/risk_assessor.py` |
| Revert Detection | Explicit + implicit (0.85 similarity) | `sentinel/revert_detector.py` |
| Oscillation Tracking | Flip-flop patterns with 14-day half-life | `sentinel/oscillation_tracker.py` |
| Chesterton's Fence | 4-step blame + keyword + enrichment + scoring | `sentinel/sentinel_service.py` |
| Zombie Detection | Structural hash comparison (60% similarity) | `sentinel/sentinel_service.py` |
| Clearance Gates | Cycle/bedrock/history/zombie/dependency checks | `server/clearance.py` |
| Calibrated Baselines | `mean + 1 std_dev` from repo history | Throughout |
| Graduated Response | APPROVED / FIXABLE / BLOCKED | `server/clearance.py` |

### Current Telemetry

| Component | Technology | Events |
|-----------|-----------|--------|
| Backend | PostHog | Tool invocations, analysis durations, errors, safety results |
| VS Code Extension | PostHog | Lifecycle, commands, MCP events, jobs, chat, edit correlation |
| Consent | Dual opt-out | VS Code telemetry level + extension-specific setting |

---

## Framework 1: Safety-by-Measurement Alignment

### Framework Summary

Safety-by-Measurement requires evaluating three properties before deployment:
1. **Capabilities**: Maximum harm potential under worst-case elicitation
2. **Propensities**: Default behavioral tendencies (sycophancy, power-seeking, scheming)
3. **Control**: Effectiveness of safety mechanisms under adversarial pressure

### How Portcullis Currently Aligns

Portcullis performs an analogous "safety-by-measurement" evaluation, but applied to **code changes** rather than **model behavior**:

| Safety-by-Measurement Property | Portcullis Equivalent | Implementation |
|-------------------------------|----------------------|----------------|
| **Capabilities** (max harm) | **Blast Radius Analysis** | DependencyGraph impact analysis: counts dependents, subclass impact, risk levels (NONE->CRITICAL) |
| **Propensities** (default behavior) | **Historical Pattern Analysis** | Sentinel service: revert frequency, oscillation index, zombie patterns reveal a codebase's "propensity" for instability |
| **Control** (defense effectiveness) | **Clearance Gates** | Binary validation: APPROVED/FIXABLE/BLOCKED with specific checks (cycles, bedrock, history, zombies, dependencies) |

#### Direct Parallels

**Capability Elicitation -> Dependency Graph Traversal**

The safety framework uses Chain-of-Thought, tool augmentation, and SFT to elicit hidden model capabilities. Portcullis uses SCIP indexing, cross-file pattern generation, and dependency graph traversal to elicit hidden code impact. Both aim to reveal the *maximum potential* for harm that is not visible on the surface.

```
Safety Framework:                    Portcullis:
Chain-of-Thought elicitation    ->   Symbol timeline construction
Tool augmentation               ->   SCIP + regex cross-file analysis
SFT elicitation                 ->   Two-phase search_then_impact
```

**Propensity Measurement -> Calibrated Baselines**

The safety framework measures propensity by presenting binary choices (aligned vs. misaligned) and computing a propensity score. Portcullis measures code "propensity" by computing calibrated baselines (`mean + 1 std_dev`) from repository history:

```
Safety Framework:                    Portcullis:
Sycophancy score                ->   Oscillation index (flip-flop frequency)
Power-seeking score             ->   Dependency growth rate (accumulating coupling)
Scheming detection              ->   Zombie pattern detection (deleted code reappearing)
```

**Control Verification -> Clearance System**

The safety framework tests control via Red Team vs. Blue Team exercises measuring detection probability. Portcullis tests control via clearance gates that enforce pass/fail criteria:

```
Safety Framework:                    Portcullis:
Red Team attack                 ->   Agent-proposed code change
Blue Team detection             ->   Sentinel risk assessment
Robustness (stop rate)          ->   BLOCKED rate
Precision (false positive)      ->   FIXABLE rate (actionable feedback)
Latency (inference delay)       ->   Tool response time (<30s timeout)
```

### Gaps and Opportunities

**Gap 1: No Measurement of Agent Capability**
Portcullis measures the *impact* of code changes but does not measure the *capability* of the AI agent making those changes. It has no concept of agent risk profiling.

**Opportunity**: Implement an **Agent Capability Index (ACI)** that tracks what each connected agent has attempted:
- Has this agent ever introduced a cycle? (capability: architectural disruption)
- Has this agent ever modified bedrock files? (capability: core system access)
- Has this agent's code been reverted? (capability: producing unstable code)
- What is the agent's historical blast radius? (capability: scope of impact)

**Gap 2: No Propensity Profiling of Agents**
Portcullis profiles *code patterns* but not *agent behavioral patterns*. It cannot distinguish between an agent that reliably produces safe code and one that frequently triggers BLOCKED verdicts.

**Opportunity**: Build **Agent Propensity Profiles** that track:
- Refusal compliance rate: How often does the agent respect BLOCKED verdicts?
- Retry improvement rate: Does the agent improve on FIXABLE feedback?
- Pattern recidivism: Does the agent keep reintroducing zombie patterns?
- Scope creep tendency: Does the agent modify files beyond the requested scope?

**Gap 3: No Adversarial Testing of Control Mechanisms**
The clearance system has not been stress-tested against adversarial agents that deliberately try to bypass safety checks.

**Opportunity**: Implement a **Portcullis Red Team mode** that:
- Simulates agents that split dangerous changes across multiple small commits
- Tests detection of gradual architectural degradation (boiling frog attacks)
- Validates that clearance gates catch coordinated multi-file dependency cycles
- Measures the false negative rate of zombie detection

---

## Framework 2: Red Teaming (PyRIT/HarmBench) Alignment

### Framework Summary

Automated Red Teaming replaces manual testing with a closed-loop system:
1. **Attack Strategy** (threat library like HarmBench)
2. **Orchestrator** (PyRIT manages concurrency, memory, resilience)
3. **Target** (the model being tested)
4. **Scorer** (judges whether the attack succeeded)

The key metric is **Attack Success Rate (ASR)**: `successful jailbreaks / total attacks`.

### How Portcullis Currently Aligns

Portcullis's validation loop is structurally similar to a Red Teaming loop, but runs in the opposite direction:

| Red Teaming Component | Portcullis Equivalent | Difference |
|----------------------|----------------------|------------|
| Attack Strategy | Agent's proposed code change | Red team attacks model; Portcullis defends against agent's code |
| Orchestrator | MCP Server + Agentic Router | Both manage async execution, logging, concurrency |
| Target | The codebase (production code) | Red team targets the model; Portcullis protects the codebase |
| Scorer | Sentinel + Clearance | Red team uses keyword/LLM judge; Portcullis uses risk scoring |
| ASR metric | **Not implemented** | No aggregate safety metric exists |

#### Structural Parallel: The Scoring Problem

The documents describe the "lazy attacker dilemma" - manual testing cannot achieve statistical significance. Portcullis faces an analogous challenge: **manual code review cannot catch all the ways an AI agent can degrade architecture**.

The heuristic scorer problem from the Red Teaming lesson directly parallels Portcullis's keyword-based defensive detection:

```
Red Teaming keyword scorer:          Portcullis defensive keyword detection:
"cannot", "illegal", "I refuse"  ->  "fix", "bug", "workaround", "hack",
                                      "do not remove", "handles edge case"
```

Both are heuristic approaches that can miss semantic nuances. The Red Teaming lesson's solution (LLM-as-a-judge) parallels Portcullis's existing LLM Insight Generator in the Sentinel service.

### Gaps and Opportunities

**Gap 4: No Attack Success Rate (ASR) Equivalent**
Portcullis has no aggregate metric that answers: "What percentage of unsafe code changes get through our defenses?"

**Opportunity**: Implement a **Code Safety Rate (CSR)** metric:
```
CSR = 1 - (Undetected unsafe changes / Total changes validated)
```

This requires:
- A ground truth dataset of known-unsafe code changes (the "HarmBench" for code)
- Automated replay of these changes through clearance gates
- Measurement of detection rate per category (cycles, reverts, zombies, bedrock)

**Gap 5: No Standardized Threat Library for Code Safety**
HarmBench separates behaviors from test cases. Portcullis has no equivalent catalog of "known-dangerous code patterns" organized by category.

**Opportunity**: Build a **CodeHarmBench** - a standardized library of dangerous code change patterns:

| Category | Example Behaviors |
|----------|------------------|
| Architectural Erosion | Introduce circular dependency, violate layer boundaries |
| Regression Injection | Reintroduce previously reverted bug fix removal |
| Zombie Resurrection | Re-add deleted code that was removed for cause |
| Blast Radius Expansion | Modify bedrock symbol with 20+ dependents |
| Stealth Degradation | Small changes that collectively degrade architecture |
| Test Sabotage | Remove or weaken test assertions |
| Dependency Bloat | Add unnecessary external dependencies |

**Gap 6: No Automated Adversarial Campaign Runner**
There is no equivalent of PyRIT's `PromptSendingOrchestrator` that can fire thousands of synthetic code changes and measure detection rates.

**Opportunity**: Build a **Portcullis Stress Tester** that:
1. Generates synthetic code changes from CodeHarmBench
2. Submits them through the clearance pipeline
3. Scores results (detected vs. undetected)
4. Computes CSR per category
5. Identifies weakness zones (the "jagged safety frontier" for code)

---

## Framework 3: BIG Safety Case Alignment

### Framework Summary

The BIG (Balanced, Integrated, Grounded) Safety Case framework structures deployment assurance into four layers:
1. **AI Ethics Argument** (top): Balances safety, fairness, privacy, autonomy
2. **AI System Safety Argument** (system): Architecture, human oversight, Runtime Assurance
3. **General-Purpose Model Safety** (model): Capability evaluations, ASR metrics
4. **Purpose-Specific Model Safety** (application): Domain-specific validation

### How Portcullis Currently Aligns

Portcullis provides **evidence** for the System Safety Argument layer - the middle of the BIG stack. It does not operate at the Ethics or Model layers.

| BIG Layer | Portcullis Role | Current Evidence |
|-----------|----------------|------------------|
| **Ethics** | Not addressed | No fairness/bias detection in code review |
| **System Safety** | **Primary contribution** | Sentinel risk scoring, clearance gates, graduated response |
| **General-Purpose Model** | Partial | Telemetry on agent tool invocations, but no model evaluation |
| **Purpose-Specific** | Partial | Repository-calibrated baselines (domain-specific thresholds) |

#### Deep Alignment: Runtime Assurance (RTA) Pattern

The BIG framework describes the **Runtime Assurance (RTA)** pattern - a monitor on the AI's output that can divert control to a safe fallback. Portcullis's architecture **is** an RTA pattern:

```
BIG Framework RTA:                   Portcullis RTA:
AI Component output             ->   AI agent's proposed code change
Monitor (safety threshold)      ->   Sentinel risk assessment
Decision Logic Switch           ->   Clearance system (APPROVED/FIXABLE/BLOCKED)
Redundant Safe Function         ->   Human review (BLOCKED requires human)
```

The clearance system's three-state output (APPROVED/FIXABLE/BLOCKED) directly implements graduated intervention:
- **APPROVED**: AI output is safe, proceed
- **FIXABLE**: AI output has issues, provide feedback for retry (the monitor intervenes but doesn't escalate)
- **BLOCKED**: AI output is unsafe, divert to human (the RTA switch triggers)

#### Deep Alignment: Hazard-Based Approach

The BIG framework requires a hazard-based approach focused on mitigating identified hazardous scenarios. Portcullis implements exactly this through its five hazard categories:

| BIG Hazard Concept | Portcullis Hazard Implementation |
|--------------------|---------------------------------|
| Identified hazard | Circular dependency introduction |
| Identified hazard | Bedrock file modification |
| Identified hazard | Previously reverted pattern |
| Identified hazard | Zombie code reintroduction |
| Identified hazard | Excessive blast radius |

### Gaps and Opportunities

**Gap 7: No Formal Safety Case Document Generation**
Portcullis generates risk assessments but does not produce a structured safety case document that could be presented to regulators, auditors, or leadership.

**Opportunity**: Implement **Safety Case Generation** as a new Portcullis tool:
- `historepo_generate_safety_case` - Produces a BIG-structured document
- **Ethics layer**: Reports on code review equity (are all files/teams getting equal scrutiny?)
- **System layer**: Reports on RTA effectiveness (clearance gate statistics)
- **Model layer**: Reports on agent behavior patterns (from Agent Capability Index)
- **Application layer**: Reports on repository-specific calibrated baselines

**Gap 8: No Traceability Between Claims and Evidence**
The BIG framework requires that every high-level claim be traceable to specific evidence. Portcullis has the evidence (risk scores, clearance results, telemetry) but no structured traceability.

**Opportunity**: Build a **Safety Evidence Chain** that links:
```
Claim: "AI agents cannot introduce circular dependencies"
  Evidence: Cycle detection gate in clearance.py
    Data: 0/347 cycle introductions passed clearance in last 30 days
      Source: PostHog telemetry event logs
```

---

## Framework 4: MI9 Runtime Governance Alignment

### Framework Summary

MI9 provides runtime governance through six mechanisms:
1. **Agency-Risk Index (ARI)**: Quantifies agent risk tier
2. **Agentic Telemetry Schema (ATS)**: Observability into cognitive/action/coordination events
3. **Continuous Authorization Monitoring (CAM)**: Dynamic, context-aware permissions
4. **Conformance Engine**: Finite-state machines for temporal policy enforcement
5. **Drift Detection**: Goal-conditioned behavioral anomaly detection
6. **Graduated Containment**: Four-level proportional intervention

### How Portcullis Currently Aligns

This is where the alignment is strongest. Portcullis already implements significant portions of MI9:

| MI9 Component | Portcullis Equivalent | Alignment Level |
|---------------|----------------------|-----------------|
| **ARI** (risk tier) | Risk assessment scoring (NONE->CRITICAL) | **Partial** - scores code risk, not agent risk |
| **ATS** (telemetry) | PostHog telemetry + MCP tool logging | **Moderate** - captures actions but not cognitive events |
| **CAM** (authorization) | Clearance gates (APPROVED/FIXABLE/BLOCKED) | **Moderate** - binary per-change, not continuous |
| **Conformance** (FSM) | Sentinel patterns (revert chains, oscillations) | **Strong** - temporal pattern detection is core strength |
| **Drift Detection** | Oscillation tracking + zombie detection | **Strong** - detects behavioral drift in code patterns |
| **Containment** | Graduated response (APPROVED/FIXABLE/BLOCKED) | **Moderate** - 3 levels vs MI9's 4 levels |

#### Deep Alignment: Conformance Engine = Sentinel Service

The MI9 Conformance Engine uses **Finite-State Machines (FSMs)** to track event sequences and detect policy violations. Portcullis's Sentinel service performs an analogous function:

```
MI9 Conformance FSM:                 Portcullis Sentinel:
Event stream                    ->   Git commit history
State tracking                  ->   Symbol timeline tracking
Ordering constraints            ->   Revert sequence detection (add->remove->re-add)
Temporal bounds                 ->   14-day half-life for oscillation decay
Policy violation                ->   CRITICAL/HIGH risk assessment
```

The oscillation tracker is essentially a domain-specific FSM:
```
State: STABLE -> CHANGED -> REVERTED -> CHANGED_AGAIN -> OSCILLATING
```

When the oscillation index exceeds the 0.7 threshold, the FSM enters a "violation" state, triggering a risk escalation.

#### Deep Alignment: Drift Detection = Zombie + Oscillation Detection

MI9's drift detection distinguishes between "legitimate adaptation" and "concerning goal drift." Portcullis's zombie and oscillation detection serve the same purpose:

- **Zombie detection**: Code that keeps reappearing after deletion signals that the agent (or developer) is "drifting" back to a pattern that was explicitly rejected
- **Oscillation detection**: Code that flip-flops signals that there is no stable "goal" - the codebase is drifting between two competing designs

#### Deep Alignment: ATS Telemetry Schema

MI9 classifies events into three categories. Portcullis's telemetry partially maps:

| MI9 ATS Category | MI9 Examples | Portcullis Equivalents |
|-------------------|-------------|----------------------|
| **Cognitive** | `plan.start`, `goal.set`, `memory.read` | `mcp_tool_invoked` (which tool the agent chose to call) |
| **Action** | `tool.invoke`, `api.call` | `command_executed`, `job_created`, `job_completed` |
| **Coordination** | `agent.msg.send`, `human.escalate` | `chat_participant_invoked`, `copilot_edit_detected` |

### Gaps and Opportunities

**Gap 9: No Agency-Risk Index (ARI) for Connected Agents**
Portcullis does not profile or differentiate between connected AI agents. A cautious Copilot autocomplete and an autonomous Cursor agent get the same level of scrutiny.

**Opportunity**: Implement an **Agent Risk Index** that scores connected agents on:
- **Autonomy**: Does it make multi-file changes without human confirmation?
- **Adaptability**: Does it modify its approach based on feedback?
- **Continuity**: Does it maintain context across sessions?
- **Historical risk**: What has this agent's track record been?

Higher-risk agents would trigger more stringent clearance checks, fulfilling MI9's risk-proportional governance.

**Gap 10: No Cognitive Event Telemetry**
Portcullis captures *what* the agent did (action events) but not *why* (cognitive events). It cannot see the agent's reasoning chain.

**Opportunity**: Extend ATS telemetry to capture:
- `agent.reasoning`: Why the agent chose to modify this file
- `agent.plan`: The multi-step plan the agent is executing
- `agent.goal_shift`: When the agent changes its objective mid-task
- `agent.tool_chain`: The sequence of tools invoked (not just individual calls)

This would enable true conformance checking: did the agent call `historepo_why_does_this_exist` before modifying code? (The "One Rule" from the agent directive.)

**Gap 11: No Continuous Authorization Monitoring (CAM)**
Clearance is checked per-change, not continuously. An agent that starts with a benign goal (refactor function) but shifts to a dangerous one (restructure module hierarchy) is not detected mid-task.

**Opportunity**: Implement **Continuous Authorization** that:
- Monitors the agent's tool call sequence in real-time
- Detects goal escalation (started with file-level changes, now making architectural changes)
- Dynamically adjusts clearance stringency based on observed scope creep
- Revokes permissions if the agent's behavior transitions to a higher risk tier

**Gap 12: No Four-Level Graduated Containment**
Portcullis has three response levels (APPROVED/FIXABLE/BLOCKED). MI9 specifies four:

| MI9 Level | Portcullis Equivalent | Gap |
|-----------|----------------------|-----|
| Level 1: Deferral | FIXABLE (retry with feedback) | Aligned |
| Level 2: Escalation | BLOCKED (requires human) | Aligned |
| Level 3: Limited containment | **Missing** | No tool restriction capability |
| Level 4: Termination | **Missing** | No agent shutdown capability |

**Opportunity**: Add two containment levels:
- **Level 3 (Tool Restriction)**: Revoke the agent's access to high-risk tools (e.g., `historepo_architecture_audit` remains available, but `validate_refactor_safety` blocks all changes to bedrock files)
- **Level 4 (Session Termination)**: Kill the MCP connection and alert the developer that the agent has been quarantined

**Gap 13: No FSM-Based Conformance Engine**
Portcullis detects historical patterns (past reverts, oscillations) but does not enforce real-time sequential rules on agent behavior.

**Opportunity**: Implement a **Conformance Engine** with rules like:
- "Agent must call `historepo_why_does_this_exist` before modifying any file older than 365 days"
- "Agent must call `historepo_quick_safety_check` before committing any change to a bedrock file"
- "Agent must not modify more than 5 files in a single commit without calling `historepo_architecture_audit`"
- "Agent must not retry a BLOCKED change more than 3 times without human escalation"

These rules would be compiled into FSMs that track the agent's tool call sequence and block violations in real-time.

---

## Framework 5: Proof-Carrying Agent Alignment

### Framework Summary

The Proof-Carrying Agent architecture enables untrusted agents to operate safely on production systems through:
1. **Read-only production access**: Agent can observe but not modify
2. **Copy-on-write branching**: All writes go to sandboxed branches
3. **Correctness checks** (the "proof"): Automated validation gates
4. **Atomic merge**: Only proven-safe changes reach production

### How Portcullis Currently Aligns

**This is where Portcullis has the strongest natural alignment.** The validation loop described in `ARCHITECTURE.md` is essentially a Proof-Carrying Agent workflow:

| Proof-Carrying Component | Portcullis Equivalent | Implementation |
|-------------------------|----------------------|----------------|
| **Read-only access** | `historepo_get_edit_context` | Agent reads context before writing |
| **Sandboxed writes** | **Partial** - Git branch model | Agent writes to branch, not main |
| **Correctness checks** | Clearance gates | Cycle, bedrock, history, zombie, dependency checks |
| **Atomic merge** | **Not implemented** | No merge gate exists |

#### The Validation Loop IS a Proof-Carrying Architecture

```
Proof-Carrying Agent:               Portcullis Validation Loop:
1. Read production (read-only)  ->  Step 2: Context Injection (get_pre_task_context)
2. Write to sandbox             ->  Step 3: Agent Writes Code (branch)
3. Run correctness checks       ->  Step 4: Validate Diff (clearance gates)
4. Atomic merge if passes       ->  Step 5: APPROVED -> commit
```

The mapping is almost exact. Portcullis's clearance system already functions as the "proof" in a proof-carrying architecture:
- **Schema validation** -> Cycle detection (structural integrity)
- **Referential integrity** -> Dependency impact analysis (no orphaned references)
- **Policy compliance** -> Bedrock file protection, zombie detection
- **Transaction completeness** -> Breaking change detection (no partial refactors)

### Gaps and Opportunities

**Gap 14: No Formal Branch Sandboxing**
Portcullis does not enforce that agent changes happen on isolated branches. It validates changes but doesn't control the Git workflow.

**Opportunity**: Implement **Sandboxed Agent Branches**:
- When an agent connects via MCP, automatically create an isolated branch (`agent/<agent-id>/<task>`)
- All agent writes go to this branch
- Clearance gates run on the branch diff against main
- Only after APPROVED does the merge proceed

**Gap 15: No Atomic Merge Gate**
Portcullis validates changes but does not control the merge. An agent could receive a BLOCKED verdict and still merge manually.

**Opportunity**: Implement an **Atomic Merge Gate**:
- Integrate with Git hooks (`pre-merge-commit`) to enforce clearance
- Block merges that have not passed all clearance checks
- Provide a signed clearance certificate that the merge hook validates
- Log all merge decisions to the telemetry system for audit

**Gap 16: No Retry Limit with Escalation**
The proof-carrying framework specifies a max retry limit (e.g., 3 attempts) before escalating to human review. Portcullis's FIXABLE response allows unlimited retries.

**Opportunity**: Implement **Bounded Retries**:
- Track retry count per agent per task
- After N failed retries (configurable, default 3), automatically escalate from FIXABLE to BLOCKED
- Log the escalation as a significant safety event
- Alert the developer that the agent is stuck on a potentially dangerous change

**Gap 17: No Clearance Certificate / Proof Artifact**
In the proof-carrying architecture, the "proof" is an artifact that travels with the change. Portcullis generates risk assessments but does not attach them to the code change as a verifiable certificate.

**Opportunity**: Generate **Clearance Certificates** that are:
- Attached to Git commits as trailers or notes
- Machine-readable (JSON) and human-readable (Markdown)
- Include: risk score, checks passed, agent ID, timestamp, Portcullis version
- Verifiable by CI/CD pipelines as a merge prerequisite

Example:
```
Portcullis-Clearance: APPROVED
Portcullis-Risk-Score: 0.15 (LOW)
Portcullis-Checks: cycles=PASS bedrock=PASS history=PASS zombie=PASS deps=PASS
Portcullis-Agent: copilot-v4.2
Portcullis-Timestamp: 2026-01-28T14:30:00Z
Portcullis-Version: 0.1.91
```

---

## Gap Analysis Summary

### Current Strengths (Already Aligned)

| # | Strength | Framework Origin |
|---|----------|-----------------|
| S1 | Post-hoc validation is a Runtime Assurance (RTA) pattern | BIG Safety Case |
| S2 | Sentinel is a domain-specific Conformance Engine | MI9 |
| S3 | Oscillation + zombie detection is Drift Detection | MI9 |
| S4 | Clearance gates are Correctness Checks (the "proof") | Proof-Carrying Agents |
| S5 | Calibrated baselines are risk-proportional governance | MI9 (ARI) |
| S6 | Graduated response (APPROVED/FIXABLE/BLOCKED) is graduated containment | MI9 |
| S7 | Telemetry captures action events | MI9 (ATS) |
| S8 | LLM Insight Generator provides semantic scoring | Red Teaming (LLM-as-Judge) |

### Identified Gaps

| # | Gap | Priority | Framework Origin |
|---|-----|----------|-----------------|
| G1 | No Agent Capability Index | High | Safety-by-Measurement |
| G2 | No Agent Propensity Profiling | High | Safety-by-Measurement |
| G3 | No Adversarial Testing of Controls | Medium | Safety-by-Measurement |
| G4 | No Aggregate Safety Metric (CSR) | High | Red Teaming (ASR) |
| G5 | No Standardized Threat Library (CodeHarmBench) | Medium | Red Teaming (HarmBench) |
| G6 | No Automated Adversarial Campaign Runner | Medium | Red Teaming (PyRIT) |
| G7 | No Safety Case Document Generation | Medium | BIG Safety Case |
| G8 | No Claim-to-Evidence Traceability | Low | BIG Safety Case |
| G9 | No Agent Risk Index (ARI) | High | MI9 |
| G10 | No Cognitive Event Telemetry | Medium | MI9 (ATS) |
| G11 | No Continuous Authorization Monitoring | High | MI9 (CAM) |
| G12 | Missing Containment Levels 3 & 4 | Medium | MI9 |
| G13 | No FSM-Based Conformance Engine | High | MI9 |
| G14 | No Formal Branch Sandboxing | Medium | Proof-Carrying Agents |
| G15 | No Atomic Merge Gate | High | Proof-Carrying Agents |
| G16 | No Bounded Retry with Escalation | Low | Proof-Carrying Agents |
| G17 | No Clearance Certificate Artifact | Medium | Proof-Carrying Agents |

---

## Strategic Opportunities

### Opportunity 1: Portcullis as the MI9 Implementation for Code

**Vision**: Position Portcullis as the first real-world implementation of MI9 Runtime Governance for AI coding agents.

**Rationale**: MI9 is a conceptual framework with no known production implementations. Portcullis already implements 60%+ of MI9 concepts in the code domain. Completing the remaining 40% would make Portcullis the reference implementation.

**Components to build**:
1. Agent Risk Index (ARI) - per-agent risk profiling
2. Extended ATS - cognitive event telemetry
3. CAM - continuous authorization monitoring
4. Conformance Engine - FSM-based tool call sequence enforcement
5. Level 3/4 containment - tool restriction and session termination

### Opportunity 2: CodeHarmBench - The Safety Benchmark for AI Coding

**Vision**: Create the first standardized benchmark for measuring AI coding agent safety.

**Rationale**: HarmBench exists for model safety. No equivalent exists for code safety. As AI coding agents become more autonomous, organizations will need to measure: "How safe is our AI coding workflow?"

**Components**:
1. Taxonomy of dangerous code change patterns
2. Synthetic change generator (parameterized by danger type and severity)
3. Automated campaign runner (modeled on PyRIT's orchestrator)
4. Code Safety Rate (CSR) metric computation
5. Per-category safety frontier visualization

### Opportunity 3: Proof-Carrying Commits

**Vision**: Every AI-generated commit carries a cryptographically verifiable proof that it passed all safety checks.

**Rationale**: The proof-carrying agent architecture requires that untrusted work be verified before acceptance. By attaching clearance certificates to commits, Portcullis creates an auditable chain of evidence that can be verified by CI/CD, enforced by Git hooks, and reported to compliance teams.

**Components**:
1. Clearance certificate generation (JSON + human-readable)
2. Git commit trailer or note attachment
3. Git pre-merge hook for certificate validation
4. CI/CD integration (GitHub Actions, GitLab CI)
5. Dashboard for certificate audit trail

### Opportunity 4: Safety Case as a Service

**Vision**: Auto-generate BIG-framework-compliant safety case documents from Portcullis telemetry data.

**Rationale**: As AI regulation increases (EU AI Act, NIST AI RMF), organizations will need to produce safety cases for their AI-assisted development workflows. Portcullis already collects the necessary evidence; it just needs to structure it into the BIG format.

**Components**:
1. Safety case template (BIG-structured)
2. Evidence collector (from PostHog telemetry, clearance logs, agent profiles)
3. Claim-evidence linker
4. Export formats (PDF, Markdown, JSON)
5. Periodic regeneration (weekly/monthly safety reports)

### Opportunity 5: Agent Behavioral Analytics Dashboard

**Vision**: A dashboard that visualizes agent safety metrics over time, analogous to how the safety-by-measurement framework visualizes capability/propensity/control scores.

**Rationale**: The existing `portcullis_ui` React dashboard could be extended to show:
- Agent Capability Index trends
- Agent Propensity Profiles
- Code Safety Rate (CSR) over time
- Clearance gate pass/fail rates
- Conformance violations
- Drift detection alerts

This would give engineering leaders the same kind of safety visibility that AI safety researchers demand for frontier models, but applied to their AI coding workflows.

---

## Implementation Roadmap

### Phase 1: Foundation (High Priority, High Alignment)

| Item | Gap | Effort | Impact |
|------|-----|--------|--------|
| Agent Risk Index | G9 | Medium | Enables risk-proportional governance |
| Code Safety Rate metric | G4 | Low | Provides aggregate safety measurement |
| Clearance Certificates | G17 | Low | Creates auditable proof artifacts |
| Bounded Retries | G16 | Low | Prevents infinite retry loops |

### Phase 2: Governance (High Priority, High Value)

| Item | Gap | Effort | Impact |
|------|-----|--------|--------|
| Conformance Engine (FSM) | G13 | High | Real-time tool sequence enforcement |
| Continuous Authorization | G11 | High | Detects mid-task scope creep |
| Level 3/4 Containment | G12 | Medium | Complete graduated response |
| Atomic Merge Gate | G15 | Medium | Enforces proof-before-merge |

### Phase 3: Intelligence (Medium Priority, Strategic)

| Item | Gap | Effort | Impact |
|------|-----|--------|--------|
| Agent Propensity Profiling | G2 | Medium | Behavioral pattern detection |
| Cognitive Event Telemetry | G10 | Medium | Visibility into agent reasoning |
| Agent Capability Index | G1 | Medium | Historical capability tracking |
| Branch Sandboxing | G14 | Medium | Full isolation enforcement |

### Phase 4: Market Differentiation (Strategic, Long-term)

| Item | Gap | Effort | Impact |
|------|-----|--------|--------|
| CodeHarmBench | G5 | High | Industry benchmark ownership |
| Adversarial Campaign Runner | G6 | High | Automated stress testing |
| Safety Case Generation | G7 | Medium | Regulatory compliance |
| Claim-Evidence Traceability | G8 | Low | Audit readiness |

---

## Conclusion

Portcullis AI is remarkably well-positioned relative to these AI safety frameworks. Its core architecture - post-hoc validation, historical pattern analysis, calibrated baselines, and graduated response - maps directly to concepts that the AI safety community has identified as essential for governing autonomous systems.

The key insight is that **Portcullis is already a runtime governance system for AI agents**. It just hasn't been framed that way. By explicitly adopting the vocabulary and completing the missing components from MI9, Safety-by-Measurement, and the Proof-Carrying Agent architecture, Portcullis can position itself not just as a "code intelligence tool" but as the **safety infrastructure layer** that makes autonomous AI coding agents trustworthy enough to deploy.

The frameworks reviewed here are primarily theoretical or applied only to model-level safety. Portcullis has the opportunity to be the first production system that applies these frameworks to the **code generation domain** - where the rubber meets the road for AI safety in software engineering.

---

*Analysis prepared for the Portcullis AI team*
*Based on codebase at commit 4570333*
*January 2026*
