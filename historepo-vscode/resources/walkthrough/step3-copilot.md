# Using Portcullis with Copilot

Portcullis tools are available directly in GitHub Copilot Chat.

## Available Commands

### Safety & Risk

```
@portcullis is it safe to remove this function?
@portcullis what's the risk of changing this class?
@portcullis check this code for breaking changes
```

### Historical Context

```
@portcullis why does this code exist?
@portcullis show me the history of processData()
@portcullis when was this function added?
```

### Impact Analysis

```
@portcullis what would break if I change this?
@portcullis who uses this class?
@portcullis show dependents of AuthService
```

## Automatic Safety Checks

Portcullis is configured to automatically check safety before suggesting code removal. If Copilot suggests deleting code, Portcullis will:

1. Check if the code has been reverted before
2. Verify the code wasn't added after a bug fix
3. Calculate the blast radius of removal
4. Provide a risk assessment

## Pro Tips

- Always run `portcullis_quick_safety_check` before major refactors
- Use `portcullis_why_does_this_exist` before deleting "dead" code
- Check `portcullis_architecture_audit` before large changes
