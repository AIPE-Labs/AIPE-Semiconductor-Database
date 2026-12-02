"""Topology-free screening: parallel count as a search variable, documents and sets."""

import json
import subprocess
import sys

import aipe_core
import pytest
from conftest import ROOT

from aipe_devices.importers.datasheet import load_candidates
from aipe_devices.repository.json_repository import JsonDeviceRepository
from aipe_devices.services.selection import (
    PositionScreening,
    PositionScreeningReport,
    ScreeningSettings,
    build_pool,
)
from aipe_devices.services.selection.position import requirement_from_core

CORE = ROOT / "tests/fixtures/core-0.2.0"


@pytest.fixture(scope="module")
def pool():
    repo = JsonDeviceRepository(ROOT / "data/canonical")
    return build_pool(load_candidates(ROOT / "data/candidates/records"), repo)


@pytest.fixture(scope="module")
def inverter():
    return aipe_core.load_component_stress(CORE / "inverter-100kw/component-stress.json")


def settings(**kwargs):
    base = {"rth_case_to_sink": 0.1, "rth_sink_to_ambient": 0.05}
    return ScreeningSettings(**(base | kwargs))


def test_requirement_is_read_from_the_stress_alone(inverter):
    stress = inverter.switch_classes["class.bridge-switch"]
    req = requirement_from_core(stress)
    assert req.peak_voltage == 800.0 and req.current_rms == pytest.approx(113.526, rel=1e-5)
    assert req.current_peak == pytest.approx(238.219, rel=1e-6)
    assert len(req.turn_off) == 201 and not req.all_turn_on_soft
    assert req.mean_power(1.0) == pytest.approx(50.0)  # one joule per 20 ms period


def test_inverter_needs_devices_in_parallel(pool, inverter):
    report = PositionScreening(settings()).screen_document(inverter, pool)
    (cls,) = report.classes
    assert len(cls.positions) == 6 and cls.groups == ("bridge",)
    assert cls.ranked, "some realisation must qualify"
    # No single 40 mOhm-class discrete carries 113 A rms: every ranked discrete is paralleled.
    assert all(a.n_parallel > 1 for a in cls.ranked if a.integration == "discrete")
    for a in cls.ranked:
        assert a.devices_in_class == 6 * a.n_parallel
        assert a.loss_per_device == pytest.approx(a.loss.total / a.n_parallel)
        assert a.electrical.current_pass and a.thermal.headroom_to_design_limit > 0
        # The count is the smallest that qualifies: every smaller one is listed as rejected.
        tried = [int(text.split()[0]) for text in a.attempts]
        assert tried == [n for n in report.parallel_options if n < a.n_parallel]
        assert any("reverse_recovery" in gap for gap in a.loss.coverage_gaps)
    tiers = [a.confidence.tier for a in cls.ranked]
    assert tiers == sorted(tiers)
    for tier in set(tiers):
        losses = [a.loss.total for a in cls.ranked if a.confidence.tier == tier]
        assert losses == sorted(losses)
    # 650 V and 900 V parts fail the 70 % derating at 800 V whatever the count.
    failed = {a.part_number: a for a in cls.excluded}
    assert failed["C3M0025065K"].n_parallel == 1
    assert failed["C3M0025065K"].attempts == ("1 in parallel: voltage derating limit exceeded",)


def test_more_parallel_options_never_raise_the_chosen_count(pool, inverter):
    few = PositionScreening(settings(), (1, 2, 4, 8)).screen_document(inverter, pool).classes[0]
    many = PositionScreening(settings(), range(1, 9)).screen_document(inverter, pool).classes[0]
    chosen = {a.part_number: a.n_parallel for a in few.ranked}
    for a in many.ranked:
        if a.part_number in chosen:
            assert a.n_parallel <= chosen[a.part_number]


def test_tight_cooling_excludes_on_junction_temperature(pool, inverter):
    cool = PositionScreening(settings()).screen_document(inverter, pool).classes[0]
    hot = PositionScreening(settings(rth_sink_to_ambient=0.6)).screen_document(inverter, pool)
    assert len(hot.classes[0].ranked) < len(cool.ranked)
    assert any(
        "no junction-temperature headroom" in text
        for a in hot.classes[0].excluded
        for text in a.attempts
    )


def test_dab_document_and_set_are_screened_per_class(pool):
    document = aipe_core.load_component_stress(CORE / "dab-10kw/component-stress.json")
    report = PositionScreening(settings(rth_sink_to_ambient=0.5)).screen_document(document, pool)
    assert [c.symmetry_class for c in report.classes] == [
        "class.primary-bridge-switch",
        "class.secondary-bridge-switch",
    ]
    assert all(len(c.positions) == 4 and c.ranked for c in report.classes)
    # At 10 kW one discrete per position is enough for the best candidates.
    assert report.classes[0].ranked[0].n_parallel == 1
    stress_set = aipe_core.load_stress_set(CORE / "dab-10kw/component-stress-set.json")
    scored = PositionScreening(settings(rth_sink_to_ambient=0.5)).screen_set(stress_set, pool)
    for cls in scored.classes:
        assert cls.screened_member == "member.rated"  # the higher current of the two members
        for a in cls.ranked:
            assert a.weighted_mean_loss is not None and a.weighted_mean_loss < a.loss.total
    assert "weighted_mean_loss" in scored.notes[-1]


def test_cli_screens_a_stress_file(tmp_path):
    out = tmp_path / "screen.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "aipe_devices.cli",
            "switch-screen",
            *("--stress", str(CORE / "inverter-100kw/component-stress.json")),
            *("--rth-cs 0.1 --rth-sa 0.05 --rg-on 2.5 --rg-off 2.5 --parallel 1 2 3 4").split(),
            *("--output", str(out)),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    )
    report = PositionScreeningReport.model_validate_json(out.read_text(encoding="utf-8"))
    assert report.screening_schema == "aipe-position-screening/0.1"
    assert report.parallel_options == (1, 2, 3, 4)
    assert json.loads(out.read_text())["topology_label"] == "three-phase-two-level-inverter"


def test_inverter_report_generator_runs():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "generate_inverter_report", ROOT / "scripts/generate_inverter_report.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = module.render()
    assert "Where the data cannot support the evaluation" in text
    assert "None is a measurement" in text
