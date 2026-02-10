#!/usr/bin/env python3
"""
Portcullis AI — Codebase MRI CLI

Single-command entry point that orchestrates all MRI analysis phases:
1. Setup & Indexing (SCIP index at HEAD)
2. Graph Construction (RustworkxDependencyGraph)
3. Temporal Analysis (TemporalSCIPService 8-phase pipeline)
4. Domain Detection (directory-based with DSM fallback)
5. Batch Risk Scoring (global Rustworkx centrality + top-N BFS)
6. Report Generation (Markdown first, HTML layer)

Usage:
    python -m services.mri.mri_cli /path/to/repo --output report.html
    python -m services.mri.mri_cli /path/to/repo --format all --commits 200
    python -m services.mri.mri_cli /path/to/repo --benchmark
"""
import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any, Tuple

# Ensure src/ is on the path
_src_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)


# ─── Dependency Bootstrap ───────────────────────────────────────────
# MRI is a standalone CLI.  The packages below are required at runtime
# but may not be installed in every environment.  We check once on
# startup and pip/npm-install anything that is missing so the user
# never has to debug import errors themselves.

# (pip_package_name, import_name, reason)
_PIP_DEPS: List[Tuple[str, str, str]] = [
    ("gitpython",  "git",              "Git repository access"),
    ("httpx",      "httpx",            "HTTP client (import-chain dependency)"),
    ("posthog",    "posthog",          "Telemetry (import-chain dependency)"),
    ("rustworkx",  "rustworkx",        "Graph centrality & algorithms"),
    ("protobuf",   "google.protobuf",  "Parse SCIP binary index output"),
]

# (npm_package, binary_name, reason)
_NPM_DEPS: List[Tuple[str, str, str]] = [
    ("@sourcegraph/scip-python", "scip-python", "SCIP indexer for Python"),
]


def _ensure_dependencies(languages: Optional[List[str]] = None) -> bool:
    """Check and install missing Python/npm dependencies.

    Returns True if all dependencies are satisfied (or were installed),
    False if a required dependency could not be installed.
    """
    missing_pip: List[Tuple[str, str]] = []
    for pkg, import_name, reason in _PIP_DEPS:
        try:
            __import__(import_name)
        except ImportError:
            missing_pip.append((pkg, reason))

    if missing_pip:
        names = [p for p, _ in missing_pip]
        _log(f"Installing missing Python packages: {', '.join(names)}")
        try:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", "--quiet"] + names,
                stdout=subprocess.DEVNULL,
            )
            _log("  Python packages installed successfully")
        except subprocess.CalledProcessError as exc:
            _log(f"  pip install failed (exit {exc.returncode}).  "
                 f"Install manually: pip install {' '.join(names)}")
            return False

    # npm / SCIP indexers — only install for detected languages
    need_languages = set(languages or [])
    missing_npm: List[Tuple[str, str, str]] = []
    for npm_pkg, binary, reason in _NPM_DEPS:
        # scip-python only needed when analysing Python
        if binary == "scip-python" and need_languages and "python" not in need_languages:
            continue
        if not shutil.which(binary):
            missing_npm.append((npm_pkg, binary, reason))

    if missing_npm:
        if not shutil.which("npm"):
            _log("  npm not found — SCIP indexer binaries cannot be installed automatically.")
            _log("  Install Node.js/npm, then: npm install -g " +
                 " ".join(p for p, _, _ in missing_npm))
            # Not fatal — the pipeline will fall back to tree-sitter
        else:
            names = [p for p, _, _ in missing_npm]
            _log(f"Installing missing SCIP indexers: {', '.join(names)}")
            try:
                subprocess.check_call(
                    ["npm", "install", "-g"] + names,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _log("  SCIP indexers installed successfully")
            except subprocess.CalledProcessError:
                _log("  npm install failed — SCIP indexing may use fallback extractor")

    return True


from services.git_service import GitService
from services.mri.models import (
    MRIReport,
    MRISummary,
    MRIFinding,
    MRIMetadata,
    DomainResult,
    DependencyOverview,
    TemporalOverview,
    ChestertonFenceSummary,
    ArchitectureType,
)
from services.mri.domain_detector import DomainDetector
from services.mri.batch_risk_analyzer import BatchRiskAnalyzer
from services.mri.report_markdown import MarkdownReportEngine
from services.mri.report_html import HTMLReportEngine


def _log(msg: str) -> None:
    """Log to stderr."""
    print(f"[MRI] {msg}", file=sys.stderr)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="portcullis-mri",
        description="Portcullis AI — Codebase MRI: one-time architectural health assessment",
    )
    parser.add_argument(
        "repo_path",
        nargs="?",
        default=".",
        help="Path to the git repository to analyze (default: current directory)",
    )
    parser.add_argument(
        "--output", "-o",
        default="mri_report",
        help="Output file path (without extension; extension added based on format)",
    )
    parser.add_argument(
        "--format", "-f",
        choices=["html", "markdown", "json", "all"],
        default="html",
        help="Report format (default: html). 'all' generates both .md and .html",
    )
    parser.add_argument(
        "--commits", "-c",
        type=int,
        default=200,
        help="Number of git commits to analyze for temporal signals (default: 200)",
    )
    parser.add_argument(
        "--languages", "-l",
        default=None,
        help="Comma-separated languages to index (default: auto-detect)",
    )
    parser.add_argument(
        "--top-n", "-n",
        type=int,
        default=10,
        help="Number of top findings to feature in the report (default: 10)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose progress logging to stderr",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        default=True,
        help="Disable LLM-generated narrative (deterministic only, default: true)",
    )
    parser.add_argument(
        "--benchmark",
        action="store_true",
        help="Run analysis and print per-phase timings as TSV to stdout",
    )
    return parser.parse_args()


class MRIOrchestrator:
    """
    Orchestrates the 6-phase MRI analysis pipeline.

    Each phase produces intermediate artifacts that feed into subsequent phases.
    The entire pipeline runs as a standalone Python process — no MCP server,
    no LLM service, no VS Code extension required.
    """

    def __init__(
        self,
        repo_path: str,
        max_commits: int = 200,
        languages: Optional[List[str]] = None,
        top_n: int = 10,
        verbose: bool = False,
        use_llm: bool = False,
    ):
        self.repo_path = os.path.abspath(repo_path)
        self.max_commits = max_commits
        self.languages = languages
        self.top_n = top_n
        self.verbose = verbose
        self.use_llm = use_llm
        self.phase_timings: Dict[str, float] = {}

        # Will be populated during analysis
        self._git_service: Optional[GitService] = None
        self._graph: Optional[Any] = None
        self._temporal_result: Optional[Any] = None
        self._domain_detector: Optional[DomainDetector] = None
        self._batch_analyzer: Optional[BatchRiskAnalyzer] = None
        self._revert_events: List[Any] = []
        self._oscillation_metrics: Dict[str, Any] = {}
        self._zombie_matches: Dict[str, Any] = {}
        self._symbol_timelines: Dict[str, Any] = {}

    def run(self) -> MRIReport:
        """Run the complete MRI pipeline and return the report."""
        total_start = time.time()

        _log(f"Starting MRI analysis on: {self.repo_path}")
        _log(f"Commits: {self.max_commits}, Top-N: {self.top_n}")

        # Phase 1: Setup & Indexing
        self._phase1_setup()

        # Phase 2: Graph Construction
        self._phase2_graph()

        # Phase 3: Temporal Analysis
        self._phase3_temporal()

        # Phase 4: Domain Detection
        self._phase4_domains()

        # Phase 5: Batch Risk Scoring
        self._phase5_risk()

        # Phase 6: Report Assembly
        report = self._phase6_assemble(total_start)

        total_duration = time.time() - total_start
        self.phase_timings["total"] = total_duration
        _log(f"MRI complete in {total_duration:.1f}s")

        return report

    # ─── Phase 1: Setup & Indexing ───────────────────────────────────

    def _phase1_setup(self) -> None:
        """Initialize services and build SCIP index at HEAD."""
        start = time.time()
        _log("Phase 1: Setup & Indexing...")

        # Initialize Git service (with GitDB backend — P0 requirement)
        self._git_service = GitService(self.repo_path)

        # Try to initialize SCIP service and build index
        try:
            from services.scip_service import SCIPService
            from storage.scip_store import SCIPStore

            store = SCIPStore()
            scip_service = SCIPService(self._git_service, store)

            # Detect languages if not specified
            if not self.languages:
                self.languages = self._detect_languages()

            _log(f"  Languages: {self.languages}")

            # Index HEAD commit using the async index_current_commit API
            try:
                head_commit = self._git_service.repo.head.commit.hexsha
                _log(f"  Indexing HEAD commit: {head_commit[:8]}")
                index_results = asyncio.run(
                    scip_service.index_current_commit(languages=self.languages)
                )
                for lang, data in index_results.items():
                    if isinstance(data, dict):
                        doc_count = len(data.get('documents', []))
                        sym_count = data.get('symbols', 0)
                        _log(f"  {lang}: {doc_count} documents, {sym_count} symbols")
                _log("  SCIP indexing complete")
            except Exception as e:
                _log(f"  SCIP indexing failed: {e}")
                if self.verbose:
                    import traceback
                    traceback.print_exc(file=sys.stderr)

            self._scip_service = scip_service
            self._store = store
        except ImportError as e:
            _log(f"  SCIP service not available: {e}")
            self._scip_service = None
            self._store = None
            if not self.languages:
                self.languages = self._detect_languages()

        self.phase_timings["setup_indexing"] = time.time() - start

    def _detect_languages(self) -> List[str]:
        """Auto-detect languages from file extensions in the repo."""
        ext_map = {
            ".py": "python", ".ts": "typescript", ".tsx": "typescript",
            ".js": "javascript", ".jsx": "javascript",
            ".java": "java", ".go": "go", ".rs": "rust",
            ".cs": "csharp", ".c": "c", ".cpp": "cpp",
        }
        detected = set()
        repo_path = self.repo_path
        for root, dirs, files in os.walk(repo_path):
            # Skip common non-code directories
            dirs[:] = [d for d in dirs if d not in {
                "node_modules", ".git", "__pycache__", "venv", ".venv",
                "dist", "build", ".tox", ".mypy_cache",
            }]
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in ext_map:
                    detected.add(ext_map[ext])
            if len(detected) >= 5:
                break
        return sorted(detected) if detected else ["python"]

    # ─── Phase 2: Graph Construction ─────────────────────────────────

    def _phase2_graph(self) -> None:
        """Build dependency graph from SCIP index."""
        start = time.time()
        _log("Phase 2: Graph Construction...")

        try:
            from services.graph.dependency_graph import RustworkxDependencyGraph

            if self._scip_service and hasattr(self._scip_service, '_extractors'):
                # Build graph from SCIP data via DependencyTracker
                from services.temporal.dependency_tracker import DependencyTracker
                tracker = DependencyTracker(self._git_service, self._scip_service)

                head = self._git_service.repo.head.commit.hexsha
                self._graph = asyncio.run(tracker.build_graph_at_commit(head))
                _log(f"  Graph built: {self._graph.total_nodes} nodes, "
                     f"{self._graph.total_edges} edges")
            else:
                # Create empty graph as fallback
                self._graph = RustworkxDependencyGraph(
                    commit_hash=self._git_service.repo.head.commit.hexsha
                )
                _log("  Empty graph created (SCIP unavailable)")

        except Exception as e:
            _log(f"  Graph construction failed: {e}")
            if self.verbose:
                import traceback
                traceback.print_exc(file=sys.stderr)
            from services.graph.dependency_graph import RustworkxDependencyGraph
            self._graph = RustworkxDependencyGraph()

        # Patch missing test→src edges that SCIP can't resolve
        self._patch_test_imports()

        self.phase_timings["graph_construction"] = time.time() - start

    # ─── Phase 2.5: Test Import Patching ─────────────────────────────

    def _patch_test_imports(self) -> None:
        """Add synthetic edges from test modules to production modules.

        scip-python uses Pyright which only sees source roots declared in
        pyproject.toml / pyrightconfig.json.  Test files rely on runtime
        ``sys.path.insert()`` to resolve ``from services.X import Y``, so
        Pyright never resolves those imports and the SCIP index has zero
        cross-domain edges from tests → src.

        This method scans test Python files for ``from X import`` /
        ``import X`` patterns, resolves X against known source roots, and
        adds module→module edges where the graph has none.
        """
        if not self._graph or self._graph.total_nodes == 0:
            return

        import re
        _IMPORT_RE = re.compile(
            r'^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))',
            re.MULTILINE,
        )

        # Detect source roots: directories containing an __init__.py that
        # are children of the repo.  We look for the conventional pattern:
        # historepo_ai/src/services → source root = historepo_ai/src
        source_roots: List[str] = []
        for root, dirs, files in os.walk(self.repo_path):
            dirs[:] = [d for d in dirs if d not in {
                "node_modules", ".git", "__pycache__", "venv", ".venv",
                "dist", "build", ".tox",
            }]
            rel = os.path.relpath(root, self.repo_path)
            if rel == ".":
                continue
            # A source root is a directory that has an __init__.py AND
            # its parent also has one (indicating a package tree), or
            # it is named "src".
            if os.path.basename(rel) == "src" and os.path.isdir(root):
                source_roots.append(rel)
        if not source_roots:
            return

        # Build a lookup: dotted module name → file-based module symbol ID
        _mod_id = lambda fp: f"scip-python python . 1.0.0 `{fp.replace('/', '.').replace(chr(92), '.').removesuffix('.py')}`/"

        module_id_lookup: Dict[str, str] = {}  # dotted_stem → graph symbol_id
        for symbol_id, data in self._graph.iter_symbols():
            if data.get("category") == "module":
                fp = data.get("file_path", "")
                if not fp:
                    continue
                # For each source root, register the module under its
                # root-relative dotted name.
                # e.g. historepo_ai/src/services/git_service.py
                #  with root historepo_ai/src → services.git_service
                for sr in source_roots:
                    prefix = sr + "/"
                    if fp.startswith(prefix):
                        stem = fp[len(prefix):].replace("/", ".").replace("\\", ".")
                        if stem.endswith(".py"):
                            stem = stem[:-3]
                        # Register both the leaf and all parent packages
                        # e.g. services.graph.dependency_graph AND services.graph AND services
                        parts = stem.split(".")
                        for i in range(1, len(parts) + 1):
                            partial = ".".join(parts[:i])
                            if partial not in module_id_lookup:
                                module_id_lookup[partial] = symbol_id

        if not module_id_lookup:
            return

        # Scan test directories for import statements
        test_dirs = []
        for root, dirs, files in os.walk(self.repo_path):
            dirs[:] = [d for d in dirs if d not in {
                "node_modules", ".git", "__pycache__", "venv", ".venv",
            }]
            rel = os.path.relpath(root, self.repo_path)
            basename = os.path.basename(rel)
            if basename in ("tests", "test") or basename.startswith("test_"):
                test_dirs.append(rel)

        edges_added = 0
        for td in test_dirs:
            td_abs = os.path.join(self.repo_path, td)
            for root, _, files in os.walk(td_abs):
                for fname in files:
                    if not fname.endswith(".py"):
                        continue
                    fpath = os.path.join(root, fname)
                    rel_path = os.path.relpath(fpath, self.repo_path)
                    test_module_id = _mod_id(rel_path)

                    # Ensure test module node exists
                    if not self._graph.has_symbol(test_module_id):
                        continue

                    try:
                        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                            content = f.read(8192)  # First 8KB is enough for imports
                    except OSError:
                        continue

                    for m in _IMPORT_RE.finditer(content):
                        dotted = m.group(1) or m.group(2)
                        if not dotted:
                            continue
                        # Try progressively shorter prefixes
                        parts = dotted.split(".")
                        for i in range(len(parts), 0, -1):
                            key = ".".join(parts[:i])
                            target_id = module_id_lookup.get(key)
                            if target_id and target_id != test_module_id:
                                if not self._graph.has_dependency(test_module_id, target_id):
                                    self._graph.add_dependency(
                                        test_module_id, target_id,
                                        dependency_type="import",
                                        source_file=rel_path,
                                    )
                                    edges_added += 1
                                break  # longest match wins

        if edges_added:
            _log(f"  Patched {edges_added} test→src import edges")

    # ─── Phase 3: Temporal Analysis ──────────────────────────────────

    def _phase3_temporal(self) -> None:
        """Run temporal analysis pipeline with sub-phase timing."""
        start = time.time()
        _log("Phase 3: Temporal Analysis...")

        scip_analysis_time = 0.0
        try:
            if self._scip_service and self._store:
                from services.temporal.temporal_scip_service import TemporalSCIPService
                temporal = TemporalSCIPService(
                    repo_path=self.repo_path,
                    git_service=self._git_service,
                    scip_service=self._scip_service,
                    llm_service=None,  # No LLM for MRI
                    store=self._store,
                )

                # Run async temporal analysis
                t_scip_start = time.time()
                self._temporal_result = asyncio.run(
                    temporal.analyze_repository(
                        max_commits=self.max_commits,
                        languages=self.languages,
                    )
                )
                scip_analysis_time = time.time() - t_scip_start
                self.phase_timings["temporal_analysis.scip_indexing"] = scip_analysis_time

                _log(f"  Temporal analysis: {self._temporal_result.commits_analyzed} commits, "
                     f"{self._temporal_result.symbols_tracked} symbols "
                     f"({scip_analysis_time:.1f}s)")

                # Extract temporal artifacts
                self._symbol_timelines = getattr(temporal, '_symbol_timelines', {})
            else:
                _log("  Temporal analysis skipped (SCIP unavailable)")

        except Exception as e:
            _log(f"  Temporal analysis failed: {e}")

        # Run sentinel analysis (revert detection, oscillation)
        t_sentinel_start = time.time()
        self._run_sentinel_analysis()
        sentinel_time = time.time() - t_sentinel_start
        self.phase_timings["temporal_analysis.sentinel"] = sentinel_time

        self.phase_timings["temporal_analysis"] = time.time() - start

    def _run_sentinel_analysis(self) -> None:
        """Run sentinel services for revert/oscillation detection."""
        try:
            from services.sentinel.revert_detector import RevertDetector
            detector = RevertDetector(self._git_service)
            self._revert_events = asyncio.run(
                detector.scan_history(max_commits=self.max_commits)
            )
            _log(f"  Revert events: {len(self._revert_events)}")
        except Exception as e:
            _log(f"  Revert detection failed: {e}")

        try:
            from services.sentinel.oscillation_tracker import OscillationTracker
            tracker = OscillationTracker(self._git_service)
            # OscillationTracker may need different init — handle gracefully
            _log("  Oscillation tracking initialized")
        except Exception as e:
            _log(f"  Oscillation tracking skipped: {e}")

    # ─── Phase 4: Domain Detection ───────────────────────────────────

    def _phase4_domains(self) -> None:
        """Run domain detection on the dependency graph."""
        start = time.time()
        _log("Phase 4: Domain Detection...")

        self._domain_detector = DomainDetector(
            graph=self._graph,
            repo_path=self.repo_path,
        )
        self._domain_detector.detect()

        _log(f"  Domains: {len(self._domain_detector.domain_map)}")
        _log(f"  Modularity: {self._domain_detector.modularity_score:.3f}")
        _log(f"  Architecture: {self._domain_detector.architecture_type.value}")
        _log(f"  Violations: {len(self._domain_detector.boundary_violations)}")

        self.phase_timings["domain_detection"] = time.time() - start

    # ─── Phase 5: Batch Risk Scoring ─────────────────────────────────

    def _phase5_risk(self) -> None:
        """Run batch risk analysis with global centrality."""
        start = time.time()
        _log("Phase 5: Batch Risk Scoring...")

        self._batch_analyzer = BatchRiskAnalyzer(
            graph=self._graph,
            temporal_data=self._symbol_timelines,
            revert_events=self._revert_events,
            oscillation_metrics=self._oscillation_metrics,
            zombie_matches=self._zombie_matches,
            domain_map=self._domain_detector.domain_map if self._domain_detector else {},
            git_service=self._git_service,
            top_n=self.top_n,
        )
        self._batch_analyzer.analyze()

        _log(f"  Findings: {len(self._batch_analyzer.findings)}")
        _log(f"  Fences: {len(self._batch_analyzer.fences)}")

        self.phase_timings["batch_risk"] = time.time() - start

    # ─── Phase 6: Report Assembly ────────────────────────────────────

    def _phase6_assemble(self, total_start: float) -> MRIReport:
        """Assemble all analysis artifacts into an MRIReport."""
        start = time.time()
        _log("Phase 6: Report Assembly...")

        # Repo metadata
        repo_name = os.path.basename(self.repo_path)
        try:
            remotes = list(self._git_service.repo.remotes)
            if remotes:
                url = remotes[0].url
                repo_name = url.split("/")[-1].replace(".git", "")
        except Exception:
            pass

        # Commit range
        try:
            commits = list(self._git_service.repo.iter_commits(max_count=self.max_commits))
            commit_range = (
                commits[-1].hexsha if commits else "unknown",
                commits[0].hexsha if commits else "unknown",
            )
        except Exception:
            commit_range = ("unknown", "unknown")

        # Build summary
        summary = self._build_summary(repo_name)

        # Build dependency overview
        dep_overview = self._build_dependency_overview()

        # Build temporal overview
        temp_overview = self._build_temporal_overview()

        # Build report
        report = MRIReport(
            repo_name=repo_name,
            repo_path=self.repo_path,
            analysis_date=datetime.now(timezone.utc),
            commit_range=commit_range,
            languages=self.languages or [],
            summary=summary,
            domains=self._domain_detector.domain_results if self._domain_detector else [],
            cross_domain_matrix=self._domain_detector.cross_domain_matrix if self._domain_detector else {},
            modularity_score=self._domain_detector.modularity_score if self._domain_detector else 0.0,
            architecture_type=self._domain_detector.architecture_type if self._domain_detector else ArchitectureType.LAYERED_BUCKET,
            findings=self._batch_analyzer.findings if self._batch_analyzer else [],
            dependency_overview=dep_overview,
            temporal_overview=temp_overview,
            fences=self._batch_analyzer.fences if self._batch_analyzer else [],
            metadata=MRIMetadata(
                analysis_duration_seconds=time.time() - total_start,
                commit_count_analyzed=self.max_commits,
                languages_indexed=self.languages or [],
                top_n=self.top_n,
                phase_timings=dict(self.phase_timings),
            ),
            domain_topology=self._domain_detector.topology if self._domain_detector else None,
        )

        self.phase_timings["report_assembly"] = time.time() - start
        return report

    def _build_summary(self, repo_name: str) -> MRISummary:
        """Build executive summary from analysis artifacts."""
        # Count files
        total_files = 0
        for _, _, files in os.walk(self.repo_path):
            total_files += len(files)

        total_symbols = self._graph.total_nodes if self._graph else 0
        total_deps = self._graph.total_edges if self._graph else 0

        # Stability metrics
        stability_scores = []
        for sid, tl in self._symbol_timelines.items():
            if hasattr(tl, 'stability_score'):
                stability_scores.append(tl.stability_score)
            elif isinstance(tl, dict):
                stability_scores.append(tl.get('stability_score', 0.7))

        repo_stability = sum(stability_scores) / len(stability_scores) if stability_scores else 0.7
        instability_pct = (
            sum(1 for s in stability_scores if s < 0.5) / len(stability_scores) * 100
            if stability_scores else 0.0
        )

        # Revert density
        revert_density = len(self._revert_events) / max(self.max_commits / 30, 1)

        # Zombie count
        zombie_count = len(self._zombie_matches)

        # Oscillation
        osc_count = sum(
            1 for m in self._oscillation_metrics.values()
            if (hasattr(m, 'is_flapping') and m.is_flapping) or
               (isinstance(m, dict) and m.get('is_flapping', False))
        )

        # Change velocity (estimate)
        try:
            commits = list(self._git_service.repo.iter_commits(max_count=min(self.max_commits, 100)))
            if len(commits) >= 2:
                first_dt = commits[-1].committed_datetime
                last_dt = commits[0].committed_datetime
                span_weeks = max((last_dt - first_dt).days / 7, 1)
                velocity = len(commits) / span_weeks
            else:
                velocity = 0.0
        except Exception:
            velocity = 0.0

        # Overall risk — density-based health verdict (Issue 2)
        findings = self._batch_analyzer.findings if self._batch_analyzer else []
        overall_risk = compute_health_verdict(findings, total_symbols, total_files)

        # Headline — contextual language based on verdict
        headline = _build_headline(
            overall_risk, findings, total_symbols, repo_stability,
            len(self._revert_events),
        )

        return MRISummary(
            total_files=total_files,
            total_symbols=total_symbols,
            total_dependencies=total_deps,
            languages=self.languages or [],
            repo_stability_score=repo_stability,
            instability_percentage=instability_pct,
            revert_density=revert_density,
            zombie_count=zombie_count,
            oscillation_hotspot_count=osc_count,
            change_velocity=velocity,
            overall_risk_level=overall_risk,
            headline_finding=headline,
        )

    def _build_dependency_overview(self) -> DependencyOverview:
        """Build dependency overview from graph."""
        if not self._graph:
            return DependencyOverview(
                total_symbols=0, total_dependencies=0, average_in_degree=0.0,
                max_in_degree=0, hotspot_count=0, hotspots=[],
                circular_dependency_count=0, deepest_chain_depth=0,
            )

        metrics = self._graph.get_coupling_metrics()

        # Build hotspot list, disambiguating duplicate display names
        raw_hotspots = []
        if hasattr(self._graph, 'find_hotspots'):
            for h in self._graph.find_hotspots()[:10]:
                name = self._graph.get_display_name(h)
                data = self._graph.get_symbol(h)
                fp = data.get("file_path", "") if data else ""
                idx = self._graph._symbol_to_idx.get(h, 0)
                count = self._graph._graph.in_degree(idx)
                raw_hotspots.append((name, fp, count))

        # Detect duplicates and append file context
        name_counts: Dict[str, int] = {}
        for name, _, _ in raw_hotspots:
            name_counts[name] = name_counts.get(name, 0) + 1

        hotspots_list = []
        for name, fp, count in raw_hotspots:
            if name_counts.get(name, 1) > 1 and fp:
                # Disambiguate: use last two path components
                short_fp = "/".join(fp.rsplit("/", 2)[-2:]) if "/" in fp else fp
                display = f"{name} ({short_fp})"
            else:
                display = name
            hotspots_list.append({"display_name": display, "count": count})

        cycles = self._graph.find_circular_dependencies()

        # Compute deepest chain across the FULL graph, not just top-N findings
        deepest, chain = self._compute_global_longest_chain()

        return DependencyOverview(
            total_symbols=metrics.total_symbols,
            total_dependencies=metrics.total_dependencies,
            average_in_degree=metrics.average_in_degree,
            max_in_degree=metrics.max_in_degree,
            hotspot_count=len(metrics.hotspots),
            hotspots=hotspots_list,
            circular_dependency_count=len(cycles),
            deepest_chain_depth=deepest,
            deepest_chain=chain,
        )

    def _compute_global_longest_chain(self) -> Tuple[int, List[str]]:
        """Compute the longest dependency chain across the full graph.

        Uses rustworkx ``dag_longest_path`` when the graph is a DAG.
        Falls back to BFS from the top-5 highest in-degree nodes otherwise.
        """
        if not self._graph or self._graph.total_edges == 0:
            return 0, []

        try:
            import rustworkx as rx
            raw = self._graph._graph
            idx_to_sym = self._graph._idx_to_symbol

            # Try DAG longest path (raises if cycles exist)
            try:
                path_indices = rx.dag_longest_path(raw)
                depth = len(path_indices) - 1
                chain = [
                    self._graph.get_display_name(idx_to_sym[i])
                    for i in path_indices if i in idx_to_sym
                ]
                return max(depth, 0), chain[:15]
            except Exception:
                pass  # Graph has cycles — fall back to BFS

            # BFS fallback: sample from top-5 highest in-degree nodes
            in_degrees = sorted(
                [(idx, raw.in_degree(idx)) for idx in raw.node_indices()],
                key=lambda x: -x[1],
            )
            best_depth = 0
            best_chain: List[str] = []
            for start_idx, _ in in_degrees[:5]:
                visited: set = set()
                queue = [(start_idx, 0, [start_idx])]
                local_best = 0
                local_chain: List[int] = []
                while queue:
                    node, d, path = queue.pop(0)
                    if node in visited:
                        continue
                    visited.add(node)
                    if d > local_best:
                        local_best = d
                        local_chain = path
                    if d < 20:
                        for succ in raw.successor_indices(node):
                            if succ not in visited:
                                queue.append((succ, d + 1, path + [succ]))
                if local_best > best_depth:
                    best_depth = local_best
                    best_chain = [
                        self._graph.get_display_name(idx_to_sym[i])
                        for i in local_chain if i in idx_to_sym
                    ]

            return best_depth, best_chain[:15]

        except ImportError:
            return 0, []

    def _build_temporal_overview(self) -> TemporalOverview:
        """Build temporal overview from analysis artifacts."""
        stability_scores = []
        for sid, tl in self._symbol_timelines.items():
            if hasattr(tl, 'stability_score'):
                stability_scores.append(tl.stability_score)
            elif isinstance(tl, dict):
                stability_scores.append(tl.get('stability_score', 0.7))

        repo_stability = sum(stability_scores) / len(stability_scores) if stability_scores else 0.7
        instability_pct = (
            sum(1 for s in stability_scores if s < 0.5) / len(stability_scores) * 100
            if stability_scores else 0.0
        )

        # Author analysis
        commits = []
        author_counter = None
        try:
            from collections import Counter
            commits = list(self._git_service.repo.iter_commits(max_count=self.max_commits))
            authors = [c.author.name for c in commits]
            unique_authors = len(set(authors))
            author_counter = Counter(authors)
            # Gini coefficient for author concentration
            counts = sorted(author_counter.values())
            n = len(counts)
            if n > 0:
                total = sum(counts)
                gini = sum(
                    (2 * (i + 1) - n - 1) * count
                    for i, count in enumerate(counts)
                ) / (n * total) if total > 0 else 0.0
            else:
                gini = 0.0
        except Exception:
            unique_authors = 0
            gini = 0.0

        # Change velocity
        try:
            if len(commits) >= 2:
                first_dt = commits[-1].committed_datetime
                last_dt = commits[0].committed_datetime
                span_weeks = max((last_dt - first_dt).days / 7, 1)
                velocity = len(commits) / span_weeks
            else:
                velocity = 0.0
        except Exception:
            velocity = 0.0

        # Bus factor computation (Avelino et al. 2016: min authors covering >50%)
        bus_factor = 0
        bus_factor_window = len(commits)
        top_author_name = ""
        top_author_pct = 0.0
        top_3_author_pct = 0.0
        if author_counter and len(commits) > 0:
            sorted_authors = author_counter.most_common()
            total_commits = sum(author_counter.values())
            top_author_name = sorted_authors[0][0]
            top_author_pct = sorted_authors[0][1] / total_commits * 100
            top_3_count = sum(c for _, c in sorted_authors[:3])
            top_3_author_pct = top_3_count / total_commits * 100
            # Walk through sorted authors until cumulative > 50%
            cumulative = 0
            for i, (_, count) in enumerate(sorted_authors):
                cumulative += count
                if cumulative / total_commits > 0.5:
                    bus_factor = i + 1
                    break
            if bus_factor == 0:
                bus_factor = len(sorted_authors)

        return TemporalOverview(
            repo_stability_score=repo_stability,
            instability_percentage=instability_pct,
            revert_density=len(self._revert_events) / max(self.max_commits / 30, 1),
            oscillation_hotspot_count=sum(
                1 for m in self._oscillation_metrics.values()
                if (hasattr(m, 'is_flapping') and m.is_flapping) or
                   (isinstance(m, dict) and m.get('is_flapping', False))
            ),
            zombie_count=len(self._zombie_matches),
            change_velocity=velocity,
            author_count=unique_authors,
            author_concentration=gini,
            bus_factor=bus_factor,
            bus_factor_window=bus_factor_window,
            top_author_name=top_author_name,
            top_author_percentage=top_author_pct,
            top_3_author_percentage=top_3_author_pct,
        )


def compute_health_verdict(
    findings: List[Any],
    total_symbols: int,
    total_files: int,
) -> str:
    """
    Compute overall health using density metrics that scale with repo size.

    Uses two tiers:
    - Small repos (<1K files): absolute counts (small N means density is noisy)
    - Large repos (>=1K files): percentage of affected symbols
    """
    high_or_critical = [f for f in findings if f.risk_score >= 0.6]
    medium = [f for f in findings if 0.3 <= f.risk_score < 0.6]

    # HIGH/CRITICAL findings are always absolute
    if len(high_or_critical) >= 2:
        return "HIGH"
    elif len(high_or_critical) == 1:
        return "MEDIUM-HIGH"

    # For MEDIUM and below, scale with repo size
    if total_files < 1000:
        # Small repo: use absolute counts
        if len(medium) >= 3:
            return "MEDIUM"
        elif len(medium) >= 1:
            return "LOW-MEDIUM"
        else:
            return "LOW"
    else:
        # Large repo: use density
        medium_affected_symbols = sum(
            f.blast_radius.transitive_dependents for f in medium
            if hasattr(f, 'blast_radius')
        )
        affected_pct = medium_affected_symbols / max(total_symbols, 1)
        if affected_pct > 0.01:
            return "MEDIUM"
        elif affected_pct > 0.001 or len(medium) >= 1:
            return "LOW-MEDIUM"
        else:
            return "LOW"


def _build_headline(
    verdict: str,
    findings: List[Any],
    total_symbols: int,
    repo_stability: float,
    revert_count: int,
) -> str:
    """Build contextual headline based on health verdict."""
    if verdict == "LOW":
        return (
            f"This codebase is in good structural health. No high-risk findings detected "
            f"across {total_symbols:,} tracked symbols. Repository stability is "
            f"{repo_stability:.2f}. The items below are informational observations, "
            f"not urgent issues."
        )
    elif verdict == "LOW-MEDIUM":
        return (
            f"This codebase is generally healthy with a few areas worth monitoring. "
            f"Analysis identified {len(findings)} observation(s) across {total_symbols:,} "
            f"tracked symbols. No critical risks detected. Repository stability is "
            f"{repo_stability:.2f}."
        )
    elif verdict == "MEDIUM":
        return (
            f"Several moderate-risk patterns detected across {total_symbols:,} tracked symbols. "
            f"Repository stability is {repo_stability:.2f} with "
            f"{revert_count} revert events. Review the findings below and prioritize "
            f"items with the highest blast radius."
        )
    else:
        return (
            f"Analysis identified {len(findings)} risk findings across "
            f"{total_symbols:,} tracked symbols. "
            f"Repository stability is {repo_stability:.2f} with "
            f"{revert_count} revert events detected."
        )


def _print_benchmark(timings: Dict[str, float], commit_count: int = 0) -> None:
    """Print benchmark TSV to stdout with sub-phase breakdown and rate flags."""
    total = timings.get("total", sum(
        v for k, v in timings.items() if "." not in k and k != "total"
    ))
    print("phase\tduration_seconds\tpercentage\tnote")

    # Separate top-level phases and sub-phases
    top_phases = [(k, v) for k, v in timings.items() if "." not in k and k != "total"]
    sub_phases = [(k, v) for k, v in timings.items() if "." in k]

    for phase, duration in top_phases:
        pct = (duration / total * 100) if total > 0 else 0.0
        note = ""
        # Per-commit rate for temporal_analysis
        if phase == "temporal_analysis" and commit_count > 0:
            rate = duration / commit_count
            if rate > 1.5:
                note = f"FAIL: {rate:.2f}s/commit — exceeds 1.5s/commit CI gate"
            elif rate > 1.0:
                note = f"WARN: {rate:.2f}s/commit — exceeds 1.0s/commit target"
            else:
                note = f"OK: {rate:.2f}s/commit"
        print(f"{phase}\t{duration:.3f}\t{pct:.1f}%\t{note}")

        # Print sub-phases indented under their parent
        for sub_phase, sub_dur in sub_phases:
            if sub_phase.startswith(phase + "."):
                sub_pct = (sub_dur / total * 100) if total > 0 else 0.0
                sub_name = "  " + sub_phase
                print(f"{sub_name}\t{sub_dur:.3f}\t{sub_pct:.1f}%\t")

    print(f"total\t{total:.3f}\t100.0%\t")


def main() -> int:
    """Main entry point."""
    args = _parse_args()

    repo_path = os.path.abspath(args.repo_path)
    if not os.path.isdir(repo_path):
        print(f"Error: not a directory: {repo_path}", file=sys.stderr)
        return 2

    git_dir = os.path.join(repo_path, ".git")
    if not os.path.exists(git_dir):
        print(f"Error: not a git repository: {repo_path}", file=sys.stderr)
        return 2

    languages = args.languages.split(",") if args.languages else None

    # ── Bootstrap: ensure all runtime dependencies are installed ──
    if not _ensure_dependencies(languages):
        return 1

    orchestrator = MRIOrchestrator(
        repo_path=repo_path,
        max_commits=args.commits,
        languages=languages,
        top_n=args.top_n,
        verbose=args.verbose,
        use_llm=not args.no_llm,
    )

    try:
        report = orchestrator.run()
    except Exception as e:
        print(f"Error: MRI analysis failed: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc(file=sys.stderr)
        return 1

    # Benchmark mode: print timings and exit
    if args.benchmark:
        _print_benchmark(orchestrator.phase_timings, commit_count=args.commits)
        return 0

    # Generate report(s)
    output_base = args.output
    # Strip known extensions from output base
    for ext in (".html", ".md", ".json"):
        if output_base.endswith(ext):
            output_base = output_base[:-len(ext)]
            break

    formats = []
    if args.format == "all":
        formats = ["markdown", "html"]
    else:
        formats = [args.format]

    for fmt in formats:
        if fmt == "markdown":
            engine = MarkdownReportEngine(report)
            content = engine.render()
            out_path = f"{output_base}.md"
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            _log(f"Markdown report: {out_path}")

        elif fmt == "html":
            engine = HTMLReportEngine(report)
            content = engine.render()
            out_path = f"{output_base}.html"
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            _log(f"HTML report: {out_path}")

        elif fmt == "json":
            content = json.dumps(report.to_dict(), indent=2, default=str)
            out_path = f"{output_base}.json"
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(content)
            _log(f"JSON report: {out_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
