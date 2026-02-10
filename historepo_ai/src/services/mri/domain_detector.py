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
    DomainTopologyAnalysis,
    DomainLayer,
    LayerInversion,
    DomainCycle,
    BottleneckDomain,
)

try:
    import rustworkx as rx
    HAS_RUSTWORKX = True
except ImportError:
    HAS_RUSTWORKX = False
    rx = None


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
        self.topology: Optional[DomainTopologyAnalysis] = None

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
        self._analyze_domain_topology()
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

    # ─── Domain Topology Analysis ────────────────────────────────────

    def _analyze_domain_topology(self) -> None:
        """Build domain condensation graph, compute topological structure,
        and derive all topology-based analyses."""
        if not HAS_RUSTWORKX or not self.cross_domain_matrix:
            self.topology = None
            return

        domains = sorted(self.domain_map.keys())
        if len(domains) < 2:
            self.topology = None
            return

        # --- Step 1: Build domain condensation graph ---
        domain_graph = rx.PyDiGraph()
        domain_to_idx: Dict[str, int] = {}
        for d in domains:
            idx = domain_graph.add_node(d)
            domain_to_idx[d] = idx

        for src_d in domains:
            for tgt_d in domains:
                if src_d == tgt_d:
                    continue
                weight = self.cross_domain_matrix.get(src_d, {}).get(tgt_d, 0)
                if weight > 0:
                    domain_graph.add_edge(domain_to_idx[src_d], domain_to_idx[tgt_d], weight)

        self._domain_graph = domain_graph

        # --- Step 2: SCC decomposition ---
        sccs = rx.strongly_connected_components(domain_graph)

        cycles: List[DomainCycle] = []
        # Map: original domain idx -> scc_id
        dag_map: Dict[int, int] = {}
        scc_members: Dict[int, List[str]] = {}

        scc_graph = rx.PyDiGraph()

        for scc_id_counter, scc_indices in enumerate(sccs):
            members = [domain_graph[i] for i in scc_indices]
            scc_node_idx = scc_graph.add_node(members)
            scc_members[scc_node_idx] = members
            for orig_idx in scc_indices:
                dag_map[orig_idx] = scc_node_idx

            if len(members) > 1:
                # Count edges within this SCC
                total_edges = 0
                scc_set = set(scc_indices)
                for idx in scc_indices:
                    for succ in domain_graph.successor_indices(idx):
                        if succ in scc_set:
                            total_edges += 1
                cycles.append(DomainCycle(domains=sorted(members), total_edges=total_edges))

        # Check fully cyclic case
        is_fully_cyclic = (len(sccs) == 1 and len(domains) > 1)

        if is_fully_cyclic:
            self.topology = DomainTopologyAnalysis(
                domain_layers=[], max_depth=0, inversions=[],
                cycles=cycles, critical_chain=[], critical_chain_depth=0,
                parallel_capacity=0, per_level_width={},
                bottlenecks=[], is_fully_cyclic=True,
            )
            return

        # Add edges between SCC nodes in the DAG
        seen_dag_edges: Set[Tuple[int, int]] = set()
        for src_idx in domain_graph.node_indices():
            for tgt_idx in domain_graph.successor_indices(src_idx):
                scc_src = dag_map[src_idx]
                scc_tgt = dag_map[tgt_idx]
                if scc_src != scc_tgt and (scc_src, scc_tgt) not in seen_dag_edges:
                    scc_graph.add_edge(scc_src, scc_tgt, 1)
                    seen_dag_edges.add((scc_src, scc_tgt))

        self._domain_dag = scc_graph

        # --- Step 3: Topological sort + layer assignment ---
        # Topo order: sources first (nothing depends on them) → sinks last
        # (depend on nothing). Edges: src→tgt means src depends on tgt.
        # Sinks (no successors) = layer 0. Process in REVERSE topo order
        # so dependencies (sinks) are assigned layers before dependents.
        topo_order = rx.topological_sort(scc_graph)

        layer_of_scc: Dict[int, int] = {}
        for scc_idx in reversed(topo_order):
            succs = scc_graph.successor_indices(scc_idx)
            if not succs:
                layer_of_scc[scc_idx] = 0
            else:
                layer_of_scc[scc_idx] = max(layer_of_scc.get(s, 0) for s in succs) + 1

        # Map SCC layers back to individual domains
        domain_layer: Dict[str, int] = {}
        for scc_idx, members in scc_members.items():
            layer = layer_of_scc.get(scc_idx, 0)
            for d in members:
                domain_layer[d] = layer

        max_depth = max(domain_layer.values()) if domain_layer else 0

        # --- Task 6: Interface stability classification ---
        domain_layers: List[DomainLayer] = []
        for d in domains:
            layer = domain_layer.get(d, 0)
            chain_above = max_depth - layer
            dep_count = self.cross_domain_matrix.get(d, {})
            ext_deps = sum(v for k, v in dep_count.items() if k != d)
            if chain_above >= 3:
                stability = "FROZEN"
            elif chain_above == 2:
                stability = "STABLE"
            elif chain_above == 1:
                stability = "FLEXIBLE"
            else:
                stability = "FREE"
            domain_layers.append(DomainLayer(
                domain_name=d, layer=layer, dependency_count=ext_deps,
                chain_above=chain_above, stability_class=stability,
            ))
        domain_layers.sort(key=lambda x: x.chain_above, reverse=True)

        # --- Task 2: Layer inversion detection ---
        inversions = self._detect_layer_inversions(domain_layer, domain_to_idx)

        # --- Task 3: Critical dependency chain (longest path) ---
        critical_chain, chain_depth = self._compute_critical_chain(
            scc_graph, scc_members, layer_of_scc, topo_order,
        )

        # --- Task 4: Parallel development capacity ---
        per_level_width: Dict[int, int] = {}
        for dl in domain_layers:
            per_level_width[dl.layer] = per_level_width.get(dl.layer, 0) + 1
        parallel_capacity = max(per_level_width.values()) if per_level_width else 0

        # --- Task 5: Bottleneck detection ---
        bottlenecks = self._detect_bottlenecks(
            scc_graph, scc_members, topo_order, len(domains),
        )

        self.topology = DomainTopologyAnalysis(
            domain_layers=domain_layers,
            max_depth=max_depth,
            inversions=inversions,
            cycles=cycles,
            critical_chain=critical_chain,
            critical_chain_depth=chain_depth,
            parallel_capacity=parallel_capacity,
            per_level_width=per_level_width,
            bottlenecks=bottlenecks,
            is_fully_cyclic=False,
        )

    def _detect_layer_inversions(
        self,
        domain_layer: Dict[str, int],
        domain_to_idx: Dict[str, int],
    ) -> List[LayerInversion]:
        """Detect cross-domain edges where a lower-layer domain imports
        from a higher-layer domain."""
        # Build reverse map: symbol -> domain
        symbol_to_domain: Dict[str, str] = {}
        for domain, symbols in self.domain_map.items():
            for sid in symbols:
                symbol_to_domain[sid] = domain

        # Collect per-domain-pair edge counts and representative files
        pair_info: Dict[Tuple[str, str], Dict] = defaultdict(
            lambda: {"count": 0, "file_pairs": defaultdict(int)}
        )
        for source, target, edge_data in self._graph.iter_dependencies():
            src_d = symbol_to_domain.get(source, "(root)")
            tgt_d = symbol_to_domain.get(target, "(root)")
            if src_d == tgt_d:
                continue
            src_layer = domain_layer.get(src_d)
            tgt_layer = domain_layer.get(tgt_d)
            if src_layer is None or tgt_layer is None:
                continue
            # Inversion: source is at lower layer but imports from higher layer
            # Edge direction: source depends on target (source imports target)
            # So src_d imports tgt_d. If tgt_d is at a higher layer, that's an inversion.
            if tgt_layer > src_layer:
                key = (src_d, tgt_d)
                pair_info[key]["count"] += 1
                src_data = self._graph.get_symbol(source)
                tgt_data = self._graph.get_symbol(target)
                sf = src_data.get("file_path", "") if src_data else ""
                tf = tgt_data.get("file_path", "") if tgt_data else ""
                pair_info[key]["file_pairs"][(sf, tf)] += 1

        inversions: List[LayerInversion] = []
        for (src_d, tgt_d), info in pair_info.items():
            src_layer = domain_layer[src_d]
            tgt_layer = domain_layer[tgt_d]
            # Find representative file pair (highest edge count)
            best_pair = max(info["file_pairs"].items(), key=lambda x: x[1])
            sf, tf = best_pair[0]
            inversions.append(LayerInversion(
                source_file=sf or "N/A",
                source_domain=src_d,
                source_layer=src_layer,
                target_file=tf or "N/A",
                target_domain=tgt_d,
                target_layer=tgt_layer,
                layer_gap=tgt_layer - src_layer,
                edge_count=info["count"],
            ))
        inversions.sort(key=lambda x: -x.layer_gap)
        return inversions

    def _compute_critical_chain(
        self,
        dag: "rx.PyDiGraph",
        scc_members: Dict[int, List[str]],
        layer_of_scc: Dict[int, int],
        topo_order: List[int],
    ) -> Tuple[List[str], int]:
        """Compute the longest path through the domain DAG using iterative DP."""
        if not topo_order:
            return [], 0

        longest_to: Dict[int, int] = {}
        predecessor: Dict[int, Optional[int]] = {}

        # Process in reverse topo order (from sinks to sources)
        # Sinks have longest_to = 0, and we build up.
        # Actually topo_order goes from sources (no predecessors) to sinks.
        # Edges: A->B means A depends on B. So successors = dependencies.
        # Layer 0 = no successors (depends on nothing) = sinks in the DAG.
        # We want longest path from max-layer to layer-0.
        # Process in topo order; longest_to[node] = max(longest_to[succ]+1)
        for scc_idx in reversed(topo_order):
            succs = dag.successor_indices(scc_idx)
            if not succs:
                longest_to[scc_idx] = 0
                predecessor[scc_idx] = None
            else:
                best_succ = max(succs, key=lambda s: longest_to.get(s, 0))
                longest_to[scc_idx] = longest_to.get(best_succ, 0) + 1
                predecessor[scc_idx] = best_succ

        if not longest_to:
            return [], 0

        chain_depth = max(longest_to.values())

        # Find start node (max longest_to)
        start = max(longest_to, key=lambda k: longest_to[k])

        # Backtrack to reconstruct chain
        chain_scc_ids: List[int] = [start]
        current = start
        while predecessor.get(current) is not None:
            current = predecessor[current]
            chain_scc_ids.append(current)

        # Convert SCC ids to domain names (bottom to top = layer 0 first)
        chain_domains: List[str] = []
        for scc_idx in reversed(chain_scc_ids):
            members = scc_members.get(scc_idx, [])
            if len(members) == 1:
                chain_domains.append(members[0])
            else:
                chain_domains.append("[" + ", ".join(sorted(members)) + "]")

        return chain_domains, chain_depth

    def _detect_bottlenecks(
        self,
        dag: "rx.PyDiGraph",
        scc_members: Dict[int, List[str]],
        topo_order: List[int],
        total_domain_count: int,
    ) -> List[BottleneckDomain]:
        """Detect bottleneck domains using DP path counting."""
        if total_domain_count < 5:
            return []

        dag_nodes = set(dag.node_indices())
        if len(dag_nodes) < 3:
            return []

        # Identify sources (in_degree==0) and sinks (out_degree==0)
        sources = [n for n in dag_nodes if dag.in_degree(n) == 0]
        sinks = [n for n in dag_nodes if dag.out_degree(n) == 0]

        if not sources or not sinks:
            return []

        sink_set = set(sinks)
        source_set = set(sources)

        def count_total_paths(excluded: Optional[int] = None) -> int:
            """Count total source->sink paths using DP, optionally excluding a node."""
            num_paths_to: Dict[int, int] = {}
            for n in dag_nodes:
                if n == excluded:
                    continue
                num_paths_to[n] = 1 if n in sink_set else 0

            for node in reversed(topo_order):
                if node == excluded:
                    continue
                if node not in sink_set:
                    num_paths_to[node] = sum(
                        num_paths_to.get(s, 0)
                        for s in dag.successor_indices(node)
                        if s != excluded
                    )
            return sum(num_paths_to.get(s, 0) for s in sources if s != excluded)

        total_paths = count_total_paths()
        if total_paths == 0:
            return []

        # Intermediate nodes (not source, not sink)
        intermediates = dag_nodes - source_set - sink_set

        bottlenecks: List[BottleneckDomain] = []
        for node in intermediates:
            paths_without = count_total_paths(excluded=node)
            paths_through = total_paths - paths_without
            pct = paths_through / total_paths if total_paths > 0 else 0.0

            # Strong cut vertex: removing it severs all source->sink connectivity
            is_cut = (paths_without == 0)

            if pct > 0.80 or is_cut:
                members = scc_members.get(node, [])
                name = members[0] if len(members) == 1 else "[" + ", ".join(sorted(members)) + "]"
                bottlenecks.append(BottleneckDomain(
                    domain_name=name,
                    paths_through=paths_through,
                    total_paths=total_paths,
                    percentage=pct,
                    is_strong_cut_vertex=is_cut,
                ))

        bottlenecks.sort(key=lambda x: -x.percentage)
        return bottlenecks
