"""CLI entry-point for the Portcullis Code Analysis Engine.

Usage
-----
    python -m portcullis_engine               # auto-detect current repo, main branch
    python -m portcullis_engine --repo owner/repo --branch develop
    python -m portcullis_engine --local /path/to/repo --branch feature/xyz
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from portcullis_engine.orchestrator import EngineOrchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("portcullis_engine")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portcullis-engine",
        description="Portcullis Code Analysis Engine – builds a knowledge graph "
        "from a Python codebase, runs structural analysis, and writes "
        "a Markdown report.",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--repo",
        type=str,
        default=None,
        help="GitHub repository in owner/name format (will be cloned).",
    )
    source.add_argument(
        "--local",
        type=str,
        default=None,
        help="Path to a local Git repository to analyse.",
    )
    parser.add_argument(
        "--branch",
        type=str,
        default=None,
        help="Branch to check out before analysis (default: main, then master).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Output path for the Markdown report (default: ./portcullis_report.md).",
    )
    parser.add_argument(
        "--memgraph-port",
        type=int,
        default=7687,
        help="Host port to bind Memgraph Bolt on (default: 7687).",
    )
    parser.add_argument(
        "--keep-container",
        action="store_true",
        default=False,
        help="Do NOT destroy the Memgraph container after the run (debugging).",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", default=False, help="Enable debug logging."
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # Resolve repo path -------------------------------------------------------
    repo_path: Path | None = None
    github_repo: str | None = None

    if args.repo:
        github_repo = args.repo
    elif args.local:
        repo_path = Path(args.local).resolve()
        if not repo_path.is_dir():
            logger.error("Local path does not exist: %s", repo_path)
            return 1
    else:
        # Auto-detect: walk up from cwd until we find .git
        candidate = Path.cwd()
        while candidate != candidate.parent:
            if (candidate / ".git").exists():
                repo_path = candidate
                break
            candidate = candidate.parent
        if repo_path is None:
            logger.error(
                "Could not detect a Git repository in any parent of %s. "
                "Pass --repo or --local explicitly.",
                Path.cwd(),
            )
            return 1
        logger.info("Auto-detected repository at %s", repo_path)

    branch = args.branch  # None means "try main, fallback master"
    output_path = Path(args.output) if args.output else Path.cwd() / "portcullis_report.md"

    # Run the engine -----------------------------------------------------------
    t0 = time.perf_counter()
    orchestrator = EngineOrchestrator(
        repo_path=repo_path,
        github_repo=github_repo,
        branch=branch,
        memgraph_port=args.memgraph_port,
        output_path=output_path,
        keep_container=args.keep_container,
    )

    try:
        report_path = orchestrator.run()
    except KeyboardInterrupt:
        logger.warning("Interrupted – cleaning up …")
        orchestrator.cleanup()
        return 130
    except Exception:
        logger.exception("Engine failed")
        orchestrator.cleanup()
        return 1

    elapsed = time.perf_counter() - t0
    print(f"\nAnalysis complete in {elapsed:.1f}s.")
    print(f"Report written to: {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
