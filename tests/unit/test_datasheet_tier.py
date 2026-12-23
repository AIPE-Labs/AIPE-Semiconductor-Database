"""The datasheet tier: complete-or-absent, min/typ/max apart, honest review status."""

import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import zipfile

import pytest
from conftest import ROOT

from aipe_devices.api import Database, QueryError
from aipe_devices.importers.datasheet.tier import (
    ABSENT_REASONS,
    DatasheetTranscription,
    build_record,
    coverage,
    expected_quantities,
    load_tier,
)
from aipe_devices.manufacturers import count_records, load_register, render
from aipe_devices.schema.enums import Technology

RECORDS = ROOT / "data/datasheets/records"
BASE = {
    "schema": "aipe-datasheet-transcription/0.2",
    "manufacturer": "Synthetic",
    "part_number": "SYN-D1",
    "technology": "diode",
    "integration": "discrete",
    "package": "TO-220-2",
    "datasheet": {
        "url": "https://example.com/syn-d1.pdf",
        "revision": "Rev. 1",
        "date": "2026-01-01",
        "retrieved_on": "2026-12-19",
    },
    "transcribed_on": "2026-12-19",
    "method": "unit test",
    "values": [
        {
            "quantity": "vrrm",
            "max": 1200,
            "unit": "V",
            "locator": {"page": 1, "table": "Maximum ratings"},
        },
        {
            "quantity": "vf",
            "typ": 1.5,
            "max": 1.8,
            "unit": "V",
            "conditions": {
                "forward_current": {"value": 20, "unit": "A"},
                "junction_temperature": {"value": 25, "unit": "°C"},
            },
            "conditions_printed": "IF = 20 A, Tj = 25 °C",
            "locator": {"page": 2, "table": "Static"},
        },
        {"quantity": "qc", "typ": 100, "unit": "nC", "locator": {"page": 2}},
    ],
    "absent": [
        {"quantity": q, "reason": "not_stated_in_source"}
        for q in ("if_max", "ifsm", "pd_max", "tj_max", "ir", "rth_jc")
    ]
    + [{"quantity": "cj", "reason": "stated_only_as_figure", "note": "Figure 5"}],
}


def make(**changes):
    data = copy.deepcopy(BASE)
    data.update(changes)
    return DatasheetTranscription.model_validate(data)


def test_min_typ_max_stay_apart_and_keep_the_printed_value():
    device = build_record(make()).device
    vf = {str(r.statistic): r for r in device.conduction.scalars if r.name == "vf"}
    assert set(vf) == {"typical", "maximum"}
    assert vf["typical"].quantity.value == 1.5 and vf["maximum"].quantity.value == 1.8
    assert vf["typical"].condition.junction_temperature.value == pytest.approx(298.15)
    locator = vf["typical"].provenance.source_locators[0]
    assert (locator.sheet, locator.original_unit, locator.original_value) == (
        "p.2 Static",
        "V",
        1.5,
    )
    assert "conditions_printed:IF = 20 A, Tj = 25 °C" in vf["typical"].quality.flags
    qc = device.capacitance.scalars[0]
    assert qc.quantity.value == pytest.approx(100e-9) and qc.quantity.unit == "C"
    assert str(qc.provenance.origin) == "manufacturer_datasheet"


def test_every_expected_quantity_is_present_or_absent_with_a_reason():
    with pytest.raises(ValueError, match="neither transcribed nor marked absent"):
        make(absent=BASE["absent"][1:])
    with pytest.raises(ValueError, match="both present and absent"):
        make(absent=[*BASE["absent"], {"quantity": "vf", "reason": "not_stated_in_source"}])
    with pytest.raises(ValueError):
        make(absent=[*BASE["absent"][1:], {"quantity": "if_max", "reason": "estimated"}])
    record = build_record(make())
    assert "absent:cj:stated_only_as_figure" in record.device.quality.flags
    assert set(record.dossier.expected) == set(record.dossier.present) | {
        a.quantity for a in record.dossier.absent
    }


def test_review_status_cannot_claim_more_than_was_done():
    assert build_record(make()).device.quality.review_status == "machine_transcribed"
    with pytest.raises(ValueError, match="needs the check"):
        make(review={"status": "sample_checked"})
    check = {
        "kind": "independent_machine_reread",
        "on": "2026-12-19",
        "by": "automated second reading",
        "scope": "all table values",
        "outcome": "agreed",
    }
    with pytest.raises(ValueError, match="named person"):
        make(review={"status": "reviewed", "checks": [check]})
    record = build_record(make(review={"status": "sample_checked", "checks": [check]}))
    assert record.device.quality.review_status == "sample_checked"
    assert "No person" in record.dossier.review_status_meaning


def test_unknown_units_quantities_and_conditions_are_refused():
    bad_unit = copy.deepcopy(BASE["values"])
    bad_unit[2]["unit"] = "furlong"
    with pytest.raises(ValueError, match="does not convert"):
        build_record(make(values=bad_unit))
    bad_key = copy.deepcopy(BASE["values"])
    bad_key[2]["quantity"] = "magic"
    with pytest.raises(ValueError, match="unknown quantity"):
        make(values=bad_key)
    bad_condition = copy.deepcopy(BASE["values"])
    bad_condition[1]["conditions"]["moon_phase"] = {"value": 1, "unit": "V"}
    with pytest.raises(ValueError, match="unknown condition"):
        make(values=bad_condition)


def test_modules_expect_isolation_and_stray_inductance():
    assert "lstray" in expected_quantities(Technology.IGBT, "module")
    assert "lstray" not in expected_quantities(Technology.IGBT, "discrete")


def test_committed_records_are_consistent_and_never_canonical():
    records = load_tier(RECORDS)
    assert records
    canonical = {p.stem for p in (ROOT / "data/canonical").glob("*.json")}
    for item in records:
        device, dossier = item.device, item.dossier
        assert device.device_id.startswith("datasheet_") and device.device_id not in canonical
        assert device.quality.review_status == dossier.review.status
        assert dossier.rights == "not_established"
        assert all(a.reason in ABSENT_REASONS for a in dossier.absent)
        assert set(dossier.expected) <= set(dossier.present) | {a.quantity for a in dossier.absent}
        assert dossier.datasheet.url.startswith("https://")
        assert bool(dossier.datasheet.sha256) == bool(dossier.present)  # read, or identity only
        for source in device.provenance:
            assert source.access.license is None and source.access.redistribution_allowed is None
        if dossier.canonical_link:
            assert dossier.canonical_link["device_id"] in canonical
    table = coverage(records)
    assert sum(m["records"] for m in table.values()) == len(records)


def test_no_datasheet_file_is_stored():
    stored = [
        p
        for p in (ROOT / "data/datasheets").rglob("*")
        if p.suffix.lower() in {".pdf", ".png", ".jpg", ".svg"}
    ]
    assert stored == []


def test_query_interface_shows_the_tier_and_its_review_status():
    db = Database(ROOT / "data")
    tier = db.summary()["collections"]["datasheet"]
    assert tier["devices"] == len(load_tier(RECORDS))
    assert "reviewed" not in tier["devices_by_review_status"]
    listed = db.list_devices(collection="datasheet")
    assert listed and all(d["review_status"] != "unreviewed" for d in listed)
    one = db.get_device(listed[0]["device_id"])
    assert "machine_transcribed" in one["collection_meaning"]
    assert all(
        s["rights"]["status"] == "source_terms_restrict_reuse_no_consent"
        for s in one["sources"]
        if s["kind"] == "manufacturer"
    )


def test_manufacturer_register_matches_the_tree():
    register = load_register(ROOT / "data/manufacturers.json")
    counts = count_records(register, ROOT / "data")
    for maker in register.manufacturers:
        assert maker.records.model_dump() == counts[maker.id], maker.id
        read = maker.terms_of_reuse.status == "read"
        assert maker.rights_status == (
            "source_terms_restrict_reuse_no_consent" if read else "not_established"
        )
        if maker.terms_of_reuse.status == "read":
            assert maker.terms_of_reuse.url.startswith("https://")
    assert sum(c["canonical"] for c in counts.values()) == 163
    names = {m.id for m in register.manufacturers}
    assert {"infineon", "fuji-electric", "microchip"} <= names
    assert (ROOT / "docs/manufacturers.md").read_text(encoding="utf-8") == render(register)
    schema = json.loads((ROOT / "docs/schemas/manufacturer-register.schema.json").read_text())
    assert schema["title"] == "Register"


def test_a_datasheet_that_could_not_be_read_is_an_identity_only_record():
    absent = [
        {"quantity": q, "reason": "source_not_retrievable"}
        for q in expected_quantities(Technology.DIODE, "discrete")
    ]
    record = build_record(make(values=[], absent=absent))
    assert "identity_only:datasheet_not_retrievable" in record.device.quality.flags
    assert record.dossier.present == () and not record.device.ratings
    with pytest.raises(ValueError, match="identity-only"):
        make(values=[], absent=[{**absent[0], "reason": "not_stated_in_source"}, *absent[1:]])


def test_index_is_committed_and_matches_the_generated_records():
    index = json.loads((ROOT / "data/datasheets/index.json").read_text(encoding="utf-8"))
    records = load_tier(RECORDS)
    assert [r["device_id"] for r in index["records"]] == sorted(r.device.device_id for r in records)
    tracked = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "data/datasheets/records/" in tracked


def test_without_the_records_the_index_answers_and_says_where_the_values_are(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(ROOT / "data/canonical", data / "canonical")
    (data / "datasheets").mkdir()
    shutil.copy(ROOT / "data/datasheets/index.json", data / "datasheets/index.json")
    shutil.copy(ROOT / "data/manufacturers.json", data / "manufacturers.json")
    db = Database(data)
    tier = db.summary()["collections"]["datasheet"]
    assert tier["records_installed"] is False and "AIPE_DEVICES_DATA" in tier["note"]
    listed = db.list_devices(collection="datasheet", limit=10000)
    assert len(listed) == tier["devices"] > 0
    assert all(d["records_installed"] is False for d in listed)
    assert {s for d in listed for s in d["rights_status"]} <= {
        "source_terms_restrict_reuse_no_consent",
        "not_established",
    }
    env = {**os.environ, "AIPE_DEVICES_DATA": str(data)}
    proc = subprocess.run(
        [sys.executable, "-m", "aipe_devices.cli", "devices", "--query", "C3M0016120K"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    rows = json.loads(proc.stdout)
    assert {r["collection"] for r in rows} == {"canonical", "datasheet"}
    with pytest.raises(QueryError) as error:
        db.get_device(listed[0]["device_id"])
    assert error.value.code == "data_not_installed"


def test_rights_status_tells_terms_read_from_terms_not_read():
    db = Database(ROOT / "data")
    statuses = {
        d["manufacturer"]: {
            s["rights"]["status"]
            for s in db.get_device(d["device_id"])["sources"]
            if s["kind"] == "manufacturer"
        }
        for d in db.list_devices(collection="candidate", limit=10000)
    }
    assert statuses["Infineon"] == {"source_terms_restrict_reuse_no_consent"}
    assert statuses["Microchip"] == {"not_established"}  # its terms could not be read


def test_data_asset_is_a_complete_data_root_without_original_files(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "build_data_asset", ROOT / "scripts/build_data_asset.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    asset = module.build(tmp_path)
    names = zipfile.ZipFile(asset).namelist()
    assert "data/rights.json" in names and "data/datasheets/index.json" in names
    assert sum(n.startswith("data/canonical/") for n in names) == 163
    assert any(n.startswith("data/datasheets/records/") for n in names)
    assert not [n for n in names if n.endswith((".pdf", ".xml")) or "/raw/" in n]
    zipfile.ZipFile(asset).extractall(tmp_path / "unpacked")
    db = Database(tmp_path / "unpacked/data")
    assert db.tier_installed and db.summary()["collections"]["canonical"]["devices"] == 163


def test_not_stated_is_not_used_for_a_value_the_document_prints():
    """An absent entry may not say in its own note that a table prints the value."""
    import re

    import yaml

    told = re.compile(
        r"(summary|key[- ]?(performance|parameter)|table 1\b)[^.;]*\b(not entered|is not entered)"
        r"|not entered from the (summary|box|key)",
        re.IGNORECASE,
    )
    offenders = []
    for path in sorted((ROOT / "data/datasheets/transcriptions").glob("*/*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for entry in data.get("absent") or []:
            if entry["reason"] == "not_stated_in_source" and told.search(entry.get("note") or ""):
                offenders.append(f"{path.name}: {entry['quantity']}")
    assert offenders == []


def test_a_bare_value_keeps_no_column():
    values = copy.deepcopy(BASE["values"])
    values[2] = {
        "quantity": "qc",
        "value": 100,
        "unit": "nC",
        "locator": {"page": 1, "table": "Key parameters"},
        "flags": ["printed_in_summary_table_only"],
    }
    record = build_record(make(values=values)).device.capacitance.scalars[0]
    assert str(record.statistic) == "unspecified" and record.quantity.value == pytest.approx(100e-9)
    values[2]["typ"] = 100
    with pytest.raises(ValueError, match="bare value"):
        make(values=values)


def test_readme_and_manifest_counts_agree_with_the_data():
    import re

    index = json.loads((ROOT / "data/datasheets/index.json").read_text(encoding="utf-8"))["records"]
    tier = len(index)
    checked = sum(r["review_status"] == "sample_checked" for r in index)
    canonical = len(list((ROOT / "data/canonical").glob("*.json")))
    candidates = len(
        [
            p
            for p in (ROOT / "data/candidates/records").glob("*.json")
            if not p.name.endswith(".dossier.json") and p.name != "index.json"
        ]
    )
    makers = len(load_register(ROOT / "data/manufacturers.json").manufacturers)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for pattern, expected in (
        (r"- (\d+) canonical device records", canonical),
        (r"- (\d+) unreviewed datasheet transcriptions", candidates),
        (r"- (\d+) datasheet records of", tier),
        (r"register of (\d+) manufacturers", makers),
        (r"(\d+) `sample_checked`", checked),
    ):
        found = re.search(pattern, readme)
        assert found, pattern
        assert int(found.group(1)) == expected, pattern
    assert "all Wolfspeed" not in readme
    manifest = (ROOT / "aipe.yaml").read_text(encoding="utf-8")
    stated = re.search(
        r"Datasheet tier \((\d+) records on [\d-]+.*?\((\d+) records sample_checked\)", manifest
    )
    assert stated and (int(stated.group(1)), int(stated.group(2))) == (tier, checked)


MODULE = {
    "schema": "aipe-datasheet-transcription/0.3",
    "manufacturer": "Synthetic",
    "part_number": "SYN-M1",
    "also_covers": ["SYN-M1T"],
    "technology": "IGBT",
    "integration": "module",
    "topology": "half-bridge",
    "switch_count": 2,
    "datasheet": {"url": "https://example.com/syn-m1.pdf", "retrieved_on": "2026-12-23"},
    "transcribed_on": "2026-12-23",
    "method": "unit test",
    "values": [
        {
            "quantity": "rth_jc",
            "max": 0.06,
            "unit": "K/W",
            "element": "transistor",
            "basis": "not_stated",
            "locator": {"page": 3, "table": "Thermal"},
        },
        {
            "quantity": "rth_jc_diode",
            "max": 87,
            "unit": "K/kW",
            "element": "diode",
            "basis": "per_switch",
            "locator": {"page": 3, "table": "Thermal"},
        },
        {
            "quantity": "ntc_r25",
            "typ": 5,
            "unit": "kΩ",
            "element": "ntc",
            "basis": "per_module",
            "locator": {"page": 4, "table": "NTC"},
        },
    ],
}


def module(**changes):
    data = copy.deepcopy(MODULE)
    data.update(changes)
    expected = expected_quantities(Technology.IGBT, "module")
    present = {v["quantity"] for v in data["values"]}
    data["absent"] = [
        {"quantity": q, "reason": "not_stated_in_source"} for q in expected if q not in present
    ]
    return DatasheetTranscription.model_validate(data)


def test_module_values_keep_element_and_basis_exactly_as_printed():
    record = build_record(module())
    by_name = {r.name: r for r in record.device.package.parasitics}
    # A value whose basis the datasheet does not state is stored as printed: not divided,
    # not multiplied, and marked so that nothing can take it for a per-switch value.
    assert by_name["rth_jc"].quantity.value == 0.06
    assert "value_basis:not_stated" in by_name["rth_jc"].quality.flags
    assert "element:transistor" in by_name["rth_jc"].quality.flags
    assert by_name["rth_jc_diode"].quantity.value == pytest.approx(0.087)
    assert by_name["ntc_r25"].quantity.value == pytest.approx(5000.0)
    assert "topology:half-bridge" in record.device.quality.flags
    assert record.device.identity.aliases == ("SYN-M1T",)
    assert record.dossier.also_covers == ("SYN-M1T",)
    with pytest.raises(ValueError):
        bad = copy.deepcopy(MODULE["values"])
        bad[0]["basis"] = "per_chip"
        module(values=bad)


def test_no_evaluation_code_reads_the_datasheet_tier_or_its_basis():
    """Screening and loss evaluation do not read the tier; a basis is never converted."""
    package = ROOT / "src/aipe_devices"
    evaluation = [
        *(package / "services/loss").rglob("*.py"),
        *(package / "services/selection").rglob("*.py"),
        *(package / "services/interpolation").rglob("*.py"),
        *(package / "services/thermal").rglob("*.py"),
        package / "services/measurement_requests.py",
        package / "cli_dab.py",
    ]
    assert evaluation
    for path in evaluation:
        text = path.read_text(encoding="utf-8")
        assert "datasheet.tier" not in text and "datasheets/" not in text, path.name
        assert "value_basis" not in text and "per_switch" not in text, path.name
    tier = (package / "importers/datasheet/tier.py").read_text(encoding="utf-8")
    assert "switch_count *" not in tier and "/ t.switch_count" not in tier


def test_zero_point_two_files_stay_valid():
    old = copy.deepcopy(BASE)
    assert old["schema"].endswith("/0.2")
    assert build_record(DatasheetTranscription.model_validate(old)).device.device_id
