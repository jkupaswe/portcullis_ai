# Portcullis Analysis Report

**Target:** historepo_ai/ (Python, ~7,600 nodes)
**Method:** SCIP + Tree-sitter → Deterministic Graph Analysis
**Date:** 2026-03-04

---

## Architecture Map

```
                    interface ──→ service ──→ persistence
                        │           │
                        ↓           ↓
                      schema    integration ──→ observability
                                    │
                                    ↓
                               infrastructure
```

**8 deny rules (forbidden directions):**

| #  | Denied Direction             | Severity |
|----|------------------------------|----------|
| D1 | persistence → service        | error    |
| D2 | persistence → interface      | error    |
| D3 | interface → persistence      | error    |
| D4 | schema → service             | error    |
| D5 | schema → persistence         | error    |
| D6 | integration → interface      | error    |
| D7 | observability → service      | warning  |
| D8 | integration → persistence    | warning  |

---

## Violations Found: 8 unique (11 raw), 0 false positives

| # | Source | Target | Type | Layers | Severity |
|---|--------|--------|------|--------|----------|
| 1 | get_services | JSONStore() | INSTANTIATION | interface→persistence | error |
| 2 | get_services | SCIPStore | IMPORT | interface→persistence | error |
| 3 | get_services | SCIPStore() | INSTANTIATION | interface→persistence | error |
| 4 | get_services | SentinelStore | IMPORT | interface→persistence | error |
| 5 | get_services | SentinelStore() | INSTANTIATION | interface→persistence | error |
| 6 | handle_scip_tool | store.get_available_commits() | CALL | interface→persistence | error |
| 7 | get_display_name | extract_display_name | IMPORT | schema→service | error |
| 8 | get_display_name | extract_display_name() | CALL | schema→service | error |

**#1-5: Composition root** — interface layer constructs persistence objects directly. Intentional but flagged. Fix: extract to factory.

**#6: Law of Demeter** — tool handler reaches through service internals to call persistence. Fix: add method to service layer.

**#7-8: Schema leak** — data model imports and calls business logic. Fix: move formatting logic to schema layer.

---

## Proof of Clean Architecture

**4 coupling directions provably zero across all 16 edge types:**

| Direction                | Edge Count |
|--------------------------|------------|
| persistence → service    | 0          |
| persistence → interface  | 0          |
| integration → interface  | 0          |
| schema → persistence     | 0          |

These aren't filtered to zero. There are genuinely no dependency edges in these directions. The layering is enforced in the code.

---

## Key Metrics

- **Clean rate:** 99.68% (1,567/1,572 cross-file runtime edges)
- **Graph:** 7,590 nodes, 9,526 enriched edges, 224 inheritance edges
- **Edge types:** 77% CALL, 9% ATTRIBUTE_ACCESS, 5% ARGUMENT, 3% INSTANTIATION
- **Validation:** 89 regression tests, 0% false positive rate across 30 sampled edges

---

## How It Works

- **SCIP:** compiler-grade cross-file symbol resolution (which function calls which)
- **Tree-sitter:** AST-level edge classification (CALL vs INSTANTIATION vs TYPE_REFERENCE)
- **Ontology:** deterministic layer classification + deny rule evaluation (no LLM)

Same codebase → same graph → same violations, every time. 7 of 9 pipeline components fully deterministic.

---

*Portcullis AI — Deterministic Code Governance — portcullis.dev*
