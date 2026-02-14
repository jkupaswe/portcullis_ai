"""Rust SCIP extractor using rust-analyzer."""
import subprocess
import json
from pathlib import Path
from typing import Dict, List, Optional
from .base_scip_extractor import SCIPExtractor, SCIPIndexerConfig
from models.scip_schemas import SCIPSymbol, Document

class RustSCIPExtractor(SCIPExtractor):
    """Extract SCIP index from Rust projects using rust-analyzer."""
    
    INDEXER_COMMAND = "rust-analyzer"
    LANGUAGE = "rust"
    
    def get_indexer_command(self) -> List[str]:
        return ["rust-analyzer", "scip", "."]
    
    def get_language_name(self) -> str:
        return "rust"
    
    def is_available(self) -> bool:
        """Check if rust-analyzer is available."""
        try:
            result = subprocess.run(
                ["rust-analyzer", "--version"],
                capture_output=True,
                text=True,
                timeout=10
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    def _get_cargo_workspace_root(self, file_path: Path) -> Optional[Path]:
        """Find the Cargo workspace root for a file."""
        current = file_path.parent
        while current != current.parent:
            if (current / "Cargo.toml").exists():
                return current
            current = current.parent
        return None
    
    def index_file(self, file_path: str) -> Optional[Document]:
        """Index a single Rust file within its cargo context."""
        path = Path(file_path)
        workspace_root = self._get_cargo_workspace_root(path)
        
        if not workspace_root:
            return None
        
        # Generate SCIP index for the workspace
        index = self.generate_index(str(workspace_root))
        if not index:
            return None
        
        # Find the document for our specific file
        relative_path = path.relative_to(workspace_root)
        for doc in index.documents:
            if doc.relative_path == str(relative_path):
                return doc
        
        return None
    
    def extract_crate_dependencies(self, workspace_path: str) -> Dict[str, List[str]]:
        """Extract crate dependencies from Cargo.toml files."""
        dependencies = {}
        workspace = Path(workspace_path)
        
        for cargo_toml in workspace.rglob("Cargo.toml"):
            try:
                import toml
                config = toml.load(cargo_toml)
                crate_name = config.get("package", {}).get("name", cargo_toml.parent.name)
                deps = []
                
                for section in ["dependencies", "dev-dependencies", "build-dependencies"]:
                    if section in config:
                        deps.extend(config[section].keys())
                
                dependencies[crate_name] = deps
            except Exception:
                continue
        
        return dependencies