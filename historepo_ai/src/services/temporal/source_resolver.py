"""
Source code resolver for SCIP indices.

Resolves "local" variable names and provides actual source code snippets
for symbols in SCIP indices by reading from git at specific commits.
"""
import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple


class SourceResolver:
    """
    Resolves source code for symbols by reading files from git commits.
    
    SCIP indices contain symbols like "local 0", "local 1" which are placeholders.
    This resolver looks up the actual variable/function names from source code.
    """
    
    def __init__(self, repo_path: str):
        self.repo_path = os.path.abspath(repo_path)
    
    def get_file_content_at_commit(
        self,
        file_path: str,
        commit_hash: str
    ) -> Optional[str]:
        """
        Get file content as it existed at a specific commit.
        
        Args:
            file_path: Path relative to repo root
            commit_hash: Git commit hash
            
        Returns:
            File content as string, or None if file doesn't exist
        """
        try:
            result = subprocess.run(
                ["git", "show", f"{commit_hash}:{file_path}"],
                capture_output=True,
                text=True,
                cwd=self.repo_path,
                timeout=10
            )
            
            if result.returncode == 0:
                return result.stdout
            return None
            
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return None
    
    def get_file_content_from_disk(self, file_path: str) -> Optional[str]:
        """
        Get file content from disk (for worktree usage).
        
        Args:
            file_path: Path relative to repo root
            
        Returns:
            File content as string, or None if file doesn't exist
        """
        try:
            full_path = os.path.join(self.repo_path, file_path)
            if os.path.exists(full_path):
                with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                    return f.read()
            return None
        except Exception:
            return None
    
    def resolve_symbol_at_position(
        self,
        file_path: str,
        line: int,
        start_char: int,
        end_char: int,
        commit_hash: Optional[str] = None
    ) -> Optional[str]:
        """
        Resolve the actual symbol name at a specific position in source code.
        
        Args:
            file_path: Path relative to repo root
            line: 0-indexed line number
            start_char: 0-indexed start character
            end_char: 0-indexed end character
            commit_hash: Git commit hash (if None, read from disk)
            
        Returns:
            The actual symbol name, or None if not found
        """
        if commit_hash:
            content = self.get_file_content_at_commit(file_path, commit_hash)
        else:
            content = self.get_file_content_from_disk(file_path)
        
        if not content:
            return None
        
        lines = content.splitlines()
        if line >= len(lines):
            return None
        
        target_line = lines[line]
        if end_char > len(target_line):
            end_char = len(target_line)
        
        if start_char < 0 or start_char >= len(target_line):
            return None
        
        # Extract the symbol text
        symbol_text = target_line[start_char:end_char]
        return symbol_text.strip()
    
    def get_line_at_commit(
        self,
        file_path: str,
        line: int,
        commit_hash: Optional[str] = None
    ) -> Optional[str]:
        """Get a specific line from a file."""
        if commit_hash:
            content = self.get_file_content_at_commit(file_path, commit_hash)
        else:
            content = self.get_file_content_from_disk(file_path)
        
        if not content:
            return None
        
        lines = content.splitlines()
        if line >= len(lines):
            return None
        
        return lines[line]
    
    def get_lines_range(
        self,
        file_path: str,
        start_line: int,
        end_line: int,
        commit_hash: Optional[str] = None
    ) -> Optional[List[str]]:
        """Get a range of lines from a file."""
        if commit_hash:
            content = self.get_file_content_at_commit(file_path, commit_hash)
        else:
            content = self.get_file_content_from_disk(file_path)
        
        if not content:
            return None
        
        lines = content.splitlines()
        return lines[start_line:end_line + 1]


class DocumentSourceResolver:
    """
    Resolves all symbols in a SCIP document by reading source code.
    
    This is more efficient than calling SourceResolver for each symbol individually
    when processing a full document.
    """
    
    def __init__(self, repo_path: str):
        self.source_resolver = SourceResolver(repo_path)
    
    def resolve_document_names(
        self,
        document: Dict[str, Any],
        commit_hash: Optional[str] = None,
        use_text_field: bool = True
    ) -> Dict[str, str]:
        """
        Resolve all local symbol names in a document.
        
        Args:
            document: SCIP document dict with occurrences
            commit_hash: Git commit (if None, read from disk or use text field)
            use_text_field: Use document's text field instead of git/disk
            
        Returns:
            Dict mapping SCIP symbol -> resolved name
        """
        resolved: Dict[str, str] = {}
        
        file_path = document.get("relative_path", "")
        occurrences = document.get("occurrences", [])
        
        # Get content source
        content = None
        if use_text_field and "text" in document and document["text"]:
            content = document["text"]
        elif commit_hash:
            content = self.source_resolver.get_file_content_at_commit(
                file_path, commit_hash
            )
        else:
            # Try reading from disk (for worktree case)
            content = self.source_resolver.get_file_content_from_disk(file_path)
        
        if not content:
            return resolved
        
        lines = content.splitlines()
        
        # Resolve each occurrence with "local" symbol
        for occ in occurrences:
            symbol = occ.get("symbol", "")
            if not symbol or not symbol.startswith("local "):
                continue
            
            # Get range
            range_data = occ.get("range", [])
            if not range_data or len(range_data) < 3:
                continue
            
            # Parse range (SCIP format: [line, start, end] or [startLine, start, endLine, end])
            if len(range_data) == 3:
                # Single line: [line, start, end]
                line, start_char, end_char = range_data
            elif len(range_data) == 4:
                # Multi-line: [startLine, start, endLine, end]
                # For now, just use start position
                line, start_char = range_data[0], range_data[1]
                end_char = range_data[3] if range_data[2] == range_data[0] else range_data[1] + 20
            else:
                continue
            
            # Validate line number
            if line < 0 or line >= len(lines):
                continue
            
            target_line = lines[line]
            
            # Validate character positions
            if start_char < 0 or start_char >= len(target_line):
                continue
            
            end_char = min(end_char, len(target_line))
            
            # Extract symbol text
            symbol_text = target_line[start_char:end_char].strip()
            
            if symbol_text:
                resolved[symbol] = symbol_text
        
        return resolved
    
    def enrich_occurrences_with_names(
        self,
        document: Dict[str, Any],
        commit_hash: Optional[str] = None,
        replace_symbol: bool = True
    ) -> Dict[str, Any]:
        """
        Add resolved names to all occurrences in a document.
        
        Args:
            document: SCIP document dict
            commit_hash: Git commit hash
            replace_symbol: If True, replace "local X" with resolved name in symbol field
        
        Modifies the document in-place and returns it.
        """
        resolved_names = self.resolve_document_names(document, commit_hash)
        
        for occ in document.get("occurrences", []):
            symbol = occ.get("symbol", "")
            if symbol in resolved_names:
                resolved_name = resolved_names[symbol]
                occ["resolved_name"] = resolved_name
                
                # Optionally replace the symbol field itself
                if replace_symbol:
                    # Create a proper symbol string with the resolved name
                    # Format: scip-python python local `file.py`/resolved_name.
                    file_path = document.get("relative_path", "unknown")
                    new_symbol = f"scip-python python local `{file_path}`/{resolved_name}."
                    occ["original_symbol"] = symbol  # Keep the original
                    occ["symbol"] = new_symbol
        
        return document


def enrich_index_with_resolved_names(
    index: Dict[str, Any],
    repo_path: str,
    commit_hash: Optional[str] = None,
    replace_symbols: bool = True
) -> Dict[str, Any]:
    """
    Enrich an entire SCIP index with resolved symbol names.
    
    This is a convenience function for processing full indices.
    Resolves "local 0", "local 1" etc to actual variable/function names.
    
    Args:
        index: SCIP index dict
        repo_path: Repository path (could be main repo or worktree)
        commit_hash: Git commit hash (optional - uses file text or disk)
        replace_symbols: If True, replace "local X" in symbol field
        
    Returns:
        The enriched index (modified in-place)
    """
    resolver = DocumentSourceResolver(repo_path)
    
    total_resolved = 0
    total_local = 0
    
    for doc in index.get("documents", []):
        # Count locals before
        for occ in doc.get("occurrences", []):
            if occ.get("symbol", "").startswith("local "):
                total_local += 1
        
        # Enrich
        resolver.enrich_occurrences_with_names(doc, commit_hash, replace_symbols)
        
        # Count resolved after
        for occ in doc.get("occurrences", []):
            if occ.get("resolved_name"):
                total_resolved += 1
    
    # Add resolution stats to metadata
    if "metadata" not in index:
        index["metadata"] = {}
    index["metadata"]["local_symbols_total"] = total_local
    index["metadata"]["local_symbols_resolved"] = total_resolved
    
    return index
