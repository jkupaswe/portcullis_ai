# Phase 3B: TanStack Tables

## Objective

Build all four TanStack Tables: Boundary Summary, Violation Overview, Dependency Hotspots, and Violations Detail. These tables use the full `@tanstack/react-table` API with `useReactTable`, typed column definitions, sorting, and filtering — a step up from the current codebase which only uses shadcn HTML table wrappers.

## Dependencies

- **Phase 1 complete**: `src/types/architecture.ts` must exist for types
- **`connection-type-badge.tsx` from Phase 3A**: The Violations Detail table uses this badge. If not available yet, create inline color logic as a fallback — but the badge version is preferred.

## Can Parallelize With

- Phase 2 (Query Layer & Route)
- Phase 3A (Header, Cards & Badges)

## Files to Create

1. `src/components/architecture/boundary-summary-table.tsx`
2. `src/components/architecture/violation-overview-table.tsx`
3. `src/components/architecture/dependency-hotspots-table.tsx`
4. `src/components/architecture/violations-detail-table.tsx`

---

## TanStack Table Pattern

All four tables follow this pattern (new to this codebase):

```typescript
import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  getFilteredRowModel,  // if filterable
  getPaginationRowModel,  // if paginated
  flexRender,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

// 1. Define columns as ColumnDef<DataType>[]
// 2. Create table instance with useReactTable({ data, columns, getCoreRowModel(), ... })
// 3. Render using shadcn Table primitives + flexRender
```

Use the shadcn `Table` HTML wrappers from `src/components/ui/table.tsx` for the DOM structure, but drive everything through `useReactTable` for sorting/filtering/pagination logic.

---

## Step 1: Boundary Summary Table (`boundary-summary-table.tsx`)

### Props
```typescript
interface BoundarySummaryTableProps {
  /** Boundary data from the report */
  boundaries: Boundary[];
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Columns
| Column | Accessor | Render |
|--------|----------|--------|
| Status | `status` | Green check icon (`✓`) if "clean", red X icon (`✗`) if "breached" |
| Direction | computed | `"{from_layer} → {to_layer}"` |
| Severity | `severity` | Badge: red for "error", amber for "warning" |
| Edge Count | `edge_count` | Number, bold if > 0 |

### Features
- Sortable by status (breached first), severity, edge_count
- Wrapped in a shadcn `Card` with title "Boundary Summary"
- `data-testid="boundary-summary-table"`
- Show count summary: "{clean}/{total} boundaries proven clean"

---

## Step 2: Violation Overview Table (`violation-overview-table.tsx`)

### Props
```typescript
interface ViolationOverviewTableProps {
  /** Violation breakdown by rule from the report */
  rules: ViolationBreakdownRule[];
  /** Currently selected rule ID (for highlight) */
  selectedRule?: string;
  /** Callback when a rule row is clicked */
  onRuleSelect: (ruleId: string | undefined) => void;
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Columns
| Column | Accessor | Render |
|--------|----------|--------|
| Rule | `rule_detail` | Formatted rule text |
| Forbidden Direction | `forbidden_direction` | Text like "schema → service" or "—" if null |
| Severity | `severity` | Badge: red for "error", amber for "warning" |
| Total | `count` | Number |
| Connection type breakdown | `by_connection_type` | Dynamic sub-columns showing count per type that exists in the data |

### Features
- Sortable by severity, count
- **Clickable rows**: clicking a row calls `onRuleSelect(rule.id)`. Clicking the same row again calls `onRuleSelect(undefined)` to clear selection.
- Selected row is visually highlighted (bg-accent or similar)
- Wrapped in a shadcn `Card` with title "Violation Overview"
- `data-testid="violation-overview-table"`

### Connection Type Breakdown Columns
The `by_connection_type` field is `Record<string, number>`. Dynamically generate columns for each unique connection type across all rules. Use `ConnectionTypeBadge` label as column header. Show count per cell, or "—" if that type doesn't exist for that rule.

---

## Step 3: Dependency Hotspots Table (`dependency-hotspots-table.tsx`)

### Props
```typescript
interface DependencyHotspotsTableProps {
  /** Hotspot data from the report */
  hotspots: Hotspot[];
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Columns
| Column | Accessor | Render |
|--------|----------|--------|
| Direction | computed | `"{from_layer} → {to_layer}"` |
| Connection Count | `edge_count` | Number |
| Dominant Type | computed | The connection type with the highest count in `by_connection_type`, rendered as `ConnectionTypeBadge` |
| Assessment | `assessment` | Badge: green for "expected", amber for "monitor", red for "violation" |

### Features
- Show only top 7 entries (sorted by `edge_count` descending)
- Sortable by edge_count, assessment
- Wrapped in a shadcn `Card` with title "Dependency Hotspots"
- `data-testid="dependency-hotspots-table"`

### Dominant Type Calculation
```typescript
function getDominantConnectionType(byType: Record<string, number>): string | null {
  const entries = Object.entries(byType);
  if (entries.length === 0) return null;
  return entries.reduce((a, b) => (a[1] > b[1] ? a : b))[0];
}
```

---

## Step 4: Violations Detail Table (`violations-detail-table.tsx`)

This is the main developer-level table — the largest and most feature-rich.

### Props
```typescript
interface ViolationsDetailTableProps {
  /** All violations from the report */
  violations: Violation[];
  /** Rule ID to filter by (from Violation Overview click) */
  selectedRule?: string;
  /** File path search filter */
  fileFilter?: string;
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Columns
| Column | Accessor | Render |
|--------|----------|--------|
| Source | `source_function` | Function name, with `source_layer` as subtle label above |
| Target | `target_function` | Function name (or "—" if null), with `target_layer` as subtle label above |
| Connection Type | `connection_type` | `ConnectionTypeBadge` component (or "—" if null) |
| Severity | `severity` | Badge: red "error", amber "warning" |
| Line | `line` | Number or "—" if null |
| Description | `message` | Truncated to ~60 chars in table |

### Features
- **Sorting**: sortable on all columns via TanStack Table's `getSortedRowModel()`
- **Filtering**: 
  - Filter by `selectedRule` (matches `rule_detail`)
  - Filter by `fileFilter` (substring match on `source_file` or `target_file`)
  - Both filters applied simultaneously
- **Pagination**: 20 rows per page, with Previous/Next buttons
- **Expandable rows**: clicking a row expands it to show:
  - Full file path: `source_file` → `target_file`
  - Line number
  - Rule detail: `rule_detail`
  - Remediation: looked up from `REMEDIATION_BY_CONNECTION_TYPE[connection_type]`
- Wrapped in a shadcn `Card` with title "Violations"
- Active filters shown as dismissible badges below the title
- `data-testid="violations-detail-table"`

### Filtering Logic
```typescript
// Pre-filter violations before passing to TanStack Table
const filteredViolations = useMemo(() => {
  let result = violations;
  if (selectedRule) {
    result = result.filter(v => v.rule_detail === selectedRule);
  }
  if (fileFilter) {
    const lower = fileFilter.toLowerCase();
    result = result.filter(v =>
      v.source_file.toLowerCase().includes(lower) ||
      (v.target_file?.toLowerCase().includes(lower) ?? false)
    );
  }
  return result;
}, [violations, selectedRule, fileFilter]);
```

### Expandable Row Pattern
Follow the pattern from `src/components/dashboard/audit-log-table.tsx` which uses a `useState<Record<string, boolean>>` to track expanded rows and renders an extra `<TableRow>` with `colSpan` when expanded.

---

## Verification

### Automated
```bash
cd portcullis_ui
npx tsc --noEmit
npx biome check src/components/architecture/boundary-summary-table.tsx src/components/architecture/violation-overview-table.tsx src/components/architecture/dependency-hotspots-table.tsx src/components/architecture/violations-detail-table.tsx
```

### Manual Checklist

- [ ] **Boundary Summary**: Renders correct number of rows matching `boundaries.length`
- [ ] **Boundary Summary**: Clean boundaries show green check, breached show red X
- [ ] **Boundary Summary**: Sortable by clicking column headers
- [ ] **Violation Overview**: Renders one row per rule in `violation_breakdown_by_rule`
- [ ] **Violation Overview**: Shows dynamic connection type columns
- [ ] **Violation Overview**: Clicking a row highlights it and emits `onRuleSelect`
- [ ] **Violation Overview**: Clicking same row again deselects (calls `onRuleSelect(undefined)`)
- [ ] **Hotspots**: Shows top 7 entries by edge count
- [ ] **Hotspots**: Dominant connection type shows correct `ConnectionTypeBadge`
- [ ] **Hotspots**: Assessment badges are color-coded (green/amber/red)
- [ ] **Violations Detail**: Default view shows all violations paginated (20/page)
- [ ] **Violations Detail**: Setting `selectedRule` filters to matching violations
- [ ] **Violations Detail**: File filter narrows results by source/target file path
- [ ] **Violations Detail**: Both filters combine correctly
- [ ] **Violations Detail**: Clicking a row expands to show full file path + remediation
- [ ] **Violations Detail**: Expanded row shows correct `REMEDIATION_BY_CONNECTION_TYPE` text
- [ ] **Violations Detail**: Pagination works (Previous/Next buttons)
- [ ] **Violations Detail**: Column sorting works

---

## Execution Prompt

```
Implement Phase 3B of the architecture dashboard plan. You are creating 4 TanStack Table components for the architecture dashboard. These tables use the FULL @tanstack/react-table API (useReactTable, ColumnDef, getCoreRowModel, getSortedRowModel, etc.) — not just the shadcn Table HTML wrappers.

READ THESE FILES FIRST for patterns and available components:
- portcullis_ui/src/components/dashboard/audit-log-table.tsx — expandable row pattern, pagination, card wrapper (but note: this does NOT use useReactTable — you'll upgrade the pattern)
- portcullis_ui/src/components/ui/table.tsx — shadcn Table primitives (Table, TableBody, TableCell, TableHead, TableHeader, TableRow) — use these for rendering
- portcullis_ui/src/components/ui/card.tsx — Card, CardContent, CardHeader, CardTitle
- portcullis_ui/src/components/ui/badge.tsx — Badge component
- portcullis_ui/src/components/ui/button.tsx — Button for pagination
- portcullis_ui/src/components/ui/skeleton.tsx — Skeleton for loading states
- portcullis_ui/src/types/architecture.ts — Boundary, Violation, Hotspot, ViolationBreakdownRule, ConnectionType, CONNECTION_TYPE_INFO, REMEDIATION_BY_CONNECTION_TYPE (Phase 1)
- portcullis_ui/src/components/architecture/connection-type-badge.tsx — ConnectionTypeBadge component (Phase 3A) — if this file exists, import and use it; if not, inline the badge rendering using CONNECTION_TYPE_INFO
- portcullis_ui/plans/architecture-dashboard/04-tanstack-tables.md — THIS plan

CREATE these 4 files:

1. portcullis_ui/src/components/architecture/boundary-summary-table.tsx
   - useReactTable with getCoreRowModel, getSortedRowModel
   - 4 columns: Status (check/X icon), Direction (from → to), Severity (badge), Edge Count
   - Sortable columns, Card wrapper, data-testid="boundary-summary-table"
   - Summary line: "N/M boundaries proven clean"

2. portcullis_ui/src/components/architecture/violation-overview-table.tsx
   - useReactTable with getCoreRowModel, getSortedRowModel
   - Columns: Rule, Forbidden Direction, Severity, Total, plus dynamic per-connection-type count columns
   - Clickable rows with onRuleSelect callback, selected row highlighted
   - Card wrapper, data-testid="violation-overview-table"

3. portcullis_ui/src/components/architecture/dependency-hotspots-table.tsx
   - useReactTable with getCoreRowModel, getSortedRowModel
   - Top 7 by edge_count, columns: Direction, Connection Count, Dominant Type (ConnectionTypeBadge), Assessment (colored badge)
   - Card wrapper, data-testid="dependency-hotspots-table"

4. portcullis_ui/src/components/architecture/violations-detail-table.tsx
   - useReactTable with getCoreRowModel, getSortedRowModel, getPaginationRowModel
   - 6 columns: Source, Target, Connection Type, Severity, Line, Description
   - Pre-filtered by selectedRule and fileFilter props (useMemo)
   - Expandable rows showing file paths + remediation (from REMEDIATION_BY_CONNECTION_TYPE)
   - Active filter badges with dismiss buttons
   - Pagination (20/page) with Previous/Next
   - Card wrapper, data-testid="violations-detail-table"

IMPORTANT PATTERN — use flexRender for all cell rendering:
```tsx
{table.getHeaderGroups().map(headerGroup => (
  <TableRow key={headerGroup.id}>
    {headerGroup.headers.map(header => (
      <TableHead key={header.id}>
        {flexRender(header.column.columnDef.header, header.getContext())}
      </TableHead>
    ))}
  </TableRow>
))}
```

VERIFY after creation:
- Run: cd portcullis_ui && npx tsc --noEmit
- Run: cd portcullis_ui && npx biome check src/components/architecture/
```
