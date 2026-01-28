#!/usr/bin/env python3
"""
Index the HEAD commit of the current repository.

Used by `portcullis setup` to pre-warm the SCIP index so that
semantic tools (analyze_symbol_impact, get_dependents) work
immediately when Codex CLI starts — without waiting for a full
multi-commit analysis to complete.

Exit codes:
  0 — HEAD indexed and persisted successfully
  1 — Fatal error (no git repo, no indexer, etc.)
  2 — Indexing completed but persistence failed (non-fatal)
"""
import asyncio
import os
import sys
import time
import json
from datetime import datetime, timezone

# --- Path setup (same as run_server.py) ---
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
src_path = os.path.join(SCRIPT_DIR, 'src')
sys.path.insert(0, src_path)

# Load .env if available
try:
    from dotenv import load_dotenv
    env_path = os.path.join(SCRIPT_DIR, '.env')
    if os.path.exists(env_path):
        load_dotenv(env_path)
except ImportError:
    pass


async def index_head() -> int:
    """Index the HEAD commit and persist to disk. Returns exit code."""
    repo_path = os.environ.get('HISTOREPO_AUTO_REPO', '').strip() or os.getcwd()

    print(f"[index-head] Repository: {repo_path}", file=sys.stderr)

    # --- Validate git repo ---
    git_dir = os.path.join(repo_path, '.git')
    if not os.path.isdir(git_dir):
        print(f"[index-head] ERROR: No .git directory at {repo_path}", file=sys.stderr)
        return 1

    # --- Initialize services ---
    try:
        from services.git_service import GitService
        from services.scip_service import SCIPService
        from storage.scip_store import SCIPStore

        git_service = GitService(repo_path)
        store = SCIPStore()
        scip_service = SCIPService(git_service, store)
    except Exception as e:
        print(f"[index-head] ERROR: Failed to initialize services: {e}", file=sys.stderr)
        return 1

    # --- Check if HEAD is already indexed ---
    head_commit = git_service.repo.head.commit.hexsha
    repo_id = scip_service.repo_id
    print(f"[index-head] HEAD commit: {head_commit[:8]}", file=sys.stderr)
    print(f"[index-head] Repo ID: {repo_id}", file=sys.stderr)
    print(f"[index-head] Store path: {store.base_path}", file=sys.stderr)

    # Detect available languages first so we can check per-language indexes
    available_langs = scip_service.get_available_languages()
    if not available_langs:
        print("[index-head] ERROR: No SCIP indexers available", file=sys.stderr)
        return 1

    # Detect which languages the project actually uses
    detected_langs = scip_service.detect_project_languages()
    project_langs = [lang for lang in detected_langs.keys() if lang in available_langs]
    if not project_langs:
        project_langs = available_langs
    print(f"[index-head] Project languages: {project_langs}", file=sys.stderr)

    # Check which languages are already indexed for this commit
    indexed_langs = await store.get_languages_for_commit(repo_id, head_commit)
    missing_langs = [lang for lang in project_langs if lang not in indexed_langs]

    if not missing_langs:
        # All languages already indexed - load merged index for summary
        merged = await store.get_merged_index(repo_id, head_commit)
        if merged and merged.get("documents"):
            doc_count = len(merged["documents"])
            sym_count = sum(len(d.get("symbols", [])) for d in merged["documents"])
            langs_str = ", ".join(indexed_langs)
            print(f"[index-head] HEAD already indexed for all languages [{langs_str}] "
                  f"({doc_count} docs, {sym_count} symbols). Skipping.", file=sys.stderr)
            print(json.dumps({
                "status": "already_indexed",
                "commit": head_commit[:8],
                "documents": doc_count,
                "symbols": sym_count,
                "languages": indexed_langs,
            }))
            return 0

    # Also check legacy single-file index for backward compat
    if not indexed_langs:
        existing = await store.get_index(repo_id, head_commit)
        if existing and existing.get("documents"):
            doc_count = len(existing["documents"])
            sym_count = sum(len(d.get("symbols", [])) for d in existing["documents"])
            print(f"[index-head] HEAD has legacy index ({doc_count} docs, {sym_count} symbols). "
                  f"Re-indexing per-language for {project_langs}.", file=sys.stderr)

    print(f"[index-head] Available indexers: {available_langs}", file=sys.stderr)
    langs_to_index = missing_langs if missing_langs else project_langs
    print(f"[index-head] Indexing HEAD commit for languages: {langs_to_index}...", file=sys.stderr)

    start_time = time.time()
    try:
        results = await scip_service.index_current_commit(languages=langs_to_index)
    except Exception as e:
        print(f"[index-head] ERROR: Indexing failed: {e}", file=sys.stderr)
        return 1

    duration_s = time.time() - start_time

    # --- Report results ---
    total_docs = 0
    total_syms = 0
    persisted = False

    languages_indexed = []
    for lang, data in results.items():
        if isinstance(data, dict) and data.get("documents"):
            doc_count = len(data["documents"])
            sym_count = sum(len(d.get("symbols", [])) for d in data["documents"])
            total_docs += doc_count
            total_syms += sym_count
            print(f"[index-head]   {lang}: {doc_count} docs, {sym_count} symbols", file=sys.stderr)

            # Persist to store with language-specific path so MCP server can find it
            try:
                from storage.scip_store import SCIPIndexMetadata
                metadata = SCIPIndexMetadata(
                    commit_hash=head_commit,
                    indexed_at=datetime.now(timezone.utc),
                    language=lang,
                    file_count=doc_count,
                    symbol_count=sym_count,
                    reference_count=0,
                    index_size_bytes=0,
                    indexer_version="index_head",
                )
                saved = await store.save_index(repo_id, head_commit, data, metadata, language=lang)
                if saved:
                    persisted = True
                    languages_indexed.append(lang)
                    print(f"[index-head]   Persisted {lang} index to store", file=sys.stderr)
                else:
                    print(f"[index-head]   WARNING: Failed to persist {lang} index", file=sys.stderr)
            except Exception as e:
                print(f"[index-head]   WARNING: Persistence error: {e}", file=sys.stderr)

    print(f"[index-head] Done in {duration_s:.1f}s: {total_docs} docs, {total_syms} symbols "
          f"across {len(languages_indexed)} languages: {languages_indexed}", file=sys.stderr)

    # Emit JSON summary on stdout for the TypeScript caller to parse
    print(json.dumps({
        "status": "indexed",
        "commit": head_commit[:8],
        "documents": total_docs,
        "symbols": total_syms,
        "duration_s": round(duration_s, 1),
        "persisted": persisted,
        "languages": languages_indexed,
    }))

    if not persisted and total_docs > 0:
        return 2  # Indexed but not persisted
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(index_head())
    sys.exit(exit_code)
