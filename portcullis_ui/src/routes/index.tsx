import { createFileRoute, redirect } from "@tanstack/react-router";

export const Route = createFileRoute("/")({
  beforeLoad: () => {
    throw redirect({ to: "/search" });
  },
  component: IndexRedirectPage,
});

/**
 * Placeholder component for the index route.
 * Redirects users to the repo search flow.
 */
function IndexRedirectPage() {
  return null;
}
