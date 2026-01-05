# Welcome to Portcullis

**Portcullis** provides temporal code intelligence - helping you understand why code exists and what might break if you change it.

## What is Portcullis?

Portcullis analyzes your repository's Git history to build a semantic understanding of how code evolved. This enables:

- **Safety Checks** - Know if a change is risky before making it
- **Chesterton's Fence** - Understand why code exists before removing it
- **Breaking Change Detection** - See what might break from a modification
- **Symbol History** - Track how functions and classes evolved

## How It Works

1. Portcullis indexes your repository's commit history
2. It builds a semantic graph of symbols and their relationships
3. It detects patterns like reverts, oscillations, and bug fixes
4. When you ask about code, it provides historical context

## Getting Started

Click **Initialize Portcullis** to start the backend and begin analyzing your repository.

Use `@portcullis` in Copilot Chat to ask questions about your code's history.
