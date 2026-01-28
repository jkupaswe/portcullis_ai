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
		<Card
			data-testid={testId}
			className="h-[160px] flex flex-col gap-0 justify-between"
		>
			<CardHeader className="pb-0 text-center flex-shrink-0 pt-4">
				<CardTitle className="text-sm font-medium text-muted-foreground">
					{title}
				</CardTitle>
			</CardHeader>
			<CardContent className="flex items-center justify-center text-center">
				{isLoading ? (
					<Skeleton className="h-8 w-20" data-testid={`${testId}-skeleton`} />
				) : (
					<div className="text-2xl font-bold" data-testid={`${testId}-value`}>
						{value}
					</div>
				)}
			</CardContent>
			<div className="px-6 pb-4 text-center flex-shrink-0">
				{isLoading && subtext ? (
					<Skeleton className="h-4 w-16 mx-auto" />
				) : subtext ? (
					<p
						className="text-xs text-muted-foreground"
						data-testid={`${testId}-subtext`}
					>
						{subtext}
					</p>
				) : null}
			</div>
		</Card>
	);
}
