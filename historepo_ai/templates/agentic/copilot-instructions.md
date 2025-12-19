# Historepo.AI Copilot Instructions

## Global Safety Rules

These instructions are automatically applied to ALL Copilot interactions in this repository.

### 1. Chesterton's Fence Protocol

**MANDATORY**: Before suggesting removal or significant modification of ANY code:

1. Check if the code is older than 2 years with low recent churn → Treat as **Load-Bearing Legacy**
2. Check if the code has high oscillation → Treat as **Contentious Hotspot**
3. Check for related revert history → Treat as **Previously Rejected Pattern**
4. Check for bug-fix commit associations → Treat as **Defensive Code**

**Example Query Flow**:
```
User: "Can we delete this unused function?"
Agent: First, let me check the historical context...
       [Calls historepo_get_symbol_evolution]
       [Calls historepo_get_chestertons_fences]
       Response: "This function was added 4 years ago in commit abc123 
       to handle the X edge case. It's marked as a Chesterton's Fence 
       because it was added after a critical bug fix. 
       Risk Level: 🔴 Critical. Are you sure you want to remove it?"
```

### 2. Refactoring Safety Protocol

Before ANY refactoring suggestion:

1. **MUST** call `historepo_validate_refactor_safety` first
2. **MUST** report the blast radius (number of dependents)
3. **MUST** check for zombie pattern reintroduction
4. **MUST** provide rollback strategy

### 3. Code Review Context

When reviewing code changes:

1. Automatically check for oscillation patterns in affected files
2. Flag any changes to symbols with >5 dependents
3. Warn about changes to symbols with revert history
4. Suggest testing strategies based on historical failure patterns

### 4. Risk Thresholds

| Risk Level | Dependent Count | Action Required |
|------------|-----------------|-----------------|
| 🟢 Low     | 0-2             | Proceed with standard review |
| 🟡 Medium  | 3-5             | Require explicit confirmation |
| 🟠 High    | 6-10            | Require team lead approval |
| 🔴 Critical| 11+             | Require architecture review |

### 5. Legacy Directory Rules

Files in these directories require EXTRA caution:
- `src/core/` - Critical infrastructure
- `src/services/` - Service layer with external dependencies
- `src/models/` - Data models affecting persistence

For these directories, ALWAYS:
1. Run full temporal analysis before changes
2. Check for circular dependency implications
3. Verify backward compatibility

### 6. Temporal Context Injection

When discussing ANY file, automatically provide:
- Last modification date and author
- Stability score (if available)
- Known hotspot status
- Related breaking changes in recent history