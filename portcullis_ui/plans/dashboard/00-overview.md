# Portcullis Dashboard — Implementation Plan Overview

## Summary

Build a risk visibility dashboard for OfferLetR leadership that visualizes AI-assisted code change analysis from the Portcullis MCP server. The dashboard displays `risk_assessed` and `clearance_override` telemetry events with filterable audit log, summary stat cards, risk distribution chart, hotspots panel, and overrides panel.

## Target Date

**P0 Complete:** January 26, 2026

## Tech Stack

- **Framework:** TanStack Start (React 19)
- **Styling:** Tailwind CSS v4 + shadcn/ui (New York style)
- **Data Fetching:** TanStack Query v5 with `queryOptions` pattern
- **Tables:** TanStack Table v8
- **Charts:** Recharts
- **Database:** Drizzle ORM (types only for now, Neon later)
- **Deployment:** Vercel via Nitro (already configured)
- **Testing:** Playwright for E2E tests

## Subplans

| # | Plan | Priority | Estimated Effort |
|---|------|----------|------------------|
| 01 | [Cleanup Demo Code](01-cleanup-demo-code.md) | P0 | 30 min |
| 02 | [Install Dependencies](02-install-dependencies.md) | P0 | 15 min |
| 03 | [Theme System](03-theme-system.md) | P0 | 45 min |
| 04 | [Data Layer](04-data-layer.md) | P0 | 1.5 hrs |
| 05 | [Dashboard Route](05-dashboard-route.md) | P0 | 1 hr |
| 06 | [Dashboard Components](06-dashboard-components.md) | P0 | 3 hrs |
| 07 | [Vercel Deployment](07-vercel-deployment.md) | P0 | 30 min |
| 08 | [Playwright Tests](08-playwright-tests.md) | P0 | 1 hr |

## Coding Standards

Per user requirements, all code must:

1. **Be readable and self-documenting** — Prefer clarity over brevity
2. **Include TSDoc comments** — All exported functions/components need `@description`, `@param`, `@returns`
3. **Use constants over magic numbers** — Define named constants for colors, limits, durations
4. **Avoid overly concise functions** — Prioritize maintainability over clever one-liners
5. **Pass Biome linting** — Tabs for indentation, double quotes, recommended rules
6. **Be type-safe** — No `any` types, proper generics, Zod validation for search params

## Key Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Override color | Blue (`#3b82f6`) | Distinct from risk spectrum, signals "approved action" |
| File paths | Readable (mock), hashed (production) | Pilot is internal, privacy less critical |
| Theme support | Light/Dark/System | Easy with existing CSS variables |
| Filter state | URL search params | Shareable links per requirements |
| Audit log | Expandable rows (no dedicated page for MVP) | Faster to ship, page is V2 |
| Loading states | Skeleton components | Progressive loading UX |

## Event Schema Reference

### `risk_assessed`
```typescript
{
  eventType: "risk_assessed",
  timestamp: Date,
  riskLevel: "critical" | "high" | "medium" | "low",
  recommendation: "proceed" | "proceed_with_mitigation" | "block",
  actionType: "proceed" | "block", // derived
  primaryFile: string,
  fileCount: number,
  changeSummary: string,
  synthesis: string,
  signals: {
    revertCount?: number,
    oscillationIndex?: number,
    dependentCount?: number,
    chestertonsFences?: number
  }
}
```

### `clearance_override`
```typescript
{
  eventType: "clearance_override",
  timestamp: Date,
  riskLevel: "critical" | "high" | "medium" | "low",
  actionType: "override", // always
  primaryFile: string,
  changeSummary: string,
  synthesis: string,
  overrideReason: string,
  clearanceToken: string, // e.g., "PC-OVR-20260120-144530-d7e9f0a2"
  signals: { ... }
}
```

## Color Constants

```typescript
// Risk levels
export const RISK_COLORS = {
  low: { bg: "#dcfce7", text: "#166534", fill: "#22c55e" },
  medium: { bg: "#fef9c3", text: "#854d0e", fill: "#eab308" },
  high: { bg: "#ffedd5", text: "#9a3412", fill: "#f97316" },
  critical: { bg: "#fee2e2", text: "#991b1b", fill: "#ef4444" },
} as const;

// Action types
export const ACTION_COLORS = {
  proceed: { bg: "transparent", border: "#e5e7eb", text: "#1f2937" },
  block: { bg: "#fef2f2", border: "#fecaca", text: "#991b1b" },
  override: { bg: "#eff6ff", border: "#bfdbfe", text: "#1e40af" },
} as const;
```

## Wireframe Reference

```
┌─────────────────────────────────────────────────────────────────────────┐
│  PORTCULLIS                                        [Last 7 days ▼]      │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │ Changes     │  │ Override    │  │ HIGH/CRIT   │  │ Blocks      │    │
│  │     78      │  │ Rate: 30%   │  │     10      │  │ Accepted: 7 │    │
│  │  this week  │  │ 3 of 10     │  │  8 H / 2 C  │  │             │    │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘    │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  🟢 45 (58%)   🟡 23 (29%)   🟠 8 (10%)   🔴 2 (3%)              │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                         │
│  ┌─────────────────────────┐  ┌──────────────────────────────────┐    │
│  │  HOTSPOTS               │  │  RECENT OVERRIDES                │    │
│  │  ─────────────────────  │  │  ────────────────────────────────│    │
│  │  scip_service.py  🔥 5  │  │  2:45pm scip_service.py 🟠       │    │
│  │  api_handler.py   ⚠️ 3  │  │  "Martin approved for MVP"       │    │
│  │  utils.py         ✓ 1   │  │                                  │    │
│  └─────────────────────────┘  └──────────────────────────────────┘    │
│                                                                         │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  AUDIT LOG                                     [Filter ▼] [Search]│  │
│  ├──────────────────────────────────────────────────────────────────┤  │
│  │  Time     File               Risk   Action     Synthesis         │  │
│  ├──────────────────────────────────────────────────────────────────┤  │
│  │  2:45pm   scip_service.py    🟠    OVERRIDE   "2 reverts + 4..." │  │
│  │  2:30pm   scip_service.py    🟠    BLOCK      "oscillation 0.8"  │  │
│  │  1:15pm   utils.py           🟢    PROCEED    "stable history"   │  │
│  └──────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
```
