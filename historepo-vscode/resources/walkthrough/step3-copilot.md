# Using Historepo with Copilot

Historepo tools are available directly in GitHub Copilot Chat.

## Available Commands

### Safety & Risk

```
@historepo is it safe to remove this function?
@historepo what's the risk of changing this class?
@historepo check this code for breaking changes
```

### Historical Context

```
@historepo why does this code exist?
@historepo show me the history of processData()
@historepo when was this function added?
```

### Impact Analysis

```
@historepo what would break if I change this?
@historepo who uses this class?
@historepo show dependents of AuthService
```

## Automatic Safety Checks

Historepo is configured to automatically check safety before suggesting code removal. If Copilot suggests deleting code, Historepo will:

1. Check if the code has been reverted before
2. Verify the code wasn't added after a bug fix
3. Calculate the blast radius of removal
4. Provide a risk assessment

## Pro Tips

- Always run `historepo_quick_safety_check` before major refactors
- Use `historepo_why_does_this_exist` before deleting "dead" code
- Check `historepo_architecture_audit` before large changes