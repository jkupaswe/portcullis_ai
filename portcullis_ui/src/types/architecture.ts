/**
 * Types for the Portcullis architecture analysis dashboard.
 * Matches the JSON payload structure from the Portcullis engine.
 */

/** Raw connection types from the Portcullis engine */
export type ConnectionType =
	| "INSTANTIATION"
	| "CALL"
	| "ATTRIBUTE_ACCESS"
	| "PARAMETER_TYPE"
	| "RETURN_TYPE"
	| "TYPE_REFERENCE"
	| "REFERENCE"
	| "IMPORTS"
	| "IMPORT"
	| "ARGUMENT"
	| "INHERITANCE"
	| "INHERITS"
	| "IMPLEMENTS"
	| "ASSIGNMENT";

/** Severity tiers for connection types */
export type ConnectionSeverityLevel =
	| "highest"
	| "high"
	| "medium"
	| "low"
	| "lowest";

/** Metadata for each connection type: human label, severity, color class */
export interface ConnectionTypeInfo {
	label: string;
	severity: ConnectionSeverityLevel;
	/** Tailwind bg class (supports dark mode) */
	color: string;
	/** Tailwind text class (supports dark mode) */
	textColor: string;
}

/** Constant map of each ConnectionType to its display info */
export const CONNECTION_TYPE_INFO: Record<ConnectionType, ConnectionTypeInfo> =
	{
		INSTANTIATION: {
			label: "Creates instance",
			severity: "highest",
			color: "bg-red-100 dark:bg-red-900/30",
			textColor: "text-red-700 dark:text-red-400",
		},
		CALL: {
			label: "Calls function",
			severity: "high",
			color: "bg-orange-100 dark:bg-orange-900/30",
			textColor: "text-orange-700 dark:text-orange-400",
		},
		ATTRIBUTE_ACCESS: {
			label: "Accesses property",
			severity: "high",
			color: "bg-amber-100 dark:bg-amber-900/30",
			textColor: "text-amber-700 dark:text-amber-400",
		},
		PARAMETER_TYPE: {
			label: "Uses as parameter type",
			severity: "medium",
			color: "bg-blue-100 dark:bg-blue-900/30",
			textColor: "text-blue-700 dark:text-blue-400",
		},
		RETURN_TYPE: {
			label: "Returns type",
			severity: "medium",
			color: "bg-blue-100 dark:bg-blue-900/30",
			textColor: "text-blue-700 dark:text-blue-400",
		},
		TYPE_REFERENCE: {
			label: "References type",
			severity: "low",
			color: "bg-sky-100 dark:bg-sky-900/30",
			textColor: "text-sky-700 dark:text-sky-400",
		},
		REFERENCE: {
			label: "References type",
			severity: "low",
			color: "bg-sky-100 dark:bg-sky-900/30",
			textColor: "text-sky-700 dark:text-sky-400",
		},
		IMPORTS: {
			label: "Imports name",
			severity: "lowest",
			color: "bg-gray-100 dark:bg-gray-800/30",
			textColor: "text-gray-600 dark:text-gray-400",
		},
		IMPORT: {
			label: "Imports name",
			severity: "lowest",
			color: "bg-gray-100 dark:bg-gray-800/30",
			textColor: "text-gray-600 dark:text-gray-400",
		},
		ARGUMENT: {
			label: "Passes as argument",
			severity: "medium",
			color: "bg-blue-100 dark:bg-blue-900/30",
			textColor: "text-blue-700 dark:text-blue-400",
		},
		INHERITANCE: {
			label: "Inherits from",
			severity: "highest",
			color: "bg-red-100 dark:bg-red-900/30",
			textColor: "text-red-700 dark:text-red-400",
		},
		INHERITS: {
			label: "Inherits from",
			severity: "highest",
			color: "bg-red-100 dark:bg-red-900/30",
			textColor: "text-red-700 dark:text-red-400",
		},
		IMPLEMENTS: {
			label: "Implements interface",
			severity: "high",
			color: "bg-orange-100 dark:bg-orange-900/30",
			textColor: "text-orange-700 dark:text-orange-400",
		},
		ASSIGNMENT: {
			label: "Assigns value",
			severity: "low",
			color: "bg-sky-100 dark:bg-sky-900/30",
			textColor: "text-sky-700 dark:text-sky-400",
		},
	};

/** Maps connection types to remediation guidance */
export const REMEDIATION_BY_CONNECTION_TYPE: Record<ConnectionType, string> = {
	INSTANTIATION:
		"Restructure to receive the object from elsewhere instead of building it",
	CALL: "Move the function to the correct layer or add an intermediary",
	ATTRIBUTE_ACCESS: "Stop reaching into internals, use a proper method instead",
	PARAMETER_TYPE:
		"Define an abstract interface instead of using the concrete type",
	RETURN_TYPE: "Return an abstract type instead",
	TYPE_REFERENCE: "Often acceptable — this is a compile-time concern only",
	REFERENCE: "Often acceptable — this is a compile-time concern only",
	IMPORTS: "Often just housekeeping, not a real dependency",
	IMPORT: "Often just housekeeping, not a real dependency",
	ARGUMENT: "Introduce an abstraction to decouple the argument type",
	INHERITANCE: "Prefer composition over inheritance from another layer",
	INHERITS: "Prefer composition over inheritance from another layer",
	IMPLEMENTS: "Move the interface to a shared layer",
	ASSIGNMENT: "Often acceptable — this is a local binding concern",
};

/** Top-level report wrapping all analysis data */
export interface ArchitectureReport {
	metadata: ReportMetadata;
	summary: ReportSummary;
	boundaries: Boundary[];
	violations: Violation[];
	hotspots: Hotspot[];
	violation_breakdown_by_rule: ViolationBreakdownRule[];
	coupling_matrix: CouplingMatrixEntry[];
	layer_summary: LayerSummary[];
}

/** Metadata about the analysis run */
export interface ReportMetadata {
	repo_name: string;
	generated_at: string;
	language: string;
	engine_version: string;
	ontology_source: string;
}

/** High-level summary statistics */
export interface ReportSummary {
	/** Health score from 0 to 100 */
	health_score: number;
	total_nodes: number;
	classified_nodes: number;
	unclassified_nodes: number;
	total_edges: number;
	errors: number;
	warnings: number;
	layers_defined: number;
	deny_rules_defined: number;
}

/** Status of a single architectural boundary */
export interface Boundary {
	from_layer: string;
	to_layer: string;
	severity: "error" | "warning";
	edge_count: number;
	status: "clean" | "breached";
}

/** A single architectural violation */
export interface Violation {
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

/** A dependency hotspot between layers */
export interface Hotspot {
	from_layer: string;
	to_layer: string;
	edge_count: number;
	by_connection_type: Record<string, number>;
	assessment: "expected" | "monitor" | "violation";
}

/** Violation count breakdown for a single rule */
export interface ViolationBreakdownRule {
	id: string;
	rule_detail: string;
	rule_type: "deny" | "role_expectation";
	severity: "error" | "warning";
	count: number;
	by_connection_type: Record<string, number>;
	forbidden_direction: string | null;
}

/** Edge count between two layers in the coupling matrix */
export interface CouplingMatrixEntry {
	from_layer: string;
	to_layer: string;
	edge_count: number;
	by_connection_type: Record<string, number>;
}

/** Summary statistics for a single layer */
export interface LayerSummary {
	layer: string;
	node_count: number;
	roles: string[];
	in_edges: number;
	out_edges: number;
}
