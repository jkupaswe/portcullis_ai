import {
	type ColumnDef,
	flexRender,
	getCoreRowModel,
	getSortedRowModel,
	type SortingState,
	useReactTable,
} from "@tanstack/react-table";
import { Check, X } from "lucide-react";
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
import type { Boundary } from "@/types/architecture";

const SEVERITY_ORDER: Record<string, number> = { error: 0, warning: 1 };

interface BoundarySummaryTableProps {
	boundaries: Boundary[];
	isLoading?: boolean;
}

const columns: ColumnDef<Boundary>[] = [
	{
		accessorKey: "status",
		header: "Status",
		cell: ({ row }) =>
			row.original.status === "clean" ? (
				<Check className="size-4 text-green-600 dark:text-green-400" />
			) : (
				<X className="size-4 text-red-600 dark:text-red-400" />
			),
	},
	{
		id: "direction",
		header: "Direction",
		accessorFn: (row) => `${row.from_layer} → ${row.to_layer}`,
	},
	{
		accessorKey: "severity",
		header: "Severity",
		sortingFn: (a, b) =>
			(SEVERITY_ORDER[a.original.severity] ?? 99) -
			(SEVERITY_ORDER[b.original.severity] ?? 99),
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
		accessorKey: "edge_count",
		header: "Edge Count",
		cell: ({ row }) => (
			<span className={row.original.edge_count > 0 ? "font-bold" : ""}>
				{row.original.edge_count}
			</span>
		),
	},
];

export function BoundarySummaryTable({
	boundaries,
	isLoading,
}: BoundarySummaryTableProps) {
	const [sorting, setSorting] = useState<SortingState>([
		{ id: "severity", desc: false },
		{ id: "edge_count", desc: true },
	]);

	const table = useReactTable({
		data: boundaries,
		columns,
		state: { sorting },
		onSortingChange: setSorting,
		getCoreRowModel: getCoreRowModel(),
		getSortedRowModel: getSortedRowModel(),
	});

	const cleanCount = useMemo(
		() => boundaries.filter((b) => b.status === "clean").length,
		[boundaries],
	);

	return (
		<Card data-testid="boundary-summary-table">
			<CardHeader>
				<CardTitle className="text-lg">Boundary Summary</CardTitle>
				{!isLoading && (
					<p className="text-sm text-muted-foreground">
						{cleanCount}/{boundaries.length} boundaries proven clean
					</p>
				)}
			</CardHeader>
			<CardContent>
				{isLoading ? (
					<div className="space-y-2">
						{Array.from({ length: 4 }, (_, i) => `boundary-skeleton-${i}`).map(
							(id) => (
								<Skeleton key={id} className="h-10 w-full" />
							),
						)}
					</div>
				) : (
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
								table.getRowModel().rows.map((row) => (
									<TableRow key={row.id}>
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
										No boundaries defined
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
