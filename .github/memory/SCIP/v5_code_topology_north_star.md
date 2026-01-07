# V5 North Star: The Prettier of Architecture

## Vision Statement

> **Portcullis becomes the industry standard for code topology intelligence - the reward function that teaches AI agents structural correctness.**

Just as Prettier ended debates about code formatting, Portcullis will end debates about code structure. Not by imposing arbitrary rules, but by learning what "good" means for each repository and enforcing it programmatically.

---

## The Strategic Thesis

### The Problem Today

Every AI coding tool optimizes for:
- Does it compile? ✓
- Do tests pass? ✓
- Does the user accept? ✓

**None ask**: "Did this make the dependency graph worse?"

Agents write *syntax* (code that runs). They don't understand *structure* (code that lasts).

### The Opportunity

If you can **mathematically define good structure**, you become:
1. The missing feedback signal for AI agents
2. The arbiter of architectural quality
3. The industry standard for structural correctness

This is **RLAF** (Reinforcement Learning from Automated Feedback) - not human feedback, but automated structural validation.

---

## The Version Roadmap

```
┌─────────────────────────────────────────────────────────────────┐
│                         PORTCULLIS ROADMAP                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  V1 (NOW - OfferLetR Pilot)                                     │
│  ├── Architectural Vitals (read-only health scorecard)          │
│  ├── Calibrated Baseline (learn from repo history)              │
│  ├── Cycle detection with size-based severity                   │
│  ├── Bedrock file tracking                                      │
│  └── check_diff() → violations list                             │
│                                                                  │
│  V1.5 (Post-Pilot)                                              │
│  ├── Actionable feedback generation                             │
│  ├── MCP tools: get_vitals, check_impact                        │
│  ├── Temporal signals (hotspots, dead code)                     │
│  └── Agent retry loop support                                   │
│                                                                  │
│  V2 (With Traction)                                             │
│  ├── Agent context injection (system prompt)                    │
│  ├── Full retry loop integration                                │
│  ├── Dashboard visualization                                    │
│  └── CI/CD gate integration                                     │
│                                                                  │
│  V3 (Enterprise)                                                │
│  ├── Custom Golden Zone configuration                           │
│  ├── Framework-specific baselines (Django, FastAPI, etc.)       │
│  ├── Multi-language support (TypeScript, Go, Rust)              │
│  └── Team-level metrics and alerts                              │
│                                                                  │
│  V4 (Platform)                                                  │
│  ├── Cross-repository analysis                                  │
│  ├── Organization-wide standards                                │
│  ├── Historical trend dashboards                                │
│  └── PR review integration                                      │
│                                                                  │
│  V5 (Industry Standard)                                         │
│  ├── "The Prettier of Architecture"                             │
│  ├── Standardized topology DSL                                  │
│  ├── Industry benchmarking                                      │
│  └── Agent training integration                                 │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## V5 Capabilities (North Star)

### 1. The Standard Body

**Vision**: A widely-adopted specification for code topology, like ESLint for linting or OpenAPI for APIs.

```yaml
# .topology.yaml - The industry standard configuration
version: "1.0"
baseline: "calibrated"  # Learn from repo history

golden_zone:
  coupling:
    min: 0.1   # Not too decoupled (nano-services)
    max: 0.4   # Not too coupled (monolith)
  depth:
    max: 6    # No deeper than 6 levels
  cohesion:
    min: 0.7  # High cohesion within modules

rules:
  cycles:
    allow: false
    max_size_before_block: 2  # Agent can fix ≤2
  bedrock:
    files:
      - "core/types.py"
      - "models/*.py"
    allow_imports: false

framework_preset: "django"  # Django-specific defaults
```

### 2. Universal Agent Integration

**Vision**: Every AI coding agent uses Portcullis as its structural feedback signal.

```python
# Agent Integration Protocol (V5)
class PortcullisAgentProtocol:
    """Standard interface for AI agent integration."""

    async def get_pre_task_context(self) -> str:
        """Inject architectural constraints before task execution."""
        return self.vitals.to_agent_context()

    async def validate_diff(self, diff: str) -> ValidationResult:
        """Post-hoc validation with actionable feedback."""
        return await self.check_architectural_impact(diff)

    async def on_violation(
        self,
        violations: List[Violation]
    ) -> AgentAction:
        """Determine agent response to violations."""
        fixable = [v for v in violations if v.auto_retry]

        if len(fixable) == len(violations):
            return AgentAction.RETRY_WITH_FEEDBACK
        else:
            return AgentAction.BLOCK_WITH_EXPLANATION
```

### 3. Industry Benchmarking

**Vision**: Compare your repository's topology health against industry standards.

```
┌─────────────────────────────────────────────────────────────────┐
│                    INDUSTRY BENCHMARKS                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  Your Repository: "my-django-app"                               │
│                                                                  │
│  METRIC           VALUE    INDUSTRY AVG    PERCENTILE           │
│  ─────────────────────────────────────────────────────          │
│  Cycle Count      0        2.3             95th                  │
│  Max Depth        4        5.1             70th                  │
│  Avg Blast Radius 3.2      4.8             80th                  │
│  Bedrock Purity   100%     78%             98th                  │
│                                                                  │
│  OVERALL TOPOLOGY SCORE: A (Top 15% of Django projects)         │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 4. Training Data for Structure-Aware Models

**Vision**: Portcullis becomes a source of training data for structure-aware AI models.

```python
# Training Data Export (V5)
class StructureTrainingData:
    """Export structural decisions for model training."""

    def export_examples(self) -> List[TrainingExample]:
        """Generate training examples from repository history."""
        examples = []

        for commit in self.history:
            before = self.vitals_at(commit.parent)
            after = self.vitals_at(commit)

            examples.append(TrainingExample(
                diff=commit.diff,
                structural_improvement=after.score > before.score,
                violations_introduced=after.violations - before.violations,
                agent_should_have=self._determine_ideal_action(commit)
            ))

        return examples
```

---

## The Golden Zone Standard

### Opposing Metrics Framework

The key insight: **Single metrics get gamed. Opposing metrics define healthy tension.**

| Dimension | Low Pathology | High Pathology | Golden Zone |
|-----------|---------------|----------------|-------------|
| **Coupling** | Nano-services (1000 files, no shared code) | Monolith (everything imports everything) | Balanced modules with clear interfaces |
| **Depth** | Flat spaghetti (all files at root) | Fragile chains (A→B→C→D→E→F) | Layered architecture (3-5 levels) |
| **Cohesion** | Scattered logic across files | God objects (one file does everything) | Single responsibility per module |
| **Fan-out** | Isolated components | Central bottlenecks | Distributed but connected |

### Repository-Specific Calibration

```python
# Not arbitrary rules, but calibrated from history
baseline = RepositoryBaseline.from_shallow_history(index)

# Thresholds are statistical, not dogmatic
threshold = baseline.avg_blast_radius + baseline.std_dev
```

---

## Agent Integration Architecture (V5)

### The Full Loop

```
┌─────────────────────────────────────────────────────────────────┐
│                        AGENT TASK FLOW                           │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  1. TASK START                                                   │
│     │                                                            │
│     ▼                                                            │
│  2. INJECT CONTEXT ◄─── Portcullis.get_pre_task_context()       │
│     │                   "Repo is cycle-free. Bedrock files:..."  │
│     ▼                                                            │
│  3. AGENT EXECUTES                                               │
│     │                                                            │
│     ▼                                                            │
│  4. VALIDATE DIFF ◄─── Portcullis.validate_diff(changes)        │
│     │                                                            │
│     ├── APPROVED ───► 6. COMMIT                                  │
│     │                                                            │
│     └── VIOLATIONS                                               │
│         │                                                        │
│         ├── FIXABLE ──► 5. AGENT RETRY (with feedback)          │
│         │               │                                        │
│         │               └──► Loop back to step 4                 │
│         │                                                        │
│         └── BLOCKING ─► HUMAN INTERVENTION                       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Feedback Quality Levels

| V1 | V2 | V3+ |
|----|----|----|
| "Cycle detected" | "Cycle: A↔B. Extract shared interface." | "Extract `UserInterface` to `shared/interfaces.py`. Both `auth.py` and `user.py` should import from there. Here's a suggested implementation..." |

The progression: **Detection → Guidance → Implementation Suggestion**

---

## Enterprise Features (V3-V4)

### Custom Golden Zones

```yaml
# Enterprise: Custom topology rules per repository
golden_zone:
  preset: "microservices"
  overrides:
    coupling:
      max: 0.2  # Stricter for microservices
    service_boundaries:
      enforce: true
      allowed_cross_service_imports:
        - "shared/types"
        - "shared/utils"
```

### Framework-Specific Defaults

```python
FRAMEWORK_PRESETS = {
    "django": {
        "bedrock_patterns": ["*/models.py", "*/types.py"],
        "expected_layers": ["models", "views", "services", "utils"],
        "allowed_depth": 5
    },
    "fastapi": {
        "bedrock_patterns": ["*/schemas.py", "*/models.py"],
        "expected_layers": ["models", "schemas", "routes", "services"],
        "allowed_depth": 4
    },
    "cli": {
        "bedrock_patterns": ["*/types.py", "*/config.py"],
        "expected_layers": ["commands", "services", "utils"],
        "allowed_depth": 3
    }
}
```

### Organization Standards

```yaml
# Organization-wide .topology.yaml
organization: "acme-corp"
version: "1.0"

standards:
  all_repos:
    cycles: never
    max_depth: 6

  by_type:
    library:
      coupling_max: 0.3
      bedrock_strict: true
    service:
      coupling_max: 0.4
      service_boundaries: enforced
    monorepo:
      package_isolation: strict
```

---

## Validation Questions (From Pilot to V5)

### V1 Validation

Ask pilot customers:

> "We just blocked a change because it made `core/types.py` import from `api/views.py`. Was that the right call? Would you have wanted to know about this before it merged?"

The answer tells you if **enforcement** is valued, not just visibility.

### V2 Validation

> "The agent created a cycle, we gave it feedback, it fixed the cycle on retry. Did this save you time?"

The answer tells you if the **retry loop** works.

### V3 Validation

> "You configured your Golden Zone with stricter coupling limits than the defaults. Has this prevented architectural drift?"

The answer tells you if **customization** matters.

### V5 Validation

> "Your competitor uses Portcullis. Do you feel pressure to adopt it for hiring/partnership reasons?"

The answer tells you if you've become **the standard**.

---

## Technical Moats

### 1. Calibrated Baselines

Competitors who impose arbitrary rules face adoption friction. "Your rules don't apply to my codebase."

Portcullis learns from each repo's history. That's defensible.

### 2. Temporal Intelligence

Static analysis is commoditized. Temporal signals (velocity, trend, oscillation) are not.

"This API is stabilizing" vs "This API is churning" requires historical analysis.

### 3. Agent Feedback Protocol

First to define a standard protocol for AI agent structural feedback owns the integration surface.

### 4. Training Data Flywheel

Every repo using Portcullis generates training data for better structural understanding.

More repos → Better models → Better feedback → More repos.

---

## Success Metrics by Version

| Version | Metric | Target |
|---------|--------|--------|
| V1 | Pilot satisfaction | > 70% would recommend |
| V1.5 | Agent retry success | > 50% for size-2 cycles |
| V2 | CI integration adoption | 20+ repos |
| V3 | Enterprise customers | 3+ paying orgs |
| V4 | Industry benchmarking users | 100+ repos |
| V5 | Agent platform integrations | 2+ major AI tools |

---

## The Endgame

### Year 1: Prove the Gatekeeper

- Block architectural regressions
- Generate actionable feedback
- Integrate with one AI agent platform

### Year 3: Become the Standard

- Published topology specification
- Multiple language support
- Framework-specific presets adopted by communities

### Year 5: "The Prettier of Architecture"

- "What's your Portcullis score?" becomes a hiring question
- AI agents trained on Portcullis-validated code
- Industry conferences have "topology" tracks

---

## The Hard Parts (Honest Assessment)

### Agent Integration Loop is Underspecified

**The Hard Questions:**
- How does the agent know *how* to invert the dependency?
- What if the "fix" creates a different violation?
- How many retries before giving up?
- Who pays for the extra inference calls?

**Reality**: "Move the import" is easy. "Extract a shared interface" requires understanding the code.

**Approach**: Start with detection and simple guidance. Let agents learn from examples. Don't over-engineer remediation in V1.

### Context Injection is Already Saturated

System prompts are crowded. Adding architectural constraints competes with style guides, framework conventions, user instructions.

**Reality**: Agents reliably ignore ~30% of system prompt instructions.

**Approach**: Post-hoc validation (Gatekeeper) is more reliable than pre-hoc instruction.

### "The Standard Body" is a 5-Year Vision, Not V2

Becoming "The Prettier of Architecture" requires:
- Industry adoption (years)
- Language-specific calibration
- Framework-specific norms
- Community buy-in

**Reality**: V2 should be "better blocking." V5 is "industry standard."

---

## Appendix: The Topology DSL (V5 Vision)

```
# Portcullis Topology DSL (future)

@bedrock
module core.types {
    exports: [User, Order, Payment]
    imports: none  # enforced
}

@layer(1)
module core.models {
    depends_on: [core.types]
}

@layer(2)
module services.* {
    depends_on: [core.models]
    coupling_max: 0.3
}

@layer(3)
module api.* {
    depends_on: [services.*]
    external_boundary: true
}

# Rules
rule no_cycles {
    check: graph.cycles.count == 0
    message: "Dependency cycle detected"
}

rule bedrock_purity {
    check: bedrock.modules.all { it.imports.count == 0 }
    message: "Bedrock module must not import"
}
```

---

This is the north star. V1 proves the Gatekeeper works. V5 makes it the industry standard.

The vision is right. The sequencing matters. Ship V1, learn, iterate.
