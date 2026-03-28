import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearch } from "@tanstack/react-router";
import { ArchitectureDashboardHeader } from "@/components/architecture/architecture-dashboard-header";
import { BoundarySummaryTable } from "@/components/architecture/boundary-summary-table";
import { DependencyHotspotsTable } from "@/components/architecture/dependency-hotspots-table";
import { HealthScoreCard } from "@/components/architecture/health-score-card";
import { ViolationCountCard } from "@/components/architecture/violation-count-card";
import { ViolationOverviewTable } from "@/components/architecture/violation-overview-table";
import { ViolationsDetailTable } from "@/components/architecture/violations-detail-table";
import { MOCK_REPO_NAMES } from "@/lib/mock-data/architecture-reports";
import {
	architectureRepoListQueryOptions,
	architectureReportQueryOptions,
} from "@/lib/queries/architecture-queries";
import type { ArchitectureSearch } from "@/routes/architecture";

export function ArchitectureDashboardLayout() {
	const search = useSearch({ from: "/architecture" });
	const navigate = useNavigate({ from: "/architecture" });

	const repoName = search.repo ?? MOCK_REPO_NAMES[0];
	const selectedRule = search.selectedRule;
	const fileFilter = search.fileFilter;

	const { data: report, isLoading } = useQuery(
		architectureReportQueryOptions(repoName),
	);
	const { data: repoList } = useQuery(architectureRepoListQueryOptions());

	const updateSearch = (updates: Partial<ArchitectureSearch>) => {
		navigate({
			search: (prev) => ({ ...prev, ...updates }),
			replace: true,
		});
	};

	const handleRepoChange = (repo: string) => {
		updateSearch({ repo, selectedRule: undefined, fileFilter: undefined });
	};

	const handleRuleSelect = (ruleId: string | undefined) => {
		updateSearch({ selectedRule: ruleId });
	};

	const handleFileFilterChange = (value: string) => {
		updateSearch({ fileFilter: value || undefined });
	};

	return (
		<div
			className="min-h-screen bg-background"
			data-testid="architecture-dashboard-layout"
		>
			<ArchitectureDashboardHeader
				currentRepo={repoName}
				repoList={repoList ?? []}
				onRepoChange={handleRepoChange}
				fileFilter={fileFilter}
				onFileFilterChange={handleFileFilterChange}
			/>

			<main className="container mx-auto px-4 py-6 space-y-6">
				{/* Top row: [Health Score + Violation Count] + Boundary Summary */}
				<div className="flex flex-row gap-6">
					<div className="flex flex-col gap-4">
						<HealthScoreCard
							score={report?.summary.health_score ?? 0}
							totalNodes={report?.summary.total_nodes ?? 0}
							totalEdges={report?.summary.total_edges ?? 0}
							isLoading={isLoading}
						/>
						<ViolationCountCard
							errors={report?.summary.errors ?? 0}
							warnings={report?.summary.warnings ?? 0}
							isLoading={isLoading}
						/>
					</div>
					<div className="flex-1">
						<BoundarySummaryTable
							boundaries={report?.boundaries ?? []}
							isLoading={isLoading}
						/>
					</div>
				</div>

				{/* Middle row: Violation Overview + Hotspots */}
				<div className="flex flex-row gap-6">
					<div className="w-1/2">
						<ViolationOverviewTable
							rules={report?.violation_breakdown_by_rule ?? []}
							selectedRule={selectedRule}
							onRuleSelect={handleRuleSelect}
							isLoading={isLoading}
						/>
					</div>
					<div className="w-1/2">
						<DependencyHotspotsTable
							hotspots={report?.hotspots ?? []}
							isLoading={isLoading}
						/>
					</div>
				</div>

				{/* Bottom: Violations Detail */}
				<ViolationsDetailTable
					violations={report?.violations ?? []}
					selectedRule={selectedRule}
					fileFilter={fileFilter}
					isLoading={isLoading}
					onClearRule={() => handleRuleSelect(undefined)}
					onClearFileFilter={() => handleFileFilterChange("")}
				/>
			</main>
		</div>
	);
}
