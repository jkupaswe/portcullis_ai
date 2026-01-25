# Step 02: Install Dependencies

## Objective

Install additional shadcn/ui components, Recharts for charting, and Playwright for E2E testing.

## shadcn Components to Add

Run these commands in the `portcullis_ui` directory:

```bash
# Required for dashboard
npx shadcn@latest add dropdown-menu
npx shadcn@latest add table
npx shadcn@latest add skeleton
npx shadcn@latest add tabs
npx shadcn@latest add tooltip
npx shadcn@latest add dialog

# Already installed (verify): badge, button, card, checkbox, select, separator
```

## npm Packages to Install

```bash
# Charts library
pnpm add recharts

# Playwright for E2E testing
pnpm add -D @playwright/test
npx playwright install
```

## Expected New Files After shadcn Add

```
src/components/ui/dropdown-menu.tsx
src/components/ui/table.tsx
src/components/ui/skeleton.tsx
src/components/ui/tabs.tsx
src/components/ui/tooltip.tsx
src/components/ui/dialog.tsx
```

## Playwright Configuration

After installing Playwright, create `playwright.config.ts`:

```typescript
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: [["line"]],
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "pnpm dev",
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
  },
});
```

## Package.json Scripts to Add

```json
{
  "scripts": {
    "test:e2e": "playwright test --reporter=line",
    "test:e2e:ui": "playwright test --ui"
  }
}
```

## Verification

After installation, verify the components are properly added:

```bash
# Check for new component files
ls -la src/components/ui/

# Verify no TypeScript errors
pnpm check

# Verify app still runs
pnpm dev

# Verify Playwright is installed
npx playwright --version
```

## Package.json Expected Additions

The shadcn CLI will automatically add required Radix dependencies:
- `@radix-ui/react-dropdown-menu`
- `@radix-ui/react-tooltip`
- `@radix-ui/react-dialog`
- `@radix-ui/react-tabs`

## Prompt for Implementation

```
Install the following dependencies in the portcullis_ui project:

1. shadcn/ui components:
   npx shadcn@latest add dropdown-menu table skeleton tabs tooltip dialog -y

2. Recharts for charting:
   pnpm add recharts

3. Playwright for E2E testing:
   pnpm add -D @playwright/test
   npx playwright install chromium

4. Create playwright.config.ts with:
   - testDir: "./e2e"
   - reporter: [["line"]]
   - baseURL: "http://localhost:3000"
   - webServer pointing to pnpm dev

5. Add scripts to package.json:
   - "test:e2e": "playwright test --reporter=line"
   - "test:e2e:ui": "playwright test --ui"

6. Create e2e/ directory for test files

After installation, verify:
1. All component files exist in src/components/ui/
2. No TypeScript errors (pnpm check)
3. Dev server runs (pnpm dev)
4. Playwright can run (npx playwright --version)
```
