import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import {
	CONNECTION_TYPE_INFO,
	type ConnectionType,
} from "@/types/architecture";

interface ConnectionTypeBadgeProps {
	/** Raw connection type from engine (e.g., "INSTANTIATION") */
	type: ConnectionType;
	/** Additional CSS classes */
	className?: string;
}

export function ConnectionTypeBadge({
	type,
	className,
}: ConnectionTypeBadgeProps) {
	const info = CONNECTION_TYPE_INFO[type];

	return (
		<Badge
			variant="outline"
			className={cn(info.color, info.textColor, "font-medium", className)}
			data-testid={`connection-type-badge-${type}`}
		>
			{info.label}
		</Badge>
	);
}
