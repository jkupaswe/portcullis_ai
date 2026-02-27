#!/usr/bin/env python3
"""
Run all 4 validation passes for Sample 2 (new set of 5 target files).
Patches target file lists and output paths, delegates to the real logic.
"""
import subprocess, sys, os

SAMPLE2_TARGETS = [
    'services/scip/base_scip_extractor.py',
    'services/extractors/symbol_table_extractor.py',
    'services/graph/package_discovery.py',
    'services/graph/import_visibility.py',
    'services/temporal/temporal_scip_service.py',
]

SCRIPTS = {
    'pass1': 'validation/run_pass1_scip.py',
    'pass2': 'validation/run_pass2_treesitter.py',
    'pass3': 'validation/run_pass3_combined.py',
}

OUTPUT_MAP = {
    'pass1_scip_only.json': 'pass1_scip_only_sample2.json',
    'pass2_treesitter_only.json': 'pass2_treesitter_only_sample2.json',
    'pass3_combined_pipeline.json': 'pass3_combined_pipeline_sample2.json',
}

def patch_and_run(script_path, pass_name):
    """Read script, patch target files + output path, run it."""
    with open(script_path) as f:
        code = f.read()

    # Patch TARGET_FILES_SHORT or TARGET_FILES
    old_targets_variants = [
        # Pass 1 and 3
        """TARGET_FILES_SHORT = [
    'services/temporal/dependency_tracker.py',
    'services/graph/dependency_graph.py',
    'services/scip/python_scip_extractor.py',
    'services/graph/syntactic_context_classifier.py',
    'services/temporal/breaking_change_detector.py',
]""",
        # Pass 2
        """TARGET_FILES = [
    'services/temporal/dependency_tracker.py',
    'services/graph/dependency_graph.py',
    'services/scip/python_scip_extractor.py',
    'services/graph/syntactic_context_classifier.py',
    'services/temporal/breaking_change_detector.py',
]""",
    ]

    new_targets_short = "TARGET_FILES_SHORT = [\n" + \
        "".join(f"    '{t}',\n" for t in SAMPLE2_TARGETS) + "]"
    new_targets = "TARGET_FILES = [\n" + \
        "".join(f"    '{t}',\n" for t in SAMPLE2_TARGETS) + "]"

    for old in old_targets_variants:
        if old in code:
            if 'TARGET_FILES_SHORT' in old:
                code = code.replace(old, new_targets_short)
            else:
                code = code.replace(old, new_targets)

    # Patch output paths
    for old_file, new_file in OUTPUT_MAP.items():
        code = code.replace(old_file, new_file)

    # Write to temp and execute
    tmp_path = f'/tmp/run_{pass_name}_sample2.py'
    with open(tmp_path, 'w') as f:
        f.write(code)

    print(f"\n{'='*60}")
    print(f"Running {pass_name} for Sample 2")
    print(f"{'='*60}")
    result = subprocess.run([sys.executable, tmp_path], capture_output=False)
    return result.returncode

if __name__ == '__main__':
    for pass_name, script in SCRIPTS.items():
        rc = patch_and_run(script, pass_name)
        if rc != 0:
            print(f"WARNING: {pass_name} exited with code {rc}")
