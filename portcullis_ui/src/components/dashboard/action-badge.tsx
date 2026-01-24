import { Badge } from "@/components/ui/badge";
import { ACTION_TYPE_COLORS } from "@/lib/constants/dashboard";
import type { ActionType } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface ActionBadgeProps {
	/** The action type to display */
	action: ActionType;
	/** Additional CSS classes */
	className?: string;
}

/**
 * A badge component that displays an action type with appropriate coloring.
 * OVERRIDE uses blue to distinguish from risk colors.
 */
export function ActionBadge({ action, className }: ActionBadgeProps) {
	const colors = ACTION_TYPE_COLORS[action];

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
			data-testid={`action-badge-${action}`}
		>
			{action}
		</Badge>
	);
}
