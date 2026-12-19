"""Build the data asset of a release: ``aipe-semiconductor-data-<version>.zip``.

The wheel carries the canonical and candidate records and only the index of the datasheet
tier. This archive is a complete ``data/`` root with the tier's generated records; unpack it
and point ``AIPE_DEVICES_DATA`` at its ``data/`` directory. It holds records, the rights
register, the manufacturer register and the tier's transcriptions and part lists: no
original manufacturer file and no datasheet.

    python scripts/build_data_asset.py [--out DIR]
"""

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDED = (
    "canonical",
    "candidates/records",
    "datasheets/records",
    "datasheets/index.json",
    "datasheets/transcriptions",
    "datasheets/partlists",
    "datasheets/README.md",
    "contributed",
    "rights.json",
    "manufacturers.json",
)
FIXED_TIME = (2020, 1, 1, 0, 0, 0)  # the archive depends on its content only


def version() -> str:
    sys.path.insert(0, str(ROOT / "scripts"))
    from release_notes import project_version

    return project_version((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def files():
    for name in INCLUDED:
        path = ROOT / "data" / name
        if path.is_file():
            yield path
        elif path.is_dir():
            yield from (
                p for p in sorted(path.rglob("*")) if p.is_file() and p.name != ".write-lock"
            )


def build(out: Path) -> Path:
    records = ROOT / "data/datasheets/records"
    if not any(records.glob("*.json")):
        raise SystemExit("Run scripts/generate_datasheet_records.py first: no tier records found")
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"aipe-semiconductor-data-{version()}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files():
            if path.suffix.lower() in {".pdf", ".xml"}:
                raise SystemExit(f"{path}: original files do not belong in the data asset")
            info = zipfile.ZipInfo(str(path.relative_to(ROOT)), FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist"))
    args = parser.parse_args(argv)
    target = build(Path(args.out))
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"{target.name} {target.stat().st_size} bytes sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
