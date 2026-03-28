import {
	type ColumnDef,
	flexRender,
	getCoreRowModel,
	getSortedRowModel,
	type SortingState,
	useReactTable,
} from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { ConnectionTypeBadge } from "@/components/architecture/connection-type-badge";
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
import type { ConnectionType, Hotspot } from "@/types/architecture";

interface DependencyHotspotsTableProps {
	hotspots: Hotspot[];
	isLoading?: boolean;
}

function getDominantConnectionType(
	byType: Record<string, number>,
): string | null {
	const entries = Object.entries(byType);
	if (entries.length === 0) return null;
	return entries.reduce((a, b) => (a[1] > b[1] ? a : b))[0];
}

const ASSESSMENT_STYLES: Record<string, string> = {
	expected:
		"bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400",
	monitor:
		"bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400",
	violation: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
};

const columns: ColumnDef<Hotspot>[] = [
	{
		id: "direction",
		header: "Direction",
		accessorFn: (row) => `${row.from_layer} → ${row.to_layer}`,
	},
	{
		accessorKey: "edge_count",
		header: "Connection Count",
	},
	{
		id: "dominant_type",
		header: "Dominant Type",
		accessorFn: (row) => getDominantConnectionType(row.by_connection_type),
		cell: ({ row }) => {
			const dominant = getDominantConnectionType(
				row.original.by_connection_type,
			);
			if (!dominant) return "—";
			return <ConnectionTypeBadge type={dominant as ConnectionType} />;
		},
	},
	{
		accessorKey: "assessment",
		header: "Assessment",
		cell: ({ row }) => (
			<Badge
				variant="outline"
				className={ASSESSMENT_STYLES[row.original.assessment] ?? ""}
			>
				{row.original.assessment}
			</Badge>
		),
	},
];

export function DependencyHotspotsTable({
	hotspots,
	isLoading,
}: DependencyHotspotsTableProps) {
	const [sorting, setSorting] = useState<SortingState>([]);

	const top7 = useMemo(
		() => [...hotspots].sort((a, b) => b.edge_count - a.edge_count).slice(0, 7),
		[hotspots],
	);

	const table = useReactTable({
		data: top7,
		columns,
		state: { sorting },
		onSortingChange: setSorting,
		getCoreRowModel: getCoreRowModel(),
		getSortedRowModel: getSortedRowModel(),
	});

	return (
		<Card data-testid="dependency-hotspots-table">
			<CardHeader>
				<CardTitle className="text-lg">Dependency Hotspots</CardTitle>
			</CardHeader>
			<CardContent className="[&_[data-slot=table-container]]:max-h-80 [&_[data-slot=table-container]]:overflow-auto">
				{isLoading ? (
					<div className="space-y-2">
						{Array.from({ length: 4 }, (_, i) => `hotspot-skeleton-${i}`).map(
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
										No hotspots detected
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
