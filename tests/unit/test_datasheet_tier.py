"""The datasheet tier: complete-or-absent, min/typ/max apart, honest review status."""

import copy
import json

import pytest
from conftest import ROOT

from aipe_devices.api import Database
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
        assert dossier.datasheet.sha256 and dossier.datasheet.url.startswith("https://")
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
        s["rights"]["status"] == "not_established"
        for s in one["sources"]
        if s["kind"] == "manufacturer"
    )


def test_manufacturer_register_matches_the_tree():
    register = load_register(ROOT / "data/manufacturers.json")
    counts = count_records(register, ROOT / "data")
    for maker in register.manufacturers:
        assert maker.records.model_dump() == counts[maker.id], maker.id
        assert maker.rights_status == "not_established"
        if maker.terms_of_reuse.status == "read":
            assert maker.terms_of_reuse.url.startswith("https://")
    assert sum(c["canonical"] for c in counts.values()) == 163
    names = {m.id for m in register.manufacturers}
    assert {"infineon", "fuji-electric", "microchip"} <= names
    assert (ROOT / "docs/manufacturers.md").read_text(encoding="utf-8") == render(register)
    schema = json.loads((ROOT / "docs/schemas/manufacturer-register.schema.json").read_text())
    assert schema["title"] == "Register"
