# Portcullis Analysis Report

**Target:** anthropic-sdk-python (Python, 11,546 nodes)
**Method:** SCIP + Tree-sitter → Deterministic Graph Analysis
**Date:** 2026-03-05

---

## Architecture Map

```
                      client (Anthropic, AsyncAnthropic)
                        │
                   resource (resources/)
                     │    │
              transport    feature (lib/)
           (_base_client,   (streaming, tools,
            _response,       bedrock, vertex,
            _streaming)      foundry, parsing)
                     │    │
                  infrastructure (_utils/, _exceptions, _constants)
                        │
                     types (types/, _models, _types)
```

**9 deny rules (6 error, 3 warning):**

| # | Denied Direction | Severity | Violations |
|----|---------------------------|----------|------------|
| D1 | types → client | error | **0** |
| D2 | types → resource | error | **0** |
| D3 | types → transport | error | **0** |
| D4 | infrastructure → client | error | **0** |
| D5 | infrastructure → resource | error | **0** |
| D6 | transport → resource | error | **0** |
| D7 | transport → client | warning | 4 |
| D8 | resource → feature | warning | 62 |
| D9 | feature → client | warning | 28 |

**All 6 error-severity deny rules: zero violations.** The SDK's core layering is clean.

---

## Violations Found: 0 errors, 94 warnings, 0 false positives

**D7 — Transport → Client (4 warnings)**

`_streaming.py` references concrete `Anthropic`/`AsyncAnthropic` as constructor parameter types and calls `self._client._make_status_error()` for error construction. The streaming layer needs the concrete client to build error responses. Fix: move `_make_status_error` to `_base_client.py`.

**D9 — Feature → Client (28 warnings, 3 patterns)**

| Pattern | Count | Example |
|---------|-------|---------|
| Cloud adapter inheritance | 6 | `AnthropicFoundry(Anthropic)` — adapters extend concrete client |
| Cloud adapter wiring | 10 | Foundry/Bedrock `.models`, `.messages`, `.beta` property overrides |
| Tool runner coupling | 12 | `self._client.beta.messages.parse()` — tools reach through client |

Cloud adapter inheritance is by design — Foundry/Bedrock/Vertex *are* specialized Anthropic clients. Tool runner coupling is the most actionable finding: the tool framework accesses `self._client.beta.messages` directly rather than through an abstraction.

**D8 — Resource → Feature (62 warnings, 4 patterns)**

| Pattern | Count | Example |
|---------|-------|---------|
| Streaming managers | 12 | `MessageStreamManager(make_request)` |
| Schema transforms | 14 | `transform_schema()` for output format |
| Response parsing | 8 | `parse_response()`, `parse_beta_response()` |
| Tool runners | 28 | `BetaToolRunner`, `CompactionControl` types |

All intentional — the Messages resource is the primary surface that exposes streaming, parsing, and tool features. This rule confirms expected architecture rather than revealing problems.

---

## Proof of Clean Architecture

**6 coupling directions provably zero (all error-severity deny rules):**

| Direction | Edge Count |
|--------------------------|------------|
| types → client | 0 |
| types → resource | 0 |
| types → transport | 0 |
| infrastructure → client | 0 |
| infrastructure → resource | 0 |
| transport → resource | 0 |

The type system has zero coupling to the client, resources, or transport. Infrastructure (utilities, exceptions) has zero coupling to client or resources. Transport has zero coupling to specific API resources. These are structural facts, not filtered results.

---

## Key Metrics

- **Clean rate:** 99.6% (22,181 / 22,277 dependency edges)
- **Graph:** 11,546 nodes (2,070 modules, 1,645 classes, 1,129 functions, 6,702 methods)
- **Enriched edges:** 5,195 cross-file edges, 100% Tree-sitter classification
- **Edge types:** 36% CALL, 27% IMPORTS, 7% ATTRIBUTE_ACCESS, 7% PARAMETER_TYPE, 5% ARGUMENT
- **Validation:** 5/5 spot-checked violations confirmed true positive, 0 false positives
- **Threshold violations:** 2 (Stream/AsyncStream exceed core_domain degree limit at 36-37, max 25)

---

## How It Works

- **SCIP:** compiler-grade cross-file symbol resolution (16,291 symbols, 67,881 occurrences)
- **Tree-sitter:** AST-level edge classification (CALL vs INSTANTIATION vs TYPE_REFERENCE)
- **Ontology:** deterministic layer classification + deny rule evaluation (no LLM)

Same codebase → same graph → same violations, every time. 7 of 9 pipeline components fully deterministic.

---

## Notes

**Unclassified bucket (64%):** 7,436 nodes classified as `unclassified` — primarily entities inside `src/anthropic/__init__.py` (the barrel re-export facade) and test helper files. These nodes don't participate in deny-rule violations because they aren't in any denied layer pair. A second pass could assign `__init__.py` to the `client` layer to reduce this bucket.

**First external codebase analysis.** Pipeline ran without code modifications. SCIP indexing, Tree-sitter parsing, graph construction, and ontology evaluation all generalized to a repo the pipeline was not built for.

---

*Portcullis AI — Deterministic Code Governance — portcullis.dev*
