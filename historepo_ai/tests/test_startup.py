#!/usr/bin/env python3
"""
Verify that all Historepo.AI components are properly configured.
Run this before starting the MCP server.
"""
import sys
import os

# Get correct paths
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)  # historepo_ai/
src_path = os.path.join(project_root, 'src')

# Add src to path
sys.path.insert(0, src_path)

from dotenv import load_dotenv

# Load .env from project root
env_path = os.path.join(project_root, '.env')
load_dotenv(env_path)


def check_dependencies():
    """Check all required packages are installed."""
    print("\n📦 Checking Dependencies...")
    
    required = {
        "mcp": "MCP Server",
        "git": "GitPython",
        "httpx": "HTTP Client",
        "pydantic": "Data Validation",
    }
    
    optional = {
        "networkx": "Temporal Coupling Analysis",
    }
    
    all_ok = True
    
    for package, description in required.items():
        try:
            __import__(package)
            print(f"   ✅ {description} ({package})")
        except ImportError:
            print(f"   ❌ {description} ({package}) - MISSING")
            all_ok = False
    
    for package, description in optional.items():
        try:
            __import__(package)
            print(f"   ✅ {description} ({package}) [optional]")
        except ImportError:
            print(f"   ⚠️  {description} ({package}) - not installed (optional)")
    
    return all_ok


def check_llm_config():
    """Check LLM provider configuration."""
    print("\n🤖 Checking LLM Configuration...")
    
    provider = os.getenv("LLM_PROVIDER", "groq")
    model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
    
    print(f"   Provider: {provider}")
    print(f"   Model: {model}")
    
    if provider == "groq":
        api_key = os.getenv("GROQ_API_KEY")
        if api_key and api_key.startswith("gsk_"):
            print(f"   ✅ GROQ_API_KEY configured")
            return True
        else:
            print(f"   ❌ GROQ_API_KEY not set or invalid")
            print(f"      Get a free key at: https://console.groq.com/keys")
            return False
    
    elif provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key and api_key.startswith("sk-"):
            print(f"   ✅ OPENAI_API_KEY configured")
            return True
        else:
            print(f"   ❌ OPENAI_API_KEY not set or invalid")
            return False
    
    elif provider == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        print(f"   ✅ Using local Ollama at {base_url}")
        print(f"      Make sure Ollama is running: ollama serve")
        return True
    
    else:
        print(f"   ❌ Unknown provider: {provider}")
        return False


def check_git_repo():
    """Check git repository access."""
    print("\n📂 Checking Git Repository...")
    
    try:
        from services.git_service import GitService
        
        # Try project root and parents to find .git
        search_paths = [
            project_root,
            os.path.dirname(project_root),
            os.path.dirname(os.path.dirname(project_root))
        ]
        
        for path in search_paths:
            try:
                git = GitService(path)
                print(f"   ✅ Repository found: {git.repo_path}")
                print(f"   ✅ Current branch: {git.get_current_branch()}")
                
                commits = git.get_commit_history(limit=3)
                print(f"   ✅ Can read commits: {len(commits)} recent commits")
                return True
            except Exception:
                continue
        
        print(f"   ❌ No git repository found in search paths")
        return False
        
    except Exception as e:
        print(f"   ❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False


def check_storage():
    """Check storage configuration."""
    print("\n💾 Checking Storage...")
    
    try:
        from storage.json_store import JSONStore
        
        store = JSONStore()
        print(f"   ✅ Storage path: {store.base_path}")
        print(f"   ✅ Storage writable: {os.access(store.base_path, os.W_OK)}")
        return True
        
    except Exception as e:
        print(f"   ❌ Storage error: {e}")
        import traceback
        traceback.print_exc()
        return False


def check_mcp_server():
    """Check MCP server can be imported."""
    print("\n🔌 Checking MCP Server...")
    
    try:
        from server.mcp_server import server, list_tools
        print(f"   ✅ Server name: {server.name}")
        print(f"   ✅ Server module loads correctly")
        return True
        
    except Exception as e:
        print(f"   ❌ Server error: {e}")
        import traceback
        traceback.print_exc()
        return False


def check_llm_service():
    """Check LLM service can be initialized."""
    print("\n🧠 Checking LLM Service...")
    
    try:
        from services.llm_service import LLMService
        
        llm = LLMService()
        info = llm.get_provider_info()
        print(f"   ✅ Provider: {info['provider']}")
        print(f"   ✅ Model: {info['model']}")
        return True
        
    except ValueError as e:
        print(f"   ⚠️  LLM not configured: {e}")
        print(f"      Living Legend features will be disabled")
        return True  # Not a failure, just a warning
        
    except Exception as e:
        print(f"   ❌ LLM error: {e}")
        return False


def check_coupling_service():
    """Check coupling service can be initialized."""
    print("\n🔗 Checking Coupling Service...")
    
    try:
        from services.git_service import GitService
        from services.coupling_service import CouplingService
        from storage.json_store import JSONStore
        
        # Find git repo
        search_paths = [
            project_root,
            os.path.dirname(project_root),
            os.path.dirname(os.path.dirname(project_root))
        ]
        
        for path in search_paths:
            try:
                git = GitService(path)
                store = JSONStore()
                coupling = CouplingService(git, store)
                print(f"   ✅ Coupling service initialized")
                return True
            except Exception:
                continue
        
        print(f"   ⚠️  Could not find git repository for coupling analysis")
        return True  # Not a failure
        
    except ImportError as e:
        print(f"   ⚠️  networkx not installed: {e}")
        print(f"      Impact analysis will be disabled")
        return True  # Not a failure, just a warning
        
    except Exception as e:
        print(f"   ❌ Coupling error: {e}")
        return False


def main():
    print("=" * 60)
    print("🔍 Historepo.AI Setup Verification")
    print("=" * 60)
    print(f"\n📁 Project root: {project_root}")
    print(f"📁 Source path: {src_path}")
    
    results = {
        "Dependencies": check_dependencies(),
        "LLM Config": check_llm_config(),
        "Git Repository": check_git_repo(),
        "Storage": check_storage(),
        "MCP Server": check_mcp_server(),
        "LLM Service": check_llm_service(),
        "Coupling Service": check_coupling_service(),
    }
    
    print("\n" + "=" * 60)
    print("📋 Summary")
    print("=" * 60)
    
    all_passed = True
    for check, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"   {check}: {status}")
        if not passed:
            all_passed = False
    
    print("\n" + "=" * 60)
    
    if all_passed:
        print("✅ All checks passed! You can start the server:")
        print(f"   cd {project_root}")
        print("   python run_server.py")
    else:
        print("⚠️  Some checks failed. Please fix the issues above.")
        print("\nQuick fixes:")
        print("1. Install missing packages: pip install -r requirements.txt")
        print("2. Create .env file from .env.example and add your API key")
        print("3. Make sure you're in a git repository")
    
    print("=" * 60)
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())