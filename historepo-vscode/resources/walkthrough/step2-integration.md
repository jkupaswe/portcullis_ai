# Quick Safety Check

Before modifying any code, use the **Quick Safety Check** to assess risk.

## How to Use

1. **Right-click** on any code in the editor
2. Select **Portcullis: Quick Safety Check**
3. Review the risk assessment

## What It Checks

| Check | Description |
|-------|-------------|
| 🔄 **Revert History** | Has this code been reverted before? |
| 📊 **Oscillation** | Is this code frequently changed? |
| 🎯 **Dependents** | How many other files depend on this? |
| 🛡️ **Chesterton's Fence** | Was this added after a bug fix? |

## Risk Levels

- 🟢 **Low** - Safe to modify with standard review
- 🟡 **Medium** - Proceed with caution
- 🟠 **High** - Requires careful testing
- 🔴 **Critical** - Architecture review recommended

## Example Output

```
🟠 HIGH RISK - Proceed with extreme caution

This code has been reverted 2 time(s)!
- abc123: "Revert: broke prod authentication"
- def456: "Revert: caused memory leak"

Code is flapping (oscillation index: 0.78)

12 direct dependents would be affected
```
