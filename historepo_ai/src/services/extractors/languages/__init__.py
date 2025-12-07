"""Language-specific Tree-sitter extractors."""
from typing import Optional
from ..base_extractor import BaseExtractor

# Import extractors conditionally to handle missing dependencies
_extractors = {}

try:
    from .python_extractor import PythonExtractor
    _extractors['python'] = PythonExtractor
except ImportError:
    pass

try:
    from .typescript_extractor import TypeScriptExtractor, JavaScriptExtractor
    _extractors['typescript'] = TypeScriptExtractor
    _extractors['javascript'] = JavaScriptExtractor
except ImportError:
    pass

try:
    from .java_extractor import JavaExtractor
    _extractors['java'] = JavaExtractor
except ImportError:
    pass

try:
    from .go_extractor import GoExtractor
    _extractors['go'] = GoExtractor
except ImportError:
    pass

try:
    from .rust_extractor import RustExtractor
    _extractors['rust'] = RustExtractor
except ImportError:
    pass

try:
    from .c_extractor import CExtractor
    _extractors['c'] = CExtractor
except ImportError:
    pass

try:
    from .cpp_extractor import CppExtractor
    _extractors['cpp'] = CppExtractor
except ImportError:
    pass

try:
    from .csharp_extractor import CSharpExtractor
    _extractors['csharp'] = CSharpExtractor
except ImportError:
    pass


def get_extractor(language: str) -> Optional[BaseExtractor]:
    """Get an extractor instance for a language."""
    extractor_class = _extractors.get(language.lower())
    if extractor_class:
        try:
            return extractor_class()
        except ImportError:
            return None
    return None


def get_available_languages() -> list:
    """Get list of available language extractors."""
    available = []
    for lang, cls in _extractors.items():
        try:
            cls()
            available.append(lang)
        except ImportError:
            pass
    return available


__all__ = [
    'get_extractor',
    'get_available_languages',
    'PythonExtractor',
    'TypeScriptExtractor',
    'JavaScriptExtractor',
    'JavaExtractor',
    'GoExtractor',
    'RustExtractor',
    'CExtractor',
    'CppExtractor',
    'CSharpExtractor',
]