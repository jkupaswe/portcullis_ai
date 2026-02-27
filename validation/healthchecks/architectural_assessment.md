# Architectural Assessment: Healthchecks

## Codebase Overview

Healthchecks is a Django-based cron job monitoring service. The codebase comprises **457 Python files** across **38,451 lines of code**, organized into 5 Django apps plus a shared library and a 31-integration plugin system.

| Component | Files | Purpose |
|---|---|---|
| hc/api | 66 | Core domain models, REST API, background jobs |
| hc/accounts | 49 | User auth, projects, team management |
| hc/front | 59 | Web UI views, forms, template tags |
| hc/integrations (31) | 252 | Notification transports (Slack, email, PagerDuty, ...) |
| hc/lib | 24 | Shared utilities (HTTP, badges, dates, S3) |
| hc/logs | 7 | Log storage |
| hc/payments | 5 | Billing (minimal) |

**24 Django models** are defined, with the `api` app containing 18 of them — the vast majority of domain logic lives in a single app.

## Dependency Map

```
                    ┌─────────┐
                    │  lib    │  ← Pure utility provider (no outbound app deps)
                    └────┬────┘
                         │
         ┌───────────────┼──────────────────┐
         │               │                  │
    ┌────▼────┐    ┌─────▼─────┐     ┌──────▼──────┐
    │accounts │◄──►│   api     │     │    logs     │
    └────┬────┘    └─────┬─────┘     └─────────────┘
         │               │
    ┌────▼────┐    ┌─────▼─────┐
    │  front  │───►│  api      │
    └────┬────┘    └─────┬─────┘
         │               │
         │    ┌──────────▼──────────┐
         └───►│   integrations     │
              │  (31 transports)   │
              └────────────────────┘
```

**Heaviest cross-app dependencies:**
1. integrations → api: 2,828 edges (every transport depends on Check/Channel models)
2. front → api: 627 edges (web UI renders domain data)
3. accounts → api: 147 edges (project ownership of checks)

## Architectural Strengths

1. **Clean plugin architecture for integrations.** Each of the 31 notification integrations (Slack, PagerDuty, Telegram, etc.) lives in its own subdirectory with a consistent structure: `transport.py`, `views.py`, `urls.py`, `forms.py`, `tests/`. This makes adding new integrations straightforward and limits blast radius.

2. **Well-isolated library layer.** `hc/lib` has zero outbound cross-app dependencies — it only provides utilities (curl, badges, dates, S3, signing). This is textbook clean architecture.

3. **Minimal payments coupling.** The billing module (`hc/payments`) is nearly isolated, with only 14 inbound edges from `accounts`. This keeps billing concerns separate from core functionality.

4. **Single base test class.** All 182 test files inherit from `BaseTestCase` in `hc/test.py`, ensuring consistent test setup and reducing boilerplate. This is a pragmatic pattern that works well at this codebase size.

## Architectural Risks

### 1. God Object: `hc/api/models.py` (Critical)

This single 1,490-line file contains **18 Django models** and is depended on by **219 files** (4,230 inbound edges). It is the single most critical file in the codebase — any breaking change here cascades to nearly half of all files.

Specific concerns:
- The `Check` model alone handles scheduling logic (cron, oncalendar), ping processing, status computation, and notification triggering
- The `Channel` model contains notification dispatch logic (`send_alert`) that depends on 31 transport implementations via string-based dynamic import
- The `TRANSPORTS` dict (lines 47-80) creates an implicit coupling to all 31 integration modules that the static graph cannot trace

**Risk:** A refactor or migration touching `Check` or `Channel` requires testing against 219 dependent files.

### 2. Circular Dependency: `accounts ↔ api` (Moderate)

The `accounts` app imports `api` models (147 edges) and `api` imports `accounts` models (46 edges). This creates a bidirectional dependency:
- `api/models.py` imports `Project` from `accounts` (ForeignKey)
- `accounts/admin.py` and `accounts/views.py` reference api models for display

While this is common in Django projects, it means neither app can be tested or deployed independently.

### 3. Front-End Orchestration Complexity (Moderate)

`hc/front/views.py` (1,393 lines, 371 outbound edges to 17 files) acts as an orchestration layer that reaches into every other app. It includes 7 lazy imports to integration views inside function bodies, which suggests the function is growing beyond its original scope.

### 4. Missing Abstraction Layer Between Integrations and Core (Low-Moderate)

All 31 integrations import directly from `hc/api/models`. There's no intermediate "notification service" abstraction. The `Transport` base class in `hc/api/transports.py` provides some interface structure (420 inbound edges), but the actual model dependencies are unmediated.

**Risk:** If the `Channel` or `Check` model schema changes, all 31 integrations must be updated.

## Top 3 Recommendations

### 1. Extract Check scheduling logic from `hc/api/models.py`

Create a dedicated `hc/api/scheduling.py` module that handles cron/oncalendar parsing, next-ping calculation, and grace period logic. The `Check` model currently mixes data definition with scheduling computation. Extracting this would:
- Reduce `models.py` by ~300 lines
- Make scheduling logic independently testable
- Reduce fan-in to `models.py` for files that only need scheduling functions

### 2. Create a notification service interface

Instead of having integrations import directly from `hc.api.models`, introduce a `hc/api/notification_service.py` that provides a stable interface (`send_notification(check, channel, notification)`) between core models and transport implementations. This would:
- Decouple integrations from model internals
- Make it possible to change the `Channel` schema without updating 31 transport modules
- Formalize the contract between core and plugins

### 3. Split `hc/front/views.py` by domain

At 1,393 lines with 371 outbound edges, this file is doing too much. Split into:
- `hc/front/views/checks.py` — check CRUD and detail views
- `hc/front/views/channels.py` — channel/integration management
- `hc/front/views/projects.py` — project-level views
- `hc/front/views/badges.py` — badge generation views

This would reduce cognitive load and make it clearer which views touch which domain concepts.

---

*Assessment generated by Portcullis dependency graph analysis. Graph: 8,488 nodes, 19,174 edges across 457 Python files. Pipeline execution: 31 seconds.*
