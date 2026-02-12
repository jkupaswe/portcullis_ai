import { useQuery } from "@tanstack/react-query";
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { type FormEvent, useId, useMemo, useState } from "react";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { repoListQueryOptions } from "@/lib/queries/repo-queries";
import { isLocalhost } from "@/lib/utils";
import { repoNameSchema } from "@/lib/validation/repo-name";

const SEARCH_LOGO_SRC = "/portcullis-activity.svg";
const SEARCH_LOGO_ALT = "Portcullis logo";
const SEARCH_TITLE = "Portcullis AI";
const SEARCH_PLACEHOLDER = "Find your repository";
const REPO_ERROR_MESSAGE = "Unable to find repository";

export const Route = createFileRoute("/search")({
  component: SearchPage,
});

/**
 * Repo search page component.
 * Renders the repo gate form and routes to the dashboard on submit.
 */
function SearchPage() {
  const [repoName, setRepoName] = useState("");
  const [hasError, setHasError] = useState(false);
  const [repoTableFilter, setRepoTableFilter] = useState("");
  const navigate = useNavigate();
  const { data: repoList, isLoading: isRepoListLoading } = useQuery(
    repoListQueryOptions(),
  );
  const shouldShowRepoTable = isLocalhost();
  const inputId = useId();
  const errorId = `${inputId}-error`;
  const trimmedRepoName = repoName.trim();
  const isSubmitDisabled = trimmedRepoName.length === 0 || isRepoListLoading;

  const filteredRepoList = useMemo(() => {
    if (!repoList) {
      return [];
    }

    const filter = repoTableFilter.trim().toLowerCase();
    if (filter.length === 0) {
      return repoList;
    }

    return repoList.filter((repo) => repo.toLowerCase().includes(filter));
  }, [repoList, repoTableFilter]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const parsedRepo = repoNameSchema.safeParse(repoName);

    if (!parsedRepo.success) {
      setHasError(true);
      return;
    }

    if (!repoList || !repoList.includes(parsedRepo.data)) {
      setHasError(true);
      return;
    }

    setHasError(false);
    void navigate({
      to: "/dashboard",
      search: { repo: parsedRepo.data },
    });
  };

  const handleRepoChange = (value: string) => {
    setRepoName(value);

    if (hasError && value.trim().length > 0) {
      setHasError(false);
    }
  };

  const handleRepoRowClick = (repo: string) => {
    void navigate({
      to: "/dashboard",
      search: { repo },
    });
  };

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <header className="flex items-center justify-end px-6 py-6">
        <ThemeToggle />
      </header>
      <main
        className={`flex flex-1 flex-col items-center gap-10 px-6 pb-16 ${
          shouldShowRepoTable ? "justify-start pt-10" : "justify-center"
        }`}
      >
        <div className="flex items-center gap-4">
          <img
            src={SEARCH_LOGO_SRC}
            alt={SEARCH_LOGO_ALT}
            className="h-14 w-14 dark:invert"
          />
          <h1 className="text-4xl font-semibold tracking-tight">
            {SEARCH_TITLE}
          </h1>
        </div>
        <form
          className="w-full max-w-2xl space-y-2"
          data-testid="repo-search-form"
          onSubmit={handleSubmit}
          noValidate
        >
          <label className="sr-only" htmlFor={inputId}>
            Repository name
          </label>
          <div className="flex w-full items-center gap-3">
            <Input
              id={inputId}
              data-testid="repo-name-input"
              placeholder={SEARCH_PLACEHOLDER}
              value={repoName}
              aria-invalid={hasError}
              aria-describedby={hasError ? errorId : undefined}
              onChange={(event) => handleRepoChange(event.target.value)}
              className="h-14 rounded-2xl text-lg"
            />
            <Button
              type="submit"
              data-testid="repo-search-submit"
              disabled={isSubmitDisabled}
              className="h-14 rounded-2xl px-6 text-base"
            >
              Search
            </Button>
          </div>
          {hasError ? (
            <p
              id={errorId}
              className="text-sm text-destructive"
              data-testid="repo-name-error"
            >
              {REPO_ERROR_MESSAGE}
            </p>
          ) : null}
        </form>

        {shouldShowRepoTable ? (
          <section className="w-full max-w-2xl" aria-label="Repository list">
            <Card>
              <CardHeader>
                <CardTitle>Repos (local)</CardTitle>
                <CardDescription>
                  Click a repo to open the dashboard with it preselected.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <Input
                  value={repoTableFilter}
                  onChange={(event) => setRepoTableFilter(event.target.value)}
                  placeholder="Filter repos…"
                  className="h-11 rounded-xl"
                  data-testid="repo-table-filter"
                />

                <div className="max-h-105 overflow-y-auto rounded-xl border">
                  <Table data-testid="repo-table">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Repository</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {isRepoListLoading ? (
                        <TableRow>
                          <TableCell className="text-muted-foreground">
                            Loading repos…
                          </TableCell>
                        </TableRow>
                      ) : filteredRepoList.length === 0 ? (
                        <TableRow>
                          <TableCell className="text-muted-foreground">
                            No repos found.
                          </TableCell>
                        </TableRow>
                      ) : (
                        filteredRepoList.map((repo) => (
                          <TableRow key={repo}>
                            <TableCell>
                              <button
                                type="button"
                                className="w-full cursor-pointer text-left underline-offset-4 hover:underline"
                                onClick={() => handleRepoRowClick(repo)}
                                data-testid={`repo-table-row-${repo}`}
                              >
                                {repo}
                              </button>
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </div>
              </CardContent>
            </Card>
          </section>
        ) : null}
      </main>
    </div>
  );
}
