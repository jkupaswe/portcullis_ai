import type { ArchitectureReport } from "@/types/architecture";
import { langchainReport } from "./langchain-report";
import { offerletrReport } from "./offerletr-report";

/** Map of repo name → ArchitectureReport for mock data lookup */
export const MOCK_ARCHITECTURE_REPORTS: Record<string, ArchitectureReport> = {
	"offerletr/landing-page": offerletrReport,
	"langchain-ai/langchain": langchainReport,
};

/** List of available mock repo names */
export const MOCK_REPO_NAMES: string[] = Object.keys(MOCK_ARCHITECTURE_REPORTS);
