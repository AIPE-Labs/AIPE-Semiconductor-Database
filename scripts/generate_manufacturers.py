"""Refresh the record counts in ``data/manufacturers.json`` and write ``docs/manufacturers.md``
and ``docs/schemas/manufacturer-register.schema.json``.

The counts are taken from the record files; everything else in the register is edited by
hand and validated here. ``--check`` fails when a committed file is out of date.
"""

import argparse
import json
import sys
from pathlib import Path

from aipe_devices.importers.datasheet.tier import DatasheetTranscription
from aipe_devices.manufacturers import Register, count_records, load_register, render

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "data/manufacturers.json"
PAGE = ROOT / "docs/manufacturers.md"
SCHEMAS = {
    "manufacturer-register": Register,
    "datasheet-transcription": DatasheetTranscription,
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    register = load_register(REGISTER)
    counts = count_records(register, ROOT / "data")
    data = json.loads(REGISTER.read_text(encoding="utf-8"))
    for maker in data["manufacturers"]:
        maker["records"] = counts[maker["id"]]
    files = {
        REGISTER: json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        PAGE: render(Register.model_validate(data)),
    }
    for name, model in SCHEMAS.items():
        schema = model.model_json_schema(by_alias=True)
        files[ROOT / f"docs/schemas/{name}.schema.json"] = json.dumps(schema, indent=2) + "\n"
    stale = [p for p, text in files.items() if not p.exists() or p.read_text("utf-8") != text]
    if args.check:
        for path in stale:
            print(f"out of date: {path.relative_to(ROOT)}")
        return 1 if stale else 0
    for path in stale:
        path.write_text(files[path], encoding="utf-8")
    print(f"{len(register.manufacturers)} manufacturers; wrote {len(stale)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
