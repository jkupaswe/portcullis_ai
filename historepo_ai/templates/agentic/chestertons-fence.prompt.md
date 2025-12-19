---
name: chestertons-fence
description: Investigate why code exists before suggesting removal
agent: historepo-architect
tools:
  - historepo_get_living_legend
  - historepo_get_chestertons_fences
  - historepo_get_symbol_evolution
  - historepo_analyze_patch_risk
variables:
  - name: file_path
    description: The file containing code to investigate
    required: true
  - name: symbol_name
    description: The specific symbol (function/class) to investigate
    required: false
---

# Chesterton's Fence Investigation

Before removing or modifying code in `${file_path}`, investigate its historical context.

## Investigation Protocol

1. **Get the Living Legend** - narrative history of the file
2. **Check for Chesterton's Fences** - code with non-obvious historical reasons
3. **Trace Symbol Evolution** - when was it created, by whom, and why
4. **Assess Modification Risk** - what could break if we change it

## Decision Framework

Based on findings, classify the code as:

- **🔴 Sacred Code**: Added after critical incident, DO NOT TOUCH
- **🟠 Load-Bearing Legacy**: Old but stable, change with extreme caution
- **🟡 Defensive Code**: Handles edge cases, verify before removal
- **🟢 Safely Removable**: Low risk, proceed with standard review

## Output

Provide a detailed report with:
- Historical timeline of the code
- Original author's intent (from commit messages)
- Bug fixes or incidents that shaped it
- Clear recommendation with risk level