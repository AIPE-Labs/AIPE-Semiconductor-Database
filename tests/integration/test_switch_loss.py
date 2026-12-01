"""Topology-free switch-position loss: Core Component Stress in, same physics as the DAB layer."""

import importlib.util
import json
import math
import subprocess
import sys

import aipe_core
import pytest
from conftest import ROOT

from aipe_devices.repository.json_repository import JsonDeviceRepository
from aipe_devices.services.interpolation import PreparedTensor
from aipe_devices.services.loss.dab import DABLossEvaluator
from aipe_devices.services.loss.document import Realisation, evaluate_document, evaluate_set
from aipe_devices.services.loss.stress import (
    SwitchStress,
    SwitchWaveform,
    stress_from_waveform,
)
from aipe_devices.services.loss.switch import SwitchLossEvaluator, _CurrentTable, operating_point

CORE = ROOT / "tests/fixtures/core-0.2.0"
WORKFLOWS = ROOT / "tests/fixtures/workflows-dab-10kw"
# Python 3.12 made the built-in sum() of floats more accurate (compensated summation),
# so results recorded with one interpreter differ from another in the last digit.
REL = 1e-12
TJ = 398.15


@pytest.fixture(scope="module")
def repo():
    return JsonDeviceRepository(ROOT / "data/canonical")


@pytest.fixture(scope="module")
def dab():
    return aipe_core.load_component_stress(CORE / "dab-10kw/component-stress.json")


@pytest.fixture(scope="module")
def inverter():
    return aipe_core.load_component_stress(CORE / "inverter-100kw/component-stress.json")


def point(**kwargs):
    return operating_point(junction_temperature=TJ, **kwargs)


def same(a, b, path="$"):
    """Recursive comparison; numbers within REL, everything else equal."""
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        assert a == b, path
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        assert math.isclose(a, b, rel_tol=REL, abs_tol=1e-15), f"{path}: {a!r} != {b!r}"
    elif isinstance(a, dict):
        assert isinstance(b, dict) and list(a) == list(b), path
        for key in a:
            same(a[key], b[key], f"{path}.{key}")
    elif isinstance(a, list):
        assert isinstance(b, list) and len(a) == len(b), path
        for k, (x, y) in enumerate(zip(a, b)):
            same(x, y, f"{path}[{k}]")
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"


# -- the 10 kW DAB results must not change -------------------------------------------------


def test_workflows_screening_record_is_reproduced():
    """AIPE-Workflows recorded this screening with aipe-devices 3.2.0; same command, same result."""
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "aipe_devices.cli",
            "dab-screen",
            "--summary",
            str(WORKFLOWS / "summary.json"),
            "--repository",
            "data/canonical",
            "--candidates",
            "data/candidates/records",
            "--derating",
            "0.7",
            "--tj-limit",
            "398.15",
            *("--tj 398.15 --fsw 100000.0 --rg-on 2.5 --rg-off 2.5").split(),
            *("--rth-cs 0.1 --rth-sa 0.5 --ambient 313.15").split(),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=True,
    ).stdout
    recorded = json.loads((WORKFLOWS / "screening.json").read_text(encoding="utf-8"))
    same(json.loads(out), recorded)


def test_committed_dab_examples_are_reproduced(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "generate_dab_examples", ROOT / "scripts/generate_dab_examples.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.main(tmp_path)
    committed = sorted((ROOT / "examples/dab").glob("*.json"))
    assert len(committed) == 5
    for path in committed:
        same(
            json.loads((tmp_path / path.name).read_text()), json.loads(path.read_text()), path.name
        )


# -- the DAB document gives the same loss as the equivalent older stress ---------------------


def legacy_equivalent(stress, samples=None):
    """The older stress form carrying the same events (and, sampled, the same current)."""
    events = {
        "turn_off_currents": tuple(e.current for e in stress.events_of("turn_off")),
        "turn_on_currents": tuple(e.current for e in stress.events_of("turn_on")),
        "zvs_turn_on": tuple(e.commutation == "soft" for e in stress.events_of("turn_on")),
    }
    if samples is None:
        return SwitchStress(
            switch_id="S",
            source="summary_metrics",
            periods=1.0,
            switching_frequency=1.0 / stress.period,
            current_rms=stress.current_rms(),
            **events,
        )
    time = [stress.period * k / samples for k in range(samples + 1)]
    current = []
    for t in time:
        x = next((x for x in stress.intervals if x.t_start <= t <= x.t_end), None)
        current.append(
            0.0 if x is None else x.i_start + (x.i_end - x.i_start) * (t - x.t_start) / x.duration
        )
    sampled = stress_from_waveform(
        SwitchWaveform(time=tuple(time), current=tuple(current)),
        switch_id="S",
        switching_frequency=1.0 / stress.period,
    )
    return sampled.model_copy(update=events)


@pytest.mark.parametrize(
    "class_id, device_id",
    [
        ("class.primary-bridge-switch", "wolfspeed_c3m0075120k"),
        ("class.secondary-bridge-switch", "wolfspeed_c3m0030090k"),
    ],
)
def test_dab_document_matches_the_equivalent_summary_stress(repo, dab, class_id, device_id):
    stress = dab.switch_classes[class_id]
    device = repo.get(device_id)
    new = SwitchLossEvaluator(stress).evaluate_detailed(
        device=device, operating_point=point(gate_resistance_on=2.5, gate_resistance_off=2.5)
    )
    op = point(
        dc_bus_voltage=stress.blocking_voltage,
        switching_frequency=1.0 / stress.period,
        gate_resistance_on=2.5,
        gate_resistance_off=2.5,
    )
    old = DABLossEvaluator(legacy_equivalent(stress)).evaluate_detailed(
        device=device, operating_point=op
    )
    # Switching: the same events through the same tensors.
    for name in ("turn_off_loss", "turn_on_loss", "switching_loss"):
        assert new.breakdown()[name] == pytest.approx(old.breakdown()[name], rel=REL)
    assert new.complete and old.complete
    # Conduction: the exact interval integral agrees with the older waveform integral of
    # the same current sampled at 20000 points. The older trapezoid rule smears the
    # current step at the end of conduction over one sample, an error of about
    # p_end / (2 * samples * p_mean), here about 1e-4; the interval integral has none
    # (see test_current_table_integral_is_exact).
    sampled = DABLossEvaluator(legacy_equivalent(stress, samples=20000)).evaluate_detailed(
        device=device, operating_point=op
    )
    assert new.breakdown()["conduction_loss"] == pytest.approx(
        sampled.breakdown()["conduction_loss"], rel=3e-4
    )
    coarse = DABLossEvaluator(legacy_equivalent(stress, samples=2000)).evaluate_detailed(
        device=device, operating_point=op
    )
    assert abs(
        coarse.breakdown()["conduction_loss"] - new.breakdown()["conduction_loss"]
    ) > 5 * abs(sampled.breakdown()["conduction_loss"] - new.breakdown()["conduction_loss"])
    # The summary-metrics path is a different method (secant resistance at I_rms), so it
    # is close but not equal; the difference is the price of having no waveform.
    assert new.breakdown()["conduction_loss"] == pytest.approx(
        old.breakdown()["conduction_loss"], rel=0.06
    )


def test_current_table_integral_is_exact(repo):
    device = repo.get("wolfspeed_c3m0075120k")
    table = _CurrentTable(PreparedTensor(device.conduction.curves[0]), TJ)
    low, high = table.grid[1], table.grid[-2]
    steps = 200000
    numeric = (
        sum(
            (lambda i: table.mean_power(i, i))(low + (high - low) * (k + 0.5) / steps)
            for k in range(steps)
        )
        / steps
    )
    assert table.mean_power(low, high) == pytest.approx(numeric, rel=1e-8)
    assert table.mean_power(high, low) == pytest.approx(table.mean_power(low, high), rel=1e-12)


# -- parallel devices ---------------------------------------------------------------------


def test_parallel_devices_share_the_position_current(repo, dab):
    stress = dab.switch_classes["class.secondary-bridge-switch"]
    device = repo.get("wolfspeed_c3m0030090k")
    one = SwitchLossEvaluator(stress).evaluate_detailed(device=device, operating_point=point())
    two = SwitchLossEvaluator(stress, n_parallel=2).evaluate_detailed(
        device=device, operating_point=point()
    )
    assert two.n_parallel == 2 and two.loss_per_device == pytest.approx(two.total_loss / 2)
    # Two devices at half the current each: lower conduction loss than one device.
    assert two.breakdown()["conduction_loss"] < one.breakdown()["conduction_loss"]
    # A purely resistive device would give exactly half; the tensors are close to that.
    ratio = two.breakdown()["conduction_loss"] / one.breakdown()["conduction_loss"]
    assert 0.4 < ratio < 0.6
    with pytest.raises(ValueError, match="positive integer"):
        SwitchLossEvaluator(stress, n_parallel=0)


def test_one_discrete_cannot_carry_the_inverter_current(repo, inverter):
    stress = inverter.switch_classes["class.bridge-switch"]
    device = repo.get("wolfspeed_c3m0016120k")
    with pytest.raises(ValueError, match="outside the source envelope"):
        SwitchLossEvaluator(stress).evaluate_detailed(device=device, operating_point=point())
    result = SwitchLossEvaluator(stress, n_parallel=3).evaluate_detailed(
        device=device, operating_point=point()
    )
    assert result.total_loss > 0 and not result.warnings[0].startswith("Negative")


# -- the inverter document runs unchanged ---------------------------------------------------


def test_inverter_losses_and_profile(repo, inverter):
    stress = inverter.switch_classes["class.bridge-switch"]
    device = repo.get("wolfspeed_cab450m12xm3")
    result = SwitchLossEvaluator(stress).evaluate_detailed(
        device=device, operating_point=point(), profile_windows=24
    )
    parts = result.breakdown()
    assert parts["conduction_loss"] > 0 and parts["turn_off_loss"] > 0 and parts["turn_on_loss"] > 0
    assert parts["conduction_loss_reverse"] > 0  # third-quadrant conduction is evaluated
    # 97 reverse-recovery events have no Err/Qrr evidence: stated, not estimated.
    assert parts["reverse_recovery_loss"] is None and not result.complete
    assert "reverse_recovery_not_included" in result.components[-1].flags
    gaps = {(c.quantity, c.status) for c in result.coverage}
    assert ("reverse_recovery_energy", "unavailable") in gaps
    assert ("dead_time_body_diode_conduction", "not_evaluated") in gaps
    assert ("measured_evidence", "unavailable") in gaps
    # The loss over time averages to the mean loss and follows the fundamental.
    profile = result.profile
    assert len(profile) == 24 and profile[-1].t_end == stress.period
    assert sum(w.total for w in profile) / 24 == pytest.approx(result.total_loss, rel=1e-9)
    assert max(w.total for w in profile) > 3 * result.total_loss
    assert min(w.total for w in profile) < 0.2 * result.total_loss
    assert result.stress["events"]["reverse_recovery:hard"] == 97


def test_evaluation_never_reads_the_topology(repo, inverter, dab):
    import dataclasses

    for document, device_id, n in (
        (inverter, "wolfspeed_cab450m12xm3", 1),
        (dab, "wolfspeed_c3m0016120k", 1),
    ):
        device = repo.get(device_id)
        relabelled = dataclasses.replace(document, topology="something-else")
        a = evaluate_document(document, Realisation(device, n), point())
        b = evaluate_document(relabelled, Realisation(device, n), point())
        assert a.total_loss == b.total_loss
        assert a.topology_label != b.topology_label


def test_document_multiplies_by_the_positions_of_each_class(repo, dab):
    realisation = {
        "class.primary-bridge-switch": Realisation(repo.get("wolfspeed_c3m0075120k")),
        "class.secondary-bridge-switch": Realisation(repo.get("wolfspeed_c3m0030090k")),
    }
    loss = evaluate_document(dab, realisation, point())
    assert [len(c.positions) for c in loss.classes] == [4, 4]
    assert loss.total_loss == pytest.approx(sum(4 * c.result.total_loss for c in loss.classes))
    assert loss.classes[0].groups == ("primary-bridge",)
    with pytest.raises(ValueError, match="every switch class"):
        evaluate_document(
            dab,
            {"class.primary-bridge-switch": realisation["class.primary-bridge-switch"]},
            point(),
        )


# -- stress sets ------------------------------------------------------------------------------


def test_stress_set_worst_case_and_weighted_mean(repo):
    stress_set = aipe_core.load_stress_set(CORE / "dab-10kw/component-stress-set.json")
    realisation = {
        "class.primary-bridge-switch": Realisation(repo.get("wolfspeed_c3m0075120k")),
        "class.secondary-bridge-switch": Realisation(repo.get("wolfspeed_c3m0030090k")),
    }
    result = evaluate_set(stress_set, realisation, point())
    totals = {m.member_id: m.loss.total_loss for m in result.members}
    assert result.worst_member == "member.rated"
    assert result.worst_total_loss == max(totals.values())
    assert result.weight_basis == "time"
    expected = 0.3 * totals["member.rated"] + 0.7 * totals["member.half-load"]
    assert result.weighted_mean_loss == pytest.approx(expected, rel=1e-12)
    assert totals["member.half-load"] < result.weighted_mean_loss < totals["member.rated"]
    assert set(result.worst_by_class) == set(realisation)
    assert result.complete and result.notes == ()


def test_cli_accepts_a_stress_document_and_a_set(tmp_path):
    def run(*args):
        out = tmp_path / "out.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "aipe_devices.cli",
                "switch-losses",
                *args,
                "--output",
                str(out),
            ],
            capture_output=True,
            text=True,
            cwd=ROOT,
            check=True,
        )
        return json.loads(out.read_text(encoding="utf-8"))

    single = run(
        *("--stress", str(CORE / "inverter-100kw/component-stress.json")),
        *("--device wolfspeed_c3m0016120k --parallel 4 --tj 398.15 --profile 12").split(),
    )
    assert single["schema"] == "aipe-switch-loss-evaluation/0.1"
    assert single["input_kind"] == "component-stress"
    entry = single["result"]["classes"][0]
    assert entry["result"]["n_parallel"] == 4 and len(entry["positions"]) == 6
    assert len(entry["result"]["profile"]) == 12
    group = run(
        *("--stress", str(CORE / "dab-10kw/component-stress-set.json")),
        *("--assign class.primary-bridge-switch=wolfspeed_c3m0075120k").split(),
        *("--assign class.secondary-bridge-switch=wolfspeed_c3m0030090k:2 --tj 398.15").split(),
    )
    assert group["input_kind"] == "component-stress-set"
    assert group["result"]["worst_member"] == "member.rated"
    assert group["result"]["members"][0]["loss"]["classes"][1]["result"]["n_parallel"] == 2


# -- hand-over to a thermal model -------------------------------------------------------------


def test_thermal_handover_is_per_device_over_temperature(repo, inverter):
    from aipe_devices.services.loss.document import thermal_handover

    device = repo.get("wolfspeed_cbb021m12fm3")
    temperatures = (298.15, 398.15, 448.15)
    handover = thermal_handover(
        inverter, Realisation(device, 3), temperatures, windows=12, gate_resistance_on=2.5
    )
    assert handover["schema"] == "aipe-device-loss-handover/0.1"
    (entry,) = handover["classes"]
    assert (
        entry["n_parallel"] == 3 and len(entry["positions"]) == 6 and entry["groups"] == ["bridge"]
    )
    profile = entry["loss"]["profile_at_tj"]
    assert profile["period_s"] == 0.02
    assert [row["tj_C"] for row in profile["rows"]] == pytest.approx([25.0, 125.0, 175.0])
    assert all(len(row["power_W"]) == 12 for row in profile["rows"])
    # Per device: a third of the position loss evaluated directly.
    position = SwitchLossEvaluator(
        inverter.switch_classes["class.bridge-switch"], n_parallel=3
    ).evaluate_detailed(
        device=device, operating_point=point(gate_resistance_on=2.5), profile_windows=12
    )
    mean = sum(profile["rows"][1]["power_W"]) / 12
    assert mean == pytest.approx(position.total_loss / 3, rel=1e-9)
    assert "reverse_recovery_not_included" in entry["flags"]
    means = [sum(row["power_W"]) for row in profile["rows"]]
    assert means == sorted(means)  # hotter junction, higher loss
    table = thermal_handover(inverter, Realisation(device, 3), temperatures)
    rows = table["classes"][0]["loss"]["power_W_at_tj"]
    assert rows[1]["power_W"] == pytest.approx(mean, rel=1e-9)


def test_thermal_handover_skips_temperatures_outside_the_tables(repo, inverter):
    from aipe_devices.services.loss.document import thermal_handover

    device = repo.get("wolfspeed_cbb021m12fm3")
    handover = thermal_handover(inverter, Realisation(device, 3), (398.15, 600.0))
    entry = handover["classes"][0]
    assert [row["tj_C"] for row in entry["loss"]["power_W_at_tj"]] == pytest.approx([125.0])
    assert entry["skipped"][0]["tj_C"] == pytest.approx(326.85)
    assert "outside the source envelope" in entry["skipped"][0]["reason"]
