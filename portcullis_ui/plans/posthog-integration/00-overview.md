# PostHog Live Data Integration — Implementation Plan Overview

## Summary

Replace mock data in the Portcullis dashboard with live PostHog telemetry data. The integration uses TanStack Start server functions to securely query PostHog's HogQL API, transforms responses to the existing `RiskEvent` type, and updates TanStack Query to use these server functions. The architecture maintains client-side rendering while server functions handle secure API calls with secrets.

## Target Date

**P0 Complete:** January 31, 2026

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              Browser (Client)                               │
├─────────────────────────────────────────────────────────────────────────────┤
│  React Components                                                           │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐        │
│  │ StatsRow    │  │ HotspotsPanel│  │ OverridesPanel│ │ AuditLogTable│      │
│  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘        │
│         │                │                │                │                │
│         └────────────────┴────────────────┴────────────────┘                │
│                                   │                                         │
│                          useSuspenseQuery()                                 │
│                          (TanStack Query)                                   │
│                                   │                                         │
│                          queryFn: getAuditLogEvents()                       │
│                                   │ (RPC call)                              │
└───────────────────────────────────┼─────────────────────────────────────────┘
                                    │
                                    ▼
┌───────────────────────────────────┬─────────────────────────────────────────┐
│                         Server (Nitro/TanStack Start)                       │
├───────────────────────────────────┬─────────────────────────────────────────┤
│  Server Functions                 │  PostHog API                            │
│  ┌─────────────────────────┐      │                                         │
│  │ getAuditLogEvents()     │──────┼────► POST /api/projects/:id/query       │
│  │ getDashboardStats()     │      │      (HogQL queries)                    │
│  │ getRiskDistribution()   │      │                                         │
│  │ getFileHotspots()       │      │      Authorization: Bearer $API_KEY     │
│  │ getRecentOverrides()    │      │                                         │
│  └─────────────────────────┘      │                                         │
│            │                      │                                         │
│            ▼                      │                                         │
│  ┌─────────────────────────┐      │                                         │
│  │ transformPostHogEvents()│      │                                         │
│  │ (PostHog → RiskEvent)   │      │                                         │
│  └─────────────────────────┘      │                                         │
└───────────────────────────────────┴─────────────────────────────────────────┘
```

## Tech Stack

- **Server Functions:** TanStack Start `createServerFn` (v1.132.0)
- **Data Fetching:** TanStack Query v5 with `useSuspenseQuery`
- **External API:** PostHog Query API with HogQL
- **Pagination:** Server-side via HogQL `LIMIT` and `OFFSET`
- **Testing:** Playwright with route interception for API mocking

## PostHog Event Structure (from historepo_ai)

### `risk_assessed` Event Properties

```typescript
{
  event: "risk_assessed",
  timestamp: string,  // ISO 8601 format from PostHog
  properties: {
    risk_assessment_id: string,          // "RA-xxxxxxxx"
    file_names: string[],                // Basenames only (privacy)
    file_count: number,
    repo_name: string | null,
    user_identifier: string,
    risk_level: "critical" | "high" | "medium" | "low",
    change_summary: string | null,       // Truncated to 200 chars
    synthesis: string | null,            // Truncated to 500 chars
    recommendation: "proceed" | "proceed_with_mitigation" | "block",
    signals: {
      revert_count?: number,
      oscillation_index?: number,
      dependent_count?: number,
      chestertons_fences?: number,
    },
    session_id: string,
    repo_hash: string,
  }
}
```

### `clearance_override` Event Properties

```typescript
{
  event: "clearance_override",
  timestamp: string,
  properties: {
    risk_assessment_id: string,
    file_name: string,                   // Single basename
    repo_name: string | null,
    user_identifier: string,
    risk_level: "critical" | "high" | "medium" | "low",
    line_number?: number,
    symbol_name?: string,
    has_mitigation: boolean,
    mitigation_preview?: string,
    dependency_count?: number,
    revert_count?: number,
    token_prefix: string,                // First 10 chars of clearance token
    override_reason_preview?: string,    // Truncated to 150 chars
    session_id: string,
    repo_hash: string,
  }
}
```

## Subplans

| #  | Plan                                   | Priority | Estimated Effort |
|----|----------------------------------------|----------|------------------|
| 01 | [Environment & Config Setup](01-environment-config.md) | P0 | 30 min |
| 02 | [PostHog Types & Transform Layer](02-posthog-types-transform.md) | P0 | 1 hr |
| 03 | [Server Functions](03-server-functions.md) | P0 | 1.5 hrs |
| 04 | [Update Query Options](04-update-query-options.md) | P0 | 1 hr |
| 05 | [Suspense Integration](05-suspense-integration.md) | P0 | 1.5 hrs |
| 06 | [Error Handling & Retry](06-error-handling-retry.md) | P0 | 1 hr |
| 07 | [Server-Side Pagination](07-server-side-pagination.md) | P0 | 1.5 hrs |
| 08 | [Playwright API Tests](08-playwright-api-tests.md) | P0 | 1.5 hrs |
| 09 | [Existing Tests Validation](09-existing-tests-validation.md) | P0 | 30 min |

## Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Server functions vs API routes | `createServerFn` | Type-safe RPC, automatic client stubs, no manual endpoint wiring |
| Suspense vs manual loading states | `useSuspenseQuery` with per-section boundaries | User preference; components load independently |
| Pagination strategy | Server-side `LIMIT`/`OFFSET` | Scalable for future growth; matches user request |
| Test data injection | Playwright route interception | More realistic; tests the full stack |
| Error fallback | Stale data + retry button | Better UX than full error state |
| API key storage | Server-only env vars (no `VITE_` prefix) | Security; never exposed to client |

## Environment Variables Required

```bash
# .env (server-only, not committed)
POSTHOG_API_KEY=phc_your_personal_api_key_here
POSTHOG_PROJECT_ID=12345
POSTHOG_HOST=https://us.posthog.com  # or https://eu.posthog.com
```

## Validation Criteria

Each subplan has specific validation steps. The overall integration is complete when:

1. ✅ All 5 dashboard queries fetch from PostHog (verified via DevTools Network tab)
2. ✅ Suspense fallbacks show during data loading
3. ✅ Error states show retry button that works
4. ✅ Pagination in audit log uses server-side `LIMIT`/`OFFSET`
5. ✅ All existing Playwright tests pass
6. ✅ New API integration tests pass with route interception
7. ✅ No PostHog secrets appear in browser DevTools Sources

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| PostHog rate limiting (120 req/hr) | Keep `staleTime: 60000`; add server-side caching later if needed |
| API key exposure | Server-only env vars; verify via build output inspection |
| Breaking existing tests | Preserve `window.__PORTCULLIS_TEST_EVENTS__` path for Playwright |
| TanStack Start version changes | Pin version in package.json; verify against docs |
| Timezone mismatches | Use UTC throughout; parse PostHog ISO strings correctly |
