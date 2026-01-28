/**
 * Error fallback components for dashboard sections.
 *
 * Each variant matches the size of its corresponding component
 * to prevent layout shift when errors occur.
 */

import { AlertCircle, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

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
 * Shared error content used by all error fallback variants.
 */
function ErrorContent({
	error,
	resetErrorBoundary,
	sectionName,
	isRetrying,
	setIsRetrying,
}: ErrorFallbackProps & {
	isRetrying: boolean;
	setIsRetrying: (value: boolean) => void;
}) {
	const handleRetry = async () => {
		setIsRetrying(true);
		await new Promise((resolve) => setTimeout(resolve, 100));
		resetErrorBoundary();
	};

	return (
		<div className="flex flex-col items-center justify-center text-center gap-3">
			<AlertCircle className="h-6 w-6 text-destructive" />
			<div className="space-y-1">
				<p className="text-sm font-medium text-destructive">
					{sectionName} failed to load
				</p>
				<p className="text-xs text-muted-foreground max-w-xs">
					{getErrorMessage(error)}
				</p>
			</div>
			<Button
				variant="outline"
				size="sm"
				onClick={handleRetry}
				disabled={isRetrying}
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
	);
}

/**
 * Default error fallback with retry functionality.
 * Used for sections without specific size requirements.
 */
export function ErrorFallback({
	error,
	resetErrorBoundary,
	sectionName = "This section",
}: ErrorFallbackProps) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<Card
			className="border-destructive/50 bg-destructive/5"
			data-testid="error-fallback"
		>
			<CardContent className="py-6 flex items-center justify-center">
				<ErrorContent
					error={error}
					resetErrorBoundary={resetErrorBoundary}
					sectionName={sectionName}
					isRetrying={isRetrying}
					setIsRetrying={setIsRetrying}
				/>
			</CardContent>
		</Card>
	);
}

/**
 * Error fallback for Risk Distribution section.
 * Matches the height of RiskDistributionSkeleton.
 */
export function RiskDistributionErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<Card
			className="border-destructive/50 bg-destructive/5"
			data-testid="error-fallback-risk-distribution"
		>
			<CardContent className="py-4 flex items-center justify-center min-h-[100px]">
				<ErrorContent
					error={error}
					resetErrorBoundary={resetErrorBoundary}
					sectionName="Risk Distribution"
					isRetrying={isRetrying}
					setIsRetrying={setIsRetrying}
				/>
			</CardContent>
		</Card>
	);
}

/**
 * Error fallback for Stats Row section.
 * Matches the grid layout and card heights of StatsRowSkeleton.
 */
export function StatsRowErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<div
			className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"
			data-testid="error-fallback-stats"
		>
			{/* First card shows the error */}
			<Card className="border-destructive/50 bg-destructive/5 h-[160px] flex items-center justify-center col-span-1 sm:col-span-2 lg:col-span-4">
				<CardContent className="py-4">
					<ErrorContent
						error={error}
						resetErrorBoundary={resetErrorBoundary}
						sectionName="Stats"
						isRetrying={isRetrying}
						setIsRetrying={setIsRetrying}
					/>
				</CardContent>
			</Card>
		</div>
	);
}

/**
 * Error fallback for Hotspots Panel.
 * Matches the height of HotspotsPanelSkeleton (h-[375px]).
 */
export function HotspotsPanelErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<Card
			className="border-destructive/50 bg-destructive/5 h-[375px] flex flex-col"
			data-testid="error-fallback-hotspots"
		>
			<CardHeader className="pb-3 flex-shrink-0">
				<CardTitle className="text-lg">Hotspots</CardTitle>
			</CardHeader>
			<CardContent className="flex-1 flex items-center justify-center">
				<ErrorContent
					error={error}
					resetErrorBoundary={resetErrorBoundary}
					sectionName="File Hotspots"
					isRetrying={isRetrying}
					setIsRetrying={setIsRetrying}
				/>
			</CardContent>
		</Card>
	);
}

/**
 * Error fallback for Overrides Panel.
 * Matches the height of OverridesPanelSkeleton (h-[375px]).
 */
export function OverridesPanelErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<Card
			className="border-destructive/50 bg-destructive/5 h-[375px] flex flex-col"
			data-testid="error-fallback-overrides"
		>
			<CardHeader className="pb-3 flex-shrink-0">
				<CardTitle className="text-lg">Recent Overrides</CardTitle>
			</CardHeader>
			<CardContent className="flex-1 flex items-center justify-center">
				<ErrorContent
					error={error}
					resetErrorBoundary={resetErrorBoundary}
					sectionName="Recent Overrides"
					isRetrying={isRetrying}
					setIsRetrying={setIsRetrying}
				/>
			</CardContent>
		</Card>
	);
}

/**
 * Error fallback for Audit Log Table.
 * Matches the approximate height of AuditLogTableSkeleton.
 */
export function AuditLogTableErrorFallback({
	error,
	resetErrorBoundary,
}: Omit<ErrorFallbackProps, "sectionName">) {
	const [isRetrying, setIsRetrying] = useState(false);

	return (
		<Card
			className="border-destructive/50 bg-destructive/5"
			data-testid="error-fallback-audit-log"
		>
			<CardHeader className="pb-3">
				<CardTitle className="text-lg">Audit Log</CardTitle>
			</CardHeader>
			<CardContent className="min-h-[300px] flex items-center justify-center">
				<ErrorContent
					error={error}
					resetErrorBoundary={resetErrorBoundary}
					sectionName="Audit Log"
					isRetrying={isRetrying}
					setIsRetrying={setIsRetrying}
				/>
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
