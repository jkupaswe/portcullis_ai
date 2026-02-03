#!/usr/bin/env node

/**
 * Portcullis Claude Code CLI
 *
 * Entry point for the CLI. Delegates to the compiled TypeScript CLI.
 */

import { run } from '../dist/cli.js';

run(process.argv.slice(2));
