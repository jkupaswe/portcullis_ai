# Phase 3A: Header, Cards & Badges

## Objective

Build the header bar, two metric cards (Health Score, Violation Count), and the reusable connection type badge component. These are the "CEO level" top-of-page elements plus the visual primitive (badge) used across all tables.

## Dependencies

- **Phase 1 complete**: `src/types/architecture.ts` must exist for type imports and `CONNECTION_TYPE_INFO`.

## Can Parallelize With

- Phase 2 (Query Layer & Route)
- Phase 3B (TanStack Tables)

## Files to Create

1. `src/components/architecture/architecture-dashboard-header.tsx`
2. `src/components/architecture/health-score-card.tsx`
3. `src/components/architecture/violation-count-card.tsx`
4. `src/components/architecture/connection-type-badge.tsx`

---

## Step 1: Connection Type Badge (`connection-type-badge.tsx`)

This is the visual primitive used everywhere — in violation tables, hotspot tables, and detail views. Build it first.

### Props
```typescript
interface ConnectionTypeBadgeProps {
  /** Raw connection type from engine (e.g., "INSTANTIATION") */
  type: ConnectionType;
  /** Additional CSS classes */
  className?: string;
}
```

### Behavior
- Looks up `CONNECTION_TYPE_INFO[type]` to get label, severity, colors
- Renders a shadcn `Badge` component with:
  - Human-readable label (e.g., "Creates instance" not "INSTANTIATION")
  - Background color from the severity tier
  - Text color from the severity tier
  - Dark mode support via Tailwind dark: prefix classes

### Colors (from spec section 5 and overview)
| Connection Type | Badge Color | Tailwind Classes |
|----------------|------------|-----------------|
| INSTANTIATION | Red | `bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400` |
| CALL | Orange | `bg-orange-100 text-orange-700 dark:bg-orange-900/30 dark:text-orange-400` |
| ATTRIBUTE_ACCESS | Amber | `bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400` |
| PARAMETER_TYPE | Blue | `bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400` |
| RETURN_TYPE | Blue | `bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400` |
| TYPE_REFERENCE / REFERENCE | Light Blue | `bg-sky-100 text-sky-700 dark:bg-sky-900/30 dark:text-sky-400` |
| IMPORTS / IMPORT | Gray | `bg-gray-100 text-gray-600 dark:bg-gray-800/30 dark:text-gray-400` |

### Reference
Follow the pattern from `src/components/dashboard/risk-badge.tsx` which uses `Badge` + color constants.

---

## Step 2: Health Score Card (`health-score-card.tsx`)

### Props
```typescript
interface HealthScoreCardProps {
  /** Health score percentage (0-100) */
  score: number;
  /** Total nodes analyzed */
  totalNodes: number;
  /** Total edges analyzed */
  totalEdges: number;
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Behavior
- Displays the score as a large number with `%` suffix (e.g., "99.7%")
- Color-coded based on thresholds:
  - Green (`text-green-600`) if score ≥ 99
  - Amber (`text-amber-600`) if score ≥ 95 and < 99
  - Red (`text-red-600`) if score < 95
- Subtext: "{totalNodes} nodes · {totalEdges} edges analyzed"
- Uses shadcn `Card` component
- Follow `StatCard` pattern from `src/components/dashboard/stat-card.tsx`
- Include `data-testid="health-score-card"` and `data-testid="health-score-value"`
- Support loading state with `Skeleton` component

---

## Step 3: Violation Count Card (`violation-count-card.tsx`)

### Props
```typescript
interface ViolationCountCardProps {
  /** Number of error-severity violations */
  errors: number;
  /** Number of warning-severity violations */
  warnings: number;
  /** Whether data is loading */
  isLoading?: boolean;
}
```

### Behavior
- Title: "Total Violations"
- Large number showing `errors + warnings`
- Below: two shadcn `Badge` components:
  - Red badge: "{errors} errors"
  - Amber badge: "{warnings} warnings"
- If total is 0, show "0" in green
- Uses shadcn `Card` + `Badge` components
- Include `data-testid="violation-count-card"` and `data-testid="violation-count-value"`
- Support loading state with `Skeleton`

---

## Step 4: Dashboard Header (`architecture-dashboard-header.tsx`)

### Props
```typescript
interface ArchitectureDashboardHeaderProps {
  /** Currently selected repo name */
  currentRepo: string;
  /** List of available repo names */
  repoList: string[];
  /** Callback when repo selection changes */
  onRepoChange: (repo: string) => void;
  /** Current file search filter value */
  fileFilter?: string;
  /** Callback when file search changes */
  onFileFilterChange: (value: string) => void;
}
```

### Behavior
- Left: "Portcullis AI" title text
- Center-right: Repo selector — shadcn `Select` dropdown showing available repos
- Right: File search — shadcn `Input` component for file path search
- Follow layout pattern from `src/components/dashboard/dashboard-header.tsx`
- Include `data-testid="architecture-header"`

---

## Verification

### Automated
```bash
cd portcullis_ui
npx tsc --noEmit
npx biome check src/components/architecture/connection-type-badge.tsx src/components/architecture/health-score-card.tsx src/components/architecture/violation-count-card.tsx src/components/architecture/architecture-dashboard-header.tsx
```

### Manual Checklist

- [ ] `ConnectionTypeBadge` renders correct label for each of the 9 connection types
- [ ] `ConnectionTypeBadge` shows correct color (red for INSTANTIATION, gray for IMPORTS, etc.)
- [ ] `HealthScoreCard` shows green for score=100, amber for score=97, red for score=90
- [ ] `HealthScoreCard` displays loading skeleton when `isLoading=true`
- [ ] `ViolationCountCard` shows "0" in green when errors=0, warnings=0
- [ ] `ViolationCountCard` shows red badge with error count and amber badge with warning count
- [ ] `ArchitectureDashboardHeader` shows repo dropdown and file search input
- [ ] All components have proper `data-testid` attributes

---

## Execution Prompt

```
Implement Phase 3A of the architecture dashboard plan. You are creating the header, metric cards, and connection type badge components. These are presentational components — they receive data via props and render UI.

READ THESE FILES FIRST for patterns and components to reuse:
- portcullis_ui/src/components/dashboard/stat-card.tsx — StatCard pattern to follow for health score and violation count cards
- portcullis_ui/src/components/dashboard/risk-badge.tsx — colored Badge pattern to follow for connection type badge
- portcullis_ui/src/components/dashboard/dashboard-header.tsx — header layout pattern
- portcullis_ui/src/components/ui/card.tsx — shadcn Card primitives
- portcullis_ui/src/components/ui/badge.tsx — shadcn Badge primitives
- portcullis_ui/src/components/ui/select.tsx — shadcn Select for repo dropdown
- portcullis_ui/src/components/ui/input.tsx — shadcn Input for file search
- portcullis_ui/src/components/ui/skeleton.tsx — Skeleton for loading states
- portcullis_ui/src/types/architecture.ts — types including ConnectionType, CONNECTION_TYPE_INFO (created in Phase 1)
- portcullis_ui/plans/architecture-dashboard/03-header-cards-badges.md — THIS plan

CREATE these 4 files:

1. portcullis_ui/src/components/architecture/connection-type-badge.tsx
   - Import Badge from @/components/ui/badge
   - Import ConnectionType, CONNECTION_TYPE_INFO from @/types/architecture
   - Import cn from @/lib/utils
   - Props: { type: ConnectionType, className?: string }
   - Look up CONNECTION_TYPE_INFO[type] for label and colors
   - Render Badge with human label, severity color classes, dark mode support
   - data-testid="connection-type-badge-{type}"

2. portcullis_ui/src/components/architecture/health-score-card.tsx
   - Import Card, CardContent, CardHeader, CardTitle from @/components/ui/card
   - Import Skeleton from @/components/ui/skeleton
   - Props: { score: number, totalNodes: number, totalEdges: number, isLoading?: boolean }
   - Large score display with % suffix, color-coded (green ≥99, amber ≥95, red <95)
   - Subtext with node/edge counts
   - data-testid="health-score-card" and data-testid="health-score-value"

3. portcullis_ui/src/components/architecture/violation-count-card.tsx
   - Import Card, Badge, Skeleton
   - Props: { errors: number, warnings: number, isLoading?: boolean }
   - Title "Total Violations", large total number
   - Two badges below: red for errors, amber for warnings
   - Green text if total is 0
   - data-testid="violation-count-card" and data-testid="violation-count-value"

4. portcullis_ui/src/components/architecture/architecture-dashboard-header.tsx
   - Import Select components, Input from shadcn
   - Props: { currentRepo, repoList, onRepoChange, fileFilter?, onFileFilterChange }
   - Left: "Portcullis AI" title
   - Right: repo selector Select dropdown + file search Input
   - data-testid="architecture-header"

VERIFY after creation:
- Run: cd portcullis_ui && npx tsc --noEmit
- Run: cd portcullis_ui && npx biome check src/components/architecture/
```
