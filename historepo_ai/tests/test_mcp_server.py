#!/usr/bin/env python3
"""Test that the MCP server responds correctly."""
import json
import subprocess
import sys

def test_server():
    """Send a test initialization message to the server."""
    
    # Start the server process
    proc = subprocess.Popen(
        [sys.executable, 'run_server.py'],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd='/Users/jkupa/MacDrive/historepo_ai/historepo_ai/historepo_ai'
    )
    
    # Send initialization message
    init_message = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "0.1.0",
            "capabilities": {},
            "clientInfo": {
                "name": "test-client",
                "version": "1.0.0"
            }
        }
    }
    
    try:
        # Send message
        proc.stdin.write(json.dumps(init_message) + '\n')
        proc.stdin.flush()
        
        # Read response (with timeout)
        import select
        if select.select([proc.stdout], [], [], 5)[0]:
            response = proc.stdout.readline()
            print("✅ Server responded!")
            print(f"Response: {response}")
            return True
        else:
            print("❌ Server did not respond within 5 seconds")
            return False
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return False
    finally:
        proc.terminate()
        proc.wait()

if __name__ == "__main__":
    success = test_server()
    sys.exit(0 if success else 1)