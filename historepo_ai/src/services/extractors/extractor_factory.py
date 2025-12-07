"""
Extractor factory for language-agnostic symbol extraction.
"""
import sys
from typing import Optional, Dict, Type
from .base_extractor import BaseExtractor


# Registry of extractors by extension
_EXTRACTOR_REGISTRY: Dict[str, Type[BaseExtractor]] = {}

# Cache of instantiated extractors (or None if failed)
_EXTRACTOR_CACHE: Dict[str, Optional[BaseExtractor]] = {}


def _register_extractors():
    """Register all available extractors."""
    global _EXTRACTOR_REGISTRY
    
    try:
        from .languages.python_extractor import PythonExtractor
        _EXTRACTOR_REGISTRY[".py"] = PythonExtractor
        _EXTRACTOR_REGISTRY[".pyw"] = PythonExtractor
    except ImportError:
        pass
    
    try:
        from .languages.typescript_extractor import TypeScriptExtractor
        _EXTRACTOR_REGISTRY[".ts"] = TypeScriptExtractor
        _EXTRACTOR_REGISTRY[".tsx"] = TypeScriptExtractor
        _EXTRACTOR_REGISTRY[".js"] = TypeScriptExtractor
        _EXTRACTOR_REGISTRY[".jsx"] = TypeScriptExtractor
    except ImportError:
        pass
    
    try:
        from .languages.java_extractor import JavaExtractor
        _EXTRACTOR_REGISTRY[".java"] = JavaExtractor
    except ImportError:
        pass
    
    try:
        from .languages.go_extractor import GoExtractor
        _EXTRACTOR_REGISTRY[".go"] = GoExtractor
    except ImportError:
        pass
    
    try:
        from .languages.rust_extractor import RustExtractor
        _EXTRACTOR_REGISTRY[".rs"] = RustExtractor
    except ImportError:
        pass
    
    try:
        from .languages.cpp_extractor import CppExtractor
        _EXTRACTOR_REGISTRY[".cpp"] = CppExtractor
        _EXTRACTOR_REGISTRY[".cc"] = CppExtractor
        _EXTRACTOR_REGISTRY[".cxx"] = CppExtractor
        _EXTRACTOR_REGISTRY[".hpp"] = CppExtractor
        _EXTRACTOR_REGISTRY[".h"] = CppExtractor
    except ImportError:
        pass
    
    try:
        from .languages.csharp_extractor import CSharpExtractor
        _EXTRACTOR_REGISTRY[".cs"] = CSharpExtractor
    except ImportError:
        pass


# Initialize registry on module load
_register_extractors()


class ExtractorFactory:
    """Factory for creating language-specific extractors."""
    
    @staticmethod
    def get_extractor_for_extension(ext: str) -> Optional[BaseExtractor]:
        """
        Get an extractor for a file extension.
        
        Args:
            ext: File extension including the dot (e.g., ".py")
            
        Returns:
            An extractor instance, or None if no extractor is available
        """
        ext = ext.lower()
        
        # Check cache first
        if ext in _EXTRACTOR_CACHE:
            return _EXTRACTOR_CACHE[ext]
        
        # Get extractor class from registry
        extractor_class = _EXTRACTOR_REGISTRY.get(ext)
        
        if not extractor_class:
            _EXTRACTOR_CACHE[ext] = None
            return None
        
        # Try to instantiate - may fail if language grammar not installed
        try:
            extractor = extractor_class()
            _EXTRACTOR_CACHE[ext] = extractor
            return extractor
        except ImportError as e:
            print(f"[ExtractorFactory] Language grammar not installed for {ext}: {e}", file=sys.stderr)
            _EXTRACTOR_CACHE[ext] = None
            return None
        except AttributeError as e:
            # Handle tree-sitter API compatibility issues
            print(f"[ExtractorFactory] Tree-sitter API error for {ext}: {e}", file=sys.stderr)
            _EXTRACTOR_CACHE[ext] = None
            return None
        except Exception as e:
            print(f"[ExtractorFactory] Failed to create extractor for {ext}: {e}", file=sys.stderr)
            _EXTRACTOR_CACHE[ext] = None
            return None
    
    @staticmethod
    def get_extractor_for_file(file_path: str) -> Optional[BaseExtractor]:
        """
        Get an extractor for a file path.
        
        Args:
            file_path: Path to the file
            
        Returns:
            An extractor instance, or None if no extractor is available
        """
        import os
        _, ext = os.path.splitext(file_path)
        return ExtractorFactory.get_extractor_for_extension(ext)
    
    @staticmethod
    def get_supported_extensions() -> list:
        """Get list of supported file extensions."""
        return list(_EXTRACTOR_REGISTRY.keys())
    
    @staticmethod
    def clear_cache():
        """Clear the extractor cache. Useful for testing."""
        global _EXTRACTOR_CACHE
        _EXTRACTOR_CACHE = {}


# Convenience function for direct import
def get_extractor_for_file(file_path: str) -> Optional[BaseExtractor]:
    """Get an extractor for a file path."""
    return ExtractorFactory.get_extractor_for_file(file_path)