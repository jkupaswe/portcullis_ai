import {
	type ColumnDef,
	flexRender,
	getCoreRowModel,
	getPaginationRowModel,
	getSortedRowModel,
	type SortingState,
	useReactTable,
} from "@tanstack/react-table";
import { ChevronDown, ChevronRight, X } from "lucide-react";
import { useMemo, useState } from "react";
import { ConnectionTypeBadge } from "@/components/architecture/connection-type-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
	Table,
	TableBody,
	TableCell,
	TableHead,
	TableHeader,
	TableRow,
} from "@/components/ui/table";
import {
	REMEDIATION_BY_CONNECTION_TYPE,
	type Violation,
} from "@/types/architecture";

interface ViolationsDetailTableProps {
	violations: Violation[];
	selectedRule?: string;
	fileFilter?: string;
	isLoading?: boolean;
	onClearRule?: () => void;
	onClearFileFilter?: () => void;
}

const PAGE_SIZE = 20;

const columns: ColumnDef<Violation>[] = [
	{
		id: "expand",
		header: "",
		cell: () => null,
		enableSorting: false,
	},
	{
		id: "source",
		header: "Source",
		accessorFn: (row) => row.source_file,
		cell: ({ row }) => (
			<div>
				<div className="text-xs text-muted-foreground">
					{row.original.source_layer}
				</div>
				<div>{row.original.source_file}</div>
			</div>
		),
	},
	{
		id: "target",
		header: "Target",
		accessorFn: (row) => row.target_file,
		cell: ({ row }) => (
			<div>
				{row.original.target_layer && (
					<div className="text-xs text-muted-foreground">
						{row.original.target_layer}
					</div>
				)}
				<div>{row.original.target_file ?? "—"}</div>
			</div>
		),
	},
	{
		accessorKey: "connection_type",
		header: "Connection Type",
		cell: ({ row }) =>
			row.original.connection_type ? (
				<ConnectionTypeBadge type={row.original.connection_type} />
			) : (
				"—"
			),
	},
	{
		accessorKey: "severity",
		header: "Severity",
		cell: ({ row }) => (
			<Badge
				variant="outline"
				className={
					row.original.severity === "error"
						? "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
						: "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400"
				}
			>
				{row.original.severity}
			</Badge>
		),
	},
	{
		accessorKey: "line",
		header: "Line",
		cell: ({ row }) => row.original.line ?? "—",
	},
	{
		accessorKey: "message",
		header: "Description",
		cell: ({ row }) => {
			const msg = row.original.message;
			return msg.length > 60 ? `${msg.slice(0, 60)}…` : msg;
		},
	},
];

function formatTrace(v: Violation) {
	const c = (text: string | null | undefined) => (
		<code className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
			{text}
		</code>
	);
	const line = v.line === null ? null : <> at line {c(String(v.line))}</>;
	if (v.connection_type === "IMPORTS") {
		return <>{c(v.source_file)} imports directly from {c(v.target_file)}</>;
	} else if (v.connection_type === "IMPORT") {
		return <>{c(v.source_function)} imports a specific symbol from {c(v.target_function)}{line}</>;
	} else if (v.connection_type === "CALL") {
		return <>{c(v.source_function)} in {c(v.source_file)} calls {c(v.target_function)} in {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "PARAMETER_TYPE") {
		return <>{c(v.source_function)} in {c(v.source_file)} accepts {c(v.target_function)} from {c(v.target_file)} as a parameter type{line}</>;
	} else if (v.connection_type === "RETURN_TYPE") {
		return <>{c(v.source_function)} in {c(v.source_file)} returns {c(v.target_function)} defined in {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "INSTANTIATION") {
		return <>{c(v.source_function)} in {c(v.source_file)} instantiates {c(v.target_function)} from {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "TYPE_REFERENCE") {
		return <>{c(v.source_function)} in {c(v.source_file)} references type {c(v.target_function)} from {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "ATTRIBUTE_ACCESS") {
		return <>{c(v.source_function)} in {c(v.source_file)} accesses attribute {c(v.target_function)} on an object from {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "ARGUMENT") {
		return <>{c(v.source_function)} in {c(v.source_file)} passes {c(v.target_function)} from {c(v.target_file)} as an argument{line}</>;
	} else if (v.connection_type === "INHERITANCE") {
		return <>{c(v.source_function)} in {c(v.source_file)} inherits from {c(v.target_function)} defined in {c(v.target_file)}{line}</>;
	} else if (v.connection_type === "INHERITS") {
		return <>{c(v.source_function)} in {c(v.source_file)} inherits from {c(v.target_function)} defined in {c(v.target_file)}</>;
	} else if (v.connection_type === "IMPLEMENTS") {
		return <>{c(v.source_function)} in {c(v.source_file)} implements {c(v.target_function)} from {c(v.target_file)}</>;
	}
	return v.target_file
		? <>{c(v.source_file)} → {c(v.target_file)}</>
		: <>{c(v.source_file)}</>;
}

export function ViolationsDetailTable({
	violations,
	selectedRule,
	fileFilter,
	isLoading,
	onClearRule,
	onClearFileFilter,
}: ViolationsDetailTableProps) {
	const [sorting, setSorting] = useState<SortingState>([]);
	const [expanded, setExpanded] = useState<Record<string, boolean>>({});

	const filteredViolations = useMemo(() => {
		let result = violations;
		if (selectedRule) {
			result = result.filter((v) => v.rule_detail === selectedRule);
		}
		if (fileFilter) {
			const lower = fileFilter.toLowerCase();
			result = result.filter(
				(v) =>
					v.source_file.toLowerCase().includes(lower) ||
					(v.target_file?.toLowerCase().includes(lower) ?? false),
			);
		}
		return result;
	}, [violations, selectedRule, fileFilter]);

	const table = useReactTable({
		data: filteredViolations,
		columns,
		state: { sorting },
		onSortingChange: setSorting,
		getCoreRowModel: getCoreRowModel(),
		getSortedRowModel: getSortedRowModel(),
		getPaginationRowModel: getPaginationRowModel(),
		initialState: {
			pagination: { pageSize: PAGE_SIZE },
		},
	});

	const hasActiveFilters = selectedRule || fileFilter;

	return (
		<Card data-testid="violations-detail-table">
			<CardHeader>
				<CardTitle className="text-lg">Violations</CardTitle>
				{hasActiveFilters && (
					<div className="flex items-center gap-2 mt-1">
						<span className="text-sm text-muted-foreground">Filtered by:</span>
						{selectedRule && (
							<Badge variant="secondary" className="gap-1">
								Rule: {selectedRule}
								{onClearRule && (
									<button
										type="button"
										onClick={onClearRule}
										className="ml-1 hover:bg-muted rounded"
										aria-label="Clear rule filter"
									>
										<X className="h-3 w-3" />
									</button>
								)}
							</Badge>
						)}
						{fileFilter && (
							<Badge variant="secondary" className="gap-1">
								File: {fileFilter}
								{onClearFileFilter && (
									<button
										type="button"
										onClick={onClearFileFilter}
										className="ml-1 hover:bg-muted rounded"
										aria-label="Clear file filter"
									>
										<X className="h-3 w-3" />
									</button>
								)}
							</Badge>
						)}
					</div>
				)}
			</CardHeader>
			<CardContent>
				{isLoading ? (
					<div className="space-y-2">
						{Array.from({ length: 5 }, (_, i) => `detail-skeleton-${i}`).map(
							(id) => (
								<Skeleton key={id} className="h-10 w-full" />
							),
						)}
					</div>
				) : (
					<>
						<Table>
							<TableHeader>
								{table.getHeaderGroups().map((headerGroup) => (
									<TableRow key={headerGroup.id}>
										{headerGroup.headers.map((header) => (
											<TableHead
												key={header.id}
												className={
													header.column.getCanSort()
														? "cursor-pointer select-none"
														: ""
												}
												onClick={header.column.getToggleSortingHandler()}
											>
												{flexRender(
													header.column.columnDef.header,
													header.getContext(),
												)}
												{header.column.getIsSorted() === "asc"
													? " ↑"
													: header.column.getIsSorted() === "desc"
														? " ↓"
														: null}
											</TableHead>
										))}
									</TableRow>
								))}
							</TableHeader>
							<TableBody>
								{table.getRowModel().rows.length > 0 ? (
									table.getRowModel().rows.map((row) => {
										const isExpanded = !!expanded[row.original.id];
										return (
											<>
												<TableRow
													key={row.id}
													className="cursor-pointer"
													onClick={() =>
														setExpanded((prev) => ({
															...prev,
															[row.original.id]: !prev[row.original.id],
														}))
													}
												>
													{row.getVisibleCells().map((cell) => (
														<TableCell key={cell.id}>
															{cell.column.id === "expand" ? (
																isExpanded ? (
																	<ChevronDown className="size-4" />
																) : (
																	<ChevronRight className="size-4" />
																)
															) : (
																flexRender(
																	cell.column.columnDef.cell,
																	cell.getContext(),
																)
															)}
														</TableCell>
													))}
												</TableRow>
												{isExpanded && (
													<TableRow key={`${row.id}-expanded`}>
														<TableCell
															colSpan={columns.length}
															className="bg-muted/30 py-3 px-6"
														>
															<div className="space-y-5 text-sm">
																{/* Location details */}
																<div className="space-y-1">
																	<div>
																		<span className="font-medium">Trace: </span>
																		{formatTrace(row.original)}
																	</div>
																</div>
																{/* Rule details */}
																<div className="space-y-1">
																	<div>
																		<span className="font-medium">Rule: </span>
																		{row.original.rule_detail}
																	</div>
																	<div>
																		<span className="font-medium">Violation Detail: </span>
																		{row.original.message}
																	</div>
																	{row.original.connection_type && (
																		<div>
																			<span className="font-medium">
																				Remediation:{" "}
																			</span>
																			{REMEDIATION_BY_CONNECTION_TYPE[
																				row.original.connection_type
																			] ?? "No remediation guidance available"}
																		</div>
																	)}
																</div>
															</div>
														</TableCell>
													</TableRow>
												)}
											</>
										);
									})
								) : (
									<TableRow>
										<TableCell
											colSpan={columns.length}
											className="text-center text-muted-foreground py-8"
										>
											No violations match the current filters
										</TableCell>
									</TableRow>
								)}
							</TableBody>
						</Table>

						{table.getPageCount() > 1 && (
							<div className="flex items-center justify-between mt-4">
								<p className="text-sm text-muted-foreground">
									Page {table.getState().pagination.pageIndex + 1} of{" "}
									{table.getPageCount()} ({filteredViolations.length}{" "}
									violations)
								</p>
								<div className="flex gap-2">
									<Button
										variant="outline"
										size="sm"
										disabled={!table.getCanPreviousPage()}
										onClick={() => table.previousPage()}
									>
										Previous
									</Button>
									<Button
										variant="outline"
										size="sm"
										disabled={!table.getCanNextPage()}
										onClick={() => table.nextPage()}
									>
										Next
									</Button>
								</div>
							</div>
						)}
					</>
				)}
			</CardContent>
		</Card>
	);
}
