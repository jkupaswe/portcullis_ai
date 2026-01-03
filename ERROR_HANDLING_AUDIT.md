# Error Handling & Resilience Audit Report
**Date:** 2026-01-03
**Auditor:** Claude Code
**Status:** Production Readiness Assessment

---

## Executive Summary

This audit analyzed error handling patterns across the Historepo.AI codebase (Python MCP server + TypeScript VSCode extension). The system shows **good intentions** with extensive try/catch usage, but suffers from **inconsistent error handling** that could lead to silent failures and poor user experience.

**Overall Risk Level:** 🟡 **MEDIUM-HIGH**
- No **critical** pilot-blocking issues found
- Several **HIGH** priority issues that degrade UX under failure conditions
- Good infrastructure exists; needs systematic refinement

---

## Critical Findings (🔴 CRITICAL - Blocks Pilot)

### None Found ✅
The codebase has no critical errors that would completely prevent the extension from functioning.

---

## High Priority Issues (🟠 HIGH - Degrades Experience)

### H1. Bare Exception Handler with Silent Failure
**Location:** `historepo_ai/src/services/scip/base_scip_extractor.py:545`

```python
try:
    version = sys.version_info
    return f"{version.major}.{version.minor}"
except:  # ❌ Bare except
    return "3.10"  # Safe default
```

**Risk:** Silently swallows ALL exceptions including KeyboardInterrupt, SystemExit
**Impact:** Impossible to debug; masks programming errors
**Recommendation:**
```python
try:
    version = sys.version_info
    return f"{version.major}.{version.minor}"
except AttributeError:  # Be specific
    return "3.10"
```

---

### H2. Git Operations Return Empty Lists on Error
**Location:** `historepo_ai/src/services/git_service.py:14-41`

```python
def fetch_commits(self, branch: str = 'main', limit: int = 50):
    try:
        commits = list(self.repo.iter_commits(branch, max_count=limit))
    except Exception:
        # ❌ Silently falls back to 'master', then returns empty list
        commits = list(self.repo.iter_commits('master', max_count=limit))
    return commits

def get_file_commits(self, file_path: str, limit: int = 50) -> List:
    try:
        return list(self.repo.iter_commits(paths=file_path, max_count=limit))
    except Exception:
        return []  # ❌ No logging - user has no idea what failed
```

**Risk:** User sees "no commits found" but doesn't know if it's:
- File doesn't exist
- Git repo corrupted
- Permission error
- Branch doesn't exist

**Impact:** Confusing UX, impossible to debug issues
**Recommendation:**
```python
def get_file_commits(self, file_path: str, limit: int = 50) -> List:
    try:
        commits = list(self.repo.iter_commits(paths=file_path, max_count=limit))
        if not commits:
            print(f"[GitService] No commits found for {file_path}", file=sys.stderr)
        return commits
    except git.exc.GitCommandError as e:
        print(f"[GitService] Git error for {file_path}: {e}", file=sys.stderr)
        return []
    except Exception as e:
        print(f"[GitService] Unexpected error getting commits for {file_path}: {e}", file=sys.stderr)
        return []
```

---

### H3. JSON Storage Silently Fails on Decode Errors
**Location:** `historepo_ai/src/storage/json_store.py:71-79`

```python
async def _read_json(self, path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        async with self._get_lock(str(path)):
            return json.loads(path.read_text())
    except (json.JSONDecodeError, IOError):
        return None  # ❌ Corrupted cache files return None, same as "not found"
```

**Risk:** Corrupted cache is indistinguishable from missing cache
**Impact:** Stale/corrupted data silently ignored; no self-healing
**Recommendation:**
```python
async def _read_json(self, path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        async with self._get_lock(str(path)):
            return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        print(f"[JSONStore] Corrupted JSON at {path}, removing: {e}", file=sys.stderr)
        path.unlink()  # Delete corrupted file
        return None
    except IOError as e:
        print(f"[JSONStore] IO error reading {path}: {e}", file=sys.stderr)
        return None
```

---

### H4. No Timeout on Git Subprocess Operations
**Location:** `historepo_ai/src/services/temporal/worktree_manager.py:88-106`

```python
async def _run_git(self, *args, cwd: Optional[str] = None) -> subprocess.CompletedProcess:
    cmd = ["git"] + list(args)
    cwd = cwd or self.repo_path

    process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
        # ❌ No timeout! Could hang indefinitely on network repos
    )
    stdout, stderr = await process.communicate()
    # ...
```

**Risk:** Git operations on network filesystems could hang forever
**Impact:** Extension becomes unresponsive; requires force-kill
**Recommendation:**
```python
async def _run_git(self, *args, cwd: Optional[str] = None, timeout: int = 30) -> subprocess.CompletedProcess:
    cmd = ["git"] + list(args)
    cwd = cwd or self.repo_path

    process = await asyncio.create_subprocess_exec(
        *cmd, cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise WorktreeError(f"Git command timed out after {timeout}s: {' '.join(cmd)}")
    # ...
```

---

### H5. MCP Client Connection Failure Doesn't Degrade Gracefully
**Location:** `historepo-vscode/src/extension.ts:119-131`

```typescript
try {
  logger.info(`Connecting to MCP server for workspace: ${workspaceRoot}`);
  await lifecycleManager.start(workspaceRoot);

  if (config.autoStartAnalysis && mcpClient.isConnected()) {
    logger.info("Auto-starting analysis...");
    await jobManager.startFullAnalysis(config.maxCommitsToAnalyze);
  }
} catch (error) {
  logger.error("Failed to start MCP server on activation", error);
  // ✅ Good: doesn't throw
  // ❌ Bad: no user-visible error message or recovery action
}
```

**Risk:** Extension appears broken, but user has no guidance
**Impact:** Poor first-run experience; users may uninstall
**Recommendation:**
```typescript
} catch (error) {
  logger.error("Failed to start MCP server on activation", error);

  const choice = await vscode.window.showErrorMessage(
    "Historepo failed to start the analysis server. The extension will have limited functionality.",
    "View Logs",
    "Retry",
    "Dismiss"
  );

  if (choice === "View Logs") {
    logger.show();
  } else if (choice === "Retry") {
    await lifecycleManager.start(workspaceRoot);
  }
}
```

---

### H6. SCIP Indexer Subprocess Has No Error Context
**Location:** `historepo_ai/src/services/scip/base_scip_extractor.py` (various locations)

Multiple subprocess calls to `scip-python`, `scip-typescript` etc. fail silently or with minimal context.

**Example Pattern:**
```python
result = subprocess.run(
    ["scip-python", "index"],
    capture_output=True,
    timeout=300
)
if result.returncode != 0:
    print(f"[SCIP] Indexing failed")  # ❌ No stderr, no command shown
    return None
```

**Risk:** Users can't diagnose why indexing fails
**Impact:** "It doesn't work" bug reports with no actionable info
**Recommendation:**
```python
if result.returncode != 0:
    print(f"[SCIP] Command failed: {' '.join(cmd)}", file=sys.stderr)
    print(f"[SCIP] Exit code: {result.returncode}", file=sys.stderr)
    print(f"[SCIP] Stderr: {result.stderr.decode()[:500]}", file=sys.stderr)
    return None
```

---

### H7. Worktree Cleanup Can Leave Orphaned Directories
**Location:** `historepo_ai/src/services/temporal/worktree_manager.py:160-203`

```python
async def remove_worktree(self, worktree: Worktree, force: bool = False) -> bool:
    # ...
    result = await self._run_git(*args)

    if result.returncode != 0:
        # Fallback: try to remove directory directly
        print(f"[WorktreeManager] git worktree remove failed, trying rmtree", file=sys.stderr)
        try:
            if os.path.exists(path):
                shutil.rmtree(path, ignore_errors=True)  # ❌ ignore_errors=True hides failures
        except Exception as e:
            print(f"[WorktreeManager] rmtree failed: {e}", file=sys.stderr)
            return False  # ✅ Good: returns False

    # ❌ But: still updates tracking even if removal failed!
    async with self._lock:
        if path in self._worktrees:
            del self._worktrees[path]
```

**Risk:** Tracking shows worktree removed, but directory still exists → disk space leak
**Impact:** Over time, temp directories accumulate and fill disk
**Recommendation:**
```python
# Only update tracking if actually removed
if result.returncode == 0 or not os.path.exists(path):
    async with self._lock:
        if path in self._worktrees:
            del self._worktrees[path]
    return True
else:
    return False
```

---

## Medium Priority Issues (🟡 MEDIUM - Minor UX Issue)

### M1. No Validation Before Spawning Python Subprocess
**Location:** `historepo-vscode/src/mcp/client.ts:85`

```typescript
this.process = spawn(pythonPath, [serverPath], {
  cwd: workspaceRoot,
  env: { ... },
  stdio: ["pipe", "pipe", "pipe"],
});
// ❌ No check that pythonPath actually exists or is executable
```

**Risk:** Cryptic error if Python path is invalid
**Impact:** "Cannot find module" error instead of "Python not found"
**Recommendation:**
```typescript
// Add before spawn:
if (!fs.existsSync(pythonPath)) {
  throw new Error(`Python executable not found at: ${pythonPath}`);
}
```

---

### M2. Missing Null Checks on Git Repository Object
**Location:** `historepo_ai/src/services/git_service.py:106-108`

```python
def get_current_branch(self) -> str:
    return self.repo.active_branch.name  # ❌ Can fail in detached HEAD state
```

**Risk:** Throws exception in detached HEAD (common during analysis)
**Impact:** Commands fail unexpectedly
**Recommendation:**
```python
def get_current_branch(self) -> str:
    try:
        return self.repo.active_branch.name
    except TypeError:  # Detached HEAD
        return f"detached@{self.repo.head.commit.hexsha[:8]}"
```

---

### M3. Legend Service Falls Back Silently Multiple Times
**Location:** `historepo_ai/src/services/legend_service.py:541-558`

```python
try:
    content = commit.tree[file_path].data_stream.read().decode('utf-8')
except Exception:
    pass  # ❌ Silent fail

try:
    blob = commit.tree / file_path
    content = blob.data_stream.read().decode('utf-8')
except Exception:
    pass  # ❌ Silent fail

try:
    # Try old path
    content = ...
except Exception:
    pass  # ❌ Silent fail

return None  # ❌ User has no idea which path was tried
```

**Risk:** Hard to debug why file content can't be retrieved
**Impact:** "Living Legend" feature silently fails
**Recommendation:** Log each attempt:
```python
print(f"[Legend] Tried commit.tree[{file_path}]: failed", file=sys.stderr)
print(f"[Legend] Tried commit.tree / {file_path}: failed", file=sys.stderr)
print(f"[Legend] All methods failed for {file_path} at {commit.hexsha[:8]}", file=sys.stderr)
```

---

### M4. SCIP Store Write Operations Not Atomic
**Location:** `historepo_ai/src/storage/scip_store.py:183-194`

```python
async def save_index(self, repo_id: str, commit_hash: str, index_data: Dict, metadata: SCIPIndexMetadata) -> bool:
    try:
        index_path = self._get_index_path(repo_id, commit_hash)
        index_path.parent.mkdir(parents=True, exist_ok=True)

        with gzip.open(index_path, 'wt', encoding='utf-8') as f:
            json.dump(index_data, f, default=str)
        # ❌ If crash here, file is corrupt but marked as written

        await self._update_metadata(repo_id, commit_hash, metadata)
        return True
    except Exception as e:
        print(f"[SCIPStore] Failed to save index: {e}")
        return False
```

**Risk:** Partial writes leave corrupted data
**Impact:** Subsequent reads fail, cache is invalid
**Recommendation:**
```python
# Write to temp file first
temp_path = index_path.with_suffix('.tmp')
with gzip.open(temp_path, 'wt', encoding='utf-8') as f:
    json.dump(index_data, f, default=str)

# Atomic rename
temp_path.rename(index_path)
```

---

### M5. No Retry Logic for LLM API Calls
**Location:** `historepo_ai/src/services/llm_service.py` (assumed location, not fully audited)

**Risk:** Transient network errors cause permanent failures
**Impact:** User must manually retry expensive operations
**Recommendation:** Add exponential backoff for 5xx errors

---

### M6. Extension Activation Can Throw and Block Startup
**Location:** `historepo-vscode/src/extension.ts:135-139`

```typescript
} catch (error) {
  console.error("🕰️ HISTOREPO: Activation failed!", error);
  vscode.window.showErrorMessage(`Historepo activation failed: ${error}`);
  throw error;  // ❌ This prevents extension from loading at all
}
```

**Risk:** Any activation error makes extension completely unavailable
**Impact:** One broken workspace blocks extension in all workspaces
**Recommendation:**
```typescript
// Don't throw - let extension load in degraded mode
} catch (error) {
  logger?.error("Activation failed, running in degraded mode", error);
  vscode.window.showWarningMessage(
    "Historepo loaded with limited functionality. Check Output panel for details."
  );
  // Don't throw - extension is still usable for commands/UI
}
```

---

## Low Priority Issues (🟢 LOW - Polish)

### L1. Inconsistent Error Logging (print vs logger)
**Files:** Most Python files

Mix of `print(f"...", file=sys.stderr)` and structured logging. Not critical but makes log parsing harder.

**Recommendation:** Standardize on Python's `logging` module with structured fields.

---

### L2. User-Facing Errors Lack Actionable Guidance
**Example:** `historepo_ai/src/server/mcp_server.py:641`

```python
return [TextContent(
    type="text",
    text=f"No commit history found for `{file_path}` in repository `{repo_path}`.\n\nThe file may not exist or has no commits."
)]
# ❌ Doesn't tell user how to fix (check spelling? check if committed?)
```

**Recommendation:** Add troubleshooting steps:
```python
text=f"No commit history found for `{file_path}`.\n\n"
     f"**Possible reasons:**\n"
     f"- File path is incorrect (try absolute path)\n"
     f"- File not yet committed to git\n"
     f"- File in .gitignore\n\n"
     f"**Repository:** {repo_path}"
```

---

### L3. Missing Timeout on MCP Client Initialize
**Location:** `historepo-vscode/src/mcp/client.ts:166-181`

```typescript
const result = await this.sendRequest(
  "initialize",
  { ... },
  10000  // ✅ Has timeout
);
```

**Status:** ✅ Already has timeout - good!

---

### L4. No Health Check for Long-Running MCP Server
**Issue:** MCP server could crash silently, extension doesn't detect until next command

**Recommendation:** Add periodic health check ping

---

## Graceful Degradation Analysis

### ✅ GOOD: SCIP Indexer Availability
**Location:** `historepo_ai/src/services/scip_service.py:111-142`

```python
if HAS_SCIP:
    self._init_extractors()

for lang in ["python", "typescript", ...]:
    try:
        extractor = get_scip_extractor(lang, repo_path)
        if extractor and extractor.is_available():
            self._extractors[lang] = extractor
    except Exception as e:
        print(f"[SCIPService] Failed to init {lang} extractor: {e}")
        # ✅ Continues without that language
```

**Status:** ✅ Excellent - gracefully degrades to Tree-sitter fallback

---

### ✅ GOOD: LLM Service Optional
**Location:** `historepo_ai/src/server/mcp_server.py:176-202`

```python
llm_service = None
llm_error = None
try:
    llm_service = LLMService()
except ValueError as e:
    llm_error = str(e)  # ✅ Stores error for later display
except Exception as e:
    llm_error = f"LLM initialization failed: {str(e)}"

# Later tools check if llm_service exists
if not legend_service:
    return [TextContent(text=f"⚠️ **Living Legend unavailable**\n\n{error_msg}")]
```

**Status:** ✅ Excellent - extension works without LLM, shows helpful error

---

### ⚠️ NEEDS IMPROVEMENT: Git Operation Failures
**Location:** `historepo_ai/src/services/git_service.py`

**Current:** Returns empty lists
**Should:** Raise specific exceptions that callers can handle

---

### ⚠️ NEEDS IMPROVEMENT: Dependency Installation Failures
**Location:** `historepo-vscode/src/mcp/lifecycle.ts:234-276`

**Current:** Shows progress notification, then throws error
**Should:** Offer "Continue without dependencies" or "Use bundled Python"

---

## Malformed Repository Structures

### ⚠️ NOT TESTED: Bare Repositories
Git bare repositories have no working directory. Code assumes `repo.working_dir` always exists.

**Location:** `historepo_ai/src/services/scip_service.py:122`
```python
repo_path = str(self.git_service.repo.working_dir)  # ❌ None for bare repos
```

**Recommendation:** Check `repo.bare` and handle gracefully

---

### ✅ GOOD: Missing .git Directory
**Location:** `historepo_ai/src/server/mcp_server.py:89-100`

```python
def _find_git_root(start_path: str) -> str:
    current = os.path.abspath(start_path)
    for _ in range(15):
        git_dir = os.path.join(current, '.git')
        if os.path.isdir(git_dir):
            return current
        # ... traverse up
    return None  # ✅ Returns None instead of crashing
```

**Status:** ✅ Good - returns None, caller handles it

---

## Prioritized Remediation Checklist

### 🔴 Fix Immediately (Before Pilot)
None - no pilot-blocking issues

---

### 🟠 Fix This Sprint (High Priority)
- [ ] **H1:** Replace bare `except:` with specific exception types in `base_scip_extractor.py:545`
- [ ] **H2:** Add logging to `GitService` error handlers (all methods)
- [ ] **H3:** Add corrupted-file deletion to `JSONStore._read_json()`
- [ ] **H4:** Add timeout to `WorktreeManager._run_git()`
- [ ] **H5:** Show actionable error message on MCP connection failure in `extension.ts`
- [ ] **H6:** Add stderr logging to all SCIP subprocess calls
- [ ] **H7:** Fix worktree tracking updates to only happen after confirmed removal

---

### 🟡 Fix Next Sprint (Medium Priority)
- [ ] **M1:** Validate Python path exists before spawning in `client.ts`
- [ ] **M2:** Handle detached HEAD state in `get_current_branch()`
- [ ] **M3:** Add debug logging for Legend Service file retrieval attempts
- [ ] **M4:** Make SCIP store writes atomic with temp file + rename
- [ ] **M5:** Add retry logic with exponential backoff for LLM API calls
- [ ] **M6:** Don't throw in extension activation - degrade gracefully

---

### 🟢 Future Improvements (Low Priority)
- [ ] **L1:** Migrate from `print()` to structured logging throughout Python code
- [ ] **L2:** Add troubleshooting steps to all user-facing error messages
- [ ] **L4:** Add periodic health check for MCP server process

---

## Testing Recommendations

### Fault Injection Tests Needed
1. **Network timeouts:** Mock git operations that hang
2. **Corrupted cache files:** Create malformed JSON in `.historepo/`
3. **Missing dependencies:** Test without scip-python installed
4. **Detached HEAD:** Test git operations when not on a branch
5. **Bare repositories:** Test with `git clone --bare`
6. **Disk full:** Mock ENOSPC during store writes
7. **Process crashes:** Kill MCP server mid-operation
8. **Invalid Python paths:** Test with non-existent Python executable

---

## Metrics & Observability Gaps

**Missing:**
- No structured error tracking (no Sentry/error IDs)
- No metrics on error rates per tool
- No user-facing error codes for support
- No automatic error reporting

**Recommendation:** Add error tracking service integration

---

## Conclusion

**Summary:**
- ✅ **No critical blockers** - extension is functional
- 🟠 **7 high-priority issues** - will degrade UX under failure
- 🟡 **6 medium-priority issues** - minor quality improvements
- 🟢 **4 low-priority issues** - polish

**Top 3 Fixes for Maximum Impact:**
1. **H4 + H7:** Fix worktree management (timeouts + cleanup tracking)
2. **H2:** Add logging to GitService (most common code path)
3. **H5:** Improve MCP connection failure UX (first-run experience)

**Estimated Effort:** 3-5 days for all HIGH priority fixes

**Production Readiness:** 🟡 **Ready with caveats** - works well in happy path, but error cases need improvement before GA.
