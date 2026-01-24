import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/")({
  component: DashboardPage,
});

function DashboardPage() {
  return (
    <div className="min-h-screen bg-background p-8">
      <h1 className="text-2xl font-bold">Portcullis Dashboard</h1>
      <p className="text-muted-foreground mt-2">
        Dashboard components will be added in Step 06.
      </p>
    </div>
  );
}
