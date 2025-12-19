---
name: refactor-safely
description: Plan and execute safe refactoring with temporal awareness
agent: historepo-architect
tools:
  - historepo_validate_refactor_safety
  - historepo_check_zombie_pattern
  - historepo_predict_change_impact
  - historepo_get_breaking_changes
variables:
  - name: target_symbol
    description: The symbol to refactor
    required: true
  - name: refactor_type
    description: Type of refactoring (rename, extract, inline, move)
    required: true
---

# Safe Refactoring Protocol

Execute a `${refactor_type}` refactoring on `${target_symbol}` with full temporal safety checks.

## Pre-Flight Checks

1. **Validate Refactor Safety** - Has similar refactoring been attempted and reverted?
2. **Check Zombie Patterns** - Are we reintroducing previously rejected code?
3. **Predict Change Impact** - What is the blast radius?
4. **Review Breaking Changes** - Any recent breaking changes in this area?

## Refactoring Execution

Only proceed if all checks pass. Then:

1. Generate the refactored code
2. Identify all files that need updates
3. Create migration/deprecation strategy if needed
4. Provide rollback procedure

## Post-Refactoring Verification

- List all tests that should be run
- Identify manual verification points
- Document the change for future developers