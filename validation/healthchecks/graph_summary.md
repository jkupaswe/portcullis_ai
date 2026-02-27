# Healthchecks — Graph Summary

## Top-Level Stats

| Metric | Value |
|---|---|
| Total Python files (excl migrations) | 457 |
| Total lines of Python | 38,451 |
| Django apps | 5 (accounts, api, front, logs, payments) + integrations + lib |
| Django models | 24 |
| Graph nodes | 8,488 |
| Graph edges | 19,174 |
| Cross-file edges | 9,366 |
| Cross-app edges | 6,877 |

## Node Kind Distribution

| Kind | Count |
|---|---|
| parameter | 3,715 |
| method | 2,306 |
| property | 977 |
| variable | 732 |
| class | 448 |
| function | 310 |

## Cross-App Dependency Matrix

Edges represent cross-file dependencies between Django apps. `(N)` = intra-app edges.

```
From → To        accounts     api     front   integrations   lib    logs  payments
─────────────────────────────────────────────────────────────────────────────────
accounts           (556)      147         3          ·        75      ·       14
api                  46    (1,263)        3          4       177      ·        ·
front               107       627     (179)         21        45      ·        ·
integrations        137     2,828       293       (342)      229      ·        ·
lib                   ·         ·         ·          ·      (136)     ·        ·
logs                  ·         ·         ·          ·         3    (20)       ·
payments              ·         ·         ·          ·         ·      ·       (0)
```

**Key observations:**
- `integrations → api` is the heaviest cross-app link (2,828 edges) — all 31 integration transports depend on api models
- `front → api` is second heaviest (627 edges) — the web UI renders API model data
- `lib` is a pure dependency provider — no outbound cross-app edges

## Circular Dependencies Between Apps

| Pair | Direction A | Direction B | Assessment |
|---|---|---|---|
| api ↔ integrations | 4 edges → | 2,828 edges ← | Asymmetric — integrations heavily depend on api; api only has 4 minor refs back |
| api ↔ front | 3 edges → | 627 edges ← | Asymmetric — front depends heavily on api; api has 3 minor refs back |
| accounts ↔ api | 147 edges → | 46 edges ← | Moderate bidirectional — api models use Account Project, accounts admin references api models |
| accounts ↔ front | 3 edges → | 107 edges ← | Asymmetric — front depends on accounts auth |
| front ↔ integrations | 21 edges → | 293 edges ← | Asymmetric — integrations use front decorators; front has lazy imports for integration forms |

## Top 10 Hub Files (Most Inbound Cross-File Edges)

| File | Inbound Edges | Source Files | Role |
|---|---|---|---|
| hc/api/models.py | 4,230 | 219 | Central domain models |
| hc/test.py | 2,088 | 182 | Base test case class |
| hc/accounts/models.py | 492 | 39 | User/project models |
| hc/api/transports.py | 420 | 33 | Transport base class |
| hc/lib/curl.py | 212 | 23 | HTTP client wrapper |
| hc/accounts/http.py | 199 | 31 | Auth request types |
| hc/front/views.py | 193 | 33 | Web UI views |
| hc/front/forms.py | 104 | 16 | Web UI forms |
| hc/front/decorators.py | 101 | 25 | Auth decorators |
| hc/lib/urls.py | 74 | 12 | URL helpers |

## Top 10 Fan-Out Files (Most Outbound Cross-File Edges)

| File | Outbound Edges | Target Files | Role |
|---|---|---|---|
| hc/front/views.py | 371 | 17 | Web UI — orchestrates all apps |
| hc/api/tests/test_check_model.py | 222 | 2 | Heavy model testing |
| hc/accounts/views.py | 219 | 9 | Account management UI |
| hc/api/views.py | 204 | 8 | API endpoints |
| hc/integrations/email/tests/test_notify.py | 138 | 2 | Integration testing |
| hc/api/tests/test_sendreports.py | 129 | 3 | Report testing |
| hc/integrations/signal/tests/test_notify.py | 113 | 2 | Integration testing |
| hc/api/tests/test_sendalerts.py | 109 | 3 | Alert testing |
| hc/accounts/tests/test_sendinactivitynotices.py | 105 | 5 | Account testing |
| hc/accounts/tests/test_project.py | 101 | 3 | Project testing |

## Orphan Files (No Cross-File Edges)

63 files have no cross-file edges. Breakdown:
- **45 `__init__.py` files** — empty package markers, expected to be isolated
- **3 test `__init__.py` files** — test package markers
- **5 management command files** — some use only Django stdlib
- **3 template tag files** — referenced via Django template system (string-based), not Python imports
- **2 context_processors** — referenced via settings.py TEMPLATES config
- **5 misc files** — leaf modules, config files, or one-off utilities

Most orphan files are correctly identified as isolated — they are either:
1. Empty `__init__.py` markers
2. Files only referenced via Django's string-based configuration (settings.py, template tags)
3. Truly standalone utilities

## URL Routing Detection

The pipeline correctly detects URL routing wiring in `urls.py` files:

| URL file | View references detected |
|---|---|
| hc/accounts/urls.py | 47 edges to accounts/views.py |
| hc/api/urls.py | 59 edges to api/views.py |
| hc/front/urls.py | 79 edges to front/views.py |
| Each integration urls.py | 3-9 edges to integration views.py |
| hc/urls.py | 1 edge to accounts/views.py |

## Inheritance Edge Detection

235 inheritance edges detected, including:
- All test case classes inheriting from `BaseTestCase` in hc/test.py
- Admin classes inheriting from model classes (e.g., `ProfileAdmin → Profile`)
- Authentication backend inheritance chain
- Custom validator inheritance from Django's `URLValidator`
