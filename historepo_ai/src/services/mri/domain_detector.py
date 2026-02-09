"""
Domain Detection Service for MRI.

Detects architectural domain structure from directory layout, computes
cross-domain coupling, identifies boundary violations, and falls back
to DSM visualization when modularity is too low.

Algorithm (4 steps):
1. Directory tree extraction (exclude non-code dirs)
2. Domain boundary identification (depth heuristic)
3. Symbol-to-domain mapping (longest prefix match)
4. Cross-domain edge classification
"""
import os
import sys
from typing import Dict, List, Optional, Set, Tuple, Any
from collections import defaultdict

from services.mri.models import (
    DomainResult,
    DomainSummary,
    Violation,
    ArchitectureType,
)


# Directories to exclude from domain detection
EXCLUDED_DIRS = frozenset({
    "node_modules", ".git", "__pycache__", "venv", ".venv",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
    "egg-info", ".eggs", ".idea", ".vscode", "target",
    "__snapshots__", "coverage", ".next", ".nuxt",
})

# Conventional domain root patterns
CONVENTIONAL_ROOTS = frozenset({
    "src", "lib", "app", "packages", "modules", "internal",
    "pkg", "cmd", "api", "core",
})


class DomainDetector:
    """
    Directory-based architectural domain detector.

    Uses directory structure as the primary signal for domain boundaries.
    Well-maintained codebases encode architectural intent in their
    directory layout.
    """

    def __init__(
        self,
        graph: Any,  # RustworkxDependencyGraph
        repo_path: str,
        min_files_for_domain: int = 3,
        max_domain_depth: int = 3,
    ):
        self._graph = graph
        self._repo_path = os.path.abspath(repo_path)
        self._min_files = min_files_for_domain
        self._max_depth = max_domain_depth

        # Outputs
        self.domain_map: Dict[str, List[str]] = {}          # domain -> [symbol_ids]
        self.domain_stats: Dict[str, DomainSummary] = {}
        self.cross_domain_matrix: Dict[str, Dict[str, int]] = {}
        self.boundary_nodes: List[str] = []
        self.boundary_violations: List[Violation] = []
        self.modularity_score: float = 0.0
        self.architecture_type: ArchitectureType = ArchitectureType.WELL_ARCHITECTED
        self.domain_results: List[DomainResult] = []
        self.dsm_matrix: Optional[Dict[str, Dict[str, int]]] = None

    def detect(self) -> "DomainDetector":
        """Run the full 4-step domain detection algorithm."""
        indexed_files = self._collect_indexed_files()
        domain_roots = self._identify_domain_roots(indexed_files)
        self._map_symbols_to_domains(domain_roots)
        self._classify_edges()
        self._compute_modularity()
        self._detect_boundary_violations()
        self._detect_boundary_nodes()
        self._build_domain_results()
        if self.architecture_type == ArchitectureType.LAYERED_BUCKET:
            self._build_dsm()
        return self

    # ─── Step 1: Directory Tree Extraction ───────────────────────────

    def _collect_indexed_files(self) -> Set[str]:
        """Collect file paths of all symbols in the dependency graph."""
        files: Set[str] = set()
        for _, data in self._graph.iter_symbols():
            fp = data.get("file_path", "")
            if fp:
                files.add(fp)
        return files

    # ─── Step 2: Domain Boundary Identification ──────────────────────

    def _identify_domain_roots(self, indexed_files: Set[str]) -> List[str]:
        """
        Identify domain root directories using depth heuristic.

        A directory is a domain root if:
        (a) it contains > min_files direct code files, or
        (b) it has > 1 subdirectory containing code, or
        (c) it matches a conventional domain pattern.

        Domain roots deeper than max_depth from repo root are grouped
        under their depth-2 ancestor to prevent over-fragmentation.
        """
        # Build a map of directory -> direct files in that dir
        dir_files: Dict[str, Set[str]] = defaultdict(set)
        dir_subdirs: Dict[str, Set[str]] = defaultdict(set)

        for fp in indexed_files:
            # Normalize path relative to repo root
            if os.path.isabs(fp):
                try:
                    rel = os.path.relpath(fp, self._repo_path)
                except ValueError:
                    rel = fp
            else:
                rel = fp

            parts = rel.replace("\\", "/").split("/")
            if any(p in EXCLUDED_DIRS for p in parts):
                continue

            # Direct parent directory
            if len(parts) > 1:
                parent_dir = "/".join(parts[:-1])
                dir_files[parent_dir].add(rel)

                # Record subdirectory relationships
                for depth in range(1, len(parts) - 1):
                    ancestor = "/".join(parts[:depth])
                    child = "/".join(parts[:depth + 1])
                    dir_subdirs[ancestor].add(child)
            else:
                # File at repo root
                dir_files["."].add(rel)

        # Identify candidate domain roots
        candidates: Set[str] = set()

        for d, files in dir_files.items():
            if len(files) >= self._min_files:
                candidates.add(d)

        for d, subdirs in dir_subdirs.items():
            code_subdirs = [s for s in subdirs if s in dir_files or s in dir_subdirs]
            if len(code_subdirs) > 1:
                candidates.add(d)

        # Add conventional roots that exist in the tree
        all_dirs = set(dir_files.keys()) | set(dir_subdirs.keys())
        for d in all_dirs:
            parts = d.split("/")
            if parts[-1] in CONVENTIONAL_ROOTS:
                candidates.add(d)

        # Depth-cap: group deep roots under depth-2 ancestor
        domain_roots: Set[str] = set()
        for c in candidates:
            depth = len(c.split("/"))
            if depth > self._max_depth:
                # Find depth-2 ancestor
                parts = c.split("/")
                ancestor = "/".join(parts[:2])
                domain_roots.add(ancestor)
            else:
                domain_roots.add(c)

        # Remove redundant roots (if parent and child are both roots,
        # keep the more specific one unless they are both at reasonable depth)
        final_roots = self._prune_redundant_roots(sorted(domain_roots))

        if not final_roots:
            # Fallback: use top-level directories
            for d in all_dirs:
                if "/" not in d and d != ".":
                    final_roots.append(d)
            final_roots.sort()

        return final_roots

    def _prune_redundant_roots(self, roots: List[str]) -> List[str]:
        """Remove parent roots that have child roots, preferring specificity."""
        if not roots:
            return roots

        pruned: List[str] = []
        for i, root in enumerate(roots):
            has_child = any(
                other.startswith(root + "/") and other != root
                for other in roots
            )
            if not has_child:
                pruned.append(root)
            else:
                # Keep parent only if it has significant direct content
                # that wouldn't be covered by children
                pruned.append(root)

        return pruned

    # ─── Step 3: Symbol-to-Domain Mapping ────────────────────────────

    def _map_symbols_to_domains(self, domain_roots: List[str]) -> None:
        """Assign each symbol to a domain via longest-prefix match."""
        # Sort roots by length descending for longest-prefix-match
        sorted_roots = sorted(domain_roots, key=len, reverse=True)

        self.domain_map = defaultdict(list)
        catch_all = "(root)"

        for symbol_id, data in self._graph.iter_symbols():
            fp = data.get("file_path", "")
            if not fp:
                self.domain_map[catch_all].append(symbol_id)
                continue

            if os.path.isabs(fp):
                try:
                    fp = os.path.relpath(fp, self._repo_path)
                except ValueError:
                    pass

            fp_normalized = fp.replace("\\", "/")

            matched = False
            for root in sorted_roots:
                if fp_normalized.startswith(root + "/") or fp_normalized == root:
                    self.domain_map[root].append(symbol_id)
                    matched = True
                    break

            if not matched:
                self.domain_map[catch_all].append(symbol_id)

    # ─── Step 4: Cross-Domain Edge Classification ────────────────────

    def _classify_edges(self) -> None:
        """Classify every graph edge as intra-domain or cross-domain."""
        # Build reverse map: symbol -> domain
        symbol_to_domain: Dict[str, str] = {}
        for domain, symbols in self.domain_map.items():
            for sid in symbols:
                symbol_to_domain[sid] = domain

        all_domains = sorted(self.domain_map.keys())
        self.cross_domain_matrix = {d: {d2: 0 for d2 in all_domains} for d in all_domains}

        intra_count = 0
        cross_count = 0

        for source, target, _ in self._graph.iter_dependencies():
            src_domain = symbol_to_domain.get(source, "(root)")
            tgt_domain = symbol_to_domain.get(target, "(root)")

            if src_domain not in self.cross_domain_matrix:
                self.cross_domain_matrix[src_domain] = {d: 0 for d in all_domains}
            if tgt_domain not in self.cross_domain_matrix.get(src_domain, {}):
                self.cross_domain_matrix[src_domain][tgt_domain] = 0

            self.cross_domain_matrix[src_domain][tgt_domain] += 1

            if src_domain == tgt_domain:
                intra_count += 1
            else:
                cross_count += 1

        # Compute per-domain stats
        for domain, symbols in self.domain_map.items():
            symbol_set = set(symbols)
            files = set()
            for sid in symbols:
                data = self._graph.get_symbol(sid)
                if data and data.get("file_path"):
                    files.add(data["file_path"])

            internal = self.cross_domain_matrix.get(domain, {}).get(domain, 0)
            external = sum(
                count
                for tgt, count in self.cross_domain_matrix.get(domain, {}).items()
                if tgt != domain
            )
            # Also count incoming external
            for src_d in self.cross_domain_matrix:
                if src_d != domain:
                    external += self.cross_domain_matrix[src_d].get(domain, 0)

            total = internal + external
            cohesion = internal / total if total > 0 else 0.0

            self.domain_stats[domain] = DomainSummary(
                symbol_count=len(symbols),
                file_count=len(files),
                internal_edge_count=internal,
                external_edge_count=external,
                cohesion=cohesion,
            )

    def _compute_modularity(self) -> None:
        """Compute modularity score as ratio of intra-domain to total edges."""
        intra = 0
        total = 0
        for src_d, targets in self.cross_domain_matrix.items():
            for tgt_d, count in targets.items():
                total += count
                if src_d == tgt_d:
                    intra += count

        self.modularity_score = intra / total if total > 0 else 0.0

        if self.modularity_score >= 0.4:
            self.architecture_type = ArchitectureType.WELL_ARCHITECTED
        elif self.modularity_score >= 0.1:
            self.architecture_type = ArchitectureType.PARTIAL_STRUCTURE
        else:
            self.architecture_type = ArchitectureType.LAYERED_BUCKET

    # ─── Boundary Analysis ───────────────────────────────────────────

    def _detect_boundary_violations(self) -> None:
        """
        Detect cross-domain edges that bypass public interfaces.

        For Python: public interface = __init__.py exports (__all__ or imports).
        For TypeScript: public interface = index.ts barrel exports.
        """
        symbol_to_domain: Dict[str, str] = {}
        for domain, symbols in self.domain_map.items():
            for sid in symbols:
                symbol_to_domain[sid] = domain

        # Build public interface cache per domain
        public_symbols: Dict[str, Set[str]] = {}
        for domain in self.domain_map:
            public_symbols[domain] = self._detect_public_interface(domain)

        self.boundary_violations = []
        for source, target, edge_data in self._graph.iter_dependencies():
            src_domain = symbol_to_domain.get(source, "(root)")
            tgt_domain = symbol_to_domain.get(target, "(root)")

            if src_domain == tgt_domain:
                continue

            # Check if target is in target domain's public interface
            if public_symbols.get(tgt_domain) is not None:
                if len(public_symbols[tgt_domain]) > 0 and target not in public_symbols[tgt_domain]:
                    src_data = self._graph.get_symbol(source)
                    tgt_data = self._graph.get_symbol(target)
                    self.boundary_violations.append(Violation(
                        source_symbol=source,
                        target_symbol=target,
                        source_domain=src_domain,
                        target_domain=tgt_domain,
                        source_file=src_data.get("file_path", "") if src_data else "",
                        target_file=tgt_data.get("file_path", "") if tgt_data else "",
                        dependency_type=edge_data.get("dependency_type", "reference"),
                    ))

    def _detect_public_interface(self, domain: str) -> Set[str]:
        """
        Detect the public interface symbols for a domain.

        Python: symbols exported via __init__.py (__all__ list or direct imports).
        TypeScript: symbols exported via index.ts/index.js.

        Returns empty set if public interface cannot be determined (conservative).
        """
        public: Set[str] = set()

        # Check for __init__.py in domain root
        init_candidates = [
            os.path.join(self._repo_path, domain, "__init__.py"),
            os.path.join(self._repo_path, domain, "index.ts"),
            os.path.join(self._repo_path, domain, "index.js"),
        ]

        for init_path in init_candidates:
            if os.path.exists(init_path):
                public.update(self._parse_exports(init_path, domain))

        return public

    def _parse_exports(self, init_path: str, domain: str) -> Set[str]:
        """Parse __init__.py or index.ts for exported symbols."""
        exports: Set[str] = set()
        try:
            with open(init_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        except (OSError, IOError):
            return exports

        if init_path.endswith(".py"):
            exports.update(self._parse_python_exports(content, domain))
        elif init_path.endswith((".ts", ".js")):
            exports.update(self._parse_typescript_exports(content, domain))

        return exports

    def _parse_python_exports(self, content: str, domain: str) -> Set[str]:
        """Parse Python __init__.py for __all__ and import statements."""
        exports: Set[str] = set()
        import_lines = []

        for line in content.split("\n"):
            stripped = line.strip()
            # __all__ list
            if stripped.startswith("__all__"):
                # Crude but effective: extract quoted names
                import re
                names = re.findall(r'["\'](\w+)["\']', content[content.index("__all__"):])
                for name in names:
                    # Map name to symbol IDs in this domain
                    for sid in self.domain_map.get(domain, []):
                        data = self._graph.get_symbol(sid)
                        if data and data.get("display_name") == name:
                            exports.add(sid)
                return exports  # __all__ is authoritative

            # from .module import Name
            if stripped.startswith("from .") and "import" in stripped:
                import_lines.append(stripped)
            elif stripped.startswith("from " + domain.replace("/", ".")) and "import" in stripped:
                import_lines.append(stripped)

        # Extract imported names
        import re
        for line in import_lines:
            match = re.search(r"import\s+(.+)", line)
            if match:
                names = [n.strip().split(" as ")[0].strip() for n in match.group(1).split(",")]
                for name in names:
                    for sid in self.domain_map.get(domain, []):
                        data = self._graph.get_symbol(sid)
                        if data and data.get("display_name") == name:
                            exports.add(sid)

        return exports

    def _parse_typescript_exports(self, content: str, domain: str) -> Set[str]:
        """Parse TypeScript index.ts for barrel exports."""
        exports: Set[str] = set()
        import re

        # export { Name } from './module'
        # export * from './module'
        for match in re.finditer(r"export\s*\{([^}]+)\}", content):
            names = [n.strip().split(" as ")[0].strip() for n in match.group(1).split(",")]
            for name in names:
                for sid in self.domain_map.get(domain, []):
                    data = self._graph.get_symbol(sid)
                    if data and data.get("display_name") == name:
                        exports.add(sid)

        return exports

    def _detect_boundary_nodes(self) -> None:
        """Find symbols with both incoming and outgoing cross-domain edges."""
        symbol_to_domain: Dict[str, str] = {}
        for domain, symbols in self.domain_map.items():
            for sid in symbols:
                symbol_to_domain[sid] = domain

        has_incoming_cross: Set[str] = set()
        has_outgoing_cross: Set[str] = set()

        for source, target, _ in self._graph.iter_dependencies():
            src_d = symbol_to_domain.get(source, "(root)")
            tgt_d = symbol_to_domain.get(target, "(root)")
            if src_d != tgt_d:
                has_outgoing_cross.add(source)
                has_incoming_cross.add(target)

        self.boundary_nodes = sorted(has_incoming_cross & has_outgoing_cross)

    # ─── DSM Fallback ────────────────────────────────────────────────

    def _build_dsm(self) -> None:
        """
        Build Dependency Structure Matrix when modularity is too low.

        DSM: square matrix of top-level directories where cell (i,j)
        shows edge count from directory i to directory j.
        """
        symbol_to_dir: Dict[str, str] = {}
        for symbol_id, data in self._graph.iter_symbols():
            fp = data.get("file_path", "")
            if not fp:
                continue
            if os.path.isabs(fp):
                try:
                    fp = os.path.relpath(fp, self._repo_path)
                except ValueError:
                    pass
            parts = fp.replace("\\", "/").split("/")
            top_dir = parts[0] if len(parts) > 1 else "(root)"
            symbol_to_dir[symbol_id] = top_dir

        all_dirs = sorted(set(symbol_to_dir.values()))
        self.dsm_matrix = {d: {d2: 0 for d2 in all_dirs} for d in all_dirs}

        for source, target, _ in self._graph.iter_dependencies():
            src_dir = symbol_to_dir.get(source)
            tgt_dir = symbol_to_dir.get(target)
            if src_dir and tgt_dir:
                self.dsm_matrix[src_dir][tgt_dir] += 1

    # ─── Results Builder ─────────────────────────────────────────────

    def _build_domain_results(self) -> None:
        """Compile DomainResult objects for the report."""
        self.domain_results = []

        # Get top symbols per domain by in-degree
        for domain, symbols in sorted(self.domain_map.items()):
            stats = self.domain_stats.get(domain)
            if not stats:
                continue

            # Get top-5 symbols by in-degree within domain
            symbol_degrees = []
            for sid in symbols:
                dependents = self._graph.get_dependents(sid)
                symbol_degrees.append((sid, len(dependents)))
            symbol_degrees.sort(key=lambda x: -x[1])
            top_symbols = [
                self._graph.get_display_name(sid)
                for sid, _ in symbol_degrees[:5]
            ]

            # Filter violations for this domain
            domain_violations = [
                v for v in self.boundary_violations
                if v.target_domain == domain
            ]

            self.domain_results.append(DomainResult(
                name=domain,
                root_path=domain,
                symbol_count=stats.symbol_count,
                file_count=stats.file_count,
                internal_edge_count=stats.internal_edge_count,
                external_edge_count=stats.external_edge_count,
                cohesion=stats.cohesion,
                top_symbols=top_symbols,
                boundary_violations=domain_violations,
            ))
