# Pipeline Performance Notes — Healthchecks Validation

## SCIP Indexing

### Success
- scip-python 0.6.6 indexed all 648 files (457 non-migration) in **24.2 seconds**
- No files skipped, no errors during indexing
- Produced 17,640 symbols and 68,370 occurrences
- Output: 6.9 MB binary SCIP index

### Warnings
- "No configuration file found" / "No pyproject.toml file found" — scip-python operates without project config; this didn't affect results
- "Could not find package information" — external dependencies (Django, pycurl, cronsim, etc.) not resolved to source; this is expected and correct behavior since we only index first-party code

### No files skipped
All 648 project files were indexed. Migrations were excluded in post-processing (191 migration files filtered out), not during indexing.

## Graph Building

### Performance
- Graph built in **6.5 seconds** from the SCIP JSON index
- Total pipeline time (SCIP + parse + graph build): **~31 seconds** for 457 files / 38K LoC
- No OOM issues, no crashes
- Memory usage appeared nominal (no swap, process completed cleanly)

### Django Metaclass Patterns
scip-python correctly indexed:
- **Django Model classes** — all 24 models with their fields recognized as class properties
- **ModelAdmin classes** — admin.py classes with their model references
- **Form classes** — Django forms with field definitions
- **Management commands** — BaseCommand subclasses with handle() methods
- **URL patterns** — path() and include() calls in urls.py
- **Custom validators** — classes with __call__ methods

### Things That Worked Well
1. **Lazy imports detected**: `from hc.integrations.xxx.views import yyy` inside function bodies were correctly captured as edges
2. **Package-level imports**: `from hc.front import forms` correctly resolved to `hc/front/forms.py`
3. **Deep nested imports**: `from hc.front.templatetags.hc_extras import ...` correctly resolved
4. **Inheritance chain**: 235 inheritance edges detected, including cross-file and cross-app inheritance
5. **URL routing wiring**: All urls.py → views.py references detected via import + call edges
6. **Rich edge types**: 11 edge types produced (argument, attribute_access, call, assignment, import, instantiation, parameter_type, reference, inheritance, return_type, type_reference)

## Known Limitations (Django-Specific)

| Pattern | Detected? | Notes |
|---|---|---|
| Python import statements | Yes | All standard import forms detected |
| Class inheritance | Yes | 235 edges including cross-file |
| ForeignKey model references | Partial | Detected as import + argument edges to the model class; does not distinguish ForeignKey from regular class usage |
| ManyToManyField references | Partial | Same as ForeignKey — detected as import edges |
| Django signals (@receiver, .connect()) | N/A | Healthchecks project doesn't use signals |
| settings.py string references | No | INSTALLED_APPS, MIDDLEWARE, context_processors referenced as strings — invisible to static analysis |
| Template tag loading | No | `{% load hc_extras %}` in HTML templates — string-based, not Python imports |
| reverse() URL lookups | No | `reverse('hc-api-check')` creates runtime coupling via URL name strings |
| Dynamic transport loading | No | `import_module("hc.integrations.xxx.transport")` in api/models.py — string-based dynamic import |
| Abstract model inheritance | Yes | Detected as standard class inheritance |
| Mixin patterns | Yes | Detected as inheritance edges |

### Summary of Detection Boundary
The pipeline correctly detects **all static Python dependencies** — imports, class inheritance, function calls, type annotations, and attribute access. It does **not** detect Django's string-based configuration patterns (settings.py references, template loading, URL name lookups, dynamic import_module calls). This is an expected limitation of static analysis and matches the documented scope.

## Edge Type Comparison (Healthchecks vs. Portcullis)

| Edge Type | Healthchecks (%) | Portcullis (%) | Delta |
|---|---|---|---|
| argument | 25.2% | 31.2% | -6.0% |
| attribute_access | 21.6% | 18.5% | +3.1% |
| call | 19.0% | 20.1% | -1.1% |
| assignment | 15.4% | 4.1% | +11.3% |
| import | 9.9% | 5.2% | +4.7% |
| instantiation | 3.5% | 2.2% | +1.3% |
| parameter_type | 1.8% | 1.9% | -0.1% |
| reference | 1.5% | 12.9% | -11.4% |
| inheritance | 1.2% | 0.1% | +1.1% |
| return_type | 0.4% | 1.7% | -1.3% |
| type_reference | 0.3% | 2.1% | -1.8% |

**Notable differences:**
- **assignment is much higher** in Healthchecks (15.4% vs 4.1%) — Django's attribute-heavy style with model fields and queryset chains produces many assignment edges
- **reference is much lower** in Healthchecks (1.5% vs 12.9%) — the Portcullis codebase (Python+TypeScript) has more unclassified reference edges, likely from TypeScript patterns
- **inheritance is higher** in Healthchecks (1.2% vs 0.1%) — Django's model/admin/form class hierarchy produces proportionally more inheritance edges

## Bugs / Issues Found

### 1. Duplicate Edges (4,302 / 22.4%)
The graph contains 4,302 duplicate edges (same source, target, and dependency_type). These appear to be the same dependency detected at multiple source locations within the same file (e.g., `Check.project` referenced on 10 different lines all create edges to `Project`). The deduplication key should include source location, or duplicates should be collapsed at the file level.

**Severity**: Low — doesn't affect accuracy, but inflates edge counts.
**Recommendation**: Add deduplication pass or count distinct (source_file, target_id, dependency_type) tuples.

### 2. Module Nodes Missing
No `module` kind nodes were produced for this run (compared to 91 in the Portcullis run). This may be because the Portcullis run included TypeScript which always generates module nodes. For Python-only codebases, module nodes may not be emitted by the current pipeline.

**Severity**: Low — doesn't affect edge accuracy.

### 3. Orphan Node Rate Higher Than Portcullis (35.9% vs 17.8%)
More orphan nodes in Healthchecks. This is likely because:
- Django model fields are extracted as `property` nodes but many are only referenced via queryset ORM (string-based), not direct Python attribute access
- Many parameters in Django view functions are framework-provided (request, *args, **kwargs) and don't participate in cross-file edges

**Severity**: Low — these are legitimate symbol definitions, just unreferenced in static analysis.

## Scalability Notes
- 457 files / 38K LoC processed in 31 seconds total — approximately 1,200 LoC/second
- Extrapolating to a 500K LoC codebase: ~7 minutes (acceptable for CI/CD)
- No memory pressure observed on this run
- scip-python's parallel indexing would further reduce wall time for historical commit analysis
