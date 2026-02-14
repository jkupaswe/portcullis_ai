"""
Tests for name collision resolution in the ontological graph generator.

Validates that when multiple files define the same symbol name, the resolver
picks the definition from the file that the source actually imports (visibility-
aware resolution) rather than blindly picking the first definition.
"""
import os
import sys
import pytest

# Add the historepo_ai directory and src/ to path so we can import the generator
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_HISTOREPO_DIR = os.path.dirname(_TESTS_DIR)
sys.path.insert(0, _HISTOREPO_DIR)
sys.path.insert(0, os.path.join(_HISTOREPO_DIR, 'src'))

from _gen_full_ontological_graph import (
    SymbolDef,
    SymbolRef,
    CollisionStats,
    extract_references,
)
from services.graph.import_visibility import has_import_visibility


# ── Helpers ──────────────────────────────────────────────────────

def _make_def(name: str, kind: str, file: str, line: int = 0) -> SymbolDef:
    return SymbolDef(
        name=name, kind=kind, file=file,
        line=line, end_line=line + 5,
    )


# ── Test 1: Single definition (fast path) ───────────────────────

class TestSingleDefinitionFastPath:
    """When only one definition exists for a name, no visibility check needed."""

    def test_single_def_resolves_directly(self):
        all_defs = {
            'file_a.py': [_make_def('MyClass', 'class', 'file_a.py')],
            'file_b.py': [],
        }
        content = 'x = MyClass()\n'
        stats = CollisionStats()

        refs = extract_references(
            'file_b.py', content, all_defs,
            import_file_pairs={('file_b.py', 'file_a.py')},
            vis_pkg_map={},
            collision_stats=stats,
        )

        # Should resolve without entering the multi-def branch
        assert stats.total_multi_def == 0
        cross_refs = [r for r in refs if r.target_file is not None]
        assert len(cross_refs) >= 1
        assert cross_refs[0].target_file == 'file_a.py'
        assert cross_refs[0].name == 'MyClass'


# ── Test 2: Multiple definitions, one visible ───────────────────

class TestMultipleDefsOneVisible:
    """Three files define the same name, only one is imported by source."""

    def test_resolves_to_imported_file(self):
        all_defs = {
            'file_a.py': [_make_def('Widget', 'class', 'file_a.py')],
            'file_b.py': [_make_def('Widget', 'class', 'file_b.py')],
            'file_c.py': [_make_def('Widget', 'class', 'file_c.py')],
            'source.py': [],
        }
        content = 'w = Widget()\n'
        import_pairs = {('source.py', 'file_b.py')}
        stats = CollisionStats()

        refs = extract_references(
            'source.py', content, all_defs,
            import_file_pairs=import_pairs,
            vis_pkg_map={},
            collision_stats=stats,
        )

        assert stats.total_multi_def == 1
        assert stats.resolved_unambiguous == 1
        cross_refs = [r for r in refs if r.target_file is not None]
        assert len(cross_refs) >= 1
        assert cross_refs[0].target_file == 'file_b.py'


# ── Test 3: Multiple definitions, zero visible ──────────────────

class TestMultipleDefsZeroVisible:
    """Two definitions exist but source imports neither → edge dropped."""

    def test_drops_edge_when_no_visible_candidate(self):
        all_defs = {
            'file_a.py': [_make_def('Gadget', 'class', 'file_a.py')],
            'file_b.py': [_make_def('Gadget', 'class', 'file_b.py')],
            'source.py': [],
        }
        content = 'g = Gadget()\n'
        import_pairs = set()  # source.py imports nothing
        stats = CollisionStats()

        refs = extract_references(
            'source.py', content, all_defs,
            import_file_pairs=import_pairs,
            vis_pkg_map={},
            collision_stats=stats,
        )

        assert stats.total_multi_def == 1
        assert stats.dropped_no_visible == 1
        cross_refs = [r for r in refs if r.target_file is not None]
        assert len(cross_refs) == 0


# ── Test 4: Multiple definitions, two visible (ambiguous) ───────

class TestMultipleDefsTwoVisible:
    """Two definitions exist, both files imported → picks first by sorted path."""

    def test_ambiguous_picks_sorted_first(self):
        all_defs = {
            'b_module.py': [_make_def('Thing', 'class', 'b_module.py')],
            'a_module.py': [_make_def('Thing', 'class', 'a_module.py')],
            'source.py': [],
        }
        content = 't = Thing()\n'
        import_pairs = {
            ('source.py', 'a_module.py'),
            ('source.py', 'b_module.py'),
        }
        stats = CollisionStats()

        refs = extract_references(
            'source.py', content, all_defs,
            import_file_pairs=import_pairs,
            vis_pkg_map={},
            collision_stats=stats,
        )

        assert stats.total_multi_def == 1
        assert stats.resolved_ambiguous == 1
        cross_refs = [r for r in refs if r.target_file is not None]
        assert len(cross_refs) >= 1
        # a_module.py sorts before b_module.py
        assert cross_refs[0].target_file == 'a_module.py'
        assert len(stats.ambiguous_details) == 1


# ── Test 5: Intra-file definition ───────────────────────────────

class TestIntraFileDefinition:
    """Symbol defined in the same file → always resolves (no cross-file edge)."""

    def test_intrafile_always_resolves(self):
        all_defs = {
            'my_file.py': [_make_def('Helper', 'class', 'my_file.py', line=0)],
            'other.py': [_make_def('Helper', 'class', 'other.py')],
        }
        content = 'class Helper:\n    pass\nx = Helper()\n'
        import_pairs = set()
        stats = CollisionStats()

        refs = extract_references(
            'my_file.py', content, all_defs,
            import_file_pairs=import_pairs,
            vis_pkg_map={},
            collision_stats=stats,
        )

        # All refs to Helper should be intra-file (target_file=None)
        helper_refs = [r for r in refs if r.name == 'Helper']
        for r in helper_refs:
            assert r.target_file is None, \
                f'Expected intra-file but got target_file={r.target_file}'


# ── Test 6: Redirected edge ─────────────────────────────────────

class TestRedirectedEdge:
    """Resolution target differs from what target_defs[0] would have been."""

    def test_redirected_counter_increments(self):
        # file_a.py sorts first alphabetically, so target_defs[0] would pick it
        all_defs = {
            'file_a.py': [_make_def('Util', 'function', 'file_a.py')],
            'file_z.py': [_make_def('Util', 'function', 'file_z.py')],
            'source.py': [],
        }
        content = 'Util()\n'
        # source only imports file_z, not file_a
        import_pairs = {('source.py', 'file_z.py')}
        stats = CollisionStats()

        refs = extract_references(
            'source.py', content, all_defs,
            import_file_pairs=import_pairs,
            vis_pkg_map={},
            collision_stats=stats,
        )

        assert stats.total_multi_def == 1
        assert stats.resolved_unambiguous == 1
        assert stats.redirected == 1  # Changed from file_a to file_z
        cross_refs = [r for r in refs if r.target_file is not None]
        assert len(cross_refs) >= 1
        assert cross_refs[0].target_file == 'file_z.py'
