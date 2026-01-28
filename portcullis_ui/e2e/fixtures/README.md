# E2E Test Fixtures

This directory contains reusable test data fixtures for Playwright E2E tests.
All scenarios provide deterministic, predictable data for reliable test assertions.

## Quick Start

```typescript
import { test, expect, scenarios, multipleFilesFilteredByScipService } from "./fixtures";

test("example test", async ({ page, mockDashboardData, gotoDashboard, waitForDashboardLoad }) => {
  // 1. Inject mock data BEFORE navigation
  await mockDashboardData("multipleFiles");

  // 2. Navigate to dashboard
  await gotoDashboard();

  // 3. Wait for data to load
  await waitForDashboardLoad();

  // 4. Make assertions using expected values
  const { expected } = scenarios.multipleFiles;
  await expect(page.getByTestId("stat-changes-analyzed-value")).toHaveText(
    String(expected.stats.changesAnalyzed)
  );
});
```

## Available Scenarios

### `defaultUnfiltered`

**Purpose:** Test default/unfiltered dashboard state

| Metric | Value |
|--------|-------|
| Total Events | 8 |
| Files | 4 (auth_service.py, handlers.py, config.py, user.py) |
| Risk Distribution | 4 low, 4 medium, 0 high, 0 critical |
| Override Rate | 0% |
| High/Critical Count | 0 |
| Blocks Accepted | 0 |

**Files:**
- `src/services/auth_service.py` - 2 events (1 low, 1 medium)
- `src/api/handlers.py` - 2 events (1 low, 1 medium)
- `src/utils/config.py` - 2 events (1 low, 1 medium)
- `src/models/user.py` - 2 events (1 low, 1 medium)

---

### `multipleFiles`

**Purpose:** Test file filtering with varied risk levels and overrides

| Metric | Value |
|--------|-------|
| Total Events | 6 |
| Files | 3 (scip_service.py, clearance.py, helpers.py) |
| Risk Distribution | 2 low, 1 medium, 2 high, 1 critical |
| Override Rate | 33% |
| High/Critical Count | 3 |
| Blocks Accepted | 2 |

**Files:**
- `src/services/scip_service.py` - 3 events (1 low, 1 high, 1 critical)
- `src/server/clearance.py` - 2 events (1 medium, 1 high override)
- `src/utils/helpers.py` - 1 event (1 low)

**Filtered Expectations:**

When filtered by `scip_service.py`:
| Metric | Value |
|--------|-------|
| Total Events | 3 |
| Risk Distribution | 1 low, 0 medium, 1 high, 1 critical |
| Override Rate | 0% |
| High/Critical Count | 2 |

When filtered by `clearance.py`:
| Metric | Value |
|--------|-------|
| Total Events | 2 |
| Risk Distribution | 0 low, 1 medium, 1 high, 0 critical |
| Override Rate | 100% |
| High/Critical Count | 1 |

---

### `singleFile`

**Purpose:** Test single-file scenarios

| Metric | Value |
|--------|-------|
| Total Events | 3 |
| Files | 1 (scip_service.py) |
| Risk Distribution | 1 low, 1 medium, 1 high, 0 critical |
| Override Rate | 0% |
| High/Critical Count | 1 |
| Blocks Accepted | 1 |

---

### `emptyTimeframe`

**Purpose:** Test empty states and disabled controls

| Metric | Value |
|--------|-------|
| Total Events | 0 |
| Files | 0 |
| Risk Distribution | 0 low, 0 medium, 0 high, 0 critical |
| Override Rate | 0% |

---

## Fixture Helpers

### `mockDashboardData(scenario)`

Injects test data before page navigation. **Must be called before `page.goto()`**.

```typescript
// Using scenario name
await mockDashboardData("multipleFiles");

// Using custom scenario object
await mockDashboardData({
  name: "Custom",
  description: "Custom test data",
  events: [createMockEvent({ id: "custom-1" })],
  expected: { /* ... */ },
});
```

### `gotoDashboard()`

Navigates to `/` and waits for the dashboard layout to be visible.

### `waitForDashboardLoad()`

Waits for all loading states (skeletons) to complete across:
- Stats row
- Hotspots panel
- Audit log table

---

## Event Factory Functions

### `createMockEvent(overrides)`

Creates a single RiskEvent with sensible defaults.

```typescript
import { createMockEvent } from "./fixtures";

const event = createMockEvent({
  id: "custom-001",
  primaryFile: "src/custom.py",
  riskLevel: "critical",
  actionType: "block",
});
```

### `createMockEvents(count, baseOverrides, perEventOverrides)`

Creates multiple events with sequential IDs.

```typescript
import { createMockEvents } from "./fixtures";

const events = createMockEvents(
  5,
  { primaryFile: "src/test.py" },
  (i) => ({ riskLevel: i % 2 === 0 ? "low" : "high" })
);
```

### `createEventsForFiles(files, eventsPerFile, riskDistribution)`

Creates events distributed across multiple files.

```typescript
import { createEventsForFiles } from "./fixtures";

const events = createEventsForFiles(
  ["src/a.py", "src/b.py"],
  3,
  { low: 1, medium: 1, high: 1 }
);
```

---

## Helper Utilities

### `getFilename(path)`

Extracts the filename from a full path.

```typescript
getFilename("src/services/auth.py"); // "auth.py"
```

### `getDirectory(path)`

Extracts the directory portion of a path (including trailing slash).

```typescript
getDirectory("src/services/auth.py"); // "src/services/"
```

---

## Data Injection Mechanism

Test data is injected via `window.__PORTCULLIS_TEST_EVENTS__`. The dashboard
queries check for this global before falling back to the default mock data.

This approach:
- ✅ Requires no API mocking
- ✅ Works with existing TanStack Query setup
- ✅ Provides full control over test data
- ✅ Keeps production code clean (single conditional check)

---

## Adding New Scenarios

1. Add scenario definition to `scenarios.ts`
2. Include all expected values for assertions
3. Export from `scenarios.ts` and `index.ts`
4. Document in this README

```typescript
// scenarios.ts
export const myNewScenario: TestScenario = {
  name: "My New Scenario",
  description: "Description of what this tests",
  events: [/* ... */],
  expected: {
    totalEvents: 5,
    files: ["file1.py", "file2.py"],
    stats: { /* ... */ },
    riskDistribution: { /* ... */ },
  },
};

// Add to scenarios object
export const scenarios = {
  // ...existing
  myNewScenario,
} as const;
```
