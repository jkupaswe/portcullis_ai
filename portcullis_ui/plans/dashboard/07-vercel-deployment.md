# Step 07: Vercel Deployment

## Objective

Configure the project for Vercel deployment using Nitro, which is already set up in the vite config.

## Current State

The project already has Nitro configured in `vite.config.ts`:

```typescript
import { nitro } from 'nitro/vite'
// ...
plugins: [
  devtools(),
  nitro(),
  // ...
]
```

## Verification Steps

### 1. Verify Nitro Configuration

The project is already configured with Nitro. No changes needed to `vite.config.ts`.

### 2. Add Vercel Configuration (Optional)

Create `vercel.json` for any custom settings:

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "framework": null,
  "buildCommand": "pnpm build",
  "outputDirectory": ".output/public",
  "installCommand": "pnpm install"
}
```

Note: Vercel should auto-detect TanStack Start with Nitro, so this file may not be necessary.

### 3. Environment Variables

Set these in Vercel dashboard (Settings > Environment Variables):

| Variable | Description | Required |
|----------|-------------|----------|
| `DATABASE_URL` | Neon PostgreSQL connection string | For DB (later) |
| `POSTHOG_API_KEY` | PostHog project API key | For telemetry (later) |

For MVP with mock data, no environment variables are required.

### 4. Build and Test Locally

```bash
# Build the project
pnpm build

# Preview the production build
pnpm preview
```

### 5. Deploy to Vercel

Option A: Via Vercel CLI
```bash
# Install Vercel CLI
pnpm add -g vercel

# Deploy
vercel
```

Option B: Via GitHub Integration
1. Push code to GitHub
2. Import repository in Vercel dashboard
3. Vercel auto-detects settings and deploys

## Deployment Checklist

- [ ] `pnpm build` completes without errors
- [ ] `pnpm preview` serves the app correctly
- [ ] Vercel deployment succeeds
- [ ] All dashboard components render on deployed site
- [ ] Theme toggle works
- [ ] URL filters work (shareable links)

## Troubleshooting

### Build Errors

If you see Nitro-related errors:
1. Ensure `nitro` package is installed: `pnpm add nitro`
2. Clear cache: `rm -rf .nitro .output node_modules/.vite`
3. Rebuild: `pnpm build`

### SSR Issues

If you see hydration errors:
1. Check `suppressHydrationWarning` is on `<html>` tag
2. Verify theme inline script is in `<head>`
3. Check for any non-deterministic rendering

## Prompt for Implementation

```
Prepare the Portcullis dashboard for Vercel deployment.

1. Verify vite.config.ts has nitro() plugin (should already exist)

2. Create vercel.json with:
   - buildCommand: "pnpm build"
   - No framework override (let Vercel auto-detect)

3. Test the build locally:
   - Run pnpm build
   - Run pnpm preview
   - Verify dashboard renders correctly

4. Deploy to Vercel:
   - Use vercel CLI or GitHub integration
   - No environment variables needed for MVP (using mock data)

5. Verify deployed site:
   - Dashboard loads
   - Theme toggle works
   - Filters update URL
   - All widgets display mock data
```
