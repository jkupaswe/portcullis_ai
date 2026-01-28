/**
 * Error fallback component for dashboard sections.
 *
 * Displays when a section fails to load, with a retry button
 * that refetches the data.
 */

import { AlertCircle, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

interface ErrorFallbackProps {
	/** Error that was caught (may be unknown type from error boundary) */
	error: unknown;
	/** Function to reset the error boundary and retry */
	resetErrorBoundary: () => void;
	/** Optional title for the section that failed */
	sectionName?: string;
}

/**
 * Extracts error message from an unknown error value.
 */
function getErrorMessage(error: unknown): string {
	if (error instanceof Error) {
		return error.message;
	}
	if (typeof error === "string") {
		return error;
	}
	return "An unexpected error occurred";
}

/**
 * Error fallback with retry functionality.
 *
 * Shows the error message and a retry button. The button is disabled
 * while retrying to prevent multiple simultaneous requests.
 */
export function ErrorFallback({
	error,
	resetErrorBoundary,
	sectionName = "This section",
}: ErrorFallbackProps) {
	const [isRetrying, setIsRetrying] = useState(false);

	const handleRetry = async () => {
		setIsRetrying(true);
		// Small delay to show loading state
		await new Promise((resolve) => setTimeout(resolve, 100));
		resetErrorBoundary();
		// Note: isRetrying will be reset when component remounts after successful fetch
	};

	return (
		<Card
			className="border-destructive/50 bg-destructive/5"
			data-testid="error-fallback"
		>
			<CardContent className="pt-6">
				<div className="flex items-start gap-4">
					<AlertCircle className="h-5 w-5 text-destructive shrink-0 mt-0.5" />
					<div className="flex-1 space-y-2">
						<p className="text-sm font-medium text-destructive">
							{sectionName} failed to load
						</p>
						<p className="text-sm text-muted-foreground">
							{getErrorMessage(error)}
						</p>
						<Button
							variant="outline"
							size="sm"
							onClick={handleRetry}
							disabled={isRetrying}
							className="mt-2"
							data-testid="error-retry-button"
						>
							{isRetrying ? (
								<>
									<RefreshCw className="h-4 w-4 mr-2 animate-spin" />
									Retrying...
								</>
							) : (
								<>
									<RefreshCw className="h-4 w-4 mr-2" />
									Retry
								</>
							)}
						</Button>
					</div>
				</div>
			</CardContent>
		</Card>
	);
}

/**
 * Minimal error fallback for inline use.
 * Used where a full card would be too prominent.
 */
export function InlineErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	const handleRetry = async () => {
		setIsRetrying(true);
		await new Promise((resolve) => setTimeout(resolve, 100));
		resetErrorBoundary();
	};

	return (
		<div
			className="flex items-center gap-2 text-sm text-destructive"
			data-testid="inline-error-fallback"
		>
			<AlertCircle className="h-4 w-4" />
			<span>{getErrorMessage(error)}</span>
			<Button
				variant="ghost"
				size="sm"
				onClick={handleRetry}
				disabled={isRetrying}
				className="h-6 px-2"
			>
				{isRetrying ? (
					<RefreshCw className="h-3 w-3 animate-spin" />
				) : (
					<RefreshCw className="h-3 w-3" />
				)}
			</Button>
		</div>
	);
}
