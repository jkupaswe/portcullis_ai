#!/usr/bin/env python3
"""
Entry point for running the Historepo.AI MCP server.
This script can be called directly or via the MCP configuration.
"""
import asyncio
import sys
import os

# Add src to path
src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src')
sys.path.insert(0, src_path)

from server.mcp_server import main

if __name__ == "__main__":
    asyncio.run(main())