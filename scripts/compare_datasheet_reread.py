"""Compare a datasheet transcription with an independent second reading, value by value.

The second reading is a JSON file ``{"part": ..., "rows": [{"quantity", "min", "typ",
"max", "unit", "temperature_C", "conditions_printed", "page"}]}`` made by a reader who saw
the datasheet and the field list, not the transcription. Values are compared in SI units
per quantity and statistic; the temperature of the row is compared for the values that
match. The script decides nothing: a datasheet with a difference stays machine_transcribed
unless the difference is resolved against the datasheet by whoever runs the check.

    python scripts/compare_datasheet_reread.py TRANSCRIPTION.yaml REREAD.json [--json OUT]
"""

import argparse
import json
import sys
from collections import Counter

from aipe_devices.importers.datasheet.tier import QUANTITIES, load_tier_transcription
from aipe_devices.normalizers.units import normalize

STATS = ("min", "typ", "max")
TEMPERATURES = (
    "junction_temperature",
    "case_temperature",
    "heatsink_temperature",
    "ambient_temperature",
)


ALIASES = {
    "C": "°C",
    "deg C": "°C",
    "degC": "°C",
    "C/W": "°C/W",
    "deg C/W": "°C/W",
    "ohm": "Ω",
    "mohm": "mΩ",
}


def _si(value, unit):
    """SI value to six significant digits; a unit the registry does not know is compared as printed."""
    unit = ALIASES.get(unit.strip(), unit.strip())
    try:
        number = normalize(float(value), unit).value
    except ValueError:
        number = float(value)
    return float(f"{number:.6g}")


def _first(transcription):
    for v in transcription.values:
        temperatures = tuple(
            sorted(
                round(normalize(v.conditions[n].value, v.conditions[n].unit).value - 273.15, 2)
                for n in TEMPERATURES
                if n in v.conditions
            )
        )
        for stat in STATS:
            if getattr(v, stat) is not None:
                yield v.quantity, stat, _si(getattr(v, stat), v.unit), temperatures
        if v.value is not None:
            # A value printed without a min/typ/max column: the second reading has no column
            # for it either and files it under typ.
            yield v.quantity, "typ", _si(v.value, v.unit), temperatures


def _second(rows):
    for row in rows:
        if row.get("quantity") not in QUANTITIES:
            continue
        temperature = row.get("temperature_C")
        for stat in STATS:
            if row.get(stat) is not None:
                yield (
                    row["quantity"],
                    stat,
                    _si(row[stat], row["unit"]),
                    None if temperature is None else round(float(temperature), 2),
                )
        if row.get("value") is not None and all(row.get(s) is None for s in STATS):
            # A second reading may carry a value printed without a column under "value".
            yield (
                row["quantity"],
                "typ",
                _si(row["value"], row["unit"]),
                None if temperature is None else round(float(temperature), 2),
            )


def compare(transcription, reread: dict) -> dict:
    a, b = list(_first(transcription)), list(_second(reread["rows"]))
    ca, cb = Counter(x[:3] for x in a), Counter(x[:3] for x in b)
    agreed = sum((ca & cb).values())
    only_a, only_b = ca - cb, cb - ca
    differences = []
    for (quantity, stat), group in _pairs(only_a, only_b).items():
        differences.append({"quantity": quantity, "statistic": stat, **group})
    temperature = []
    for key in ca & cb:
        first = {t for x in a if x[:3] == key for t in x[3]}
        second = {x[3] for x in b if x[:3] == key and x[3] is not None}
        # A temperature the second reader names must be one the transcription structured;
        # a header temperature that only one of them carried over is not a difference of value.
        if first and second and not second <= first:
            temperature.append(
                {
                    "quantity": key[0],
                    "statistic": key[1],
                    "value_si": key[2],
                    "transcription": sorted(first),
                    "second_reading": sorted(second),
                }
            )
    compared = agreed + sum(
        max(len(d["transcription_only"]), len(d["second_reading_only"])) for d in differences
    )
    return {
        "part": transcription.part_number,
        "values_in_transcription": len(a),
        "values_in_second_reading": len(b),
        "agreed": agreed,
        "compared": compared,
        "differences": differences,
        "temperature_differences": temperature,
    }


def _pairs(only_a, only_b):
    out = {}
    for (quantity, stat, value), n in only_a.items():
        out.setdefault((quantity, stat), {"transcription_only": [], "second_reading_only": []})[
            "transcription_only"
        ] += [value] * n
    for (quantity, stat, value), n in only_b.items():
        out.setdefault((quantity, stat), {"transcription_only": [], "second_reading_only": []})[
            "second_reading_only"
        ] += [value] * n
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcription")
    parser.add_argument("reread")
    parser.add_argument("--json")
    args = parser.parse_args(argv)
    with open(args.reread, encoding="utf-8") as handle:
        result = compare(load_tier_transcription(args.transcription), json.load(handle))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    print(f"{result['part']}: {result['agreed']} of {result['compared']} compared values agree")
    for d in result["differences"]:
        print(
            f"  {d['quantity']} {d['statistic']}: transcription {d['transcription_only']} | second reading {d['second_reading_only']}"
        )
    for d in result["temperature_differences"]:
        print(
            f"  temperature of {d['quantity']} {d['statistic']} {d['value_si']}: {d['transcription']} | {d['second_reading']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
