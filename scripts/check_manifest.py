"""Validate ``aipe.yaml`` the way AIPE-Registry's index does.

    python scripts/check_manifest.py ../AIPE-Registry

The Registry checkout's own offline snapshots supply the other capabilities (so that
dependencies, contract lines and ``tasks[].next`` ids resolve); this repository's entry is
replaced by the local manifest. Exits 1 on any error diagnostic for this capability.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDENT = "aipe.semiconductor-database"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry", type=Path, help="AIPE-Registry checkout")
    args = parser.parse_args()
    sys.path.insert(0, str(args.registry.resolve() / "scripts"))
    import registry

    entries = registry.discover(args.registry.resolve() / "sources/repositories.yaml", None)
    manifest = registry.read_yaml(ROOT / "aipe.yaml")
    replaced = False
    for entry in entries:
        if entry["manifest"]["id"] == IDENT:
            entry["manifest"], entry["root"], replaced = manifest, ROOT, True
    if not replaced:
        entries.append({"manifest": manifest, "root": ROOT, "provenance": {}})
    diagnostics = [d for d in registry.validate(entries) if d.get("id") == IDENT]
    errors = [d for d in diagnostics if d["severity"] == "error"]
    print(json.dumps({"errors": errors, "warnings": len(diagnostics) - len(errors)}, indent=2))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
