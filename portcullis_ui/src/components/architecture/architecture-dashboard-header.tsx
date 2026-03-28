import { PortcullisLogo } from "@/components/portcullis-logo";
import { ThemeToggle } from "@/components/theme-toggle";
import { Input } from "@/components/ui/input";
import {
	Select,
	SelectContent,
	SelectItem,
	SelectTrigger,
	SelectValue,
} from "@/components/ui/select";

const LOGO_SIZE = 20;

interface ArchitectureDashboardHeaderProps {
	/** Currently selected repo name */
	currentRepo: string;
	/** List of available repo names */
	repoList: string[];
	/** Callback when repo selection changes */
	onRepoChange: (repo: string) => void;
	/** Current file search filter value */
	fileFilter?: string;
	/** Callback when file search changes */
	onFileFilterChange: (value: string) => void;
}

export function ArchitectureDashboardHeader({
	currentRepo,
	repoList,
	onRepoChange,
	fileFilter,
	onFileFilterChange,
}: ArchitectureDashboardHeaderProps) {
	return (
		<header
			className="sticky top-0 z-50 w-full border-b bg-background/95 backdrop-blur supports-backdrop-filter:bg-background/60"
			data-testid="architecture-header"
		>
			<div className="container mx-auto px-4 h-14 flex items-center justify-between">
				<div className="flex items-center gap-2">
					<PortcullisLogo size={LOGO_SIZE} className="text-foreground" />
					<h1 className="text-xl font-bold tracking-tight">Portcullis AI</h1>
				</div>

				<div className="flex items-center gap-4">
					<Select value={currentRepo} onValueChange={onRepoChange}>
						<SelectTrigger
							className="w-48"
							data-testid="architecture-repo-selector"
						>
							<SelectValue placeholder="Select repository" />
						</SelectTrigger>
						<SelectContent data-testid="architecture-repo-options">
							{repoList.map((repo) => (
								<SelectItem
									key={repo}
									value={repo}
									data-testid={`architecture-repo-${repo}`}
								>
									{repo}
								</SelectItem>
							))}
						</SelectContent>
					</Select>

					<Input
						type="text"
						placeholder="Search files..."
						value={fileFilter ?? ""}
						onChange={(e) => onFileFilterChange(e.target.value)}
						className="w-48"
						data-testid="architecture-file-search"
					/>
					<ThemeToggle />
				</div>
			</div>
		</header>
	);
}
