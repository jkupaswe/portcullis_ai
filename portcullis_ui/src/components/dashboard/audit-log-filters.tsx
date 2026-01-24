import { Button } from "@/components/ui/button";
import {
	DropdownMenu,
	DropdownMenuCheckboxItem,
	DropdownMenuContent,
	DropdownMenuLabel,
	DropdownMenuSeparator,
	DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Filter } from "lucide-react";
import { RISK_LEVEL_COLORS, ACTION_TYPE_COLORS } from "@/lib/constants/dashboard";
import type { RiskLevel, ActionType } from "@/types/dashboard";

interface AuditLogFiltersProps {
	/** Currently selected risk levels */
	riskLevels: RiskLevel[];
	/** Currently selected action types */
	actionTypes: ActionType[];
	/** Callback when risk levels change */
	onRiskLevelsChange: (levels: RiskLevel[]) => void;
	/** Callback when action types change */
	onActionTypesChange: (types: ActionType[]) => void;
}

const RISK_LEVELS: RiskLevel[] = ["low", "medium", "high", "critical"];
const ACTION_TYPES: ActionType[] = ["proceed", "block", "override"];

/**
 * Dropdown filter controls for the audit log table.
 */
export function AuditLogFilters({
	riskLevels,
	actionTypes,
	onRiskLevelsChange,
	onActionTypesChange,
}: AuditLogFiltersProps) {
	/**
	 * Toggles a risk level in the filter array.
	 */
	const toggleRiskLevel = (level: RiskLevel) => {
		if (riskLevels.includes(level)) {
			onRiskLevelsChange(riskLevels.filter((l) => l !== level));
		} else {
			onRiskLevelsChange([...riskLevels, level]);
		}
	};

	/**
	 * Toggles an action type in the filter array.
	 */
	const toggleActionType = (type: ActionType) => {
		if (actionTypes.includes(type)) {
			onActionTypesChange(actionTypes.filter((t) => t !== type));
		} else {
			onActionTypesChange([...actionTypes, type]);
		}
	};

	const hasActiveFilters = riskLevels.length > 0 || actionTypes.length > 0;

	return (
		<DropdownMenu>
			<DropdownMenuTrigger asChild>
				<Button
					variant="outline"
					size="sm"
					className="gap-2"
					data-testid="audit-log-filter-button"
				>
					<Filter className="h-4 w-4" />
					Filter
					{hasActiveFilters && (
						<span className="ml-1 rounded-full bg-primary text-primary-foreground text-xs px-1.5">
							{riskLevels.length + actionTypes.length}
						</span>
					)}
				</Button>
			</DropdownMenuTrigger>
			<DropdownMenuContent align="end" className="w-48" data-testid="audit-log-filter-menu">
				<DropdownMenuLabel>Risk Level</DropdownMenuLabel>
				{RISK_LEVELS.map((level) => (
					<DropdownMenuCheckboxItem
						key={level}
						checked={riskLevels.includes(level)}
						onCheckedChange={() => toggleRiskLevel(level)}
						data-testid={`filter-risk-${level}`}
					>
						<span className="mr-2">{RISK_LEVEL_COLORS[level].emoji}</span>
						<span className="uppercase">{level}</span>
					</DropdownMenuCheckboxItem>
				))}

				<DropdownMenuSeparator />

				<DropdownMenuLabel>Action</DropdownMenuLabel>
				{ACTION_TYPES.map((type) => (
					<DropdownMenuCheckboxItem
						key={type}
						checked={actionTypes.includes(type)}
						onCheckedChange={() => toggleActionType(type)}
						data-testid={`filter-action-${type}`}
					>
						<span className="uppercase">{type}</span>
					</DropdownMenuCheckboxItem>
				))}
			</DropdownMenuContent>
		</DropdownMenu>
	);
}
