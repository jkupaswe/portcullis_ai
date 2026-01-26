#!/usr/bin/env node
/**
 * Portcullis Codex CLI entry point
 */

import { run } from '../dist/cli.js';

run(process.argv.slice(2));
