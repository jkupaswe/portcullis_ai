import {
	type ColumnDef,
	flexRender,
	getCoreRowModel,
	getSortedRowModel,
	type SortingState,
	useReactTable,
} from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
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
import { cn } from "@/lib/utils";
import {
	CONNECTION_TYPE_INFO,
	type ConnectionType,
	type ViolationBreakdownRule,
} from "@/types/architecture";

interface ViolationOverviewTableProps {
	rules: ViolationBreakdownRule[];
	selectedRule?: string;
	onRuleSelect: (ruleId: string | undefined) => void;
	isLoading?: boolean;
}

export function ViolationOverviewTable({
	rules,
	selectedRule,
	onRuleSelect,
	isLoading,
}: ViolationOverviewTableProps) {
	const [sorting, setSorting] = useState<SortingState>([
		{ id: "count", desc: true },
	]);

	const connectionTypes = useMemo(() => {
		const typeSet = new Set<string>();
		for (const rule of rules) {
			for (const key of Object.keys(rule.by_connection_type)) {
				typeSet.add(key);
			}
		}
		return Array.from(typeSet);
	}, [rules]);

	const columns = useMemo<ColumnDef<ViolationBreakdownRule>[]>(() => {
		const base: ColumnDef<ViolationBreakdownRule>[] = [
			{
				accessorKey: "rule_detail",
				header: "Rule",
			},
			{
				accessorKey: "forbidden_direction",
				header: "Forbidden Direction",
				cell: ({ row }) => row.original.forbidden_direction ?? "—",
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
				accessorKey: "count",
				header: "Total",
			},
		];

		const dynamicCols: ColumnDef<ViolationBreakdownRule>[] =
			connectionTypes.map((ct) => ({
				id: `ct_${ct}`,
				header: () => {
					const info = CONNECTION_TYPE_INFO[ct as ConnectionType];
					return info ? info.label : ct;
				},
				accessorFn: (row) => row.by_connection_type[ct] ?? 0,
				cell: ({ row }) => {
					const val = row.original.by_connection_type[ct];
					return val != null ? val : "—";
				},
			}));

		return [...base, ...dynamicCols];
	}, [connectionTypes]);

	const table = useReactTable({
		data: rules,
		columns,
		state: { sorting },
		onSortingChange: setSorting,
		getCoreRowModel: getCoreRowModel(),
		getSortedRowModel: getSortedRowModel(),
	});

	return (
		<Card data-testid="violation-overview-table">
			<CardHeader>
				<CardTitle className="text-lg">Violation Overview</CardTitle>
			</CardHeader>
			<CardContent className="[&_[data-slot=table-container]]:max-h-80 [&_[data-slot=table-container]]:overflow-auto">
				{isLoading ? (
					<div className="space-y-2">
						{Array.from({ length: 4 }, (_, i) => `vo-skeleton-${i}`).map(
							(id) => (
								<Skeleton key={id} className="h-10 w-full" />
							),
						)}
					</div>
				) : (
					<Table>
						<TableHeader className="sticky top-0 z-10 bg-card">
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
								table.getRowModel().rows.map((row) => (
									<TableRow
										key={row.id}
										className={cn(
											"cursor-pointer",
											selectedRule === row.original.rule_detail && "bg-accent",
										)}
										onClick={() =>
											onRuleSelect(
												selectedRule === row.original.rule_detail
													? undefined
													: row.original.rule_detail,
											)
										}
									>
										{row.getVisibleCells().map((cell) => (
											<TableCell key={cell.id}>
												{flexRender(
													cell.column.columnDef.cell,
													cell.getContext(),
												)}
											</TableCell>
										))}
									</TableRow>
								))
							) : (
								<TableRow>
									<TableCell
										colSpan={columns.length}
										className="text-center text-muted-foreground py-8"
									>
										No violation rules
									</TableCell>
								</TableRow>
							)}
						</TableBody>
					</Table>
				)}
			</CardContent>
		</Card>
	);
}
