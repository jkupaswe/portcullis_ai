"""
Tests for multi-language SCIP index storage, merging, and retrieval.

Covers:
- Per-language index save/load (language-specific file paths)
- Merged index loading across multiple languages
- Language discovery for a commit
- Backward compatibility with legacy single-file indexes
- Deduplication in get_available_commits
- get_index fallthrough to get_merged_index
- save_enriched_index with language parameter
- Edge cases (empty indexes, single language, missing files)
"""
import sys
import os
import json
import gzip
import pytest
import tempfile
import shutil
from pathlib import Path
from datetime import datetime, timezone

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from storage.scip_store import SCIPStore, SCIPIndexMetadata


# ============== Fixtures ==============

@pytest.fixture
def temp_dir():
    """Create a temporary directory for store tests."""
    tmpdir = tempfile.mkdtemp()
    yield Path(tmpdir)
    shutil.rmtree(tmpdir, ignore_errors=True)


@pytest.fixture
def store(temp_dir):
    """Create a SCIPStore with temp base path."""
    return SCIPStore(base_path=str(temp_dir / "scip_indices"))


def _make_metadata(commit_hash: str, language: str, file_count: int = 1, symbol_count: int = 1) -> SCIPIndexMetadata:
    """Helper to create SCIPIndexMetadata."""
    return SCIPIndexMetadata(
        commit_hash=commit_hash,
        indexed_at=datetime.now(timezone.utc),
        language=language,
        file_count=file_count,
        symbol_count=symbol_count,
        reference_count=0,
        index_size_bytes=0,
        indexer_version="test",
    )


def _make_index(language: str, files: list[dict] = None) -> dict:
    """Helper to create a minimal SCIP index dict."""
    if files is None:
        if language == "python":
            files = [
                {
                    "relative_path": "main.py",
                    "symbols": [
                        {"symbol": "scip-python python main.py/main().", "display_name": "main"},
                        {"symbol": "scip-python python main.py/process_data().", "display_name": "process_data"},
                    ],
                    "occurrences": [
                        [0, 0, 4, 0],
                        [5, 0, 12, 0],
                    ],
                },
                {
                    "relative_path": "utils.py",
                    "symbols": [
                        {"symbol": "scip-python python utils.py/helper().", "display_name": "helper"},
                    ],
                    "occurrences": [
                        [0, 0, 6, 0],
                    ],
                },
            ]
        elif language == "typescript":
            files = [
                {
                    "relative_path": "src/index.ts",
                    "symbols": [
                        {"symbol": "scip-typescript npm . src/index.ts/App#.", "display_name": "App"},
                        {"symbol": "scip-typescript npm . src/index.ts/render().", "display_name": "render"},
                    ],
                    "occurrences": [
                        [0, 0, 3, 0],
                        [10, 0, 6, 0],
                    ],
                },
            ]
        elif language == "javascript":
            files = [
                {
                    "relative_path": "lib/utils.js",
                    "symbols": [
                        {"symbol": "scip-typescript npm . lib/utils.js/formatDate().", "display_name": "formatDate"},
                    ],
                    "occurrences": [
                        [0, 0, 10, 0],
                    ],
                },
            ]
        else:
            files = [
                {
                    "relative_path": f"file.{language}",
                    "symbols": [{"symbol": f"scip-{language} symbol", "display_name": "sym"}],
                    "occurrences": [],
                },
            ]

    return {
        "metadata": {"tool_info": {"name": f"scip-{language}"}},
        "documents": files,
        "external_symbols": [],
    }


# ============== Per-Language Save/Load Tests ==============

class TestPerLanguageSaveLoad:
    """Test saving and loading indexes with language-specific paths."""

    @pytest.mark.asyncio
    async def test_save_with_language_creates_language_specific_file(self, store):
        """Saving with language= should create {hash}.{lang}.scip.gz."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"
        lang = "python"

        index = _make_index(lang)
        meta = _make_metadata(commit, lang, file_count=2, symbol_count=3)

        success = await store.save_index(repo_id, commit, index, meta, language=lang)
        assert success

        expected_path = store._get_index_path(repo_id, commit, language=lang)
        assert expected_path.exists()
        assert f".{lang}.scip.gz" in expected_path.name

    @pytest.mark.asyncio
    async def test_save_without_language_uses_metadata_language(self, store):
        """When language= is not passed, it should derive from metadata.language."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        index = _make_index("python")
        meta = _make_metadata(commit, "python")

        success = await store.save_index(repo_id, commit, index, meta)
        assert success

        # Should use metadata.language as fallback
        expected_path = store._get_index_path(repo_id, commit, language="python")
        assert expected_path.exists()

    @pytest.mark.asyncio
    async def test_load_with_language_returns_correct_index(self, store):
        """Loading with language= should return only that language's index."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        py_index = _make_index("python")
        ts_index = _make_index("typescript")

        await store.save_index(repo_id, commit, py_index, _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, ts_index, _make_metadata(commit, "typescript"), language="typescript")

        loaded_py = await store.get_index(repo_id, commit, language="python")
        assert loaded_py is not None
        assert len(loaded_py["documents"]) == 2  # main.py and utils.py
        assert loaded_py["documents"][0]["relative_path"] == "main.py"

        loaded_ts = await store.get_index(repo_id, commit, language="typescript")
        assert loaded_ts is not None
        assert len(loaded_ts["documents"]) == 1
        assert loaded_ts["documents"][0]["relative_path"] == "src/index.ts"

    @pytest.mark.asyncio
    async def test_multiple_languages_do_not_overwrite_each_other(self, store):
        """Saving Python and TypeScript for the same commit creates separate files."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        commits_dir = store._get_repo_path(repo_id) / "commits"
        files = sorted(f.name for f in commits_dir.glob("*.scip.gz"))

        assert f"{commit[:8]}.python.scip.gz" in files
        assert f"{commit[:8]}.typescript.scip.gz" in files
        assert len(files) == 2


# ============== Merged Index Tests ==============

class TestGetMergedIndex:
    """Test merging multiple language indexes into a single unified index."""

    @pytest.mark.asyncio
    async def test_merge_two_languages(self, store):
        """Merging Python + TypeScript should combine all documents."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None

        docs = merged["documents"]
        # Python has 2 docs (main.py, utils.py), TypeScript has 1 (src/index.ts)
        assert len(docs) == 3

        paths = [d["relative_path"] for d in docs]
        assert "main.py" in paths
        assert "utils.py" in paths
        assert "src/index.ts" in paths

    @pytest.mark.asyncio
    async def test_merge_includes_languages_list(self, store):
        """Merged index should contain _languages metadata."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert "_languages" in merged
        assert sorted(merged["_languages"]) == ["python", "typescript"]

    @pytest.mark.asyncio
    async def test_merge_combines_resolved_names(self, store):
        """Resolved names from all languages should be merged."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        py_index = _make_index("python")
        py_index["_resolved_names"] = {
            "scip-python python main.py/main().": {"display_name": "main", "kind": "function"},
        }

        ts_index = _make_index("typescript")
        ts_index["_resolved_names"] = {
            "scip-typescript npm . src/index.ts/App#.": {"display_name": "App", "kind": "class"},
        }

        await store.save_index(repo_id, commit, py_index, _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, ts_index, _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert "_resolved_names" in merged
        assert len(merged["_resolved_names"]) == 2
        assert "scip-python python main.py/main()." in merged["_resolved_names"]
        assert "scip-typescript npm . src/index.ts/App#." in merged["_resolved_names"]

    @pytest.mark.asyncio
    async def test_merge_single_language_returns_that_language(self, store):
        """Merging with only one language file should return its documents."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        assert len(merged["documents"]) == 2
        assert merged["_languages"] == ["python"]

    @pytest.mark.asyncio
    async def test_merge_three_languages(self, store):
        """Merging Python + TypeScript + JavaScript should combine all docs."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        for lang in ["python", "typescript", "javascript"]:
            await store.save_index(
                repo_id, commit,
                _make_index(lang), _make_metadata(commit, lang),
                language=lang
            )

        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        # python: 2, typescript: 1, javascript: 1
        assert len(merged["documents"]) == 4
        assert sorted(merged["_languages"]) == ["javascript", "python", "typescript"]

    @pytest.mark.asyncio
    async def test_merge_nonexistent_commit_returns_none(self, store):
        """Merging a commit with no indexes at all should return None."""
        merged = await store.get_merged_index("nonexistent_repo", "deadbeef")
        assert merged is None

    @pytest.mark.asyncio
    async def test_merge_skips_empty_language_files(self, store):
        """Language files with no documents should be skipped."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save Python with docs
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        # Save TypeScript with empty docs
        empty_ts = {"metadata": {}, "documents": [], "external_symbols": []}
        await store.save_index(repo_id, commit, empty_ts, _make_metadata(commit, "typescript", file_count=0, symbol_count=0), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        assert len(merged["documents"]) == 2  # Only Python docs
        assert merged["_languages"] == ["python"]


# ============== Backward Compatibility Tests ==============

class TestBackwardCompatibility:
    """Test that legacy single-file indexes still work."""

    @pytest.mark.asyncio
    async def test_legacy_file_loaded_by_get_merged_index(self, store):
        """get_merged_index should fall back to legacy {hash}.scip.gz."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Write a legacy file directly (no language suffix)
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        legacy_data = _make_index("python")
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(legacy_data, f)

        # Verify legacy file exists
        assert legacy_path.name == f"{commit[:8]}.scip.gz"
        assert legacy_path.exists()

        # get_merged_index should find it via fallback
        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        assert len(merged["documents"]) == 2

    @pytest.mark.asyncio
    async def test_get_index_without_language_falls_through_to_merged(self, store):
        """get_index(repo, hash) with no language should try merged index."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save per-language files (no legacy file)
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        # Verify no legacy file exists
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        assert not legacy_path.exists()

        # get_index without language should fall through to merged
        result = await store.get_index(repo_id, commit)
        assert result is not None
        assert len(result["documents"]) == 3  # 2 python + 1 typescript

    @pytest.mark.asyncio
    async def test_get_index_prefers_legacy_when_it_exists(self, store):
        """If a legacy file exists, get_index without language returns it directly."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Write a legacy file directly
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        legacy_data = _make_index("python")
        legacy_data["_legacy_marker"] = True
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(legacy_data, f)

        result = await store.get_index(repo_id, commit)
        assert result is not None
        assert result.get("_legacy_marker") is True

    @pytest.mark.asyncio
    async def test_get_index_no_files_at_all_returns_none(self, store):
        """get_index with no files should return None."""
        result = await store.get_index("nonexistent", "deadbeef")
        assert result is None


# ============== Language Discovery Tests ==============

class TestGetLanguagesForCommit:
    """Test discovering which languages have been indexed for a commit."""

    @pytest.mark.asyncio
    async def test_returns_indexed_languages(self, store):
        """Should return languages that have per-language index files."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        langs = await store.get_languages_for_commit(repo_id, commit)
        assert sorted(langs) == ["python", "typescript"]

    @pytest.mark.asyncio
    async def test_empty_when_no_indexes(self, store):
        """Should return empty list when no indexes exist."""
        langs = await store.get_languages_for_commit("nonexistent", "deadbeef")
        assert langs == []

    @pytest.mark.asyncio
    async def test_ignores_legacy_file(self, store):
        """Should not include 'languages' from legacy {hash}.scip.gz files."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Write a legacy file directly
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(_make_index("python"), f)

        langs = await store.get_languages_for_commit(repo_id, commit)
        assert langs == []  # Legacy file should not be detected as a language

    @pytest.mark.asyncio
    async def test_different_commits_tracked_separately(self, store):
        """Languages for different commits should be independent."""
        repo_id = "repo1"
        commit_a = "aaaa111122223333"
        commit_b = "bbbb444455556666"

        await store.save_index(repo_id, commit_a, _make_index("python"), _make_metadata(commit_a, "python"), language="python")
        await store.save_index(repo_id, commit_b, _make_index("typescript"), _make_metadata(commit_b, "typescript"), language="typescript")

        langs_a = await store.get_languages_for_commit(repo_id, commit_a)
        langs_b = await store.get_languages_for_commit(repo_id, commit_b)

        assert langs_a == ["python"]
        assert langs_b == ["typescript"]


# ============== Available Commits Deduplication Tests ==============

class TestGetAvailableCommitsDedup:
    """Test that get_available_commits deduplicates across languages."""

    @pytest.mark.asyncio
    async def test_deduplicates_multi_language_commits(self, store):
        """A commit with Python + TypeScript should appear once."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        commits = await store.get_available_commits(repo_id)
        assert len(commits) == 1
        assert commit[:8] in commits

    @pytest.mark.asyncio
    async def test_multiple_commits_multiple_languages(self, store):
        """Two commits each with two languages should return two unique entries."""
        repo_id = "repo1"
        commit_a = "aaaa111122223333"
        commit_b = "bbbb444455556666"

        for c in [commit_a, commit_b]:
            for lang in ["python", "typescript"]:
                await store.save_index(repo_id, c, _make_index(lang), _make_metadata(c, lang), language=lang)

        commits = await store.get_available_commits(repo_id)
        assert len(commits) == 2

    @pytest.mark.asyncio
    async def test_includes_legacy_commits(self, store):
        """Legacy single-file indexes should also appear in available commits."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Write a legacy file
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(_make_index("python"), f)

        commits = await store.get_available_commits(repo_id)
        assert len(commits) == 1
        assert commit[:8] in commits


# ============== Index Path Tests ==============

class TestIndexPaths:
    """Test that _get_index_path produces correct paths."""

    def test_path_without_language(self, store):
        """Legacy path should be {hash}.scip.gz."""
        path = store._get_index_path("repo1", "aabbccdd11223344")
        assert path.name == "aabbccdd.scip.gz"

    def test_path_with_language(self, store):
        """Language-specific path should be {hash}.{lang}.scip.gz."""
        path = store._get_index_path("repo1", "aabbccdd11223344", language="python")
        assert path.name == "aabbccdd.python.scip.gz"

    def test_path_with_typescript(self, store):
        path = store._get_index_path("repo1", "aabbccdd11223344", language="typescript")
        assert path.name == "aabbccdd.typescript.scip.gz"

    def test_path_language_none_gives_legacy(self, store):
        path = store._get_index_path("repo1", "aabbccdd11223344", language=None)
        assert path.name == "aabbccdd.scip.gz"


# ============== Enriched Index Tests ==============

class TestSaveEnrichedIndexWithLanguage:
    """Test save_enriched_index with language parameter."""

    @pytest.mark.asyncio
    async def test_enriched_index_saved_with_language(self, store):
        """save_enriched_index should use language-specific path."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        index = _make_index("python")
        resolved = {
            "scip-python python main.py/main().": {"display_name": "main", "kind": "function"},
        }
        meta = _make_metadata(commit, "python")

        success = await store.save_enriched_index(repo_id, commit, index, resolved, meta, language="python")
        assert success

        # Verify it was saved with language suffix
        expected_path = store._get_index_path(repo_id, commit, language="python")
        assert expected_path.exists()

        # Verify resolved names are embedded
        loaded = await store.get_index(repo_id, commit, language="python")
        assert loaded is not None
        assert "_resolved_names" in loaded
        assert "scip-python python main.py/main()." in loaded["_resolved_names"]

    @pytest.mark.asyncio
    async def test_enriched_index_included_in_merge(self, store):
        """Enriched indexes should be properly merged."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        py_index = _make_index("python")
        py_resolved = {"py_sym": {"display_name": "py_func"}}
        await store.save_enriched_index(repo_id, commit, py_index, py_resolved, _make_metadata(commit, "python"), language="python")

        ts_index = _make_index("typescript")
        ts_resolved = {"ts_sym": {"display_name": "ts_func"}}
        await store.save_enriched_index(repo_id, commit, ts_index, ts_resolved, _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        assert len(merged["_resolved_names"]) == 2
        assert "py_sym" in merged["_resolved_names"]
        assert "ts_sym" in merged["_resolved_names"]


# ============== _load_index_file Tests ==============

class TestLoadIndexFile:
    """Test the internal _load_index_file helper."""

    @pytest.mark.asyncio
    async def test_loads_legacy_file(self, store):
        """Should load a legacy {hash}.scip.gz file."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        data = _make_index("python")
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(data, f)

        result = await store._load_index_file(repo_id, commit)
        assert result is not None
        assert len(result["documents"]) == 2

    @pytest.mark.asyncio
    async def test_returns_none_when_no_legacy_file(self, store):
        """Should return None if no legacy file exists."""
        result = await store._load_index_file("nonexistent", "deadbeef")
        assert result is None

    @pytest.mark.asyncio
    async def test_does_not_load_language_specific_files(self, store):
        """Should only load the legacy file, not per-language files."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save only per-language file (no legacy)
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        # _load_index_file should NOT find it
        result = await store._load_index_file(repo_id, commit)
        assert result is None


# ============== End-to-End Multi-Language Scenario ==============

class TestMultiLanguageEndToEnd:
    """End-to-end test simulating the full setup + MCP tool flow."""

    @pytest.mark.asyncio
    async def test_setup_indexes_all_languages_then_mcp_merges(self, store):
        """
        Simulates portcullis setup indexing Python + TypeScript,
        then MCP server loading a merged index for symbol resolution.
        """
        repo_id = "repo_optimize_ai"
        commit = "d3476c9011223344"

        # Step 1: Setup indexes both languages (like index_head.py does)
        py_index = _make_index("python")
        py_index["_resolved_names"] = {
            "scip-python python main.py/minify_code().": {
                "display_name": "minify_code",
                "kind": "function",
                "file": "main.py",
                "line": 42,
            }
        }
        ts_index = _make_index("typescript")
        ts_index["_resolved_names"] = {
            "scip-typescript npm . src/index.ts/App#.": {
                "display_name": "App",
                "kind": "class",
                "file": "src/index.ts",
                "line": 1,
            }
        }

        await store.save_index(repo_id, commit, py_index, _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, ts_index, _make_metadata(commit, "typescript"), language="typescript")

        # Step 2: Verify languages indexed
        langs = await store.get_languages_for_commit(repo_id, commit)
        assert sorted(langs) == ["python", "typescript"]

        # Step 3: MCP server loads merged index (like mcp_server.py does)
        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None

        # Step 4: Verify all documents are present
        all_paths = [d["relative_path"] for d in merged["documents"]]
        assert "main.py" in all_paths
        assert "utils.py" in all_paths
        assert "src/index.ts" in all_paths

        # Step 5: Verify resolved names from both languages
        resolved = merged.get("_resolved_names", {})
        assert "scip-python python main.py/minify_code()." in resolved
        assert "scip-typescript npm . src/index.ts/App#." in resolved

        # Step 6: The minify_code symbol that was previously unfindable is now present
        minify_entry = resolved["scip-python python main.py/minify_code()."]
        assert minify_entry["display_name"] == "minify_code"
        assert minify_entry["kind"] == "function"

    @pytest.mark.asyncio
    async def test_incremental_language_indexing(self, store):
        """
        Simulates re-running setup when one language is already indexed.
        Only the missing language should be indexed.
        """
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # First run: only Python indexed
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        # Check what's missing
        indexed = await store.get_languages_for_commit(repo_id, commit)
        assert indexed == ["python"]

        project_langs = ["python", "typescript"]
        missing = [lang for lang in project_langs if lang not in indexed]
        assert missing == ["typescript"]

        # Second run: index only TypeScript
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        # Now both should be present
        indexed = await store.get_languages_for_commit(repo_id, commit)
        assert sorted(indexed) == ["python", "typescript"]

        # Merged should have everything
        merged = await store.get_merged_index(repo_id, commit)
        assert len(merged["documents"]) == 3

    @pytest.mark.asyncio
    async def test_legacy_to_new_format_migration(self, store):
        """
        Simulates upgrading from legacy single-file to per-language format.
        The legacy file should still work, and new per-language files should
        be preferred when present.
        """
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Old format: single legacy file
        legacy_path = store._get_index_path(repo_id, commit, language=None)
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        legacy_data = _make_index("python")
        legacy_data["_legacy"] = True
        with gzip.open(legacy_path, 'wt', encoding='utf-8') as f:
            json.dump(legacy_data, f)

        # Verify legacy works
        result = await store.get_merged_index(repo_id, commit)
        assert result is not None
        assert result.get("_legacy") is True

        # Now save new per-language files
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        # get_merged_index should now prefer per-language files
        merged = await store.get_merged_index(repo_id, commit)
        assert merged is not None
        assert "_legacy" not in merged  # Should not contain legacy marker
        assert len(merged["documents"]) == 3
        assert sorted(merged["_languages"]) == ["python", "typescript"]


# ============== PR Comment Fix Tests ==============

class TestGetLanguagesValidatesDocuments:
    """Tests for comment 1 & 5: get_languages_for_commit must validate documents."""

    @pytest.mark.asyncio
    async def test_excludes_empty_document_language_files(self, store):
        """A language file with zero documents should NOT count as indexed."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save Python with docs
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        # Save TypeScript with empty docs
        empty_ts = {"metadata": {}, "documents": [], "external_symbols": []}
        await store.save_index(repo_id, commit, empty_ts, _make_metadata(commit, "typescript", file_count=0, symbol_count=0), language="typescript")

        # TypeScript file exists on disk but has 0 documents
        ts_path = store._get_index_path(repo_id, commit, language="typescript")
        assert ts_path.exists()

        # get_languages_for_commit should only return python
        langs = await store.get_languages_for_commit(repo_id, commit)
        assert langs == ["python"]

    @pytest.mark.asyncio
    async def test_excludes_malformed_language_files(self, store):
        """A corrupt/unreadable language file should not count as indexed."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save a valid Python index
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        # Write a corrupt TypeScript file (invalid gzip)
        ts_path = store._get_index_path(repo_id, commit, language="typescript")
        ts_path.parent.mkdir(parents=True, exist_ok=True)
        ts_path.write_bytes(b"this is not valid gzip data")

        langs = await store.get_languages_for_commit(repo_id, commit)
        assert langs == ["python"]

    @pytest.mark.asyncio
    async def test_consistent_with_get_merged_index(self, store):
        """get_languages_for_commit and get_merged_index._languages should agree."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save Python with docs, TypeScript empty, JavaScript with docs
        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        empty_ts = {"metadata": {}, "documents": [], "external_symbols": []}
        await store.save_index(repo_id, commit, empty_ts, _make_metadata(commit, "typescript", file_count=0, symbol_count=0), language="typescript")
        await store.save_index(repo_id, commit, _make_index("javascript"), _make_metadata(commit, "javascript"), language="javascript")

        langs = await store.get_languages_for_commit(repo_id, commit)
        merged = await store.get_merged_index(repo_id, commit)

        assert sorted(langs) == sorted(merged["_languages"])

    @pytest.mark.asyncio
    async def test_returns_sorted_list(self, store):
        """Languages should be returned in sorted order."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        # Save in non-alphabetical order
        for lang in ["typescript", "python", "javascript"]:
            await store.save_index(repo_id, commit, _make_index(lang), _make_metadata(commit, lang), language=lang)

        langs = await store.get_languages_for_commit(repo_id, commit)
        assert langs == sorted(langs)


class TestMergedIndexExternalSymbols:
    """Tests for comment 4: external_symbols should be merged and deduplicated."""

    @pytest.mark.asyncio
    async def test_merges_external_symbols_from_multiple_languages(self, store):
        """external_symbols from each language should all appear in merged index."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        py_index = _make_index("python")
        py_index["external_symbols"] = [
            {"symbol": "scip-python python os/path/join().", "display_name": "join"},
        ]

        ts_index = _make_index("typescript")
        ts_index["external_symbols"] = [
            {"symbol": "scip-typescript npm react App#.", "display_name": "App"},
        ]

        await store.save_index(repo_id, commit, py_index, _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, ts_index, _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        ext_syms = merged["external_symbols"]
        assert len(ext_syms) == 2
        ext_sym_ids = {s["symbol"] for s in ext_syms}
        assert "scip-python python os/path/join()." in ext_sym_ids
        assert "scip-typescript npm react App#." in ext_sym_ids

    @pytest.mark.asyncio
    async def test_deduplicates_external_symbols(self, store):
        """If two languages reference the same external symbol, it appears once."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        shared_ext = {"symbol": "scip-shared shared/util().", "display_name": "util"}

        py_index = _make_index("python")
        py_index["external_symbols"] = [shared_ext]

        ts_index = _make_index("typescript")
        ts_index["external_symbols"] = [shared_ext]

        await store.save_index(repo_id, commit, py_index, _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, ts_index, _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        ext_syms = merged["external_symbols"]
        assert len(ext_syms) == 1
        assert ext_syms[0]["symbol"] == "scip-shared shared/util()."

    @pytest.mark.asyncio
    async def test_empty_external_symbols_when_none_present(self, store):
        """If no language has external_symbols, the merged list should be empty."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        merged = await store.get_merged_index(repo_id, commit)
        assert merged["external_symbols"] == []


class TestMergedIndexLogGating:
    """Tests for comment 3: stderr merge log should only fire for multi-language."""

    @pytest.mark.asyncio
    async def test_no_log_for_single_language(self, store, capsys):
        """Single-language merge should not print to stderr."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")

        await store.get_merged_index(repo_id, commit)
        captured = capsys.readouterr()
        assert "[SCIPStore] Merged" not in captured.err

    @pytest.mark.asyncio
    async def test_log_for_multi_language(self, store, capsys):
        """Multi-language merge should print summary to stderr."""
        repo_id = "repo1"
        commit = "aabbccdd11223344"

        await store.save_index(repo_id, commit, _make_index("python"), _make_metadata(commit, "python"), language="python")
        await store.save_index(repo_id, commit, _make_index("typescript"), _make_metadata(commit, "typescript"), language="typescript")

        await store.get_merged_index(repo_id, commit)
        captured = capsys.readouterr()
        assert "[SCIPStore] Merged 2 language indexes" in captured.err
