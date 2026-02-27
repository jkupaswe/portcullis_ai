# Healthchecks — 4-Layer Triangulation Report

## Methodology

Four independent extraction methods compared against 5 sample files spanning 5 different Django apps:

| Layer | Method | What it measures |
|---|---|---|
| **L1** | Raw scip-python | SCIP index symbols & cross-file occurrence references |
| **L2** | Vanilla tree-sitter | AST-only extraction (imports, classes, functions, calls, inheritance) |
| **L3** | Pipeline (SCIP + tree-sitter enrichment) | Full Portcullis pipeline with edge type classification |
| **L4** | LLM validation (grep + source reading) | Manual ground truth verification |

## Sample Files

| # | File | App | Lines | Complexity |
|---|---|---|---|---|
| 1 | hc/api/models.py | api | 1,490 | God object — 18 Django models, 6 cross-file imports |
| 2 | hc/front/views.py | front | 1,393 | Highest fan-out — 52 functions, 16 cross-file imports (incl. 7 lazy) |
| 3 | hc/accounts/views.py | accounts | 939 | Auth views — 28 functions, 8 cross-file imports |
| 4 | hc/lib/curl.py | lib | 240 | Utility — 5 functions, 1 cross-file import |
| 5 | hc/integrations/slack/transport.py | integrations | 118 | Integration transport — 3 classes, 6 cross-file imports |

---

## Aggregate Cross-File Import Accuracy

| Layer | TP | FP | FN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| L1 (Raw SCIP) | 37 | 10 | 0 | 78.7% | 100% | 88.1 |
| L2 (Vanilla tree-sitter) | 37 | 0 | 0 | 100% | 100% | 100.0 |
| **L3 (Pipeline SCIP+TS)** | **37** | **0** | **0** | **100%** | **100%** | **100.0** |
| L4 (LLM ground truth) | -- | 0 | 0 | 100% | 100% | 100.0 |

### L1 False Positive Analysis
All 10 L1 false positives are **self-referencing module paths** — SCIP emits occurrences where a file's own symbols reference the file's own module (e.g., `hc.api.models` refs inside `hc/api/models.py`). The pipeline (L3) correctly filters these out.

### Key Insight
Raw SCIP (L1) has perfect recall (finds everything) but lower precision (78.7%) due to self-references and package-level refs. The pipeline's import visibility filter eliminates these false positives, achieving 100% precision while maintaining 100% recall.

---

## Per-File Cross-File Import Comparison

### File 1: hc/api/models.py (api app)

| Target | L1 | L2 | L3 | L4 (truth) |
|---|---|---|---|---|
| hc/accounts/models.py | 4 refs | import | import+argument | Project |
| hc/api/transports.py | 10 refs | import | import+call+attr+type_ref | transports module |
| hc/lib/emails.py | 5 refs | import | import+call+attr | emails module |
| hc/lib/date.py | 5 refs | import | import+call | month_boundaries, seconds_in_month |
| hc/lib/s3.py | 10 refs | import | import+call+arg+type_ref | GetObjectError, get/put/remove_object |
| hc/lib/urls.py | 14 refs | import | import+call+arg | absolute_reverse |
| hc/api/models.py (self) | 37 refs | -- | -- | (filtered correctly) |
| **Result** | **6 TP, 3 FP** | **6 TP, 0 FP** | **6 TP, 0 FP** | **6 expected** |

### File 2: hc/front/views.py (front app)

| Target | L1 | L2 | L3 | L4 (truth) |
|---|---|---|---|---|
| hc/accounts/http.py | 43 refs | import | 43 edges (6 types) | AuthenticatedHttpRequest |
| hc/accounts/models.py | 38 refs | import | 38 edges (7 types) | Member, Profile, Project |
| hc/api/models.py | 212 refs | import | 212 edges (9 types!) | Channel, Check, Flip, etc. |
| hc/front/forms.py | 26 refs | import | 26 edges (4 types) | forms module |
| hc/front/templatetags/hc_extras.py | 9 refs | import | 9 edges | down_title, sortchecks, etc. |
| hc/front/validators.py | 7 refs | import | 7 edges | CronValidator, OnCalendarValidator |
| hc/lib/badges.py | 5 refs | import | 5 edges | get_badge_url |
| hc/lib/tz.py | 5 refs | import | 5 edges | all_timezones |
| hc/lib/urls.py | 4 refs | import | 4 edges | absolute_reverse |
| hc/integrations/email/views.py | 3 refs | lazy import L1318 | 3 edges | email_form |
| hc/integrations/webhook/views.py | 3 refs | lazy import L1322 | 3 edges | webhook_form |
| hc/integrations/sms/views.py | 3 refs | lazy import L1326 | 3 edges | sms_form |
| hc/integrations/signal/views.py | 3 refs | lazy import L1330 | 3 edges | signal_form |
| hc/integrations/whatsapp/views.py | 3 refs | lazy import L1334 | 3 edges | whatsapp_form |
| hc/integrations/ntfy/views.py | 3 refs | lazy import L1338 | 3 edges | ntfy_form |
| hc/integrations/group/views.py | 3 refs | lazy import L1342 | 3 edges | group_form |
| **Result** | **16 TP, 2 FP** | **16 TP, 0 FP** | **16 TP, 0 FP** | **16 expected** |

Note: All 7 lazy imports (inside function bodies at lines 1318-1342) were correctly detected by all 3 layers.

### File 3: hc/accounts/views.py (accounts app)

| Result | L1 | L2 | L3 | L4 |
|---|---|---|---|---|
| True positives | 8 | 8 | 8 | 8 expected |
| False positives | 2 | 0 | 0 | -- |
| False negatives | 0 | 0 | 0 | -- |

### File 4: hc/lib/curl.py (lib)

| Result | L1 | L2 | L3 | L4 |
|---|---|---|---|---|
| True positives | 1 | 1 | 1 | 1 expected |
| False positives | 1 | 0 | 0 | -- |
| False negatives | 0 | 0 | 0 | -- |

### File 5: hc/integrations/slack/transport.py (integrations app)

| Result | L1 | L2 | L3 | L4 |
|---|---|---|---|---|
| True positives | 6 | 6 | 6 | 6 expected |
| False positives | 2 | 0 | 0 | -- |
| False negatives | 0 | 0 | 0 | -- |

---

## Symbol / Node Count Comparison

| File | L1 (SCIP) | L2 (tree-sitter) | L3 (Pipeline) | Notes |
|---|---|---|---|---|
| hc/api/models.py | 692 | 124 | 439 | L1 counts locals; L2 counts only defs; L3 includes params |
| hc/front/views.py | 407 | 54 | 161 | L2 sees only top-level functions |
| hc/accounts/views.py | 237 | 28 | 70 | Same pattern |
| hc/lib/curl.py | 95 | 11 | 52 | L3 adds parameter nodes |
| hc/integrations/slack/transport.py | 34 | 9 | 27 | L3 adds parameter nodes |

**Why the counts differ:**
- **L1 (SCIP)** counts everything: definitions, locals, parameters, properties — including `local N` bare symbols
- **L2 (tree-sitter)** counts only named definitions (classes, functions, methods) — the minimal architectural view
- **L3 (Pipeline)** includes classes, functions, methods, properties, variables, AND parameters — a middle ground suitable for dependency analysis

---

## Inheritance Detection Comparison

| File | L2 (tree-sitter) | L3 (Pipeline) | L4 (Ground truth) | Notes |
|---|---|---|---|---|
| hc/api/models.py | 22 | 0 | 19 | L3 misses external base classes (models.Model, BaseModel, Exception, TypedDict) |
| hc/front/views.py | 2 | 0 | 2 | Same — TypedDict is external |
| hc/accounts/views.py | 0 | 0 | 0 | No inheritance (correct) |
| hc/lib/curl.py | 1 | 0 | 1 | Exception is external |
| hc/integrations/slack/transport.py | 2 | **3** | 3 | L3 captures all — base classes are first-party! |

**Root cause of L3 inheritance gap:**
Inheritance edges in L3 require BOTH the child class AND the parent class to exist as nodes in the graph. External base classes (Django's `models.Model`, Pydantic's `BaseModel`, Python's `Exception`, `TypedDict`) are third-party — they have no nodes in the first-party graph. Therefore:

- **First-party → first-party inheritance: DETECTED** (e.g., Slack → Slackalike → HttpTransport)
- **First-party → third-party inheritance: NOT DETECTED** (e.g., Check → models.Model)

Tree-sitter (L2) has an advantage here: it can read the AST's superclass node even without resolving the base class to a file. This is a known limitation of the SCIP-based approach.

**Total inheritance in graph:** 235 edges (all first-party → first-party, mostly test classes → BaseTestCase)

---

## Edge Type Richness (L3 Exclusive Feature)

The pipeline's tree-sitter enrichment classifies each SCIP reference into a specific edge type. This is the key differentiator over raw SCIP (L1) which only knows "definition" vs "reference".

### hc/front/views.py → hc/api/models.py (212 edges, 9 types!)

| Edge Type | Count | Example |
|---|---|---|
| assignment | 76 | `check = get_object_or_404(Check, ...)` |
| attribute_access | 61 | `check.status`, `channel.kind` |
| call | 28 | `Check.objects.filter(...)`, `prepare_durations(...)` |
| argument | 18 | `channel=channel` in function calls |
| import | 9 | `from hc.api.models import Channel, Check, ...` |
| return_type | 6 | Functions returning Check/Channel types |
| parameter_type | 5 | `check: Check` type annotations |
| type_reference | 5 | `isinstance(x, Check)` |
| instantiation | 4 | `Flip(...)`, `Notification(...)` |

This level of granularity is impossible with raw SCIP or tree-sitter alone.

---

## Cross-App Edge Validation

20 randomly sampled cross-app edges were manually verified against source code:
- **20/20 TRUE POSITIVES (100%)**
- Edge types verified: import, call, attribute_access, assignment, instantiation, inheritance, parameter_type, return_type, argument

---

## Package Structure Detection

| Check | Result |
|---|---|
| Django apps detected | 7/7 (accounts, api, front, integrations, lib, logs, payments) |
| Integration sub-packages detected | 31/30 (all + apprise) |
| Root-level files detected | 4 (settings.py, test.py, urls.py, wsgi.py) |
| Missing apps | 0 |

---

## Summary: What Each Layer Provides

| Capability | L1 (SCIP) | L2 (tree-sitter) | L3 (Pipeline) | L4 (LLM) |
|---|---|---|---|---|
| Cross-file import detection | 100% recall, 78.7% precision | 100% / 100% | **100% / 100%** | Ground truth |
| Edge type classification | No (def/ref only) | No (import/call only) | **Yes (11 types)** | Manual |
| Inheritance (first-party) | No | Partial (AST only) | **Yes** | Manual |
| Inheritance (third-party) | No | **Yes** (AST reads superclass) | No | Manual |
| Lazy/conditional imports | Yes | Yes | **Yes** | Manual |
| Parameter nodes | Yes (as locals) | No | **Yes** | N/A |
| Symbol resolution | **Yes** (qualified IDs) | No | **Yes** | Manual |
| Execution speed | 24s (indexing) | <1s | 31s (total) | Minutes |

### Key Takeaway
The pipeline (L3) combines the best of both layers: SCIP's cross-file symbol resolution with tree-sitter's edge type classification. It achieves **100% precision and 100% recall** on cross-file imports while providing rich edge type information that neither layer can produce alone. The one gap is third-party inheritance, which tree-sitter detects but the pipeline does not — a known and addressable limitation.
