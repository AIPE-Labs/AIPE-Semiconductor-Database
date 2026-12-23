"""Part number against transcription: voltage class and nominal current where the name encodes them.

A consistency test for the datasheet tier, not a correction: where the number in a part name and
the transcribed rating differ, the difference is printed and the transcription stays as read
from the datasheet. Covers the name patterns of batch 2 (modules and IGBT).

    python scripts/check_part_number_encoding.py [--date 2026-12-23]
"""

import glob
import json
import re
import sys
from pathlib import Path

from aipe_devices.importers.datasheet.tier import load_tier_transcription
from aipe_devices.normalizers.units import normalize

R = str(Path(__file__).resolve().parent.parent / "data/datasheets/transcriptions") + "/"
DATE = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--date" else "2026-12-23"
VI = {
    "12": 1200,
    "17": 1700,
    "07": 650,
    "06": 600,
    "08": 750,
    "33": 3300,
    "20": 2000,
    "23": 2300,
    "10": 1000,
}


def enc(maker, pn):
    """(voltage, current) the name encodes, None where it does not."""
    if maker == "Infineon":
        m = re.match(r"^[A-Z0-9-]*?(\d+)MR(\d{2})", pn)
        if m:
            return VI.get(m.group(2)), None
        m = re.match(r"^(?:FF|FS|FP|FZ|FD|F3L|F4|DF)[A-Z-]*?(\d+)R(\d{2})", pn)
        if m:
            return VI.get(m.group(2)), float(m.group(1))
        m = re.match(r"^A?I[KGH][A-Z]{1,3}(\d+)[NT](\d{2,3})", pn)
        if m:
            return int(m.group(2)) * 10, float(m.group(1))
    if maker == "Mitsubishi Electric":
        m = re.match(r"^(?:CMH?|FMF)(\d+)[A-Z0-9]+-(\d{2})", pn)
        if m:
            return {"24": 1200, "13": 650, "34": 1700, "12": 600}.get(m.group(2)), float(m.group(1))
    if maker == "onsemi":
        m = re.match(r"^(?:FG[A-Z0-9]*?|NGT[BG]|AFG[A-Z0-9]*?)(\d{2,3})[TNS](\d{2,3})", pn)
        if m:
            return int(m.group(2)) * 10, float(m.group(1))
        m = re.match(r"^NXH\d+[A-Z](\d{2,3})", pn)
        if m:
            return int(m.group(1)) * 10, None
    if maker == "Wolfspeed":
        m = re.search(r"[MACF](\d{2})[A-Z]{2}\d", pn)
        if m:
            return VI.get(m.group(1)), None
    if maker == "ROHM":
        m = re.match(r"^RG[A-Z]+\d{2}[A-Z]{2}(\d{2})", pn)
        if m:
            return int(m.group(1)) * 10, None
        m = re.match(r"^BS[MT](\d{3})[A-Z](\d{2})", pn)
        if m:
            return int(m.group(2)) * 100, float(m.group(1))
    return None, None


out = {
    "checked_v": 0,
    "agree_v": 0,
    "checked_i": 0,
    "agree_i": 0,
    "voltage": [],
    "current": [],
    "no_voltage": [],
}
for f in sorted(glob.glob(R + "*/*.yaml")):
    t = load_tier_transcription(f)
    if not t.values or str(t.transcribed_on) != DATE:
        continue
    v, i = enc(t.manufacturer, t.part_number)
    volts = sorted(
        {
            normalize(x, e.unit).value
            for e in t.values
            if e.quantity in ("vds_max", "vces_max") and e.element in (None, "transistor", "module")
            for x in (e.max, e.value, e.min, e.typ)
            if x is not None
        }
    )
    if v:
        if not volts:
            out["no_voltage"].append(t.part_number)
        else:
            out["checked_v"] += 1
            if v in volts:
                out["agree_v"] += 1
            else:
                out["voltage"].append((t.manufacturer, t.part_number, v, volts))
    if i:
        amps = sorted(
            {
                normalize(x, e.unit).value
                for e in t.values
                if e.quantity in ("ic_max", "ic_nom", "id_max")
                and e.element in (None, "transistor")
                for x in (e.max, e.value, e.typ)
                if x is not None
            }
        )
        if amps:
            out["checked_i"] += 1
            if i in amps:
                out["agree_i"] += 1
            else:
                out["current"].append((t.manufacturer, t.part_number, i, amps))
print(json.dumps(out, indent=1))
