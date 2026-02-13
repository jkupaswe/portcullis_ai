"""
Factory for creating language-specific SCIP extractors.

Provides a unified interface for obtaining SCIP extractors,
with automatic fallback to Tree-sitter when SCIP indexers are unavailable.
"""
import os
from typing import Dict, Optional, Type, List
from pathlib import Path

from .base_scip_extractor import SCIPExtractor
from models.scip_schemas import Language


# Registry of SCIP extractors by language
_SCIP_EXTRACTOR_REGISTRY: Dict[str, Type[SCIPExtractor]] = {}

# Cache of instantiated extractors
_SCIP_EXTRACTOR_CACHE: Dict[str, Optional[SCIPExtractor]] = {}


def _register_scip_extractors():
    """Register all available SCIP extractors."""
    global _SCIP_EXTRACTOR_REGISTRY
    
    # Python
    try:
        from .python_scip_extractor import PythonSCIPExtractorWithFallback
        _SCIP_EXTRACTOR_REGISTRY["python"] = PythonSCIPExtractorWithFallback
    except ImportError:
        pass
    
    # TypeScript/JavaScript (with Tree-sitter fallback)
    try:
        from .typescript_scip_extractor import (
            TypeScriptSCIPExtractorWithFallback, JavaScriptSCIPExtractorWithFallback
        )
        _SCIP_EXTRACTOR_REGISTRY["typescript"] = TypeScriptSCIPExtractorWithFallback
        _SCIP_EXTRACTOR_REGISTRY["javascript"] = JavaScriptSCIPExtractorWithFallback
    except ImportError:
        pass
    
    # Java
    try:
        from .java_scip_extractor import JavaSCIPExtractor
        _SCIP_EXTRACTOR_REGISTRY["java"] = JavaSCIPExtractor
    except ImportError:
        pass
    
    # Go
    try:
        from .go_scip_extractor import GoSCIPExtractor
        _SCIP_EXTRACTOR_REGISTRY["go"] = GoSCIPExtractor
    except ImportError:
        pass
    
    # Rust
    try:
        from .rust_scip_extractor import RustSCIPExtractor
        _SCIP_EXTRACTOR_REGISTRY["rust"] = RustSCIPExtractor
    except ImportError:
        pass
    
    # C#
    try:
        from .csharp_scip_extractor import CSharpSCIPExtractor
        _SCIP_EXTRACTOR_REGISTRY["csharp"] = CSharpSCIPExtractor
    except ImportError:
        pass
    
    # C
    try:
        from .c_scip_extractor import CSCIPExtractorWithFallback
        _SCIP_EXTRACTOR_REGISTRY["c"] = CSCIPExtractorWithFallback
    except ImportError:
        pass
    
    # C++
    try:
        from .cpp_scip_extractor import CppSCIPExtractorWithFallback
        _SCIP_EXTRACTOR_REGISTRY["cpp"] = CppSCIPExtractorWithFallback
        _SCIP_EXTRACTOR_REGISTRY["c++"] = CppSCIPExtractorWithFallback
    except ImportError:
        pass


# Initialize registry on module load
_register_scip_extractors()


# File extension to language mapping
_EXTENSION_TO_LANGUAGE: Dict[str, str] = {
    # Python
    ".py": "python",
    ".pyw": "python",
    ".pyi": "python",
    
    # TypeScript
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    
    # JavaScript
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    
    # Java
    ".java": "java",
    
    # Go
    ".go": "go",
    
    # Rust
    ".rs": "rust",
    
    # C#
    ".cs": "csharp",
    
    # C
    ".c": "c",
    
    # C++ (and headers that could be either)
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".c++": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".hh": "cpp",
    ".h": "c",  # Default to C, but could be C++
    ".H": "cpp",
}


class SCIPExtractorFactory:
    """
    Factory for creating and managing SCIP extractors.
    
    Provides:
    - Language detection from file paths
    - Extractor caching per repository
    - Availability checking
    - Fallback handling
    """
    
    @staticmethod
    def get_extractor_for_language(
        language: str,
        repo_path: str = "."
    ) -> Optional[SCIPExtractor]:
        """
        Get a SCIP extractor for a specific language.
        
        Args:
            language: Language name (e.g., 'python', 'typescript', 'cpp')
            repo_path: Path to the repository
            
        Returns:
            SCIPExtractor instance or None if not available
        """
        language = language.lower()
        cache_key = f"{language}:{os.path.abspath(repo_path)}"
        
        # Check cache
        if cache_key in _SCIP_EXTRACTOR_CACHE:
            return _SCIP_EXTRACTOR_CACHE[cache_key]
        
        # Get extractor class
        extractor_class = _SCIP_EXTRACTOR_REGISTRY.get(language)
        if not extractor_class:
            _SCIP_EXTRACTOR_CACHE[cache_key] = None
            return None
        
        # Instantiate extractor
        try:
            extractor = extractor_class(repo_path)
            _SCIP_EXTRACTOR_CACHE[cache_key] = extractor
            return extractor
        except Exception as e:
            print(f"[SCIPFactory] Failed to create {language} extractor: {e}")
            _SCIP_EXTRACTOR_CACHE[cache_key] = None
            return None
    
    @staticmethod
    def get_extractor_for_file(
        file_path: str,
        repo_path: str = "."
    ) -> Optional[SCIPExtractor]:
        """
        Get a SCIP extractor for a file based on its extension.
        
        Args:
            file_path: Path to the file
            repo_path: Path to the repository
            
        Returns:
            SCIPExtractor instance or None if not available
        """
        ext = os.path.splitext(file_path)[1].lower()
        language = _EXTENSION_TO_LANGUAGE.get(ext)
        
        if not language:
            return None
        
        # Special handling for .h files - check if it's C or C++
        if ext == ".h":
            language = SCIPExtractorFactory._detect_header_language(file_path, repo_path)
        
        return SCIPExtractorFactory.get_extractor_for_language(language, repo_path)
    
    @staticmethod
    def _detect_header_language(file_path: str, repo_path: str) -> str:
        """
        Detect if a .h file is C or C++ by checking nearby files.
        """
        path = Path(file_path)
        dir_path = path.parent
        
        # Check for C++ files in same directory
        cpp_extensions = {".cpp", ".cc", ".cxx", ".hpp"}
        c_extensions = {".c"}
        
        has_cpp = False
        has_c = False
        
        try:
            if dir_path.exists():
                for f in dir_path.iterdir():
                    if f.suffix.lower() in cpp_extensions:
                        has_cpp = True
                    if f.suffix.lower() in c_extensions:
                        has_c = True
        except Exception:
            pass
        
        # Prefer C++ if mixed or only C++ files present
        if has_cpp:
            return "cpp"
        return "c"
    
    @staticmethod
    def get_available_languages(repo_path: str = ".") -> List[str]:
        """
        Get list of languages with available SCIP indexers.
        
        Checks actual availability, not just registration.
        """
        available = []
        
        for language in _SCIP_EXTRACTOR_REGISTRY.keys():
            extractor = SCIPExtractorFactory.get_extractor_for_language(language, repo_path)
            if extractor and extractor.is_available():
                available.append(language)
        
        return available
    
    @staticmethod
    def get_all_registered_languages() -> List[str]:
        """Get list of all registered languages (may not all be available)."""
        return list(_SCIP_EXTRACTOR_REGISTRY.keys())
    
    @staticmethod
    def get_supported_extensions() -> List[str]:
        """Get list of supported file extensions."""
        return list(_EXTENSION_TO_LANGUAGE.keys())
    
    @staticmethod
    def clear_cache():
        """Clear the extractor cache. Useful for testing."""
        global _SCIP_EXTRACTOR_CACHE
        _SCIP_EXTRACTOR_CACHE = {}
    
    @staticmethod
    def get_install_instructions(language: str) -> str:
        """Get installation instructions for a language's SCIP indexer."""
        extractor_class = _SCIP_EXTRACTOR_REGISTRY.get(language.lower())
        if not extractor_class:
            return f"No SCIP indexer available for {language}"
        
        try:
            # Create a temporary instance to get instructions
            extractor = extractor_class()
            return extractor._get_install_instructions()
        except Exception as e:
            return f"Could not get instructions: {e}"


# Convenience functions for direct import
def get_scip_extractor(language: str, repo_path: str = ".") -> Optional[SCIPExtractor]:
    """Get a SCIP extractor for a language."""
    return SCIPExtractorFactory.get_extractor_for_language(language, repo_path)


def get_scip_extractor_for_file(file_path: str, repo_path: str = ".") -> Optional[SCIPExtractor]:
    """Get a SCIP extractor for a file."""
    return SCIPExtractorFactory.get_extractor_for_file(file_path, repo_path)


def get_available_scip_languages(repo_path: str = ".") -> List[str]:
    """Get list of available SCIP languages."""
    return SCIPExtractorFactory.get_available_languages(repo_path)