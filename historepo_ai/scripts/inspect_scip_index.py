from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path


def _ensure_src_on_path() -> None:
    # scripts/inspect_scip_index.py -> project root is one level up from scripts/
    project_root = Path(__file__).resolve().parents[1]
    src_dir = project_root / "src"
    if src_dir.exists() and str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/inspect_scip_index.py path/to/index.scip", file=sys.stderr)
        return 2

    _ensure_src_on_path()

    import scip_pb2  # from src/scip_pb2.py

    p = Path(sys.argv[1])
    data = p.read_bytes()

    idx = scip_pb2.Index()
    idx.ParseFromString(data)

    role_counts = Counter()
    docs = len(idx.documents)
    occs = 0
    syms = 0

    for doc in idx.documents:
        syms += len(doc.symbols)
        for occ in doc.occurrences:
            occs += 1
            role_counts[int(occ.symbol_roles)] += 1

    print(f"documents={docs} symbols={syms} occurrences={occs}")
    print("symbol_roles histogram:")
    for role, count in sorted(role_counts.items()):
        print(f"  {role}: {count}")

    for doc in idx.documents:
        for occ in doc.occurrences:
            if int(occ.symbol_roles) != 1:  # not DEFINITION
                print("\nexample non-definition occurrence:")
                print(f"  file={doc.relative_path}")
                print(f"  symbol_roles={int(occ.symbol_roles)} symbol={occ.symbol}")
                print(f"  range={list(occ.range)}")
                return 0

    print("\n(no non-definition occurrences found)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())