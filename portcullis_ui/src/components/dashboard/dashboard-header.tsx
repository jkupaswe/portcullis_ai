import { ThemeToggle } from "@/components/theme-toggle";
import {
	Combobox,
	ComboboxContent,
	ComboboxEmpty,
	ComboboxInput,
	ComboboxItem,
	ComboboxList,
} from "@/components/ui/combobox";
import {
	Select,
	SelectContent,
	SelectItem,
	SelectTrigger,
	SelectValue,
} from "@/components/ui/select";
import { TIME_RANGE_OPTIONS, type TimeRange } from "@/lib/constants/dashboard";

interface DashboardHeaderProps {
	/** Currently selected time range */
	timeRange: TimeRange;
	/** Callback when time range changes */
	onTimeRangeChange: (timeRange: TimeRange) => void;
	/** Currently selected file filter */
	fileFilter?: string;
	/** Callback when file filter changes */
	onFileFilterChange: (file?: string) => void;
	/** List of available files to filter by */
	files: string[];
	/** Whether the file list is loading */
	isLoadingFiles?: boolean;
}

/**
 * Splits a file path into directory and filename portions.
 * @example splitFilePath("src/services/auth.py") => ["src/services/", "auth.py"]
 */
function splitFilePath(path: string): [string, string] {
	const lastSlash = path.lastIndexOf("/");
	if (lastSlash === -1) {
		return ["", path];
	}
	return [path.slice(0, lastSlash + 1), path.slice(lastSlash + 1)];
}

/**
 * Dashboard header with title, time range selector, file filter, and theme toggle.
 * Uses a sticky position with backdrop blur for a modern look.
 */
export function DashboardHeader({
	timeRange,
	onTimeRangeChange,
	fileFilter,
	onFileFilterChange,
	files,
	isLoadingFiles = false,
}: DashboardHeaderProps) {
	const isDisabled = isLoadingFiles || files.length === 0;
	// Use consistent placeholder to avoid hydration mismatch
	// The disabled state already indicates loading/empty status
	const placeholderText = "Filter by File";

	// Validate fileFilter - if it's not in the files list, clear it
	const validFileFilter =
		fileFilter && files.includes(fileFilter) ? fileFilter : undefined;

	// Auto-clear invalid filter if needed
	if (fileFilter && !validFileFilter && files.length > 0) {
		// Use setTimeout to avoid updating state during render
		setTimeout(() => onFileFilterChange(undefined), 0);
	}

	return (
		<header
			className="sticky top-0 z-50 w-full border-b bg-background/95 backdrop-blur supports-backdrop-filter:bg-background/60"
			data-testid="dashboard-header"
		>
			<div className="container mx-auto px-4 h-14 flex items-center justify-between">
				<h1
					className="text-xl font-bold tracking-tight"
					data-testid="dashboard-title"
				>
					PORTCULLIS
				</h1>

				<div className="flex items-center gap-4">
					<Combobox
						value={validFileFilter ?? null}
						onValueChange={(value) => onFileFilterChange(value ?? undefined)}
						items={files}
						itemToStringValue={(file) => file}
						disabled={isDisabled}
						autoHighlight
						data-testid="file-filter-combobox"
					>
						<ComboboxInput
							placeholder={placeholderText}
							showClear={!!validFileFilter}
							disabled={isDisabled}
							className={`w-40 md:w-52 ${validFileFilter ? "font-semibold" : ""}`}
							data-testid="file-filter-input"
						/>
						<ComboboxContent data-testid="file-filter-content">
							<ComboboxEmpty>No files found.</ComboboxEmpty>
							<ComboboxList>
								{(file) => {
									const [directory, filename] = splitFilePath(file);
									return (
										<ComboboxItem
											key={file}
											value={file}
											data-testid={`file-filter-option-${filename}`}
										>
											<span className="truncate">
												<span className="text-muted-foreground">
													{directory}
												</span>
												<span>{filename}</span>
											</span>
										</ComboboxItem>
									);
								}}
							</ComboboxList>
						</ComboboxContent>
					</Combobox>

					<Select
						value={timeRange}
						onValueChange={(value) => onTimeRangeChange(value as TimeRange)}
					>
						<SelectTrigger className="w-40" data-testid="time-range-selector">
							<SelectValue placeholder="Select time range" />
						</SelectTrigger>
						<SelectContent data-testid="time-range-options">
							{TIME_RANGE_OPTIONS.map((option) => (
								<SelectItem
									key={option.value}
									value={option.value}
									data-testid={`time-range-${option.value}`}
								>
									{option.label}
								</SelectItem>
							))}
						</SelectContent>
					</Select>

					<ThemeToggle />
				</div>
			</div>
		</header>
	);
}
