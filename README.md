# Portcullis

**Governance, codebase knowledge graphs, and deterministic architectural guardrails for AI-Assisted Development**

[![VS Code](https://img.shields.io/badge/VS%20Code-Marketplace-007ACC.svg)](https://marketplace.visualstudio.com/items?itemName=portcullis.portcullis-vscode)
[![Open VSX](https://img.shields.io/badge/Open%20VSX-Registry-purple.svg)](https://open-vsx.org/extension/portcullis/portcullis-vscode)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## The Challenge

AI coding assistants are powerful, but they work from a narrow snapshot of your code. They don't know what your team knows:

- Which files are stable vs. frequently changing
- What downstream code depends on a given function
- Why certain patterns and boundaries exist in your architecture
- Which changes have caused production issues before

**The result:** AI-generated code that looks correct locally but breaks architectural boundaries or conflicts with patterns your team learned the hard way.

---

## What Portcullis Provides

Portcullis combines an **MCP server & IDE extension** for real-time agent context with a **graph-based architectural governance engine** for deterministic rule enforcement:

### 1. Real-Time Agent Context (MCP Server & IDE Extension)
- **Risk Assessment:** Evaluates proposed changes and flags historical and cross-file concerns before code is written.
- **Impact Visibility:** Shows downstream dependencies and blast radius across files via Tree-sitter and SCIP.
- **Contextual Guidance:** Surfaces commit history and architectural rationale directly to coding agents in VS Code, Cursor, Copilot, and Codex CLI ([`historepo_ai/`](historepo_ai/README.md), [`historepo-vscode/`](historepo-vscode/README.md), [`portcullis-codex/`](portcullis-codex/)).

### 2. Deterministic Architectural Governance Engine (`portcullis-engine`)
- **Codebase Knowledge Graph:** Parses Python & TypeScript/JS with **Tree-sitter + SCIP**, ingests typed edges into an ephemeral **Memgraph** container, and runs centrality, PageRank, community, cycle, and architectural-drift analysis ([`graphical-approach/engine/`](graphical-approach/engine/README.md)).
- **Ontology Rule Enforcement & CI Mode:** Evaluates YAML-driven architectural rules (layer boundaries, deny rules, coupling thresholds, role constraints) with non-interactive CI support (`--auto-approve`).
- **Claude-Powered Synthesis:** Optionally uses the **Anthropic API** (`ANTHROPIC_API_KEY`) to propose starter ontologies and synthesize human-readable governance reports, plus JSON payloads for [`portcullis_ui/`](portcullis_ui/).

---

## Getting Started

### IDE Extension (VS Code & Cursor)
1. Open the Extensions panel (`Ctrl/Cmd + Shift + X`)
2. Search for **"Portcullis"** (or install directly from [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=portcullis.portcullis-vscode) / [Open VSX](https://open-vsx.org/extension/portcullis/portcullis-vscode))
3. Click **Install** — initial indexing runs automatically when you open a project

### Architectural Governance CLI (`portcullis-engine`)
```bash
cd graphical-approach/engine
pip install -e ".[llm]"

# Analyze a local repo and generate graph + ontology governance reports
portcullis-engine --local /path/to/repo

# CI mode (non-interactive ontology approval & rule evaluation)
portcullis-engine --local /path/to/repo --auto-approve
```

---

## When It Helps Most

| Scenario | How Portcullis Helps |
|----------|----------------------|
| **Onboarding** | Get up to speed on unfamiliar code without asking teammates |
| **Refactoring** | Understand cross-file blast radius before making structural changes |
| **Fast-moving projects** | Enforce architectural boundaries deterministically as code scales |
| **Code review & CI** | Catch layer violations, cycles, and risky AI-generated diffs automatically |

---

## Documentation

- **Analysis & Ontology Engine:** [`graphical-approach/engine/README.md`](graphical-approach/engine/README.md)
- **System Architecture:** [`ARCHITECTURE.md`](ARCHITECTURE.md)
- **Technical Whitepaper:** [`TECHNICAL_WHITEPAPER.md`](TECHNICAL_WHITEPAPER.md)

## Support

Questions? Reach out at **help@portcullisai.com**

## License

MIT License — see [`LICENSE`](LICENSE).
