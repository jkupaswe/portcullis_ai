import { Badge } from "@/components/ui/badge";
import { RISK_LEVEL_COLORS } from "@/lib/constants/dashboard";
import type { RiskLevel } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface RiskBadgeProps {
	/** The risk level to display */
	level: RiskLevel;
	/** Whether to show the emoji prefix */
	showEmoji?: boolean;
	/** Additional CSS classes */
	className?: string;
}

/**
 * A badge component that displays a risk level with appropriate coloring.
 *
 * @example
 * ```tsx
 * <RiskBadge level="high" showEmoji />
 * // Renders: 🟠 HIGH
 * ```
 */
export function RiskBadge({
	level,
	showEmoji = true,
	className,
}: RiskBadgeProps) {
	const colors = RISK_LEVEL_COLORS[level];

	return (
		<Badge
			variant="outline"
			className={cn(
				colors.background,
				colors.text,
				colors.border,
				"font-medium uppercase",
				className,
			)}
			data-testid={`risk-badge-${level}`}
		>
			{showEmoji && <span className="mr-1">{colors.emoji}</span>}
			{level}
		</Badge>
	);
}
