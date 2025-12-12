"""
Automatic SCIP indexer installation service.

Provides frictionless installation of SCIP indexers with:
- Automatic platform detection
- Language-specific installation
- Progress reporting
- Graceful fallback to Tree-sitter
"""
import subprocess
import sys
import os
import platform
import shutil
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum


class InstallStatus(Enum):
    SUCCESS = "success"
    ALREADY_INSTALLED = "already_installed"
    FAILED = "failed"
    SKIPPED = "skipped"  # Missing prerequisite (e.g., no npm for TS)


@dataclass
class InstallResult:
    language: str
    status: InstallStatus
    message: str
    command_used: Optional[str] = None


class IndexerInstaller:
    """
    Handles automatic installation of SCIP indexers.
    
    Design principles:
    - Non-blocking: failures don't break the system
    - Informative: clear messages about what's happening
    - Idempotent: safe to run multiple times
    """
    
    # Installation recipes per language
    INSTALL_RECIPES = {
        "python": {
            "check_cmd": ["scip-python", "--version"],
            "install_cmd": ["npm", "install", "-g", "@sourcegraph/scip-python"],
            "prereq": "npm",
            "prereq_check": ["npm", "--version"],
            "notes": "Requires Node.js v16+ and Python 3.10+",
        },
        "typescript": {
            "check_cmd": ["scip-typescript", "--version"],
            "install_cmd": ["npm", "install", "-g", "@sourcegraph/scip-typescript"],
            "prereq": "npm",
            "prereq_check": ["npm", "--version"],
        },
        "javascript": {
            # Same as TypeScript
            "check_cmd": ["scip-typescript", "--version"],
            "install_cmd": ["npm", "install", "-g", "@sourcegraph/scip-typescript"],
            "prereq": "npm",
            "prereq_check": ["npm", "--version"],
        },
        "go": {
            "check_cmd": ["scip-go", "--version"],
            "install_cmd": ["go", "install", "github.com/sourcegraph/scip-go/cmd/scip-go@latest"],
            "prereq": "go",
            "prereq_check": ["go", "version"],
        },
        "rust": {
            "check_cmd": ["rust-analyzer", "--version"],
            "install_cmd": ["rustup", "component", "add", "rust-analyzer"],
            "prereq": "rustup",
            "prereq_check": ["rustup", "--version"],
        },
        "csharp": {
            "check_cmd": ["scip-dotnet", "--version"],
            "install_cmd": ["dotnet", "tool", "install", "--global", "scip-dotnet"],
            "prereq": "dotnet",
            "prereq_check": ["dotnet", "--version"],
        },
        "java": {
            "check_cmd": ["scip-java", "--version"],
            # Java requires manual download or coursier
            "install_cmd": None,  # Special handling required
            "prereq": "java",
            "prereq_check": ["java", "-version"],
            "manual_instructions": (
                "Java SCIP indexer requires manual installation:\n"
                "  Option 1: Download from https://github.com/sourcegraph/scip-java/releases\n"
                "  Option 2: If you have Coursier: cs install --contrib scip-java"
            ),
        },
        "c": {
            "check_cmd": ["scip-clang", "--version"],
            "install_cmd": None,  # Binary download required
            "prereq": None,
            "prereq_check": None,
            "binary_download": True,
        },
        "cpp": {
            "check_cmd": ["scip-clang", "--version"],
            "install_cmd": None,  # Binary download required
            "prereq": None,
            "prereq_check": None,
            "binary_download": True,
        },
    }
    
    # Binary download URLs for scip-clang
    SCIP_CLANG_VERSION = "0.2.0"
    SCIP_CLANG_URLS = {
        ("Darwin", "arm64"): f"https://github.com/nicovank/scip-clang/releases/download/v{SCIP_CLANG_VERSION}/scip-clang-macos-arm64",
        ("Darwin", "x86_64"): f"https://github.com/nicovank/scip-clang/releases/download/v{SCIP_CLANG_VERSION}/scip-clang-macos-x86_64",
        ("Linux", "x86_64"): f"https://github.com/nicovank/scip-clang/releases/download/v{SCIP_CLANG_VERSION}/scip-clang-linux-x86_64",
    }
    
    def __init__(self):
        self.install_dir = Path.home() / ".local" / "bin"
        self.install_dir.mkdir(parents=True, exist_ok=True)
    
    def is_installed(self, language: str) -> bool:
        """Check if a language's SCIP indexer is already installed."""
        recipe = self.INSTALL_RECIPES.get(language)
        if not recipe or not recipe.get("check_cmd"):
            return False
        
        try:
            result = subprocess.run(
                recipe["check_cmd"],
                capture_output=True,
                timeout=10
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    def check_prerequisite(self, language: str) -> Tuple[bool, str]:
        """Check if prerequisites for a language are met."""
        recipe = self.INSTALL_RECIPES.get(language)
        if not recipe:
            return False, f"Unknown language: {language}"
        
        prereq = recipe.get("prereq")
        if not prereq:
            return True, ""
        
        prereq_check = recipe.get("prereq_check")
        if not prereq_check:
            return True, ""
        
        try:
            result = subprocess.run(
                prereq_check,
                capture_output=True,
                timeout=10
            )
            if result.returncode == 0:
                return True, ""
            return False, f"Prerequisite '{prereq}' not found"
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False, f"Prerequisite '{prereq}' not installed"
    
    def install_language(self, language: str) -> InstallResult:
        """Install SCIP indexer for a specific language."""
        language = language.lower()
        
        # Check if already installed
        if self.is_installed(language):
            return InstallResult(
                language=language,
                status=InstallStatus.ALREADY_INSTALLED,
                message=f"✅ {language} indexer already installed"
            )
        
        recipe = self.INSTALL_RECIPES.get(language)
        if not recipe:
            return InstallResult(
                language=language,
                status=InstallStatus.SKIPPED,
                message=f"❓ No installer available for {language}"
            )
        
        # Check prerequisites
        prereq_ok, prereq_msg = self.check_prerequisite(language)
        if not prereq_ok:
            return InstallResult(
                language=language,
                status=InstallStatus.SKIPPED,
                message=f"⚠️ {prereq_msg}. {language} indexer skipped."
            )
        
        # Handle binary downloads (C/C++)
        if recipe.get("binary_download"):
            return self._download_binary(language)
        
        # Handle manual installation (Java)
        if recipe.get("manual_instructions"):
            return InstallResult(
                language=language,
                status=InstallStatus.SKIPPED,
                message=recipe["manual_instructions"]
            )
        
        # Run installation command
        install_cmd = recipe.get("install_cmd")
        if not install_cmd:
            return InstallResult(
                language=language,
                status=InstallStatus.SKIPPED,
                message=f"No automatic installer for {language}"
            )
        
        try:
            result = subprocess.run(
                install_cmd,
                capture_output=True,
                timeout=300,  # 5 minute timeout
                text=True
            )
            
            if result.returncode == 0:
                return InstallResult(
                    language=language,
                    status=InstallStatus.SUCCESS,
                    message=f"✅ {language} indexer installed successfully",
                    command_used=" ".join(install_cmd)
                )
            else:
                return InstallResult(
                    language=language,
                    status=InstallStatus.FAILED,
                    message=f"❌ {language} installation failed: {result.stderr[:200]}",
                    command_used=" ".join(install_cmd)
                )
        except subprocess.TimeoutExpired:
            return InstallResult(
                language=language,
                status=InstallStatus.FAILED,
                message=f"❌ {language} installation timed out"
            )
        except Exception as e:
            return InstallResult(
                language=language,
                status=InstallStatus.FAILED,
                message=f"❌ {language} installation error: {str(e)}"
            )
    
    def _download_binary(self, language: str) -> InstallResult:
        """Download pre-built binary for C/C++ (scip-clang)."""
        system = platform.system()
        machine = platform.machine()
        
        # Normalize machine name
        if machine in ("AMD64", "x86_64"):
            machine = "x86_64"
        
        url = self.SCIP_CLANG_URLS.get((system, machine))
        if not url:
            return InstallResult(
                language=language,
                status=InstallStatus.SKIPPED,
                message=f"⚠️ No pre-built scip-clang for {system}/{machine}. "
                        f"Build from source: https://github.com/nicovank/scip-clang"
            )
        
        target_path = self.install_dir / "scip-clang"
        
        try:
            import urllib.request
            print(f"Downloading scip-clang from {url}...", file=sys.stderr)
            urllib.request.urlretrieve(url, target_path)
            target_path.chmod(0o755)
            
            # Verify it works
            result = subprocess.run(
                [str(target_path), "--version"],
                capture_output=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return InstallResult(
                    language=language,
                    status=InstallStatus.SUCCESS,
                    message=f"✅ scip-clang installed to {target_path}\n"
                            f"   Add {self.install_dir} to your PATH if not already."
                )
            else:
                return InstallResult(
                    language=language,
                    status=InstallStatus.FAILED,
                    message=f"❌ Downloaded scip-clang but verification failed"
                )
        except Exception as e:
            return InstallResult(
                language=language,
                status=InstallStatus.FAILED,
                message=f"❌ Failed to download scip-clang: {str(e)}"
            )
    
    def install_all_detected(self, repo_path: str) -> List[InstallResult]:
        """Install indexers for all languages detected in a repository."""
        try:
            from services.scip_service import SCIPService
            from services.git_service import GitService
            
            git_service = GitService(repo_path)
            scip_service = SCIPService(git_service)
            detected = scip_service.detect_project_languages()
        except Exception:
            detected = {}
        
        results = []
        for language in detected.keys():
            result = self.install_language(language)
            results.append(result)
        
        return results
    
    def install_selected(self, languages: List[str]) -> List[InstallResult]:
        """Install indexers for selected languages."""
        results = []
        for language in languages:
            result = self.install_language(language)
            results.append(result)
        return results
    
    def get_status_report(self) -> str:
        """Get a formatted status report of all indexers."""
        lines = ["# SCIP Indexer Status\n"]
        lines.append("| Language | Status | Tree-sitter Fallback |")
        lines.append("|----------|--------|---------------------|")
        
        for lang in self.INSTALL_RECIPES.keys():
            if lang == "javascript":  # Skip duplicate (same as TypeScript)
                continue
            
            if self.is_installed(lang):
                status = "✅ Installed"
            else:
                prereq_ok, _ = self.check_prerequisite(lang)
                if prereq_ok:
                    status = "⬜ Not installed"
                else:
                    status = "⚠️ Missing prereq"
            
            # Check Tree-sitter availability
            ts_available = self._check_tree_sitter(lang)
            ts_status = "✅ Available" if ts_available else "❌ Unavailable"
            
            lines.append(f"| {lang} | {status} | {ts_status} |")
        
        lines.append("\n**Note:** Tree-sitter provides basic symbol extraction out of the box.")
        lines.append("SCIP indexers provide enhanced features like cross-file navigation and type information.")
        
        return "\n".join(lines)
    
    def _check_tree_sitter(self, language: str) -> bool:
        """Check if Tree-sitter is available for a language."""
        try:
            from services.extractors.extractor_factory import ExtractorFactory
            
            ext_map = {
                "python": ".py",
                "typescript": ".ts",
                "javascript": ".js",
                "java": ".java",
                "go": ".go",
                "rust": ".rs",
                "c": ".c",
                "cpp": ".cpp",
                "csharp": ".cs",
            }
            
            ext = ext_map.get(language)
            if ext:
                extractor = ExtractorFactory.get_extractor_for_extension(ext)
                return extractor is not None
        except Exception:
            pass
        return False