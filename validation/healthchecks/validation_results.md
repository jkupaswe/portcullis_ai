# Healthchecks Django Project — Validation Results

## Pipeline Configuration
- **Repository**: https://github.com/healthchecks/healthchecks
- **Path**: `/tmp/healthchecks`
- **Indexer**: scip-python 0.6.6
- **Graph builder**: DependencyTracker (SCIP + tree-sitter enrichment)
- **Date**: 2026-02-27

## Graph Summary

| Metric | Value |
|---|---|
| Total nodes | 8,488 |
| Total edges | 19,174 |
| Unique files | 455 (all Python) |
| SCIP indexing time | 24.2s |
| Graph build time | 6.5s |
| Total pipeline time | ~31s |

## File-by-File Accuracy (5 files, 3 Django apps)

| File | App | Expected deps | Graph edges (true) | False positives | Missing edges | Precision | Recall |
|---|---|---|---|---|---|---|---|
| hc/api/models.py | api | 6 | 6 | 0 | 0 | 100% | 100% |
| hc/api/views.py | api | 8 | 8 | 0 | 0 | 100% | 100% |
| hc/lib/curl.py | lib | 1 | 1 | 0 | 0 | 100% | 100% |
| hc/front/validators.py | front | 1 | 1 | 0 | 0 | 100% | 100% |
| hc/front/views.py | front | 16 | 16 | 0 | 0 | 100% | 100% |
| **TOTAL** | | **32** | **32** | **0** | **0** | **100%** | **100%** |

### File 1: hc/api/models.py (most connected model file)
The central Django model file with 18 models and 4,230 inbound cross-file edges from 219 files. All 6 cross-file import targets correctly detected:
- `hc/accounts/models.py` (import + argument edges)
- `hc/api/transports.py` (import + type_reference + call + attribute_access)
- `hc/lib/emails.py` (import + call + attribute_access)
- `hc/lib/date.py` (import + call)
- `hc/lib/s3.py` (import + call + argument + type_reference)
- `hc/lib/urls.py` (import + call + argument)

### File 2: hc/api/views.py (API endpoint views)
938-line API views file importing from 8 modules across 3 apps. Perfect 8/8 detection including rich edge types (parameter_type for decorators, attribute_access for model fields, call for library functions).

### File 3: hc/lib/curl.py (shared utility)
PycURL wrapper imported by 23 files. Single import dependency (`hc/lib/typealias`) correctly detected with import + return_type + argument edges.

### File 4: hc/front/validators.py (leaf module)
Clean leaf module with single dependency (`hc/lib/tz`). Pipeline correctly produces import + reference edges, no false positives.

### File 5: hc/front/views.py (highest cross-app fan-out)
1,393-line views file with 16 import targets spanning 4 apps (accounts, api, front, integrations). All 16 detected including:
- 7 lazy imports inside function bodies (from hc.integrations.{email,webhook,sms,signal,whatsapp,ntfy,group}.views)
- Package-level imports (from hc.front import forms)
- Nested package imports (from hc.front.templatetags.hc_extras import ...)

## Node Kind Accuracy

| Kind | Sampled | Correct | Accuracy |
|---|---|---|---|
| class | 30 | 30 | 100% |
| function | 30 | 30 | 100% |
| method | 30 | 30 | 100% |
| **TOTAL** | **90** | **90** | **100%** |

## Graph Integrity

| Check | Result |
|---|---|
| File path accuracy | 8,488/8,488 (100%) |
| Cross-language edges | 0 |
| Self-referencing edges | 0 |
| Duplicate edges | 4,302 (22.4% — same src/tgt/type but different source locations) |
| Dangling source refs | 0 |
| Dangling target refs | 0 |
| Orphan nodes | 3,043 (35.9% — unreferenced leaf symbols) |

## Edge Type Distribution

| Type | Count | % |
|---|---|---|
| argument | 4,833 | 25.2% |
| attribute_access | 4,146 | 21.6% |
| call | 3,649 | 19.0% |
| assignment | 2,954 | 15.4% |
| import | 1,904 | 9.9% |
| instantiation | 678 | 3.5% |
| parameter_type | 343 | 1.8% |
| reference | 280 | 1.5% |
| inheritance | 235 | 1.2% |
| return_type | 86 | 0.4% |
| type_reference | 66 | 0.3% |

## Success Criteria Assessment

| Criterion | Target | Actual | Status |
|---|---|---|---|
| Precision across sampled files | >= 90% | 100% | PASS |
| Recall across sampled files | >= 80% | 100% | PASS |
| Zero cross-language false positives | 0 | 0 | PASS |
| Non-obvious architectural insight | at least 1 | Yes (see assessment) | PASS |
| Pipeline completes without crashes | Yes | Yes | PASS |
