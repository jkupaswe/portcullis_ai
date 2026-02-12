import { z } from "zod";

const MIN_REPO_NAME_LENGTH = 1;
const MAX_REPO_NAME_LENGTH = 64;
const DISALLOWED_SUFFIXES = [".git", ".atom"];
// Example valid: "portcullis-ai", invalid: "portcullis--ai" (double separator)
const REPO_NAME_REGEX = /^[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*$/;
const RESERVED_REPO_NAMES = new Set([
	"about",
	"account",
	"accounts",
	"admin",
	"api",
	"apps",
	"assets",
	"dashboard",
	"download",
	"downloads",
	"explore",
	"features",
	"help",
	"import",
	"login",
	"marketplace",
	"oauth",
	"organizations",
	"projects",
	"public",
	"search",
	"snippets",
	"status",
	"support",
	"tour",
	"users",
]);

/**
 * Normalizes and validates repository names across GitHub, GitLab, and Azure DevOps.
 * Applies lowercase normalization, length limits, separator rules, and reserved name checks.
 */
export const repoNameSchema = z.preprocess(
	(value) => {
		if (typeof value === "string") {
			return value.trim().toLowerCase();
		}
		return value;
	},
	z
		.string()
		.min(MIN_REPO_NAME_LENGTH)
		.max(MAX_REPO_NAME_LENGTH)
		.regex(REPO_NAME_REGEX)
		.refine(
			(name) => !DISALLOWED_SUFFIXES.some((suffix) => name.endsWith(suffix)),
			{ message: "Repository name cannot end with .git or .atom" },
		)
		.refine((name) => !RESERVED_REPO_NAMES.has(name), {
			message: "Repository name is reserved by hosting providers",
		}),
);
