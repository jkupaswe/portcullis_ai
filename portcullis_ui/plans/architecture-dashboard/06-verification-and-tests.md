# Phase 4: Verification & Tests

## Objective

Validate the complete architecture dashboard with automated tests and manual verification across both mock repos (healthy and unhealthy states).

## Dependencies

- **All previous phases complete**: Types, mock data, queries, route, all components, layout

---

## Step 1: Vitest Unit Tests

Create `src/components/architecture/__tests__/architecture-dashboard.test.tsx`

### Test Cases

#### Connection Type Badge
```typescript
describe("ConnectionTypeBadge", () => {
  it("renders correct label for INSTANTIATION", () => {
    // Expect text "Creates instance"
  });

  it("renders correct label for CALL", () => {
    // Expect text "Calls function"
  });

  it("renders correct label for IMPORTS", () => {
    // Expect text "Imports name"
  });

  it("applies red styling for INSTANTIATION", () => {
    // Check for red color classes
  });

  it("applies gray styling for IMPORTS", () => {
    // Check for gray color classes
  });
});
```

#### Health Score Card
```typescript
describe("HealthScoreCard", () => {
  it("renders score with percentage", () => {
    // render(<HealthScoreCard score={99.7} totalNodes={100} totalEdges={200} />)
    // Expect "99.7%"
  });

  it("shows green color for score >= 99", () => {
    // Check for green text class
  });

  it("shows amber color for score 95-99", () => {
    // render with score=97
    // Check for amber text class
  });

  it("shows red color for score < 95", () => {
    // render with score=90
    // Check for red text class
  });

  it("shows loading skeleton when isLoading", () => {
    // Expect skeleton element
  });

  it("displays node and edge counts in subtext", () => {
    // Expect "100 nodes · 200 edges analyzed"
  });
});
```

#### Violation Count Card
```typescript
describe("ViolationCountCard", () => {
  it("renders total violations count", () => {
    // render(<ViolationCountCard errors={41} warnings={120} />)
    // Expect "161"
  });

  it("shows error badge with count", () => {
    // Expect badge with "41 errors"
  });

  it("shows warning badge with count", () => {
    // Expect badge with "120 warnings"
  });

  it("shows green when zero violations", () => {
    // render with errors=0, warnings=0
    // Expect "0" with green styling
  });
});
```

#### Boundary Summary Table
```typescript
describe("BoundarySummaryTable", () => {
  it("renders correct number of rows", () => {
    // Pass 10 boundaries, expect 10 rows
  });

  it("shows check icon for clean boundaries", () => {
    // Expect green check for status="clean"
  });

  it("shows X icon for breached boundaries", () => {
    // Expect red X for status="breached"
  });

  it("shows clean count summary", () => {
    // Expect "10/10 boundaries proven clean" for all-clean
    // Expect "3/8 boundaries proven clean" for mixed
  });
});
```

#### Violations Detail Table
```typescript
describe("ViolationsDetailTable", () => {
  it("renders violations with pagination", () => {
    // Pass 30 violations, expect 20 on first page
  });

  it("filters by selectedRule", () => {
    // Pass selectedRule matching some violations
    // Expect only matching rows
  });

  it("filters by fileFilter", () => {
    // Pass fileFilter="manager.py"
    // Expect only violations with manager.py in source or target
  });

  it("combines both filters", () => {
    // Pass both selectedRule and fileFilter
    // Expect intersection
  });

  it("expands row to show remediation", () => {
    // Click a row, expect expanded content with remediation text
  });
});
```

### Test Setup
- Use `@testing-library/react` for rendering
- Mock TanStack Router context (or wrap in test router) for components using `useSearch`/`useNavigate`
- Import mock data from `@/lib/mock-data/architecture-reports` for realistic test data

---

## Step 2: Automated Checks

```bash
cd portcullis_ui

# Type check entire project
npx tsc --noEmit

# Lint all new files
npx biome check \
  src/types/architecture.ts \
  src/lib/mock-data/architecture-reports.ts \
  src/lib/queries/architecture-queries.ts \
  src/routes/architecture.tsx \
  src/components/architecture/

# Run unit tests
npx vitest run src/components/architecture/

# Run all tests to confirm no regressions
npx vitest run
```

---

## Step 3: Manual Verification Checklist

### Page Load
- [ ] Navigate to `/architecture` — page loads without errors
- [ ] Default repo is selected (first in list)
- [ ] All sections render: header, health card, boundary table, violation card, violation overview, hotspots, violations detail

### Repo Switching
- [ ] Switch to "offerletr/landing-age" — healthy state renders
  - Health: 100.0% (green)
  - Boundaries: 10/10 clean
  - Violations: 0 errors, 1 warning
  - Violation overview: 1 rule row
  - Violations detail: 1 row
- [ ] Switch to "langchain-ai/langchain" — unhealthy state renders
  - Health: 99.09% (green, barely above 99%)
  - Boundaries: 3/8 clean, 5/8 breached
  - Violations: 41 errors, 120 warnings
  - Violation overview: multiple rules
  - Violations detail: 161 rows with pagination

### Drill-Down Flow
- [ ] Click a rule in Violation Overview → Violations Detail filters to that rule's violations
- [ ] URL updates with `?selectedRule=...`
- [ ] Click same rule again → filter clears, URL param removed
- [ ] Type file path in search → Violations Detail filters
- [ ] URL updates with `?fileFilter=...`

### Tables
- [ ] All tables have functional column sorting (click header to sort)
- [ ] Boundary table: green check for clean, red X for breached
- [ ] Violation overview: connection type breakdown columns show counts
- [ ] Hotspots: assessment badges are color-coded
- [ ] Violations detail: expandable rows show file path + remediation text
- [ ] Violations detail: pagination works (20 per page, Previous/Next)

### Connection Type Badges
- [ ] INSTANTIATION = red "Creates instance"
- [ ] CALL = orange "Calls function"
- [ ] ATTRIBUTE_ACCESS = amber "Accesses property"
- [ ] PARAMETER_TYPE = blue "Uses as parameter type"
- [ ] RETURN_TYPE = blue "Returns type"
- [ ] TYPE_REFERENCE = light blue "References type"
- [ ] IMPORTS/IMPORT = gray "Imports name"

### Responsiveness
- [ ] Desktop (1440px+): 3-column top row, 2-column middle, full-width bottom
- [ ] Tablet (768px): columns stack or reduce
- [ ] Mobile (375px): all sections stack vertically

### URL State
- [ ] Refreshing preserves repo, selectedRule, fileFilter params
- [ ] Direct URL with params loads correct state: `/architecture?repo=langchain-ai/langchain&selectedRule=deny: schema -> service`

---

## Execution Prompt

```
Implement Phase 4 of the architecture dashboard plan. You are creating unit tests and running verification checks.

READ THESE FILES FIRST:
- portcullis_ui/plans/architecture-dashboard/06-verification-and-tests.md — THIS plan
- portcullis_ui/src/components/architecture/ — all components to test (read each file)
- portcullis_ui/src/types/architecture.ts — types and constants
- portcullis_ui/src/lib/mock-data/architecture-reports.ts — mock data for test assertions
- portcullis_ui/vitest.config.ts — existing vitest configuration

Also check existing test patterns:
- Look for any existing test files under portcullis_ui/src/ for patterns (test utilities, router mocking, etc.)
- portcullis_ui/e2e/ — for Playwright patterns if relevant

CREATE:
portcullis_ui/src/components/architecture/__tests__/architecture-dashboard.test.tsx

Test the following components with @testing-library/react:
1. ConnectionTypeBadge — correct labels and color classes for each connection type
2. HealthScoreCard — correct score display, color thresholds (green/amber/red), loading state
3. ViolationCountCard — total count, error/warning badges, zero state
4. BoundarySummaryTable — row count, check/X icons, clean count summary
5. ViolationsDetailTable — pagination, filtering by selectedRule, filtering by fileFilter, combined filters, expandable rows

For components that use useSearch/useNavigate (TanStack Router), either:
- Test the child components in isolation (they receive props, not route context)
- Or mock the router context if testing the layout

Use the Langchain-core mock data for tests with violations (it has 161 violations, diverse connection types).
Use the Offerletr mock data for tests with clean state.

THEN RUN:
- cd portcullis_ui && npx tsc --noEmit
- cd portcullis_ui && npx biome check src/components/architecture/ src/types/architecture.ts src/lib/mock-data/ src/lib/queries/architecture-queries.ts src/routes/architecture.tsx
- cd portcullis_ui && npx vitest run src/components/architecture/
- Report any failures and fix them
```
