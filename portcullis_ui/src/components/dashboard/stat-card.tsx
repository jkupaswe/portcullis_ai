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
