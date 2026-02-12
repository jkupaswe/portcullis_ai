#!/usr/bin/env python3
"""
Full graph visualization for a single Python file.

Produces:
  1. Node table   — every architectural symbol defined in or referenced by the file
  2. Edge table   — every classified edge with source code context
  3. Graph image  — rendered DOT graph (SVG) showing nodes + typed edges
"""

import asyncio
import logging
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPT_DIR / "src"))
REPO_ROOT = SCRIPT_DIR.parent

logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
for noisy in ("urllib3", "posthog", "urllib3.connectionpool"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)


# ── Helpers ────────────────────────────────────────────────────────────

ARCHITECTURAL_CATEGORIES = frozenset({"module", "class", "function", "method"})


def determine_category(scip_id: str) -> str:
    s = scip_id.rstrip()
    if s.startswith("local "):
        return "local"
    if re.search(r"\.\([^)]+\)$", s):
        return "parameter"
    if re.search(r"#[^#(]+\(\)", s):
        return "method"
    if re.search(r"/[^/]+#$", s):
        return "class"
    if "#" in s and "()" not in s:
        return "property"
    if "()" in s and "#" not in s:
        return "function"
    if s.endswith("/"):
        return "module"
    if s.endswith(".") and "#" not in s and "()" not in s:
        return "variable"
    return "unknown"


def is_definition(roles: int) -> bool:
    return bool(roles & 1)


def is_py_project_symbol(scip_id: str) -> bool:
    """Check if a SCIP ID is a project-level Python symbol (not stdlib/external)."""
    if not scip_id.startswith("scip-python "):
        return False
    # Exclude stdlib symbols
    if "python stdlib " in scip_id:
        return False
    # Exclude builtins
    if "python builtins " in scip_id:
        return False
    return True


def canonicalize(scip_id: str) -> str:
    return scip_id.rstrip()


def short_name(scip_id: str) -> str:
    parts = scip_id.rstrip("#.()/ ").split("/")
    name = parts[-1] if parts else scip_id
    name = name.strip("`").rstrip("#.()")
    # For module symbols ending with /, the last split part may be empty.
    # Fall back to the second-to-last part (the file name).
    if not name and len(parts) >= 2:
        name = parts[-2].strip("`").rstrip("#.()")
    if not name:
        name = scip_id.split("/")[-1] or scip_id[:30]
    if len(parts) >= 2:
        parent = parts[-2].strip("`").rstrip("#.()")
        if parent and parent[0].isupper():
            return f"{parent}.{name}"
    return name


def file_from_symbol(scip_id: str) -> str:
    """Extract the file path embedded in a SCIP Python symbol."""
    m = re.search(r"`([^`]+\.py)`", scip_id)
    return m.group(1) if m else ""


def read_source_line(file_path: str, line_0: int) -> str:
    try:
        full = os.path.join(str(REPO_ROOT), file_path)
        with open(full) as f:
            for i, line in enumerate(f):
                if i == line_0:
                    return line.rstrip()
    except Exception:
        pass
    return ""


def find_enclosing_definition(line: int, defs_sorted: list) -> str:
    best = ""
    lo, hi = 0, len(defs_sorted) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if defs_sorted[mid]["line"] <= line:
            best = defs_sorted[mid]["symbol"]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


# ── Style constants ────────────────────────────────────────────────────

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

EDGE_COLORS_ANSI = {
    "call":             "\033[36m",
    "instantiation":    "\033[33m",
    "inheritance":      "\033[35m",
    "implementation":   "\033[95m",
    "import":           "\033[90m",
    "type_reference":   "\033[34m",
    "parameter_type":   "\033[94m",
    "return_type":      "\033[34m",
    "argument":         "\033[32m",
    "attribute_access": "\033[32m",
    "reference":        "\033[37m",
    "decorator":        "\033[31m",
}

EDGE_ARROWS = {
    "call":             "-->",
    "instantiation":    "==>",
    "inheritance":      "--|>",
    "implementation":   "-.|>",
    "import":           "..>",
    "type_reference":   "~~>",
    "parameter_type":   "~=>",
    "return_type":      "<~~",
    "argument":         "o->",
    "attribute_access": ".->",
    "reference":        "-->",
    "decorator":        "@->",
}

# Graphviz DOT edge colours
EDGE_DOT_COLORS = {
    "call":             "#0891b2",    # cyan-600
    "instantiation":    "#d97706",    # amber-600
    "inheritance":      "#9333ea",    # purple-600
    "implementation":   "#c026d3",    # fuchsia-600
    "import":           "#9ca3af",    # gray-400
    "type_reference":   "#2563eb",    # blue-600
    "parameter_type":   "#e11d48",    # rose-600 — contract surface
    "return_type":      "#3b82f6",    # blue-500
    "argument":         "#16a34a",    # green-600
    "attribute_access": "#22c55e",    # green-500
    "reference":        "#6b7280",    # gray-500
    "decorator":        "#dc2626",    # red-600
    "assignment":       "#f59e0b",    # amber-400
}

EDGE_DOT_STYLES = {
    "call":             "solid",
    "instantiation":    "bold",
    "inheritance":      "bold",
    "implementation":   "dashed",
    "import":           "dotted",
    "type_reference":   "dashed",
    "parameter_type":   "solid",      # contract surface — solid to stand out
    "return_type":      "dashed",
    "argument":         "solid",
    "attribute_access": "solid",
    "reference":        "dotted",
    "decorator":        "bold",
    "assignment":       "solid",
}

NODE_DOT_COLORS = {
    "class":    "#dbeafe",   # blue-100
    "method":   "#ccfbf1",   # teal-100
    "function": "#fef3c7",   # amber-100
    "module":   "#f3e8ff",   # purple-100
}

NODE_DOT_BORDERS = {
    "class":    "#2563eb",
    "method":   "#0d9488",
    "function": "#d97706",
    "module":   "#9333ea",
}

NODE_SHAPES = {
    "class":    "component",
    "method":   "box",
    "function": "box",
    "module":   "folder",
}


async def run(target_file: str, output_path: str):
    repo_path = str(REPO_ROOT)

    from services.git_service import GitService
    from services.scip_service import SCIPService
    from storage.scip_store import SCIPStore

    git_service = GitService(repo_path)
    store = SCIPStore()
    scip_service = SCIPService(git_service, store)
    head_commit = git_service.repo.head.commit.hexsha

    print(f"\n{BOLD}Indexing HEAD ({head_commit[:8]}) for Python ...{RESET}", file=sys.stderr)
    results = await scip_service.index_current_commit(languages=["python"])
    merged_docs = []
    for lang, data in results.items():
        if isinstance(data, dict) and data.get("documents"):
            merged_docs.extend(data["documents"])

    # Import tree-sitter classifier
    try:
        from services.graph.syntactic_context_classifier import (
            classify_syntactic_context,
            resolve_edge_type,
            FileASTCache,
        )
        from services.graph.enrichment_telemetry import EnrichmentTelemetry
        has_ts = True
    except ImportError:
        has_ts = False

    telemetry = EnrichmentTelemetry() if has_ts else None
    ast_cache = FileASTCache(max_size=8, telemetry=telemetry) if has_ts else None

    # ========== PASS 1: Nodes ==========
    node_set = {}
    definitions_by_file = defaultdict(list)

    for doc in merged_docs:
        fp = doc.get("relative_path", "")
        for occ in doc.get("occurrences", []):
            sid = canonicalize(occ.get("symbol", ""))
            roles = occ.get("symbol_roles", 0)
            if not sid or not is_py_project_symbol(sid):
                continue
            if not is_definition(roles):
                continue
            cat = determine_category(sid)
            if cat not in ARCHITECTURAL_CATEGORIES:
                continue

            rng = occ.get("range", [0, 0, 0])
            line_num = rng[0] if isinstance(rng, list) else 0

            node_set[sid] = {
                "category": cat,
                "file_path": fp,
                "line": line_num,
                "display_name": short_name(sid),
            }
            definitions_by_file[fp].append({
                "symbol": sid,
                "line": line_num,
                "category": cat,
            })

    for fp in definitions_by_file:
        definitions_by_file[fp].sort(key=lambda d: d["line"])

    # ========== PASS 2: Edges ==========
    all_edges = []

    for doc in merged_docs:
        fp = doc.get("relative_path", "")
        for occ in doc.get("occurrences", []):
            sid = canonicalize(occ.get("symbol", ""))
            roles = occ.get("symbol_roles", 0)
            if not sid or is_definition(roles):
                continue
            target_symbol = sid
            if target_symbol not in node_set:
                continue

            rng = occ.get("range", [0, 0, 0])
            ref_line = rng[0] if isinstance(rng, list) else 0
            ref_col = rng[1] if isinstance(rng, list) and len(rng) >= 2 else None

            source_symbol = find_enclosing_definition(ref_line, definitions_by_file.get(fp, []))
            if not source_symbol or source_symbol not in node_set:
                continue
            if source_symbol == target_symbol:
                continue

            cls_source = "heuristic"
            dep_type = "reference"
            if has_ts and ref_col is not None:
                parsed = ast_cache.get_or_parse(fp, repo_path)
                if parsed is not None:
                    ctx = classify_syntactic_context(parsed, ref_line, ref_col, telemetry=telemetry)
                    dep_type = resolve_edge_type(ctx, target_symbol, roles)
                    cls_source = "tree_sitter"

            all_edges.append({
                "source": source_symbol,
                "target": target_symbol,
                "dep_type": dep_type,
                "cls_source": cls_source,
                "source_file": fp,
                "source_line": ref_line,
                "source_col": ref_col or 0,
            })

    # ── Filter to target file ──
    edges_from_file = [
        e for e in all_edges
        if target_file in e["source_file"] or e["source_file"].endswith(target_file)
    ]

    # Collect all node IDs that appear in file edges (as source or target)
    file_node_ids = set()
    for e in edges_from_file:
        file_node_ids.add(e["source"])
        file_node_ids.add(e["target"])

    file_nodes = {nid: node_set[nid] for nid in file_node_ids if nid in node_set}

    # Separate: nodes defined IN this file vs external targets
    local_node_ids = set()
    external_node_ids = set()
    for nid, ndata in file_nodes.items():
        if target_file in ndata["file_path"] or ndata["file_path"].endswith(target_file):
            local_node_ids.add(nid)
        else:
            external_node_ids.add(nid)

    # ════════════════════════════════════════════════════════════════════
    #  TERMINAL OUTPUT
    # ════════════════════════════════════════════════════════════════════

    total_nodes = len(file_nodes)
    total_edges = len(edges_from_file)

    print()
    print(f"{BOLD}{'═' * 110}{RESET}")
    print(f"{BOLD} [PY] FULL GRAPH: {target_file}{RESET}")
    print(f"{BOLD} Commit: {head_commit[:8]}  |  Nodes: {total_nodes}  |  Edges: {total_edges}{RESET}")
    print(f"{BOLD}{'═' * 110}{RESET}")

    # ── NODE TABLE ──
    print(f"\n{BOLD} NODES ({len(local_node_ids)} local, {len(external_node_ids)} external){RESET}")
    print(f"{BOLD}{'─' * 110}{RESET}")
    print(f"  {'#':>3}  {'Category':<10} {'Name':<35} {'File':<40} {'Line':>5}")
    print(f"  {'─'*3}  {'─'*10} {'─'*35} {'─'*40} {'─'*5}")

    idx = 0
    # Local nodes first
    for nid in sorted(local_node_ids, key=lambda n: file_nodes[n]["line"]):
        idx += 1
        nd = file_nodes[nid]
        cat_color = {
            "class": "\033[34m", "method": "\033[36m",
            "function": "\033[33m", "module": "\033[35m",
        }.get(nd["category"], "")
        short_file = nd["file_path"].split("/")[-1] if "/" in nd["file_path"] else nd["file_path"]
        print(f"  {idx:>3}  {cat_color}{nd['category']:<10}{RESET} {nd['display_name']:<35} {short_file:<40} {nd['line']:>5}")

    # External nodes
    if external_node_ids:
        print(f"\n  {DIM}── External targets ──{RESET}")
        for nid in sorted(external_node_ids, key=lambda n: file_nodes[n]["display_name"]):
            idx += 1
            nd = file_nodes[nid]
            cat_color = {
                "class": "\033[34m", "method": "\033[36m",
                "function": "\033[33m", "module": "\033[35m",
            }.get(nd["category"], "")
            short_file = nd["file_path"].split("/")[-1] if "/" in nd["file_path"] else nd["file_path"]
            print(f"  {DIM}{idx:>3}  {cat_color}{nd['category']:<10}{RESET}{DIM} {nd['display_name']:<35} {short_file:<40} {nd['line']:>5}{RESET}")

    # ── EDGE TABLE ──
    print(f"\n{BOLD} EDGES ({total_edges} total, grouped by source symbol){RESET}")
    print(f"{BOLD}{'─' * 110}{RESET}")

    by_source = defaultdict(list)
    for e in edges_from_file:
        by_source[e["source"]].append(e)

    sorted_sources = sorted(by_source.items(), key=lambda kv: min(e["source_line"] for e in kv[1]))

    edge_type_totals = defaultdict(int)

    for src_sym, edges in sorted_sources:
        src_nd = file_nodes.get(src_sym, {})
        src_short = src_nd.get("display_name", short_name(src_sym))
        src_cat = src_nd.get("category", "?")
        edges_sorted = sorted(edges, key=lambda e: (e["source_line"], e["source_col"]))

        cat_color = {
            "class": "\033[34m", "method": "\033[36m",
            "function": "\033[33m", "module": "\033[35m",
        }.get(src_cat, "")

        print(f"\n  {cat_color}{BOLD}{src_short}{RESET}  [{src_cat}]  ({len(edges_sorted)} edges)")
        print(f"  {'Line':>5}  {'Col':>3}  {'Edge Type':<18} {'Cls':>3} {'Arrow':>5}  {'Target':<28} {'Source Code'}")
        print(f"  {'─'*5}  {'─'*3}  {'─'*18} {'─'*3} {'─'*5}  {'─'*28} {'─'*40}")

        for e in edges_sorted:
            dep = e["dep_type"]
            cls = e["cls_source"]
            tgt = file_nodes.get(e["target"], {}).get("display_name", short_name(e["target"]))
            icon = EDGE_ARROWS.get(dep, "-->")
            color = EDGE_COLORS_ANSI.get(dep, "")
            code = read_source_line(e["source_file"], e["source_line"])
            if len(code) > 50:
                code = code[:47] + "..."

            edge_type_totals[dep] += 1
            cls_m = cls[0].upper() if cls else "?"
            print(f"  {e['source_line']:>5}  {e['source_col']:>3}  {color}{dep:<18}{RESET} [{cls_m}] {color}{icon:>5}{RESET}  {tgt:<28} {DIM}{code}{RESET}")

    # ── SUMMARY ──
    print(f"\n{BOLD}{'═' * 110}{RESET}")
    print(f"{BOLD} EDGE TYPE DISTRIBUTION{RESET}")
    print(f"{'─' * 50}")
    max_count = max(edge_type_totals.values()) if edge_type_totals else 1
    for etype, count in sorted(edge_type_totals.items(), key=lambda x: -x[1]):
        bar_len = int(count / max_count * 35)
        color = EDGE_COLORS_ANSI.get(etype, "")
        pct = count / total_edges * 100 if total_edges else 0
        print(f"  {etype:<18} {count:>4} ({pct:>4.1f}%)  {color}{'█' * bar_len}{RESET}")
    print(f"  {'─'*18} {'─'*4}")
    print(f"  {'TOTAL':<18} {total_edges:>4}")

    # ════════════════════════════════════════════════════════════════════
    #  GRAPHVIZ DOT RENDERING
    # ════════════════════════════════════════════════════════════════════

    import graphviz
    import html as html_mod

    def dot_safe_id(scip_id: str) -> str:
        """Make SCIP ID safe for DOT node identifiers."""
        return scip_id.replace("`", "").replace("<", "_").replace(">", "_").replace('"', '\\"')

    def dot_safe_label(text: str) -> str:
        """Escape for HTML-label context in DOT."""
        return html_mod.escape(text.replace("`", ""))

    dot = graphviz.Digraph(
        name="dependency_graph",
        format="svg",
        graph_attr={
            "rankdir": "TB",
            "fontname": "Helvetica",
            "fontsize": "11",
            "bgcolor": "#fafafa",
            "pad": "0.5",
            "nodesep": "0.6",
            "ranksep": "0.8",
            "label": f"<<B>Edge Classification Graph (Python): {target_file.split('/')[-1]}</B><BR/>"
                     f"<FONT POINT-SIZE='9' COLOR='#666666'>Nodes: {total_nodes}  |  Edges: {total_edges}  |  Commit: {head_commit[:8]}</FONT>>",
            "labelloc": "t",
        },
        node_attr={
            "fontname": "Helvetica",
            "fontsize": "10",
            "style": "filled",
            "penwidth": "1.5",
        },
        edge_attr={
            "fontname": "Helvetica",
            "fontsize": "8",
        },
    )

    # Subgraph: local file nodes
    with dot.subgraph(name="cluster_local") as local_sg:
        local_sg.attr(
            label=f"<<B>{target_file.split('/')[-1]}</B>>",
            style="dashed",
            color="#94a3b8",
            bgcolor="#ffffff",
            fontname="Helvetica",
            fontsize="10",
        )
        for nid in sorted(local_node_ids, key=lambda n: file_nodes[n]["line"]):
            nd = file_nodes[nid]
            cat = nd["category"]
            safe_name = dot_safe_label(nd["display_name"])
            label = f"<<B>{safe_name}</B><BR/><FONT POINT-SIZE='8' COLOR='#666666'>{cat} (L{nd['line']})</FONT>>"
            local_sg.node(
                dot_safe_id(nid),
                label=label,
                shape=NODE_SHAPES.get(cat, "box"),
                fillcolor=NODE_DOT_COLORS.get(cat, "#f1f5f9"),
                color=NODE_DOT_BORDERS.get(cat, "#64748b"),
            )

    # Subgraph: external target nodes
    if external_node_ids:
        with dot.subgraph(name="cluster_external") as ext_sg:
            ext_sg.attr(
                label="<<B>External Dependencies</B>>",
                style="dashed",
                color="#d1d5db",
                bgcolor="#f9fafb",
                fontname="Helvetica",
                fontsize="10",
            )
            for nid in sorted(external_node_ids, key=lambda n: file_nodes[n]["display_name"]):
                nd = file_nodes[nid]
                cat = nd["category"]
                safe_name = dot_safe_label(nd["display_name"])
                safe_file = dot_safe_label(nd["file_path"].split("/")[-1])
                label = f"<<B>{safe_name}</B><BR/><FONT POINT-SIZE='8' COLOR='#999999'>{cat} ({safe_file})</FONT>>"
                ext_sg.node(
                    dot_safe_id(nid),
                    label=label,
                    shape=NODE_SHAPES.get(cat, "box"),
                    fillcolor="#f1f5f9",
                    color="#94a3b8",
                    fontcolor="#4b5563",
                    style="filled,dashed",
                )

    # Edges — deduplicate (same source->target->type) but track counts
    edge_key_map = {}
    for e in edges_from_file:
        key = (e["source"], e["target"], e["dep_type"])
        if key not in edge_key_map:
            edge_key_map[key] = {"count": 0, "lines": []}
        edge_key_map[key]["count"] += 1
        edge_key_map[key]["lines"].append(e["source_line"])

    for (src, tgt, dep_type), info in edge_key_map.items():
        color = EDGE_DOT_COLORS.get(dep_type, "#6b7280")
        style = EDGE_DOT_STYLES.get(dep_type, "solid")
        lines_str = ",".join(str(l) for l in sorted(set(info["lines"])))
        label_text = dep_type
        if info["count"] > 1:
            label_text += f" (x{info['count']})"

        # Contract surface edges get thicker lines and larger labels
        is_contract_surface = dep_type in ("parameter_type", "return_type")
        pw = "2.5" if is_contract_surface else ("1.5" if dep_type in ("inheritance", "instantiation") else "1.0")
        fs = "10" if is_contract_surface else None  # default inherits from edge_attr

        edge_attrs = dict(
            label=f"  {label_text}  ",
            color=color,
            fontcolor=color,
            style=style,
            penwidth=pw,
            arrowsize="0.8",
        )
        if fs:
            edge_attrs["fontsize"] = fs
        dot.edge(dot_safe_id(src), dot_safe_id(tgt), **edge_attrs)

    # Render
    dot.render(output_path, cleanup=True)
    print(f"\n{BOLD} Graph rendered -> {output_path}.svg{RESET}")

    # ── LEGEND (in terminal) ──
    print(f"\n{BOLD} LEGEND{RESET}")
    print(f"{'─' * 50}")
    print(f"  Node shapes:")
    print(f"    \033[35m[folder]\033[0m  module       \033[34m[component]\033[0m  class")
    print(f"    \033[36m[box]\033[0m     method       \033[33m[box]\033[0m        function")
    print(f"  Edge styles:")
    for etype in ("call", "instantiation", "inheritance", "parameter_type", "return_type", "type_reference", "import", "attribute_access", "decorator"):
        c = EDGE_COLORS_ANSI.get(etype, "")
        style_desc = EDGE_DOT_STYLES.get(etype, "solid")
        arrow = EDGE_ARROWS.get(etype, "-->")
        print(f"    {c}{arrow:>5} {etype:<18}{RESET} ({style_desc})")
    print()


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "historepo_ai/src/services/scip/base_scip_extractor.py"
    out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/base_scip_extractor_graph"
    asyncio.run(run(target, out))
