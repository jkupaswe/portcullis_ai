# Phase 3C: Layout Orchestrator

## Objective

Build the top-level layout component that orchestrates all architecture dashboard sub-components, manages shared state (selected rule, file filter, repo selection), and fetches data via TanStack Query.

## Dependencies

- **Phase 1 complete**: Types and mock data
- **Phase 2 complete**: Query options and route file
- **Phase 3A complete**: Header, cards, and badge components
- **Phase 3B complete**: All four TanStack Table components

This is the integration phase — it wires everything together.

## Files to Create / Update

1. `src/components/architecture/architecture-dashboard-layout.tsx` — Create (or replace stub from Phase 2)

---

## Layout Structure (matching wireframe)

```
┌─────────────────────────────────────────────────────────────┐
│  Header: "Portcullis AI"    [Repo Selector]  [File Search]  │
├──────────┬──────────────────────────────┬───────────────────┤
│ Health   │     Boundary Summary         │  Total Violations │
│ Score    │     (TanStack Table)         │  Card             │
│ Card     │                              │                   │
├──────────┴──────────┬───────────────────┴───────────────────┤
│ Violation Overview  │  Dependency Hotspots                  │
│ (TanStack Table)    │  (TanStack Table)                     │
│ ~55% width          │  ~45% width                           │
├─────────────────────┴───────────────────────────────────────┤
│ Violations Detail Table (full width)                        │
│ (TanStack Table — filterable, sortable, expandable rows)    │
└─────────────────────────────────────────────────────────────┘
```

---

## Component Implementation

### State Management

```typescript
// Read route search params
const search = useSearch({ from: "/architecture" });
const navigate = useNavigate({ from: "/architecture" });

// Derive repo — default to first available if not in URL
const repoName = search.repo ?? MOCK_REPO_NAMES[0];

// Fetch data
const { data: report, isLoading } = useQuery(architectureReportQueryOptions(repoName));
const { data: repoList } = useQuery(architectureRepoListQueryOptions());

// URL-driven state (shareable)
const selectedRule = search.selectedRule;
const fileFilter = search.fileFilter;
```

### Navigation Callbacks

```typescript
const updateSearch = (updates: Partial<ArchitectureSearch>) => {
  navigate({
    search: (prev) => ({ ...prev, ...updates }),
    replace: true,
  });
};

const handleRepoChange = (repo: string) => {
  updateSearch({ repo, selectedRule: undefined, fileFilter: undefined });
};

const handleRuleSelect = (ruleId: string | undefined) => {
  updateSearch({ selectedRule: ruleId });
};

const handleFileFilterChange = (value: string) => {
  updateSearch({ fileFilter: value || undefined });
};
```

### Rendering

```tsx
return (
  <div className="min-h-screen bg-background" data-testid="architecture-dashboard-layout">
    <ArchitectureDashboardHeader
      currentRepo={repoName}
      repoList={repoList ?? []}
      onRepoChange={handleRepoChange}
      fileFilter={fileFilter}
      onFileFilterChange={handleFileFilterChange}
    />

    <main className="container mx-auto px-4 py-6 space-y-6">
      {/* Top row: Health Score + Boundary Summary + Violation Count */}
      <div className="grid grid-cols-1 lg:grid-cols-[200px_1fr_200px] gap-6">
        <HealthScoreCard
          score={report?.summary.health_score ?? 0}
          totalNodes={report?.summary.total_nodes ?? 0}
          totalEdges={report?.summary.total_edges ?? 0}
          isLoading={isLoading}
        />
        <BoundarySummaryTable
          boundaries={report?.boundaries ?? []}
          isLoading={isLoading}
        />
        <ViolationCountCard
          errors={report?.summary.errors ?? 0}
          warnings={report?.summary.warnings ?? 0}
          isLoading={isLoading}
        />
      </div>

      {/* Middle row: Violation Overview + Hotspots */}
      <div className="grid grid-cols-1 lg:grid-cols-[55fr_45fr] gap-6">
        <ViolationOverviewTable
          rules={report?.violation_breakdown_by_rule ?? []}
          selectedRule={selectedRule}
          onRuleSelect={handleRuleSelect}
          isLoading={isLoading}
        />
        <DependencyHotspotsTable
          hotspots={report?.hotspots ?? []}
          isLoading={isLoading}
        />
      </div>

      {/* Bottom: Violations Detail */}
      <ViolationsDetailTable
        violations={report?.violations ?? []}
        selectedRule={selectedRule}
        fileFilter={fileFilter}
        isLoading={isLoading}
      />
    </main>
  </div>
);
```

---

## Drill-Down Flow

The core interaction pattern from the spec:

1. **CEO clicks "8 errors"** on Violation Count Card → (future: could scroll/navigate to Violation Overview)
2. **CTO clicks a rule row** in Violation Overview Table → `onRuleSelect` updates `selectedRule` in URL → Violations Detail Table filters to that rule
3. **Developer clicks a violation row** in Violations Detail Table → row expands showing full path, line, remediation
4. **CTO clicks same rule row again** → deselects, Violations Detail shows all violations

File search works orthogonally: typing in the header search input filters the Violations Detail Table by source/target file path.

---

## Verification

### Automated
```bash
cd portcullis_ui
npx tsc --noEmit
npx biome check src/components/architecture/architecture-dashboard-layout.tsx
```

### Manual Checklist

- [ ] Navigate to `/architecture` — page renders with default repo (first in list)
- [ ] Repo selector dropdown shows both mock repos
- [ ] Switching repos reloads all data (health score, boundaries, violations change)
- [ ] Switching repos clears selectedRule and fileFilter
- [ ] Health score card shows correct score with correct color
- [ ] Boundary summary table shows correct boundaries
- [ ] Violation count card shows correct error/warning counts
- [ ] Violation overview table shows rule breakdown
- [ ] Dependency hotspots table shows top hotspots
- [ ] Violations detail table shows all violations
- [ ] **Drill-down**: Click a rule in Violation Overview → Violations Detail filters to that rule
- [ ] **Drill-down**: Click same rule again → filter clears, all violations show
- [ ] **File search**: Type a file path → Violations Detail filters by source/target file
- [ ] **URL state**: selectedRule and fileFilter appear in URL query string
- [ ] **URL state**: Refreshing the page preserves the filter state
- [ ] Layout is responsive — cards stack vertically on mobile

### Test with Both Repos

**Offerletr (healthy):**
- Health score: 100.0% (green)
- Boundaries: 10/10 clean (all green checks)
- Violations: 0 errors, 1 warning
- Violation overview: 1 rule row (role_expectation)
- Violations detail: 1 row

**Langchain-core (unhealthy):**
- Health score: 99.09% (green, just above 99%)
- Boundaries: 3/8 clean, 5/8 breached (mix of checks and X marks)
- Violations: 41 errors, 120 warnings
- Violation overview: multiple rule rows with diverse connection types
- Violations detail: 161 rows with pagination

---

## Execution Prompt

```
Implement Phase 3C of the architecture dashboard plan. You are creating the layout orchestrator that wires all components together. This is the integration phase.

READ THESE FILES FIRST for patterns:
- portcullis_ui/src/components/dashboard/dashboard-layout.tsx — layout orchestration pattern with useSearch, useNavigate, filter state management
- portcullis_ui/src/routes/architecture.tsx — the route file with ArchitectureSearch type (Phase 2)
- portcullis_ui/src/lib/queries/architecture-queries.ts — query options to use (Phase 2)
- portcullis_ui/src/lib/mock-data/architecture-reports.ts — MOCK_REPO_NAMES import (Phase 1)
- portcullis_ui/plans/architecture-dashboard/05-layout-orchestrator.md — THIS plan

Also read all existing architecture components (Phase 3A + 3B) to understand their props:
- portcullis_ui/src/components/architecture/architecture-dashboard-header.tsx
- portcullis_ui/src/components/architecture/health-score-card.tsx
- portcullis_ui/src/components/architecture/violation-count-card.tsx
- portcullis_ui/src/components/architecture/boundary-summary-table.tsx
- portcullis_ui/src/components/architecture/violation-overview-table.tsx
- portcullis_ui/src/components/architecture/dependency-hotspots-table.tsx
- portcullis_ui/src/components/architecture/violations-detail-table.tsx

CREATE (or replace stub):
portcullis_ui/src/components/architecture/architecture-dashboard-layout.tsx

This component:
- Uses useSearch({ from: "/architecture" }) and useNavigate({ from: "/architecture" })
- Defaults repo to MOCK_REPO_NAMES[0] if not in URL
- Fetches report via useQuery(architectureReportQueryOptions(repoName))
- Fetches repo list via useQuery(architectureRepoListQueryOptions()) 
- Manages selectedRule and fileFilter via URL search params (navigate with replace: true)
- Passes data slices to each child component
- Grid layout matching the wireframe: [card | table | card] → [table | table] → [table]
- data-testid="architecture-dashboard-layout"

When user selects a new repo, clear selectedRule and fileFilter.
When user clicks a rule in ViolationOverview, set selectedRule in URL.
When user types in file search, update fileFilter in URL.

VERIFY after creation:
- Run: cd portcullis_ui && npx tsc --noEmit
- Run: cd portcullis_ui && npx biome check src/components/architecture/architecture-dashboard-layout.tsx
- Start dev server and navigate to /architecture — verify the full page renders without errors
```
