---
name: analyze-cycles
description: Detect and resolve circular dependencies in Python code
agent: historepo-architect
tools:
  - historepo_get_dependency_metrics
  - historepo_predict_change_impact
variables:
  - name: target_file
    description: The file to analyze for circular dependencies
    required: true
---

# Circular Dependency Analysis

Analyze the circular dependencies in `${target_file}` and provide a resolution strategy.

## Analysis Steps

1. **Map the dependency graph** of the target file
2. **Identify the Feedback Arc Set** - minimal edges to break cycles
3. **Evaluate resolution strategies**:
   - Extract to Common: Move shared logic to utility module
   - Lazy Loading: Implement imports inside functions
   - Dependency Injection: Decouple modules entirely
4. **Generate refactored code** based on selected strategy

## Output Format

Provide:
- Visual representation of the cycle
- Risk assessment for each resolution option
- Recommended approach with code changes
- Testing strategy to verify the fix