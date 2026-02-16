#!/usr/bin/env python3
"""Portcullis Analyze — Architectural analysis for code changes."""
import sys
import os

# Add src to path so imports work
src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

import asyncio
from cli.gate import main

if __name__ == "__main__":
    asyncio.run(main())
