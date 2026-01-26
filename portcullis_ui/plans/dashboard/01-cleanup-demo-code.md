# Step 01: Cleanup Demo Code

## Objective

Remove all demo/template code and resume-related files to create a clean foundation for the dashboard. The application should have only the root route (`/`) after cleanup.

## Files to Delete

### Demo Routes (entire folder)
```
src/routes/demo/          # Delete entire folder (15+ files)
```

### Demo Data Files
```
src/data/demo-table-data.ts
src/data/demo.punk-songs.ts
```

### Demo Hooks
```
src/hooks/demo.form-context.ts
src/hooks/demo.form.ts
```

### Demo Lib Files
```
src/lib/demo-store.ts
src/lib/demo-store-devtools.tsx
```

### Demo Components
```
src/components/demo.FormComponents.tsx
```

### Resume-Related Files
```
src/components/ResumeAssistant.tsx
src/components/ResumeAssistantButton.tsx
src/lib/resume-ai-hook.ts
src/lib/resume-tools.ts
src/routes/api.resume-chat.ts
content/education/           # Delete entire folder
content/jobs/                # Delete entire folder
```

### Content Collections Config (if only used for resume)
```
content-collections.ts       # Review - may need to keep but empty
```

## Files to Modify

### 1. `src/routes/__root.tsx`

**Current state:** Imports `Header` and `StoreDevtools`

**Changes needed:**
- Remove `Header` import and usage (dashboard has its own header)
- Remove `StoreDevtools` import (demo-related)
- Update page title from "TanStack Start Starter" to "Portcullis"
- Keep TanStack Query devtools

**Target code:**
```tsx
import {
  HeadContent,
  Scripts,
  createRootRouteWithContext,
} from "@tanstack/react-router";
import { TanStackRouterDevtoolsPanel } from "@tanstack/react-router-devtools";
import { TanStackDevtools } from "@tanstack/react-devtools";

import TanStackQueryDevtools from "../integrations/tanstack-query/devtools";

import appCss from "../styles.css?url";

import type { QueryClient } from "@tanstack/react-query";

interface MyRouterContext {
  queryClient: QueryClient;
}

export const Route = createRootRouteWithContext<MyRouterContext>()({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: "Portcullis" },
    ],
    links: [
      { rel: "stylesheet", href: appCss },
    ],
  }),
  shellComponent: RootDocument,
});

function RootDocument({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <HeadContent />
      </head>
      <body className="bg-background text-foreground">
        {children}
        <TanStackDevtools
          config={{ position: "bottom-right" }}
          plugins={[
            { name: "TanStack Router", render: <TanStackRouterDevtoolsPanel /> },
            TanStackQueryDevtools,
          ]}
        />
        <Scripts />
      </body>
    </html>
  );
}
```

### 2. `src/routes/index.tsx`

**Current state:** Resume viewer with job filtering

**Changes needed:**
- Remove all resume-related code
- Replace with placeholder dashboard component (will be built in Step 06)

**Target code (temporary placeholder):**
```tsx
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
```

### 3. `src/components/Header.tsx`

**Action:** Delete entire file (dashboard will have its own header component)

## Side Effects to Watch

1. **Route tree regeneration** — After deleting routes, run `pnpm dev` to regenerate `routeTree.gen.ts`

2. **Content Collections** — If `content-collections.ts` references `jobs` or `education`, update or remove it:
   ```ts
   // If keeping content-collections for future use, make it empty:
   import { defineCollection, defineConfig } from "@content-collections/core";
   export default defineConfig({ collections: [] });
   ```

3. **Package.json AI deps** — The following AI-related deps were used by resume chat. Keep them (may be useful later):
   - `@tanstack/ai`, `@tanstack/ai-anthropic`, `@tanstack/ai-openai`, etc.

4. **TypeScript errors** — After cleanup, run `pnpm check` to verify no broken imports

## Terminal Commands

```bash
# Delete all demo and resume files
cd /home/darius/Projects/portcullis_ai/portcullis_ui

rm -rf src/routes/demo \
  src/data/demo-table-data.ts \
  src/data/demo.punk-songs.ts \
  src/hooks/demo.form-context.ts \
  src/hooks/demo.form.ts \
  src/lib/demo-store.ts \
  src/lib/demo-store-devtools.tsx \
  src/components/demo.FormComponents.tsx \
  src/components/ResumeAssistant.tsx \
  src/components/ResumeAssistantButton.tsx \
  src/lib/resume-ai-hook.ts \
  src/lib/resume-tools.ts \
  src/routes/api.resume-chat.ts \
  content/education \
  content/jobs \
  src/components/Header.tsx
```

## Verification Checklist

- [ ] `pnpm dev` starts without errors
- [ ] Only `/` route exists (check devtools)
- [ ] No TypeScript errors (`pnpm check`)
- [ ] No Biome lint errors (`pnpm lint`)
- [ ] Page displays placeholder "Portcullis Dashboard" text

## Prompt for Implementation

```
Delete all demo and resume-related code from the portcullis_ui project. 

Delete these files/folders:
- src/routes/demo/ (entire folder)
- src/data/demo-table-data.ts
- src/data/demo.punk-songs.ts  
- src/hooks/demo.form-context.ts
- src/hooks/demo.form.ts
- src/lib/demo-store.ts
- src/lib/demo-store-devtools.tsx
- src/components/demo.FormComponents.tsx
- src/components/ResumeAssistant.tsx
- src/components/ResumeAssistantButton.tsx
- src/lib/resume-ai-hook.ts
- src/lib/resume-tools.ts
- src/routes/api.resume-chat.ts
- content/education/ (entire folder)
- content/jobs/ (entire folder)
- src/components/Header.tsx

Update src/routes/__root.tsx to:
- Remove Header import and usage
- Remove StoreDevtools import and usage
- Update title to "Portcullis"
- Add className="bg-background text-foreground" to body

Update src/routes/index.tsx to be a simple placeholder with heading "Portcullis Dashboard"

Update content-collections.ts to have empty collections array.

After changes, verify no TypeScript or Biome errors.
```
