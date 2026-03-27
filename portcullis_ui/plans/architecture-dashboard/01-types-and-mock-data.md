# Phase 1: TypeScript Interfaces & Mock Data

## Objective

Define all TypeScript interfaces matching the Portcullis engine JSON payload structure and create hardcoded mock data for two repos (healthy + unhealthy states). This is the foundation — all other phases depend on these types.

## Dependencies

None — this phase can start immediately.

## Files to Create

1. `src/types/architecture.ts` — All TypeScript interfaces
2. `src/lib/mock-data/architecture-reports.ts` — Two hardcoded JSON payloads

---

## Step 1: TypeScript Interfaces (`src/types/architecture.ts`)

### Interfaces to Define

Based on the JSON payloads from issue #93, define these interfaces:

```typescript
/** Top-level report wrapping all analysis data */
interface ArchitectureReport {
  metadata: ReportMetadata;
  summary: ReportSummary;
  boundaries: Boundary[];
  violations: Violation[];
  hotspots: Hotspot[];
  violation_breakdown_by_rule: ViolationBreakdownRule[];
  coupling_matrix: CouplingMatrixEntry[];
  layer_summary: LayerSummary[];
}

interface ReportMetadata {
  repo_name: string;
  generated_at: string;
  language: string;
  engine_version: string;
  ontology_source: string;
}

interface ReportSummary {
  health_score: number;        // 0-100
  total_nodes: number;
  classified_nodes: number;
  unclassified_nodes: number;
  total_edges: number;
  errors: number;
  warnings: number;
  layers_defined: number;
  deny_rules_defined: number;
}

interface Boundary {
  from_layer: string;
  to_layer: string;
  severity: "error" | "warning";
  edge_count: number;
  status: "clean" | "breached";
}

interface Violation {
  id: string;
  rule_type: "deny" | "role_expectation";
  severity: "error" | "warning";
  message: string;
  source_file: string;
  source_function: string;
  source_layer: string;
  target_file: string | null;
  target_function: string | null;
  target_layer: string | null;
  connection_type: ConnectionType | null;
  line: number | null;
  rule_detail: string;
}

interface Hotspot {
  from_layer: string;
  to_layer: string;
  edge_count: number;
  by_connection_type: Record<string, number>;
  assessment: "expected" | "monitor" | "violation";
}

interface ViolationBreakdownRule {
  id: string;
  rule_detail: string;
  rule_type: "deny" | "role_expectation";
  severity: "error" | "warning";
  count: number;
  by_connection_type: Record<string, number>;
  forbidden_direction: string | null;
}

interface CouplingMatrixEntry {
  from_layer: string;
  to_layer: string;
  edge_count: number;
  by_connection_type: Record<string, number>;
}

interface LayerSummary {
  layer: string;
  node_count: number;
  roles: string[];
  in_edges: number;
  out_edges: number;
}
```

### Connection Type System

```typescript
/** Raw connection types from the Portcullis engine */
type ConnectionType =
  | "INSTANTIATION"
  | "CALL"
  | "ATTRIBUTE_ACCESS"
  | "PARAMETER_TYPE"
  | "RETURN_TYPE"
  | "TYPE_REFERENCE"
  | "REFERENCE"
  | "IMPORTS"
  | "IMPORT";

/** Severity tiers for connection types */
type ConnectionSeverityLevel = "highest" | "high" | "medium" | "low" | "lowest";

/** Metadata for each connection type: human label, severity, color class */
interface ConnectionTypeInfo {
  label: string;
  severity: ConnectionSeverityLevel;
  color: string;       // Tailwind bg class
  textColor: string;   // Tailwind text class
}

/**
 * Constant map: CONNECTION_TYPE_INFO
 * Maps each ConnectionType to its display info.
 *
 * INSTANTIATION → { label: "Creates instance", severity: "highest", color: "bg-red-100 dark:bg-red-900/30", textColor: "text-red-700 dark:text-red-400" }
 * CALL → { label: "Calls function", severity: "high", color: "bg-orange-100 dark:bg-orange-900/30", textColor: "text-orange-700 dark:text-orange-400" }
 * ATTRIBUTE_ACCESS → { label: "Accesses property", severity: "high", color: "bg-amber-100 dark:bg-amber-900/30", textColor: "text-amber-700 dark:text-amber-400" }
 * PARAMETER_TYPE → { label: "Uses as parameter type", severity: "medium", color: "bg-blue-100 dark:bg-blue-900/30", textColor: "text-blue-700 dark:text-blue-400" }
 * RETURN_TYPE → { label: "Returns type", severity: "medium", color: "bg-blue-100 dark:bg-blue-900/30", textColor: "text-blue-700 dark:text-blue-400" }
 * TYPE_REFERENCE → { label: "References type", severity: "low", color: "bg-sky-100 dark:bg-sky-900/30", textColor: "text-sky-700 dark:text-sky-400" }
 * REFERENCE → { label: "References type", severity: "low", color: "bg-sky-100 dark:bg-sky-900/30", textColor: "text-sky-700 dark:text-sky-400" }
 * IMPORTS → { label: "Imports name", severity: "lowest", color: "bg-gray-100 dark:bg-gray-800/30", textColor: "text-gray-600 dark:text-gray-400" }
 * IMPORT → { label: "Imports name", severity: "lowest", color: "bg-gray-100 dark:bg-gray-800/30", textColor: "text-gray-600 dark:text-gray-400" }
 */
```

Also export a helper:

```typescript
/**
 * REMEDIATION_BY_CONNECTION_TYPE: Record<ConnectionType, string>
 * Maps connection types to remediation guidance from the spec.
 *
 * INSTANTIATION → "Restructure to receive the object from elsewhere instead of building it"
 * CALL → "Move the function to the correct layer or add an intermediary"
 * ATTRIBUTE_ACCESS → "Stop reaching into internals, use a proper method instead"
 * PARAMETER_TYPE → "Define an abstract interface instead of using the concrete type"
 * RETURN_TYPE → "Return an abstract type instead"
 * TYPE_REFERENCE / REFERENCE → "Often acceptable — this is a compile-time concern only"
 * IMPORTS / IMPORT → "Often just housekeeping, not a real dependency"
 */
```

---

## Step 2: Mock Data (`src/lib/mock-data/architecture-reports.ts`)

Create two typed `ArchitectureReport` objects using the full JSON from issue #93.

### Mock Repo 1: Offerletr (Healthy State)

- `repo_name`: `"offerletr/landing-age"`
- `health_score`: `100.0`
- `errors`: `0`, `warnings`: `1`
- All 10 boundaries clean
- 1 violation (role_expectation warning only)
- 7 hotspots (all expected/monitor, no violations)

Use the **complete** Offerletr JSON payload from the issue's first reply.

### Mock Repo 2: Langchain-core (Unhealthy State)

- `repo_name`: `"langchain-ai/langchain"`
- `health_score`: `99.09`
- `errors`: `41`, `warnings`: `120`
- 5 of 8 boundaries breached
- 161 violations with diverse connection types (INSTANTIATION, CALL, IMPORTS, PARAMETER_TYPE, RETURN_TYPE, ATTRIBUTE_ACCESS, TYPE_REFERENCE, IMPORT)
- Multiple hotspots including violations

Use the **complete** Langchain-core JSON payload from the issue's second reply.

### Export

```typescript
/** Map of repo name → ArchitectureReport for mock data lookup */
export const MOCK_ARCHITECTURE_REPORTS: Record<string, ArchitectureReport> = {
  "offerletr/landing-age": offerletrReport,
  "langchain-ai/langchain": langchainReport,
};

/** List of available mock repo names */
export const MOCK_REPO_NAMES: string[] = Object.keys(MOCK_ARCHITECTURE_REPORTS);
```

---

## Verification

### Automated
```bash
cd portcullis_ui
npx tsc --noEmit src/types/architecture.ts
npx biome check src/types/architecture.ts src/lib/mock-data/architecture-reports.ts
```

### Manual Checklist

- [ ] `ArchitectureReport` interface matches both JSON payloads without type errors
- [ ] All exported types are used (no unused exports)
- [ ] `CONNECTION_TYPE_INFO` constant covers all 9 connection types
- [ ] `REMEDIATION_BY_CONNECTION_TYPE` covers all 9 connection types
- [ ] Mock data compiles — `MOCK_ARCHITECTURE_REPORTS` is `Record<string, ArchitectureReport>` with no type errors
- [ ] Offerletr mock has `health_score: 100.0`, 10 boundaries, 1 violation
- [ ] Langchain-core mock has all violations from the payload (verify count matches `summary.errors + summary.warnings`)
- [ ] `MOCK_REPO_NAMES` returns `["offerletr/landing-age", "langchain-ai/langchain"]`

---

## Execution Prompt

```
Implement Phase 1 of the architecture dashboard plan. You are creating TypeScript interfaces and mock data for the Portcullis architecture analysis dashboard. Do NOT write any React components — only types and data.

READ THESE FILES FIRST for context and conventions:
- portcullis_ui/src/types/dashboard.ts — existing type conventions (TSDoc, export style)
- portcullis_ui/src/lib/posthog/mock-responses.ts — existing mock data patterns
- portcullis_ui/plans/architecture-dashboard/00-overview.md — full plan overview
- portcullis_ui/plans/architecture-dashboard/01-types-and-mock-data.md — THIS plan (detailed spec)
- portcullis_ui/plans/issue-93.md — the full issue with JSON payloads (read ALL of it for the complete Offerletr and Langchain-core JSON)

CREATE these 2 files:

1. portcullis_ui/src/types/architecture.ts
   - Export all interfaces listed in the plan: ArchitectureReport, ReportMetadata, ReportSummary, Boundary, Violation, Hotspot, ViolationBreakdownRule, CouplingMatrixEntry, LayerSummary
   - Export ConnectionType union type (9 values)
   - Export ConnectionSeverityLevel union type
   - Export ConnectionTypeInfo interface
   - Export CONNECTION_TYPE_INFO constant: Record<ConnectionType, ConnectionTypeInfo> with human labels, severity levels, and Tailwind color classes (support dark mode)
   - Export REMEDIATION_BY_CONNECTION_TYPE constant: Record<ConnectionType, string> with fix guidance from the spec
   - Follow the TSDoc conventions from src/types/dashboard.ts
   - Use double quotes, tabs for indentation (Biome config)

2. portcullis_ui/src/lib/mock-data/architecture-reports.ts
   - Import types from @/types/architecture
   - Create 2 complete ArchitectureReport objects using the FULL JSON payloads from issue-93.md
   - Offerletr: the complete first reply JSON (TypeScript repo, 100% health, all boundaries clean)
   - Langchain-core: the complete second reply JSON (Python repo, 99.09% health, many breached boundaries, 161 violations — include ALL violations from the payload)
   - Export MOCK_ARCHITECTURE_REPORTS: Record<string, ArchitectureReport>
   - Export MOCK_REPO_NAMES: string[] (derived from the map keys)
   - The mock data must type-check without errors against the interfaces

VERIFY after creation:
- Run: cd portcullis_ui && npx tsc --noEmit
- Run: cd portcullis_ui && npx biome check src/types/architecture.ts src/lib/mock-data/architecture-reports.ts
- Confirm no type errors and no lint violations
```
