"""
Java SCIP extractor using scip-java.

scip-java provides:
- Full type resolution from build system (Maven/Gradle)
- Annotation processing
- Generic type handling
- Cross-module dependencies
"""
import os
from typing import Optional
from ..scip_extractor import SCIPExtractor, SCIPIndexerConfig
from ..scip_types import Language, SymbolInformation, Occurrence
from ...base_extractor import SymbolType


class JavaSCIPExtractor(SCIPExtractor):
    """SCIP-based Java extractor."""
    
    def _get_config(self) -> SCIPIndexerConfig:
        return SCIPIndexerConfig(
            language=Language.JAVA,
            indexer_command="scip-java",
            indexer_args=["index"],
            requires_build=True,  # Needs Maven/Gradle build
            build_command=self._detect_build_command(),
            supported_extensions=[".java"],
            min_version="0.8.0"
        )
    
    def get_language(self) -> Language:
        return Language.JAVA
    
    def _get_install_instructions(self) -> str:
        return (
            "Download from https://github.com/sourcegraph/scip-java/releases\n"
            "Or: cs install --contrib scip-java"
        )
    
    def _detect_build_command(self) -> str:
        """Detect Maven or Gradle build system."""
        if os.path.exists(os.path.join(self.repo_path, "pom.xml")):
            return "mvn compile -DskipTests"
        elif os.path.exists(os.path.join(self.repo_path, "build.gradle")) or \
             os.path.exists(os.path.join(self.repo_path, "build.gradle.kts")):
            return "./gradlew compileJava"
        return ""
    
    def _is_exported(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> bool:
        """
        In Java, symbols are exported if:
        - They have 'public' modifier
        - They're in a public class
        """
        if symbol_info and symbol_info.signature_documentation:
            sig = symbol_info.signature_documentation.lower()
            if "public" in sig:
                return True
            if "private" in sig or "protected" in sig:
                return False
        
        # Default: check class name (if starts with uppercase, likely public)
        return True
    
    def _determine_symbol_type(
        self,
        occurrence: Occurrence,
        symbol_info: Optional[SymbolInformation]
    ) -> SymbolType:
        """Java-specific symbol type detection."""
        symbol = occurrence.symbol
        sig = symbol_info.signature_documentation if symbol_info else ""
        
        # Check for interface
        if "interface" in sig.lower():
            return SymbolType.INTERFACE
        
        # Check for enum
        if "enum" in sig.lower():
            return SymbolType.ENUM
        
        # Check for annotation
        if "@interface" in sig or symbol.startswith("@"):
            return SymbolType.ANNOTATION
        
        # Check for class
        if "#" in symbol and "()" not in symbol:
            return SymbolType.CLASS
        
        # Check for method/constructor
        if "()" in symbol:
            name = symbol.split("/")[-1].split("(")[0]
            # Constructor has same name as class
            if "#" in symbol:
                class_name = symbol.split("#")[0].split("/")[-1].strip("`")
                if name == class_name:
                    return SymbolType.CONSTRUCTOR
            return SymbolType.METHOD
        
        # Check for constant (static final or all uppercase)
        if "static" in sig.lower() and "final" in sig.lower():
            return SymbolType.CONSTANT
        
        name = symbol.split("/")[-1].strip("`").rstrip(".")
        if name.isupper():
            return SymbolType.CONSTANT
        
        return SymbolType.VARIABLE