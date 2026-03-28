import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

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

function getScoreColor(score: number): string {
	if (score >= 99) return "text-green-600 dark:text-green-400";
	if (score >= 95) return "text-amber-600 dark:text-amber-400";
	return "text-red-600 dark:text-red-400";
}

export function HealthScoreCard({
	score,
	totalNodes,
	totalEdges,
	isLoading = false,
}: HealthScoreCardProps) {
	return (
		<Card
			data-testid="health-score-card"
			className="h-[160px] flex flex-col gap-0 justify-between"
		>
			<CardHeader className="pb-0 text-center flex-shrink-0 pt-4">
				<CardTitle className="text-sm font-medium text-muted-foreground">
					Health Score
				</CardTitle>
			</CardHeader>
			<CardContent className="flex items-center justify-center text-center">
				{isLoading ? (
					<Skeleton
						className="h-8 w-20"
						data-testid="health-score-card-skeleton"
					/>
				) : (
					<div
						className={cn("text-2xl font-bold", getScoreColor(score))}
						data-testid="health-score-value"
					>
						{score}%
					</div>
				)}
			</CardContent>
			<div className="px-6 pb-4 text-center flex-shrink-0">
				{isLoading ? (
					<Skeleton className="h-4 w-32 mx-auto" />
				) : (
					<p className="text-xs text-muted-foreground">
						{totalNodes} nodes · {totalEdges} edges analyzed
					</p>
				)}
			</div>
		</Card>
	);
}
