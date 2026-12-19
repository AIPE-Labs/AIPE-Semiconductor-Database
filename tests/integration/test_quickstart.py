"""One-line start: bundled records, self-test, first command, rights register, manifest blocks."""

import json
import subprocess
import sys
import zipfile

import pytest
from conftest import ROOT

from aipe_devices import __version__, selftest
from aipe_devices.api import Database


def test_self_test_passes_on_the_records_and_reports_where_they_are():
    report = selftest.run()
    assert report["ok"] and report["version"] == __version__
    assert [c["check"] for c in report["checks"]] == [
        "records_present",
        "known_device_lookup",
        "loss_point_reproduces",
    ]
    assert all(c["passed"] for c in report["checks"])
    assert report["data_root"].endswith("data")


def test_self_test_fails_when_the_records_are_absent(tmp_path, monkeypatch):
    monkeypatch.setenv("AIPE_DEVICES_DATA", str(tmp_path))
    report = selftest.run()
    assert report["ok"] is False
    assert report["checks"][0]["check"] == "records_present" and not report["checks"][0]["passed"]
    proc = subprocess.run([sys.executable, "-m", "aipe_devices.cli", "self-test"], cwd=tmp_path)
    assert proc.returncode == 1


def test_self_test_fails_on_a_changed_table(tmp_path, monkeypatch):
    """The stored loss point guards the values, not only the presence of files."""
    (tmp_path / "canonical").mkdir()
    for path in (ROOT / "data/canonical").glob("*.json"):
        text = path.read_text(encoding="utf-8")
        if path.stem == selftest.KNOWN_DEVICE:
            record = json.loads(text)
            curve = next(c for c in record["switching"]["curves"] if c["name"] == "Eoff")
            curve["values"] = [v * 1.01 for v in curve["values"]]
            text = json.dumps(record)
        (tmp_path / "canonical" / path.name).write_text(text, encoding="utf-8")
    monkeypatch.setenv("AIPE_DEVICES_DATA", str(tmp_path))
    report = selftest.run()
    assert report["ok"] is False
    assert [c["passed"] for c in report["checks"]] == [True, True, False]


def test_first_command_needs_no_repository_file(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "aipe_devices.cli", "devices", "--query", "C3M0040120K"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=True,
    )
    rows = json.loads(proc.stdout)
    assert {r["collection"] for r in rows} == {"canonical", "candidate"}
    by_collection = {r["collection"]: r for r in rows if r["part_number"] == "C3M0040120K"}
    assert by_collection["canonical"]["rights_status"] == [
        "redistribution_permitted_by_repository_owner"
    ]
    # The maker's terms were read and restrict reuse; the link to the canonical record is AIPE's.
    assert "source_terms_restrict_reuse_no_consent" in by_collection["candidate"]["rights_status"]


def test_reading_commands_find_the_records_from_any_directory(tmp_path):
    out = tmp_path / "loss.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "aipe_devices.cli",
            "switch-losses",
            *("--stress", str(ROOT / "tests/fixtures/core-0.2.0/dab-10kw/component-stress.json")),
            *("--device wolfspeed_c3m0075120k --tj 398.15 --output").split(),
            str(out),
        ],
        capture_output=True,
        cwd=tmp_path,
        check=True,
    )
    assert json.loads(out.read_text())["result"]["complete"] is True


def test_rights_register_says_what_is_known_and_what_is_not():
    register = json.loads((ROOT / "data/rights.json").read_text(encoding="utf-8"))
    (entry,) = register["determinations"]
    assert entry["status"] == "redistribution_permitted_by_repository_owner"
    assert (
        entry["determined_on"] == "2026-12-08" and entry["determined_by"] == "the repository owner"
    )
    assert entry["license"] is None and entry["basis"] is None
    assert entry["commercial_use_allowed"] is None
    assert "have not read the manufacturer's terms" in entry["not_verified"]
    assert "not affiliated with or endorsed by Wolfspeed" in entry["attribution"]
    # The determination is not written into the records: they keep what the source stated.
    record = json.loads((ROOT / "data/canonical/wolfspeed_c3m0075120k.json").read_text())
    access = record["provenance"][0]["access"]
    assert access["license"] is None and access["redistribution_allowed"] is None
    # Without the register the same record reads as not established.
    assert Database(ROOT / "data").get_device("C3M0075120K")["sources"][0]["rights"]["status"] == (
        "redistribution_permitted_by_repository_owner"
    )
    licensing = (ROOT / "LICENSING.md").read_text(encoding="utf-8")
    assert "repository owner's determination of 2026-12-08" in licensing
    for forbidden in ("licensed under", "Wolfspeed granted", "permission from Wolfspeed"):
        assert forbidden not in licensing


def test_register_missing_means_not_established(tmp_path):
    (tmp_path / "canonical").mkdir()
    source = ROOT / "data/canonical/wolfspeed_c3m0075120k.json"
    (tmp_path / "canonical" / source.name).write_bytes(source.read_bytes())
    rights = Database(tmp_path).get_device("C3M0075120K")["sources"][0]["rights"]
    assert rights["status"] == "not_established"


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    out = tmp_path_factory.mktemp("wheel")
    subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "-o", str(out)],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    (path,) = out.glob("*.whl")
    return path


def test_wheel_bundles_the_records_and_not_the_original_files(wheel):
    names = zipfile.ZipFile(wheel).namelist()
    bundled = [n for n in names if n.startswith("aipe_devices/_bundled/")]
    assert sum(n.startswith("aipe_devices/_bundled/canonical/") for n in bundled) == 163
    assert sum(n.startswith("aipe_devices/_bundled/candidates/records/") for n in bundled) == 39
    assert "aipe_devices/_bundled/rights.json" in names
    assert not [n for n in names if n.endswith((".xml", ".pdf")) or "/raw/" in n or "legacy/v" in n]
    assert wheel.stat().st_size < 2 * 1024 * 1024  # a clean install stays small


def test_manifest_quickstart_matches_the_package():
    manifest = json.loads((ROOT / "aipe.yaml").read_text(encoding="utf-8"))
    quickstart = manifest["quickstart"]
    assert f"AIPE-Semiconductor-Database@v{__version__}" in quickstart["install"]
    assert quickstart["self_test"] == "aipe-devices self-test"
    assert quickstart["first_command"].startswith("aipe-devices devices")
    assert quickstart["mcp"] == {"command": "aipe-devices-mcp", "transport": "stdio"}
    assert all(len(v) <= 600 for v in quickstart.values() if isinstance(v, str))
    capabilities = set(manifest["capabilities"])
    for task in manifest["tasks"]:
        assert task["capability"] in capabilities and 8 <= len(task["task"]) <= 160
        assert "|" not in task["task"]
    text = " ".join(t["task"] for t in manifest["tasks"])
    assert "reverse recovery is not evaluated" in text and "datasheet ratings" in text
