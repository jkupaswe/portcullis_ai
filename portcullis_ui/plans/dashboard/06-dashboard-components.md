# Step 06: Dashboard Components

## Objective

Build all dashboard UI components with loading states, proper styling, and data-testid attributes for testing.

## Component Priority Order

1. **AuditLogTable** — Main data table with expandable rows
2. **OverridesPanel** — Recent overrides list
3. **RiskDistributionBar** — Recharts horizontal stacked bar
4. **StatsRow / StatCard** — Summary metric cards
5. **HotspotsPanel** — File hotspot rankings

## Architecture

```
src/components/dashboard/
├── index.ts                    # Barrel exports
├── dashboard-layout.tsx        # Main layout (from Step 05)
├── dashboard-header.tsx        # Header (from Step 05)
├── stat-card.tsx              # Individual stat card
├── stats-row.tsx              # Row of 4 stat cards
├── risk-distribution-bar.tsx  # Recharts stacked bar
├── hotspots-panel.tsx         # File hotspot list
├── overrides-panel.tsx        # Recent overrides list
├── audit-log-table.tsx        # Main data table
├── audit-log-filters.tsx      # Filter controls for table
├── audit-log-row.tsx          # Expandable table row
└── risk-badge.tsx             # Reusable risk level badge
```

## Implementation

### 1. Risk Badge (`src/components/dashboard/risk-badge.tsx`)

```tsx
import { Badge } from "@/components/ui/badge";
import { RISK_LEVEL_COLORS } from "@/lib/constants/dashboard";
import type { RiskLevel } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface RiskBadgeProps {
  /** The risk level to display */
  level: RiskLevel;
  /** Whether to show the emoji prefix */
  showEmoji?: boolean;
  /** Additional CSS classes */
  className?: string;
}

/**
 * A badge component that displays a risk level with appropriate coloring.
 * 
 * @example
 * ```tsx
 * <RiskBadge level="high" showEmoji />
 * // Renders: 🟠 HIGH
 * ```
 */
export function RiskBadge({ level, showEmoji = true, className }: RiskBadgeProps) {
  const colors = RISK_LEVEL_COLORS[level];

  return (
    <Badge
      variant="outline"
      className={cn(
        colors.background,
        colors.text,
        colors.border,
        "font-medium uppercase",
        className
      )}
      data-testid={`risk-badge-${level}`}
    >
      {showEmoji && <span className="mr-1">{colors.emoji}</span>}
      {level}
    </Badge>
  );
}
```

### 2. Action Badge (`src/components/dashboard/action-badge.tsx`)

```tsx
import { Badge } from "@/components/ui/badge";
import { ACTION_TYPE_COLORS } from "@/lib/constants/dashboard";
import type { ActionType } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface ActionBadgeProps {
  /** The action type to display */
  action: ActionType;
  /** Additional CSS classes */
  className?: string;
}

/**
 * A badge component that displays an action type with appropriate coloring.
 * OVERRIDE uses blue to distinguish from risk colors.
 */
export function ActionBadge({ action, className }: ActionBadgeProps) {
  const colors = ACTION_TYPE_COLORS[action];

  return (
    <Badge
      variant="outline"
      className={cn(
        colors.background,
        colors.text,
        colors.border,
        "font-medium uppercase",
        className
      )}
      data-testid={`action-badge-${action}`}
    >
      {action}
    </Badge>
  );
}
```

### 3. Stat Card (`src/components/dashboard/stat-card.tsx`)

```tsx
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

interface StatCardProps {
  /** Title displayed at the top of the card */
  title: string;
  /** Main value to display (large text) */
  value: string | number;
  /** Subtext displayed below the value */
  subtext?: string;
  /** Whether data is loading */
  isLoading?: boolean;
  /** Test ID for Playwright */
  testId: string;
}

/**
 * A card component for displaying a single dashboard statistic.
 */
export function StatCard({
  title,
  value,
  subtext,
  isLoading = false,
  testId,
}: StatCardProps) {
  return (
    <Card data-testid={testId}>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="space-y-2">
            <Skeleton className="h-8 w-20" data-testid={`${testId}-skeleton`} />
            {subtext && <Skeleton className="h-4 w-16" />}
          </div>
        ) : (
          <>
            <div 
              className="text-2xl font-bold"
              data-testid={`${testId}-value`}
            >
              {value}
            </div>
            {subtext && (
              <p 
                className="text-xs text-muted-foreground mt-1"
                data-testid={`${testId}-subtext`}
              >
                {subtext}
              </p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
```

### 4. Stats Row (`src/components/dashboard/stats-row.tsx`)

```tsx
import { useQuery } from "@tanstack/react-query";

import { StatCard } from "./stat-card";
import { dashboardStatsQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardFilters } from "@/types/dashboard";

interface StatsRowProps {
  /** Current filter state for the dashboard */
  filters: DashboardFilters;
}

/**
 * Row of 4 summary statistic cards for the dashboard.
 * Displays: Changes Analyzed, Override Rate, HIGH/CRITICAL count, Blocks Accepted.
 */
export function StatsRow({ filters }: StatsRowProps) {
  const { data, isLoading } = useQuery(
    dashboardStatsQueryOptions({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels,
      actionTypes: filters.actionTypes,
      fileFilter: filters.fileFilter,
    })
  );

  /** Get the time range label for subtext */
  const timeRangeLabel = {
    "24h": "last 24 hours",
    "7d": "this week",
    "30d": "this month",
  }[filters.timeRange];

  return (
    <div 
      className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
      data-testid="stats-row"
    >
      <StatCard
        title="Changes Analyzed"
        value={data?.changesAnalyzed ?? 0}
        subtext={timeRangeLabel}
        isLoading={isLoading}
        testId="stat-changes-analyzed"
      />
      <StatCard
        title="Override Rate"
        value={`${Math.round(data?.overrideRate ?? 0)}%`}
        subtext={`${data?.overridesCount ?? 0} of ${data?.blocksTotal ?? 0} blocks`}
        isLoading={isLoading}
        testId="stat-override-rate"
      />
      <StatCard
        title="HIGH / CRITICAL"
        value={(data?.highCount ?? 0) + (data?.criticalCount ?? 0)}
        subtext={`${data?.highCount ?? 0} HIGH, ${data?.criticalCount ?? 0} CRITICAL`}
        isLoading={isLoading}
        testId="stat-high-critical"
      />
      <StatCard
        title="Blocks Accepted"
        value={data?.blocksAccepted ?? 0}
        subtext="risky changes stopped"
        isLoading={isLoading}
        testId="stat-blocks-accepted"
      />
    </div>
  );
}
```

### 5. Risk Distribution Bar (`src/components/dashboard/risk-distribution-bar.tsx`)

```tsx
import { useQuery } from "@tanstack/react-query";
import {
  BarChart,
  Bar,
  XAxis,
  ResponsiveContainer,
  Cell,
  LabelList,
} from "recharts";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { riskDistributionQueryOptions } from "@/lib/queries/dashboard-queries";
import { RISK_LEVEL_COLORS } from "@/lib/constants/dashboard";
import type { DashboardFilters, RiskLevel } from "@/types/dashboard";

interface RiskDistributionBarProps {
  /** Current filter state for the dashboard */
  filters: DashboardFilters;
}

/** Order of risk levels from left to right in the chart */
const RISK_LEVEL_ORDER: RiskLevel[] = ["low", "medium", "high", "critical"];

/**
 * Horizontal stacked bar chart showing the distribution of risk levels.
 * Non-interactive, provides at-a-glance view of risk distribution.
 */
export function RiskDistributionBar({ filters }: RiskDistributionBarProps) {
  const { data, isLoading } = useQuery(
    riskDistributionQueryOptions({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels,
      actionTypes: filters.actionTypes,
      fileFilter: filters.fileFilter,
    })
  );

  if (isLoading) {
    return (
      <Card data-testid="risk-distribution-loading">
        <CardContent className="py-4">
          <Skeleton className="h-12 w-full" />
        </CardContent>
      </Card>
    );
  }

  if (!data || data.total === 0) {
    return (
      <Card data-testid="risk-distribution-empty">
        <CardContent className="py-4 text-center text-muted-foreground">
          No events in the selected time range
        </CardContent>
      </Card>
    );
  }

  /** Transform data for Recharts horizontal stacked bar */
  const chartData = RISK_LEVEL_ORDER.map((level) => ({
    name: level,
    value: data[level],
    percentage: Math.round((data[level] / data.total) * 100),
    fill: RISK_LEVEL_COLORS[level].fill,
  }));

  return (
    <Card data-testid="risk-distribution-chart">
      <CardContent className="py-4">
        <div className="flex items-center gap-4 flex-wrap">
          {chartData.map((item) => (
            <div
              key={item.name}
              className="flex items-center gap-2"
              data-testid={`risk-dist-${item.name}`}
            >
              <span>{RISK_LEVEL_COLORS[item.name as RiskLevel].emoji}</span>
              <span className="font-medium uppercase text-sm">{item.name}:</span>
              <span className="text-sm">
                {item.value} ({item.percentage}%)
              </span>
            </div>
          ))}
        </div>

        <div className="mt-4 h-8" data-testid="risk-distribution-bar">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={[{ name: "distribution", ...Object.fromEntries(chartData.map(d => [d.name, d.value])) }]}
              layout="vertical"
              margin={{ top: 0, right: 0, bottom: 0, left: 0 }}
            >
              <XAxis type="number" hide />
              {RISK_LEVEL_ORDER.map((level) => (
                <Bar
                  key={level}
                  dataKey={level}
                  stackId="a"
                  fill={RISK_LEVEL_COLORS[level].fill}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}
```

### 6. Hotspots Panel (`src/components/dashboard/hotspots-panel.tsx`)

```tsx
import { useQuery } from "@tanstack/react-query";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { hotspotsQueryOptions } from "@/lib/queries/dashboard-queries";
import { HOTSPOT_STATUS } from "@/lib/constants/dashboard";
import type { DashboardFilters, FileHotspot } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface HotspotsPanelProps {
  /** Current filter state for the dashboard */
  filters: DashboardFilters;
  /** Callback when a file is clicked */
  onFileClick: (filePath: string) => void;
}

/**
 * Panel showing files ranked by HIGH/CRITICAL event count.
 * Clicking a file filters the audit log to that file.
 */
export function HotspotsPanel({ filters, onFileClick }: HotspotsPanelProps) {
  const { data, isLoading } = useQuery(
    hotspotsQueryOptions({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels,
      actionTypes: filters.actionTypes,
    })
  );

  return (
    <Card data-testid="hotspots-panel">
      <CardHeader className="pb-3">
        <CardTitle className="text-lg">Hotspots</CardTitle>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="space-y-3">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton 
                key={i} 
                className="h-8 w-full" 
                data-testid={`hotspot-skeleton-${i}`}
              />
            ))}
          </div>
        ) : data && data.length > 0 ? (
          <div className="space-y-2">
            {data.map((hotspot) => (
              <HotspotRow
                key={hotspot.filePath}
                hotspot={hotspot}
                onClick={() => onFileClick(hotspot.filePath)}
              />
            ))}
          </div>
        ) : (
          <p 
            className="text-muted-foreground text-sm"
            data-testid="hotspots-empty"
          >
            No files with events in this time range
          </p>
        )}
      </CardContent>
    </Card>
  );
}

interface HotspotRowProps {
  hotspot: FileHotspot;
  onClick: () => void;
}

/**
 * A single row in the hotspots panel.
 */
function HotspotRow({ hotspot, onClick }: HotspotRowProps) {
  const statusConfig = HOTSPOT_STATUS[hotspot.status];
  
  /** Extract just the filename for display */
  const fileName = hotspot.filePath.split("/").pop() ?? hotspot.filePath;

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "w-full flex items-center justify-between p-2 rounded-md",
        "hover:bg-accent transition-colors text-left",
        "focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2"
      )}
      data-testid={`hotspot-row-${fileName}`}
    >
      <span className="font-mono text-sm truncate flex-1" title={hotspot.filePath}>
        {fileName}
      </span>
      <span className="flex items-center gap-2 ml-2">
        <span>{statusConfig.emoji}</span>
        <span className="text-sm text-muted-foreground">
          {hotspot.highCriticalCount}
        </span>
      </span>
    </button>
  );
}
```

### 7. Overrides Panel (`src/components/dashboard/overrides-panel.tsx`)

```tsx
import { useQuery } from "@tanstack/react-query";
import { formatDistanceToNow } from "date-fns";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { RiskBadge } from "./risk-badge";
import { recentOverridesQueryOptions } from "@/lib/queries/dashboard-queries";
import type { DashboardFilters, RiskEvent } from "@/types/dashboard";

interface OverridesPanelProps {
  /** Current filter state for the dashboard */
  filters: DashboardFilters;
}

/**
 * Panel showing the 5 most recent override events.
 */
export function OverridesPanel({ filters }: OverridesPanelProps) {
  const { data, isLoading } = useQuery(
    recentOverridesQueryOptions({
      timeRange: filters.timeRange,
      riskLevels: filters.riskLevels,
      fileFilter: filters.fileFilter,
    })
  );

  return (
    <Card data-testid="overrides-panel">
      <CardHeader className="pb-3">
        <CardTitle className="text-lg">Recent Overrides</CardTitle>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="space-y-3">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton 
                key={i} 
                className="h-16 w-full" 
                data-testid={`override-skeleton-${i}`}
              />
            ))}
          </div>
        ) : data && data.length > 0 ? (
          <div className="space-y-3">
            {data.map((event) => (
              <OverrideRow key={event.id} event={event} />
            ))}
          </div>
        ) : (
          <p 
            className="text-muted-foreground text-sm"
            data-testid="overrides-empty"
          >
            No overrides in this time range
          </p>
        )}
      </CardContent>
    </Card>
  );
}

interface OverrideRowProps {
  event: RiskEvent;
}

/**
 * A single row in the overrides panel.
 */
function OverrideRow({ event }: OverrideRowProps) {
  /** Extract just the filename for display */
  const fileName = event.primaryFile.split("/").pop() ?? event.primaryFile;

  /** Format the timestamp as relative time */
  const timeAgo = formatDistanceToNow(event.timestamp, { addSuffix: true });

  return (
    <div 
      className="p-3 rounded-md border bg-blue-50 dark:bg-blue-950/50 border-blue-200 dark:border-blue-800"
      data-testid={`override-row-${event.id}`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">{timeAgo}</span>
        <span className="font-mono text-sm truncate flex-1" title={event.primaryFile}>
          {fileName}
        </span>
        <RiskBadge level={event.riskLevel} showEmoji />
      </div>
      {event.overrideReason && (
        <p className="text-sm mt-2 text-muted-foreground line-clamp-2">
          "{event.overrideReason}"
        </p>
      )}
    </div>
  );
}
```

### 8. Audit Log Table (`src/components/dashboard/audit-log-table.tsx`)

```tsx
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  useReactTable,
  getCoreRowModel,
  getExpandedRowModel,
  flexRender,
  type ExpandedState,
} from "@tanstack/react-table";
import { ChevronDown, ChevronRight, X } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import { RiskBadge } from "./risk-badge";
import { ActionBadge } from "./action-badge";
import { AuditLogFilters } from "./audit-log-filters";
import { auditLogQueryOptions } from "@/lib/queries/dashboard-queries";
import { AUDIT_LOG_PAGE_SIZE, ACTION_TYPE_COLORS } from "@/lib/constants/dashboard";
import type { DashboardFilters, RiskEvent } from "@/types/dashboard";
import type { DashboardSearch } from "@/routes/index";
import { cn } from "@/lib/utils";

interface AuditLogTableProps {
  /** Current filter state */
  filters: DashboardFilters;
  /** Callback to update filters */
  onFiltersChange: (updates: Partial<DashboardSearch>) => void;
  /** Current file filter (for display) */
  fileFilter?: string;
  /** Callback to clear file filter */
  onClearFileFilter: () => void;
}

/**
 * Main audit log table with expandable rows, filters, and pagination.
 */
export function AuditLogTable({
  filters,
  onFiltersChange,
  fileFilter,
  onClearFileFilter,
}: AuditLogTableProps) {
  const [expanded, setExpanded] = useState<ExpandedState>({});

  const { data, isLoading } = useQuery(auditLogQueryOptions(filters));

  const events = data?.events ?? [];
  const totalCount = data?.totalCount ?? 0;
  const totalPages = Math.ceil(totalCount / AUDIT_LOG_PAGE_SIZE);

  const table = useReactTable({
    data: events,
    columns: [],
    state: { expanded },
    onExpandedChange: setExpanded,
    getRowCanExpand: () => true,
    getCoreRowModel: getCoreRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
  });

  return (
    <Card data-testid="audit-log-table">
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between">
          <CardTitle className="text-lg">Audit Log</CardTitle>
          <AuditLogFilters
            riskLevels={filters.riskLevels}
            actionTypes={filters.actionTypes}
            onRiskLevelsChange={(riskLevels) => onFiltersChange({ riskLevels })}
            onActionTypesChange={(actionTypes) => onFiltersChange({ actionTypes })}
          />
        </div>

        {fileFilter && (
          <div className="flex items-center gap-2 mt-2">
            <span className="text-sm text-muted-foreground">Filtered by:</span>
            <Badge variant="secondary" className="gap-1">
              {fileFilter}
              <button
                type="button"
                onClick={onClearFileFilter}
                className="ml-1 hover:bg-muted rounded"
                aria-label="Clear file filter"
              >
                <X className="h-3 w-3" />
              </button>
            </Badge>
          </div>
        )}
      </CardHeader>

      <CardContent>
        {isLoading ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton 
                key={i} 
                className="h-12 w-full" 
                data-testid={`audit-skeleton-${i}`}
              />
            ))}
          </div>
        ) : events.length > 0 ? (
          <>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-10" />
                  <TableHead className="w-24">Time</TableHead>
                  <TableHead>File</TableHead>
                  <TableHead className="w-28">Risk</TableHead>
                  <TableHead className="w-28">Action</TableHead>
                  <TableHead>Synthesis</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {events.map((event) => (
                  <AuditLogRow
                    key={event.id}
                    event={event}
                    isExpanded={!!expanded[event.id]}
                    onToggle={() =>
                      setExpanded((prev) => ({
                        ...prev,
                        [event.id]: !prev[event.id],
                      }))
                    }
                  />
                ))}
              </TableBody>
            </Table>

            {/* Pagination */}
            <div 
              className="flex items-center justify-between mt-4"
              data-testid="audit-log-pagination"
            >
              <p className="text-sm text-muted-foreground">
                Showing {(filters.page - 1) * AUDIT_LOG_PAGE_SIZE + 1} to{" "}
                {Math.min(filters.page * AUDIT_LOG_PAGE_SIZE, totalCount)} of {totalCount}
              </p>
              <div className="flex gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={filters.page <= 1}
                  onClick={() => onFiltersChange({ page: filters.page - 1 })}
                  data-testid="audit-log-prev"
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={filters.page >= totalPages}
                  onClick={() => onFiltersChange({ page: filters.page + 1 })}
                  data-testid="audit-log-next"
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        ) : (
          <p 
            className="text-center text-muted-foreground py-8"
            data-testid="audit-log-empty"
          >
            No events match the current filters
          </p>
        )}
      </CardContent>
    </Card>
  );
}

interface AuditLogRowProps {
  event: RiskEvent;
  isExpanded: boolean;
  onToggle: () => void;
}

/**
 * A single expandable row in the audit log table.
 */
function AuditLogRow({ event, isExpanded, onToggle }: AuditLogRowProps) {
  const actionColors = ACTION_TYPE_COLORS[event.actionType];
  
  /** Format time as HH:MM */
  const timeStr = event.timestamp.toLocaleTimeString("en-US", {
    hour: "numeric",
    minute: "2-digit",
  });

  /** Extract just the filename for display */
  const fileName = event.primaryFile.split("/").pop() ?? event.primaryFile;

  /** Truncate synthesis for table view */
  const truncatedSynthesis =
    event.synthesis.length > 50
      ? `${event.synthesis.slice(0, 50)}...`
      : event.synthesis;

  return (
    <>
      <TableRow
        className={cn(actionColors.background, "cursor-pointer")}
        onClick={onToggle}
        data-testid={`audit-row-${event.id}`}
      >
        <TableCell>
          <button type="button" className="p-1" aria-label="Expand row">
            {isExpanded ? (
              <ChevronDown className="h-4 w-4" />
            ) : (
              <ChevronRight className="h-4 w-4" />
            )}
          </button>
        </TableCell>
        <TableCell className="text-sm">{timeStr}</TableCell>
        <TableCell>
          <span className="font-mono text-sm" title={event.primaryFile}>
            {fileName}
          </span>
        </TableCell>
        <TableCell>
          <RiskBadge level={event.riskLevel} />
        </TableCell>
        <TableCell>
          <ActionBadge action={event.actionType} />
        </TableCell>
        <TableCell className="text-sm text-muted-foreground">
          {truncatedSynthesis}
        </TableCell>
      </TableRow>

      {isExpanded && (
        <TableRow data-testid={`audit-row-${event.id}-expanded`}>
          <TableCell colSpan={6} className="bg-muted/50 p-4">
            <div className="space-y-3">
              <div>
                <h4 className="font-medium text-sm">Full Synthesis</h4>
                <p className="text-sm text-muted-foreground mt-1">
                  {event.synthesis}
                </p>
              </div>

              <div>
                <h4 className="font-medium text-sm">Signals</h4>
                <div className="flex flex-wrap gap-4 mt-1 text-sm">
                  {event.signals.revertCount !== undefined && (
                    <span>Reverts: {event.signals.revertCount}</span>
                  )}
                  {event.signals.oscillationIndex !== undefined && (
                    <span>
                      Oscillation: {event.signals.oscillationIndex.toFixed(2)}
                    </span>
                  )}
                  {event.signals.dependentCount !== undefined && (
                    <span>Dependents: {event.signals.dependentCount}</span>
                  )}
                  {event.signals.chestertonsFences !== undefined && (
                    <span>
                      Chesterton's Fences: {event.signals.chestertonsFences}
                    </span>
                  )}
                </div>
              </div>

              {event.isOverride && event.overrideReason && (
                <div>
                  <h4 className="font-medium text-sm">Override Reason</h4>
                  <p className="text-sm text-muted-foreground mt-1">
                    {event.overrideReason}
                  </p>
                </div>
              )}

              {event.fileCount > 1 && (
                <div>
                  <h4 className="font-medium text-sm">Files</h4>
                  <p className="text-sm text-muted-foreground mt-1">
                    {event.fileCount} files in this change
                  </p>
                </div>
              )}
            </div>
          </TableCell>
        </TableRow>
      )}
    </>
  );
}
```

### 9. Audit Log Filters (`src/components/dashboard/audit-log-filters.tsx`)

```tsx
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Filter } from "lucide-react";
import { RISK_LEVEL_COLORS, ACTION_TYPE_COLORS } from "@/lib/constants/dashboard";
import type { RiskLevel, ActionType } from "@/types/dashboard";

interface AuditLogFiltersProps {
  /** Currently selected risk levels */
  riskLevels: RiskLevel[];
  /** Currently selected action types */
  actionTypes: ActionType[];
  /** Callback when risk levels change */
  onRiskLevelsChange: (levels: RiskLevel[]) => void;
  /** Callback when action types change */
  onActionTypesChange: (types: ActionType[]) => void;
}

const RISK_LEVELS: RiskLevel[] = ["low", "medium", "high", "critical"];
const ACTION_TYPES: ActionType[] = ["proceed", "block", "override"];

/**
 * Dropdown filter controls for the audit log table.
 */
export function AuditLogFilters({
  riskLevels,
  actionTypes,
  onRiskLevelsChange,
  onActionTypesChange,
}: AuditLogFiltersProps) {
  /**
   * Toggles a risk level in the filter array.
   */
  const toggleRiskLevel = (level: RiskLevel) => {
    if (riskLevels.includes(level)) {
      onRiskLevelsChange(riskLevels.filter((l) => l !== level));
    } else {
      onRiskLevelsChange([...riskLevels, level]);
    }
  };

  /**
   * Toggles an action type in the filter array.
   */
  const toggleActionType = (type: ActionType) => {
    if (actionTypes.includes(type)) {
      onActionTypesChange(actionTypes.filter((t) => t !== type));
    } else {
      onActionTypesChange([...actionTypes, type]);
    }
  };

  const hasActiveFilters = riskLevels.length > 0 || actionTypes.length > 0;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button 
          variant="outline" 
          size="sm" 
          className="gap-2"
          data-testid="audit-log-filter-button"
        >
          <Filter className="h-4 w-4" />
          Filter
          {hasActiveFilters && (
            <span className="ml-1 rounded-full bg-primary text-primary-foreground text-xs px-1.5">
              {riskLevels.length + actionTypes.length}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48" data-testid="audit-log-filter-menu">
        <DropdownMenuLabel>Risk Level</DropdownMenuLabel>
        {RISK_LEVELS.map((level) => (
          <DropdownMenuCheckboxItem
            key={level}
            checked={riskLevels.includes(level)}
            onCheckedChange={() => toggleRiskLevel(level)}
            data-testid={`filter-risk-${level}`}
          >
            <span className="mr-2">{RISK_LEVEL_COLORS[level].emoji}</span>
            <span className="uppercase">{level}</span>
          </DropdownMenuCheckboxItem>
        ))}

        <DropdownMenuSeparator />

        <DropdownMenuLabel>Action</DropdownMenuLabel>
        {ACTION_TYPES.map((type) => (
          <DropdownMenuCheckboxItem
            key={type}
            checked={actionTypes.includes(type)}
            onCheckedChange={() => toggleActionType(type)}
            data-testid={`filter-action-${type}`}
          >
            <span className="uppercase">{type}</span>
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
```

### 10. Barrel Export (`src/components/dashboard/index.ts`)

```typescript
export { DashboardLayout } from "./dashboard-layout";
export { DashboardHeader } from "./dashboard-header";
export { StatCard } from "./stat-card";
export { StatsRow } from "./stats-row";
export { RiskDistributionBar } from "./risk-distribution-bar";
export { HotspotsPanel } from "./hotspots-panel";
export { OverridesPanel } from "./overrides-panel";
export { AuditLogTable } from "./audit-log-table";
export { AuditLogFilters } from "./audit-log-filters";
export { RiskBadge } from "./risk-badge";
export { ActionBadge } from "./action-badge";
```

## Data Test IDs Summary

| Component | Test ID Pattern |
|-----------|-----------------|
| Risk Badge | `risk-badge-{level}` |
| Action Badge | `action-badge-{action}` |
| Stat Card | `stat-{name}`, `stat-{name}-value`, `stat-{name}-skeleton` |
| Stats Row | `stats-row` |
| Risk Distribution | `risk-distribution-chart`, `risk-dist-{level}` |
| Hotspots Panel | `hotspots-panel`, `hotspot-row-{filename}` |
| Overrides Panel | `overrides-panel`, `override-row-{id}` |
| Audit Log | `audit-log-table`, `audit-row-{id}`, `audit-log-pagination` |
| Audit Filters | `audit-log-filter-button`, `filter-risk-{level}`, `filter-action-{type}` |

## Verification Checklist

- [ ] All components render without errors
- [ ] Loading states display skeletons
- [ ] Empty states show appropriate messages
- [ ] Colors match design spec (blue for override)
- [ ] Expandable rows work correctly
- [ ] Filters update URL params
- [ ] Pagination works correctly
- [ ] All data-testid attributes are present

## Prompt for Implementation

```
Create all dashboard components for the Portcullis dashboard following the specifications in this document.

Create these files in src/components/dashboard/:
1. risk-badge.tsx - Risk level badge with emoji and colors
2. action-badge.tsx - Action type badge (blue for override)
3. stat-card.tsx - Individual stat card with loading state
4. stats-row.tsx - Row of 4 stat cards with useQuery
5. risk-distribution-bar.tsx - Recharts horizontal stacked bar
6. hotspots-panel.tsx - File rankings with click handler
7. overrides-panel.tsx - Recent overrides list
8. audit-log-table.tsx - Main table with TanStack Table
9. audit-log-filters.tsx - Dropdown filter controls
10. index.ts - Barrel exports

Requirements:
- All components must have TSDoc comments
- All components must include data-testid attributes per the spec
- Use RISK_LEVEL_COLORS and ACTION_TYPE_COLORS constants
- Use Skeleton components for loading states
- Blue styling for OVERRIDE actions (not orange)
- Follow Biome formatting (tabs, double quotes)
```
