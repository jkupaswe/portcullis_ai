# Portcullis Analysis Report — Anthropic Python SDK

**Target:** anthropic-sdk-python (Python, 3,956 nodes, 11,924 edges)
**Method:** SCIP + Tree-sitter → Deterministic Graph Analysis
**Date:** 2026-03-05

---

## Architecture Map

```
                      client (Anthropic, AsyncAnthropic, __init__.py)
                        │
                   resource (resources/)
                        │
              ┌─────────┴─────────┐
          transport            feature (lib/)
       (_base_client,        (streaming, tools,
        _response,            bedrock, vertex,
        _streaming)           foundry, parsing)
              └─────────┬─────────┘
               infrastructure (_utils/, _exceptions, _constants)
                        │
                     types (types/, _models, _types)
```

**7 deny rules (6 error, 1 warning) + 1 warning added in second pass:**

| # | Denied Direction | Severity | Violations |
|----|---------------------------|----------|------------|
| D1 | types → client | error | **0** |
| D2 | types → resource | error | **0** |
| D3 | types → transport | error | **0** |
| D4 | infrastructure → client | error | **0** |
| D5 | infrastructure → resource | error | **0** |
| D6 | transport → resource | error | **0** |
| D7 | transport → client | warning | 4 |
| D9 | feature → client | warning | 28 |

**All 6 error-severity deny rules: zero violations.** The SDK's core layering is clean.

D8 (resource → feature) was removed after first-pass validation confirmed all 62 warnings were intentional coupling — the Messages resource is designed to expose streaming, parsing, and tool features from `lib/`.

---

## Violations Found: 0 errors, 32 warnings, 2 thresholds

**D7 — Transport → Client (4 warnings)**

`_streaming.py` references concrete `Anthropic`/`AsyncAnthropic` as constructor parameter types and calls `self._client._make_status_error()` for error construction. The streaming layer needs the concrete client to build error responses.

*Fix:* move `_make_status_error` to `_base_client.py` (transport layer) so the streaming code depends only on the base abstraction.

**D9 — Feature → Client (28 warnings, 3 patterns)**

| Pattern | Count | Example |
|---------|-------|---------|
| Cloud adapter inheritance | 4 | `AnthropicFoundry(Anthropic)` — inherits + implements concrete client |
| Cloud adapter wiring | 14 | Foundry/Bedrock `.models`, `.messages`, `.beta`, `.copy` overrides |
| Tool runner coupling | 10 | `self._client.beta.messages.parse()` — tools chain through client |

Cloud adapter inheritance is by design — Foundry/Bedrock/Vertex *are* specialized Anthropic clients. Tool runner coupling is the most actionable finding: `_beta_runner.py` accesses `self._client.beta.messages` directly rather than through an abstraction, creating a deep dependency chain.

**Threshold — Stream/AsyncStream (2 warnings)**

Both `Stream` (degree 36) and `AsyncStream` (degree 37) exceed the core_domain max_degree limit of 25. These classes are the primary streaming abstraction, touching types, transport, infrastructure, and client layers. Their high coupling reflects their central role in the SDK.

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

## Layer Distribution

| Layer | Nodes | % |
|-------|-------|---|
| types | 903 | 22.8% |
| test | 903 | 22.8% |
| external | 775 | 19.6% |
| feature | 405 | 10.2% |
| resource | 318 | 8.0% |
| transport | 256 | 6.5% |
| infrastructure | 223 | 5.6% |
| unclassified | 69 | 1.7% |
| client | 58 | 1.5% |

**Unclassified: 1.7%** (69 nodes) — down from 64% in first pass after fixing `__init__.py` classification and clearing stale Memgraph data.

---

## Key Metrics

| Metric | Value |
|--------|-------|
| Clean rate | **99.6%** (9,315 / 9,349 dependency edges) |
| Graph | 3,956 nodes (1,381 modules, 1,361 methods, 752 classes, 462 functions) |
| Enriched edges | 5,195 cross-file edges, 100% Tree-sitter classification |
| SCIP symbols | 16,291 symbols, 67,881 occurrences |
| Deny violations | 0 errors, 32 warnings |
| Threshold violations | 2 (Stream/AsyncStream) |
| Spot-check | 5/5 violations confirmed true positive, 0 false positives |

---

## Edge Type Breakdown

| Type | Count | % |
|------|-------|---|
| IMPORTS | 3,222 | 34.5% |
| CALL | 1,650 | 17.6% |
| PARAMETER_TYPE | 1,260 | 13.5% |
| ARGUMENT | 572 | 6.1% |
| INHERITS | 541 | 5.8% |
| TYPE_REFERENCE | 511 | 5.5% |
| RETURN_TYPE | 397 | 4.2% |
| IMPLEMENTS | 391 | 4.2% |
| INHERITANCE | 342 | 3.7% |
| INSTANTIATION | 315 | 3.4% |
| ATTRIBUTE_ACCESS | 100 | 1.1% |
| Other | 48 | 0.5% |

---

## How It Works

- **SCIP:** compiler-grade cross-file symbol resolution (16,291 symbols, 67,881 occurrences)
- **Tree-sitter:** AST-level edge classification (CALL vs INSTANTIATION vs TYPE_REFERENCE)
- **Ontology:** deterministic layer classification + deny rule evaluation (no LLM)

Same codebase → same graph → same violations, every time. 7 of 9 pipeline components fully deterministic.

**First external codebase analysis.** Pipeline ran on anthropic-sdk-python without any code modifications. SCIP indexing, Tree-sitter parsing, graph construction, and ontology evaluation all generalized to a repo the pipeline was not built for.

---

*Portcullis AI — Deterministic Code Governance — portcullis.dev*
