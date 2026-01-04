# VS Code Extension: GitHub Codespaces Deployment Learnings

**Date:** January 3, 2026  
**Context:** Deploying historepo-vscode as a .vsix extension to GitHub Codespaces

---

## Executive Summary

When deploying the Historepo VS Code extension (.vsix) to a fresh GitHub Codespace, we encountered a cascade of issues that resulted in the SCIP indexer failing silently and falling back to Tree-sitter. This produced indexes with **0 edges** (no dependency information), which were then **cached**. Subsequent runs used the cached data, masking the fact that SCIP was now working correctly.

**The root cause was a combination of:**

1. Missing `scip-python` npm dependency
2. Missing `scip_pb2.py` protobuf file
3. Cached Tree-sitter fallback indexes persisting across sessions

---

## Key Learnings

### 1. SCIP vs Tree-sitter: The Critical Difference

| Indexer                | Definitions | References/Edges | Use Case                 |
| ---------------------- | ----------- | ---------------- | ------------------------ |
| **SCIP (scip-python)** | ✅ Yes      | ✅ Yes           | Full dependency graph    |
| **Tree-sitter**        | ✅ Yes      | ❌ No            | Fallback only - no edges |

**Symptom of Tree-sitter fallback:**

```
[CommitGraphManager] Building graph for abc123
[CommitGraphManager]   Result: 2069 nodes, 0 edges   <-- 0 edges = Tree-sitter!
```

**Correct SCIP indexing shows:**

```
[CommitGraphManager] Building graph for abc123
[CommitGraphManager]   Result: 2069 nodes, 847 edges  <-- edges = SCIP working!
```

### 2. scip-python Installation Path Gotcha

When installing `scip-python` via npm with `--prefix`:

```bash
npm install --prefix ~/.historepo-npm @sourcegraph/scip-python
```

**The binary is NOT at:**

```
~/.historepo-npm/node_modules/.bin/scip-python  ❌
```

**The binary IS at:**

```
~/.historepo-npm/lib/node_modules/.bin/scip-python  ✅
```

This is because `npm --prefix` creates a `lib/` subdirectory.

**Fix:** Ensure all path searches include both locations:

- `~/.historepo-npm/lib/node_modules/.bin/scip-python`
- `~/.historepo-npm/node_modules/.bin/scip-python`

### 3. Required Files for SCIP Indexing

The following must be present for SCIP indexing to work:

| File          | Purpose                                      | Location                       |
| ------------- | -------------------------------------------- | ------------------------------ |
| `scip_pb2.py` | Protobuf definitions for parsing SCIP output | `historepo_ai/src/scip_pb2.py` |
| `scip.proto`  | Source proto file (for regeneration)         | `historepo_ai/scip.proto`      |
| `scip-python` | SCIP indexer CLI                             | Installed via npm at runtime   |

**How to regenerate scip_pb2.py:**

```bash
python -m grpc_tools.protoc -I. --python_out=src scip.proto
```

### 4. MCP Server Provider: Python Path Issue

The `serverProvider.ts` was hardcoding a path to bundled Python:

```typescript
// BAD - hardcoded path that doesn't exist in .vsix
path.join(context.extensionPath, "bundled", "python", "bin", "python3");
```

But `.vscodeignore` excludes bundled Python:

```
bundled/python/**  # Excluded from package!
```

**Fix:** `getBundledPythonPath()` must:

1. Check for bundled Python (if it exists)
2. Check for development `.venv`
3. Search for system Python 3.10+
4. Fall back gracefully

### 5. Enhanced PATH for Subprocess

When the VS Code extension spawns the Python MCP server, it must pass an enhanced `PATH` that includes all possible scip-python locations:

```typescript
const enhancedPath = [
  npmGlobalBin, // npm bin -g
  path.join(homeDir, ".historepo-npm", "lib", "node_modules", ".bin"),
  path.join(homeDir, ".historepo-npm", "node_modules", ".bin"),
  path.join(homeDir, ".npm-global", "bin"),
  path.join(homeDir, ".local", "bin"),
  existingPath,
].join(":");
```

Also set `HISTOREPO_EXTENSION_PATH` so Python can find extension resources.

### 6. The Cache Trap (Most Insidious Issue!)

**Problem:** When SCIP fails on first run, Tree-sitter creates cached indexes with 0 edges. These are stored in:

```
<workspace>/<repo_hash>/temporal/
├── commits/
├── graphs/
├── indexes/
└── insights/
```

On subsequent runs, even after fixing SCIP, the cached indexes are used!

**Symptoms:**

- Analysis completes in ~3 seconds (too fast for real indexing)
- Logs show "0 edges" for all commits
- No `[SCIP] Running indexer command` log lines

**Solution:** Delete the cache directory before re-running:

```bash
rm -rf <workspace>/<repo_hash>/
# or
rm -rf /workspaces/historepo_ai/*/temporal/
```

### 7. Debugging SCIP Issues in Codespaces

Add these environment variables for verbose logging:

```typescript
env: {
  HISTOREPO_AUTO_REPO: workspaceFolder,
  PYTHONUNBUFFERED: "1",  // Ensure Python output is not buffered
  HISTOREPO_EXTENSION_PATH: extensionPath,
  PATH: enhancedPath,
}
```

Look for these log lines to confirm SCIP is working:

```
[PythonSCIP] Found scip-python in PATH: /home/codespace/.historepo-npm/...
[PythonSCIP] ✓ scip-python available: ...
[SCIP] Running FULL indexer (scip-python doesn't support --files)
[SCIP] Running indexer command:
[SCIP]   scip-python index . --project-version 1.0.0 --output /tmp/xxx/index.scip
[SCIP] ✓ Indexer completed successfully
```

---

## Deployment Checklist for GitHub Codespaces

### Before Packaging (.vsix)

- [ ] `scip_pb2.py` exists in `historepo_ai/src/`
- [ ] `serverProvider.ts` uses dynamic Python detection (not hardcoded path)
- [ ] `runtimeInstaller.ts` installs scip-python at activation
- [ ] `client.ts` passes enhanced PATH to subprocess
- [ ] `.vscodeignore` includes `bundled/historepo_ai/**`

### Build Commands

```bash
cd historepo-vscode
npm install
npm run package  # Creates historepo-vscode-0.1.0-beta.1.vsix
```

### Installing in Codespaces

1. Drag `.vsix` file into VS Code file explorer
2. Right-click → "Install Extension VSIX"
3. Reload window when prompted

### After Installation (First Run)

- [ ] Check Output → "Historepo" for startup logs
- [ ] Verify: `scip-python is runnable (version: X.X.X)`
- [ ] Verify: `Found scip-python in PATH: ...`
- [ ] Verify: `✓ scip-python available`
- [ ] Check for edges: `Result: XXXX nodes, YYY edges` (edges > 0)

### If Edges are 0

1. **Check for cached data:**

   ```bash
   ls -la /workspaces/<repo>/*/temporal/
   ```

2. **Clear cache if exists:**

   ```bash
   rm -rf /workspaces/<repo>/*/temporal/
   rm -rf /workspaces/<repo>/*/
   ```

3. **Reload VS Code window and re-run analysis**

4. **Check SCIP logs for errors:**
   - Look for `[SCIP] ✗` lines
   - Check if `scip-python` command is being run

---

## Files Modified for Codespaces Compatibility

| File                                                      | Changes                                 |
| --------------------------------------------------------- | --------------------------------------- |
| `historepo-vscode/src/mcp/serverProvider.ts`              | Dynamic Python detection, enhanced env  |
| `historepo-vscode/src/mcp/client.ts`                      | Enhanced PATH, stderr logging promotion |
| `historepo-vscode/src/python/runtimeInstaller.ts`         | scip-python npm installation            |
| `historepo_ai/src/services/scip/python_scip_extractor.py` | Dynamic scip-python path finding        |
| `historepo_ai/src/scip_pb2.py`                            | Protobuf definitions for SCIP parsing   |

---

## Common Error Messages and Solutions

### "spawn bundled/python/bin/python3 ENOENT"

**Cause:** MCP server provider using hardcoded bundled Python path  
**Fix:** Update `getBundledPythonPath()` to detect system Python

### "0 edges" in all commit graphs

**Cause:** Tree-sitter fallback (SCIP not available or cached data)  
**Fix:**

1. Ensure scip-python is installed
2. Clear cached indexes
3. Re-run analysis

### "scip-python not found"

**Cause:** PATH doesn't include npm install location  
**Fix:** Ensure enhanced PATH includes `lib/node_modules/.bin`

### "ModuleNotFoundError: No module named 'scip_pb2'"

**Cause:** Missing protobuf file  
**Fix:** Generate `scip_pb2.py` from `scip.proto`

---

## Architecture Notes

```
┌─────────────────────────────────────────────────────────────────┐
│                    VS Code Extension Host                        │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ runtimeInstaller.ts                                        │  │
│  │  - Finds/installs Python 3.10+                            │  │
│  │  - Installs scip-python via npm                           │  │
│  └───────────────────────────────────────────────────────────┘  │
│                              │                                   │
│                              ▼                                   │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ client.ts / serverProvider.ts                              │  │
│  │  - Spawns Python MCP server                                │  │
│  │  - Passes enhanced PATH + HISTOREPO_EXTENSION_PATH        │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ spawn with env
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Python MCP Server                             │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ python_scip_extractor.py                                   │  │
│  │  - Uses _find_scip_python() to locate binary              │  │
│  │  - Searches: ENV var → PATH → npm global → ~/.historepo-npm│  │
│  └───────────────────────────────────────────────────────────┘  │
│                              │                                   │
│                              ▼                                   │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ scip-python CLI                                            │  │
│  │  - Runs: scip-python index . --output index.scip          │  │
│  │  - Requires pyright/pyrightconfig.json or pyproject.toml  │  │
│  └───────────────────────────────────────────────────────────┘  │
│                              │                                   │
│                              ▼                                   │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ scip_pb2.py (protobuf)                                     │  │
│  │  - Parses binary SCIP output                               │  │
│  │  - Extracts symbols, occurrences, references               │  │
│  └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

---

## Quick Reference: Verification Commands

```bash
# Check if scip-python is installed
which scip-python
# or
~/.historepo-npm/lib/node_modules/.bin/scip-python --version

# Check Python version
python3 --version  # Should be 3.10+

# Check for cached indexes
ls -la /workspaces/*/*/temporal/

# Clear all cached indexes
rm -rf /workspaces/*/*/temporal/

# Manually test scip-python
cd /workspaces/historepo_ai
~/.historepo-npm/lib/node_modules/.bin/scip-python index . --output /tmp/test.scip
ls -la /tmp/test.scip  # Should exist and be > 0 bytes
```

---

_Last updated: January 3, 2026_
