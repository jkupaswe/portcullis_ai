import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

interface ViolationCountCardProps {
	/** Number of error-severity violations */
	errors: number;
	/** Number of warning-severity violations */
	warnings: number;
	/** Whether data is loading */
	isLoading?: boolean;
}

export function ViolationCountCard({
	errors,
	warnings,
	isLoading = false,
}: ViolationCountCardProps) {
	const total = errors + warnings;

	return (
		<Card
			data-testid="violation-count-card"
			className="h-[160px] flex flex-col gap-0 justify-between"
		>
			<CardHeader className="pb-0 text-center flex-shrink-0 pt-4">
				<CardTitle className="text-sm font-medium text-muted-foreground">
					Total Violations
				</CardTitle>
			</CardHeader>
			<CardContent className="flex items-center justify-center text-center">
				{isLoading ? (
					<Skeleton
						className="h-8 w-20"
						data-testid="violation-count-card-skeleton"
					/>
				) : (
					<div
						className={cn(
							"text-2xl font-bold",
							total === 0
								? "text-green-600 dark:text-green-400"
								: "text-foreground",
						)}
						data-testid="violation-count-value"
					>
						{total}
					</div>
				)}
			</CardContent>
			<div className="px-6 pb-4 text-center flex-shrink-0">
				{isLoading ? (
					<Skeleton className="h-4 w-32 mx-auto" />
				) : (
					<div className="flex items-center justify-center gap-2">
						<Badge
							variant="outline"
							className="bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400"
						>
							{errors} errors
						</Badge>
						<Badge
							variant="outline"
							className="bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400"
						>
							{warnings} warnings
						</Badge>
					</div>
				)}
			</div>
		</Card>
	);
}
