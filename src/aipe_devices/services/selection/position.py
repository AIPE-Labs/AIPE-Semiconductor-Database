"""Device screening checks for one switch position, independent of the topology.

A position is described by a :class:`Requirement` (voltage, current, switching events).
Candidates are judged by (1) a data-confidence tier and (2) the estimated loss at the
evaluation junction temperature. Tier A devices carry canonical manufacturer tensors;
tier B devices only have datasheet points, which are scaled linearly in voltage and
current and flagged as estimates; tier C devices lack a rating or a loss term and are
never ranked. Tiers are never interleaved, so an incomplete dataset cannot outrank
complete evidence by looking cheap. ``n`` devices in parallel share the position
current equally. Evaluation layer: reads device records, writes nothing.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from aipe_devices.domain.base import Model
from aipe_devices.domain.device import PowerSemiconductorDevice
from aipe_devices.importers.datasheet import CandidateImport
from aipe_devices.services.loss.switch import Event
from aipe_devices.services.thermal import FixedPointResult, electro_thermal_fixed_point

Tier = Literal["A_canonical_tensors", "B_datasheet_points", "C_insufficient"]
Evidence = Literal["canonical_tensor", "datasheet_point", "missing"]


class ScreeningSettings(Model):
    junction_temperature: float = Field(default=398.15, gt=0)
    gate_resistance_on: float | None = Field(default=2.0, ge=0)
    gate_resistance_off: float | None = Field(default=2.0, ge=0)
    gate_voltage_on: float | None = 15.0
    gate_voltage_off: float | None = -4.0
    derating_limit: float = Field(default=0.70, gt=0, le=1)
    rth_case_to_sink: float = Field(ge=0)
    rth_sink_to_ambient: float = Field(ge=0)
    ambient_temperature: float = Field(default=313.15, gt=0)
    design_tj_limit: float = Field(default=398.15, gt=0)
    allow_extrapolation: bool = False


class LossEstimate(Model):
    evidence: Evidence
    conduction: float | None = None
    turn_off: float | None = None
    turn_on: float | None = None
    total: float | None = None
    complete: bool = False
    method: str
    flags: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    coverage_gaps: tuple[str, ...] = ()


class ElectricalCheck(Model):
    vds_rating: float | None = None
    voltage_utilisation: float | None = None
    derating_pass: bool | None = None
    id_rating: float | None = None
    id_rating_condition: str | None = None
    rms_current_margin: float | None = None
    peak_current_margin: float | None = None
    current_pass: bool | None = None
    flags: tuple[str, ...] = ()


class ThermalCheck(Model):
    rth_junction_to_case: float | None = None
    rth_source: str | None = None
    rth_total: float | None = None
    tj_at_fixed_loss: float | None = None
    headroom_to_design_limit: float | None = None
    tj_max_rating: float | None = None
    headroom_to_rating: float | None = None
    fixed_point: FixedPointResult | None = None
    flags: tuple[str, ...] = ()


class Confidence(Model):
    score: float = Field(ge=0, le=1)
    tier: Tier
    components: dict[str, float]
    reasons: tuple[str, ...]


class DevicePool(Model):
    """One manufacturer/part with optional canonical and candidate evidence."""

    manufacturer: str
    part_number: str
    canonical: PowerSemiconductorDevice | None = None
    candidate: CandidateImport | None = None

    @property
    def label(self):
        return f"{self.manufacturer} {self.part_number}"


def build_pool(candidates, canonical_repository=None, extra_canonical_ids=()):
    """Merge candidate records with their linked canonical records by identity."""
    pool = {}
    for item in candidates:
        canonical = None
        link = item.dossier.canonical_link
        if link is not None and canonical_repository is not None:
            canonical = canonical_repository.get(link.device_id)
        key = (item.device.identity.manufacturer.lower(), item.device.identity.part_number.lower())
        pool[key] = DevicePool(
            manufacturer=item.device.identity.manufacturer,
            part_number=item.device.identity.part_number,
            canonical=canonical,
            candidate=item,
        )
    for device_id in extra_canonical_ids:
        device = canonical_repository.get(device_id)
        key = (device.identity.manufacturer.lower(), device.identity.part_number.lower())
        if key in pool:
            pool[key] = pool[key].model_copy(update={"canonical": device})
        else:
            pool[key] = DevicePool(
                manufacturer=device.identity.manufacturer,
                part_number=device.identity.part_number,
                canonical=device,
            )
    return tuple(pool.values())


def _tj_interpolate(points, tj, flags, label):
    """Linear interpolation between datasheet temperature points; never beyond them."""
    points = sorted(points, key=lambda p: p[0])
    if len(points) == 1 or tj <= points[0][0] or tj >= points[-1][0]:
        nearest = min(points, key=lambda p: abs(p[0] - tj))
        if abs(nearest[0] - tj) > 1e-9:
            flags.append(
                f"{label}:nearest_datasheet_temperature_{nearest[0] - 273.15:.0f}degC_used"
            )
        return nearest[1]
    for (t0, v0), (t1, v1) in zip(points, points[1:]):
        if t0 <= tj <= t1:
            flags.append(
                f"{label}:linear_in_tj_between_{t0 - 273.15:.0f}_and_{t1 - 273.15:.0f}degC"
            )
            return v0 + (v1 - v0) * (tj - t0) / (t1 - t0)
    return points[-1][1]


def _group_rds_on(device, settings):
    records = [r for r in device.conduction.scalars if r.name == "rds_on"]
    typical = [r for r in records if str(r.statistic) in {"typical", "unspecified"}]
    pool = typical or records
    groups = {}
    for r in pool:
        if r.condition.junction_temperature is None:
            continue
        key = (
            r.condition.gate_voltage_on.value if r.condition.gate_voltage_on else None,
            r.condition.drain_current.value if r.condition.drain_current else None,
        )
        groups.setdefault(key, []).append(r)
    if not groups:
        return None, ()

    def preference(item):
        key, members = item
        vgs_match = settings.gate_voltage_on is not None and key[0] == settings.gate_voltage_on
        return (
            len({m.condition.junction_temperature.value for m in members}),
            vgs_match,
            key[0] or 0,
        )

    key, members = max(groups.items(), key=preference)
    return members, key


def _datasheet_energy(device, metric, settings, vdc):
    records = [r for r in device.switching.scalars if r.name == metric]
    if not records:
        return None
    body = [
        r for r in records if any(f.startswith("freewheeling:body_diode") for f in r.quality.flags)
    ]
    pool = body or records
    groups = {}
    for r in pool:
        c = r.condition
        key = (
            c.dc_bus_voltage.value if c.dc_bus_voltage else None,
            c.drain_current.value if c.drain_current else None,
            c.gate_resistance_off.value if c.gate_resistance_off else None,
            c.gate_voltage_off.value if c.gate_voltage_off else None,
        )
        groups.setdefault(key, []).append(r)

    def preference(item):
        key, members = item
        voltage_distance = abs((key[0] or 0) - vdc)
        return (len(members), -voltage_distance)

    key, members = max(groups.items(), key=preference)
    return members


@dataclass(frozen=True)
class Requirement:
    """What a switch position demands of a device, whatever produced the stress."""

    label: str
    reference_voltage: float  # voltage of the position, for datasheet scaling
    peak_voltage: float  # highest off-state voltage, for the derating check
    current_rms: float  # of the position
    current_peak: float  # largest absolute current of the position
    turn_off: tuple[Event, ...]
    turn_on: tuple[Event, ...]
    all_turn_on_soft: bool
    mean_power: Callable[[float], float]  # energy summed over the stress window -> W


def electrical_check(settings, pool: DevicePool, req: "Requirement", n: int = 1) -> ElectricalCheck:
    """Voltage derating against the blocking voltage; current rating of ``n`` devices against the position current."""
    flags = []
    device = pool.candidate.device if pool.candidate else None
    ratings = list(device.ratings) if device else []
    vds = [r for r in ratings if r.name == "vds_max"]
    ids = [r for r in ratings if r.name == "id_max"]
    check = {}
    if vds:
        rating = vds[0].quantity.value
        utilisation = req.peak_voltage / rating
        check.update(
            vds_rating=rating,
            voltage_utilisation=utilisation,
            derating_pass=utilisation <= settings.derating_limit,
        )
        flags.extend(
            f for f in vds[0].quality.flags if f.startswith("basis:") and "manufacturer" not in f
        )
    else:
        flags.append("vds_rating_unavailable")
    if ids:

        def condition_distance(r):
            tc = r.condition.case_temperature
            return abs(tc.value - 373.15) if tc else 1e9

        chosen = min(ids, key=condition_distance)
        tc = chosen.condition.case_temperature
        ext = {e.name: e.quantity.value for e in chosen.condition.extensions}
        if tc:
            condition = f"TC {tc.value - 273.15:.0f} degC"
        elif "heatsink_temperature" in ext:
            condition = f"heatsink {ext['heatsink_temperature'] - 273.15:.0f} degC"
        else:
            condition = "conditions not stated"
        rating = chosen.quantity.value
        rms = req.current_rms / n
        peak = req.current_peak / n
        check.update(
            id_rating=rating,
            id_rating_condition=condition,
            rms_current_margin=rating / rms if rms else None,
            peak_current_margin=rating / peak if peak else None,
            current_pass=rating >= rms,
        )
        if peak and rating < peak:
            flags.append("continuous_rating_below_peak_current")
        if "conditions_not_stated" in chosen.quality.flags:
            flags.append("id_rating_conditions_not_stated")
    else:
        flags.append("id_rating_unavailable")
    return ElectricalCheck(**check, flags=tuple(flags))


def datasheet_loss(settings, device, req: "Requirement", tj: float, n: int = 1) -> LossEstimate:
    """Datasheet-point estimate of the position loss with ``n`` devices sharing the current."""
    vdc = req.reference_voltage
    flags = []
    gaps = []
    evidence_ids = []
    rds_points, key = _group_rds_on(device, settings)
    conduction = None
    if rds_points:
        points = [(r.condition.junction_temperature.value, r.quantity.value) for r in rds_points]
        resistance = _tj_interpolate(points, tj, flags, "rds_on")
        conduction = n * resistance * (req.current_rms / n) ** 2
        evidence_ids.extend(r.id for r in rds_points)
        flags.append("conduction:rds_on_times_irms_squared")
        if (
            key[0] is not None
            and settings.gate_voltage_on is not None
            and key[0] != settings.gate_voltage_on
        ):
            flags.append(f"rds_on_at_vgs_{key[0]:g}V_not_{settings.gate_voltage_on:g}V")
        if max(t for t, _ in points) < tj:
            gaps.append("rds_on at the evaluation temperature (hot value not printed)")
    else:
        gaps.append("rds_on with junction-temperature condition")
    turn_off = None
    off_points = _datasheet_energy(device, "Eoff", settings, vdc)
    if off_points:
        ref = off_points[0].condition
        energies = []
        scaled = [
            (
                r.condition.junction_temperature.value
                if r.condition.junction_temperature
                else None,
                r.quantity.value,
            )
            for r in off_points
        ]
        with_tj = [(t, e) for t, e in scaled if t is not None]
        if with_tj:
            base = _tj_interpolate(with_tj, tj, flags, "Eoff")
        else:
            base = scaled[0][1]
            flags.append("Eoff:datasheet_point_without_junction_temperature")
        v_ref = ref.dc_bus_voltage.value if ref.dc_bus_voltage else None
        i_ref = ref.drain_current.value if ref.drain_current else None
        if not v_ref or not i_ref:
            gaps.append("Eoff test voltage/current")
        else:
            for event in req.turn_off:
                soft = event.current <= 0 if event.soft is None else event.soft
                if soft:
                    energies.append(0.0)
                    continue
                voltage = vdc if event.voltage is None else event.voltage
                energies.append(
                    n * base * (voltage / v_ref) * (max(event.current, 0.0) / n / i_ref)
                )
            turn_off = req.mean_power(sum(energies))
            flags.append(
                f"Eoff:datasheet_point_linear_scaling_from_{v_ref:g}V_{i_ref:g}A_to_{vdc:g}V_"
                f"{max(e.current for e in req.turn_off) / n:.1f}A"
            )
            rg = ref.gate_resistance_off.value if ref.gate_resistance_off else None
            if (
                rg is not None
                and settings.gate_resistance_off is not None
                and abs(rg - settings.gate_resistance_off) > 0.5 * settings.gate_resistance_off
            ):
                flags.append(
                    f"Eoff:datasheet_rg_{rg:g}Ohm_differs_from_requested_{settings.gate_resistance_off:g}Ohm_no_scaling"
                )
            if abs(v_ref - vdc) > 0.2 * vdc:
                flags.append("Eoff:test_voltage_differs_by_more_than_20_percent")
            evidence_ids.extend(r.id for r in off_points)
    else:
        gaps.append("Eoff datasheet point")
    turn_on = None
    if req.all_turn_on_soft:
        turn_on = 0.0
        flags.append("turn_on:zvs_assumed_lossless_from_current_condition")
    else:
        on_points = _datasheet_energy(device, "Eon", settings, vdc)
        if on_points:
            ref = on_points[0].condition
            v_ref = ref.dc_bus_voltage.value if ref.dc_bus_voltage else None
            i_ref = ref.drain_current.value if ref.drain_current else None
            scaled = [
                (
                    r.condition.junction_temperature.value
                    if r.condition.junction_temperature
                    else None,
                    r.quantity.value,
                )
                for r in on_points
            ]
            with_tj = [(t, e) for t, e in scaled if t is not None]
            base = _tj_interpolate(with_tj, tj, flags, "Eon") if with_tj else scaled[0][1]
            if v_ref and i_ref:
                energies = [
                    0.0
                    if event.soft
                    else n
                    * base
                    * ((vdc if event.voltage is None else event.voltage) / v_ref)
                    * (max(event.current, 0.0) / n / i_ref)
                    for event in req.turn_on
                ]
                turn_on = req.mean_power(sum(energies))
                flags.append("Eon:datasheet_point_linear_scaling")
                evidence_ids.extend(r.id for r in on_points)
            else:
                gaps.append("Eon test voltage/current")
        else:
            gaps.append("Eon datasheet point (hard turn-on)")
    complete = conduction is not None and turn_off is not None and turn_on is not None
    total = sum(v for v in (conduction, turn_off, turn_on) if v is not None) if complete else None
    return LossEstimate(
        evidence="datasheet_point",
        conduction=conduction,
        turn_off=turn_off,
        turn_on=turn_on,
        total=total,
        complete=complete,
        method="Datasheet points: Rds(on)(Tj) * I_rms^2; Eoff/Eon scaled linearly in V and I "
        "from the printed test point, interpolated linearly in Tj where two temperatures "
        "are printed; no gate-resistance scaling",
        flags=tuple(flags),
        evidence_ids=tuple(evidence_ids),
        coverage_gaps=tuple(gaps),
    )


def thermal_check(
    settings, evaluator, pool, loss_total, loss_at, tj_eval, n: int = 1
) -> ThermalCheck:
    """Steady junction temperature of one device. ``loss_total`` is the position loss.

    With ``n`` devices each carries ``loss_total / n`` through its own junction-to-case and
    case-to-sink resistance, and the position's heat sink carries the whole position loss.
    """
    s = settings
    flags = []
    rth = None
    source = None
    if pool.canonical is not None and pool.canonical.thermal:
        network = pool.canonical.thermal[0]
        rth = evaluator.steady_state_resistance(network).value
        source = f"cauer_network:{network.id}"
    elif pool.candidate is not None:
        parasitics = pool.candidate.device.package.parasitics
        jc = [r for r in parasitics if r.name == "rth_jc"]
        jhs = [r for r in parasitics if r.name == "rth_jhs"]
        if jc:
            typical = [r for r in jc if str(r.statistic) in {"typical", "unspecified"}] or jc
            rth = typical[0].quantity.value
            source = f"datasheet_scalar:{typical[0].id} ({typical[0].statistic})"
            if any(str(r.statistic) == "maximum" for r in jc):
                flags.append(f"rth_jc_maximum_available:{max(r.quantity.value for r in jc):g}")
        elif jhs:
            rth = jhs[0].quantity.value
            source = f"datasheet_scalar_junction_to_heatsink:{jhs[0].id}"
            flags.append("rth_jhs_includes_tim; case-to-sink resistance not added")
    tj_max = None
    if pool.candidate is not None:
        ratings = [r for r in pool.candidate.device.ratings if r.name == "tj_max"]
        if ratings:
            tj_max = ratings[0].quantity.value
    check = {"rth_junction_to_case": rth, "rth_source": source, "tj_max_rating": tj_max}
    if rth is None:
        flags.append("thermal_resistance_unavailable")
        return ThermalCheck(**check, flags=tuple(flags))
    case_to_sink = 0.0 if source and "junction_to_heatsink" in source else s.rth_case_to_sink
    total = rth + case_to_sink + s.rth_sink_to_ambient
    check["rth_total"] = total if n == 1 else (rth + case_to_sink) / n + s.rth_sink_to_ambient
    if loss_total is not None:
        if n == 1:
            tj = s.ambient_temperature + loss_total * total
        else:
            tj = (
                s.ambient_temperature
                + loss_total / n * (rth + case_to_sink)
                + loss_total * s.rth_sink_to_ambient
            )
        check["tj_at_fixed_loss"] = tj
        check["headroom_to_design_limit"] = s.design_tj_limit - tj
        if tj_max is not None:
            check["headroom_to_rating"] = tj_max - tj
        if loss_at is not None:
            check["fixed_point"] = electro_thermal_fixed_point(
                loss_at,
                rth_junction_to_sink=total,
                sink_temperature=s.ambient_temperature,
                tj_initial=tj_eval,
                tolerance=0.05,
                relaxation=0.7,
                tj_limit=(tj_max or 473.15) + 50,
            )
    return ThermalCheck(**check, flags=tuple(flags))


def confidence_of(pool, electrical, loss, thermal) -> Confidence:
    """Data-confidence score and tier of one assessment; independent of the stress."""
    reasons = []
    components = {}
    ratings = 0.0
    if electrical.vds_rating is not None:
        ratings += 0.5
    else:
        reasons.append("no VDS rating")
    if electrical.id_rating is not None:
        ratings += 0.25
    if thermal.tj_max_rating is not None:
        ratings += 0.25
    if any(f.startswith("basis:third_party") for f in electrical.flags):
        ratings *= 0.8
        reasons.append("ratings cited by a third party, not read from the datasheet")
    components["ratings"] = ratings
    if loss.evidence == "canonical_tensor":
        components["conduction"] = 1.0 if loss.conduction is not None else 0.0
        switching = 1.0 if loss.turn_off is not None else 0.0
        if any("rg_dependence_unavailable" in f for f in loss.flags):
            switching -= 0.15
            reasons.append("no gate-resistance dependence in the switching tensor")
        if any("table_reference_used" in f for f in loss.flags):
            switching -= 0.15
        components["switching"] = max(switching, 0.0)
        reasons.append("manufacturer PLECS tensors (unreviewed model data, not measurements)")
    elif loss.evidence == "datasheet_point":
        conduction = 0.0
        if loss.conduction is not None:
            conduction = 0.7 if any("linear_in_tj" in f for f in loss.flags) else 0.35
            if conduction < 0.5:
                reasons.append("Rds(on) at the evaluation temperature is not printed")
        components["conduction"] = conduction
        switching = 0.0
        if loss.turn_off is not None:
            switching = 0.6
            if any("Eoff:nearest" in f or "without_junction_temperature" in f for f in loss.flags):
                switching -= 0.1
            if any("more_than_20_percent" in f for f in loss.flags):
                switching -= 0.1
            if any("no_scaling" in f for f in loss.flags):
                switching -= 0.1
            reasons.append("switching energies are datasheet points scaled linearly in V and I")
        else:
            reasons.append("no Eoff datasheet point")
        components["switching"] = max(switching, 0.0)
    else:
        components["conduction"] = 0.0
        components["switching"] = 0.0
        reasons.append("no loss evidence")
    if thermal.rth_source is None:
        components["thermal"] = 0.0
        reasons.append("no thermal resistance")
    elif thermal.rth_source.startswith("cauer"):
        components["thermal"] = 1.0
    elif "junction_to_heatsink" in thermal.rth_source:
        components["thermal"] = 0.6
    else:
        components["thermal"] = 0.7 if any("maximum_available" in f for f in thermal.flags) else 0.6
    capacitance = 0.0
    if pool.candidate is not None:
        names = {r.name for r in pool.candidate.device.capacitance.scalars}
        if "coss" in names:
            capacitance = 1.0 if "Eoss" in names else 0.6
    if capacitance == 0.0:
        reasons.append("no Coss/Eoss evidence for charge-based ZVS checks")
    components["capacitance"] = capacitance
    components["measured_evidence"] = 0.0
    weights = {
        "ratings": 0.15,
        "conduction": 0.25,
        "switching": 0.30,
        "thermal": 0.15,
        "capacitance": 0.10,
        "measured_evidence": 0.05,
    }
    score = sum(weights[k] * components[k] for k in weights)
    if electrical.vds_rating is None or not loss.complete:
        tier = "C_insufficient"
    elif loss.evidence == "canonical_tensor":
        tier = "A_canonical_tensors"
    else:
        tier = "B_datasheet_points"
    return Confidence(
        score=round(min(max(score, 0.0), 1.0), 4),
        tier=tier,
        components=components,
        reasons=tuple(reasons),
    )


# -- screening of a Component Stress document ---------------------------------------------

POSITION_SCHEMA = "aipe-position-screening/0.1"
RANKING_RULE = (
    "For each device the smallest number in parallel that passes every gate (voltage "
    "derating, current rating, tensor envelope, junction-temperature headroom) is used. "
    "Eligible realisations are sorted by confidence tier (A before B), then by the loss of "
    "the position. More devices in parallel would lower the loss further: the count is the "
    "minimum that qualifies, not an optimum. Tier B values are datasheet-point estimates "
    "and are not comparable with tier A tensor evaluations."
)


class PositionAssessment(Model):
    candidate_id: str | None
    canonical_id: str | None
    manufacturer: str
    part_number: str
    package: str | None
    integration: str
    symmetry_class: str
    n_parallel: int
    devices_in_class: int
    electrical: ElectricalCheck
    loss: LossEstimate
    loss_per_device: float | None
    thermal: ThermalCheck
    confidence: Confidence
    eligible: bool
    rank: int | None = None
    attempts: tuple[str, ...] = ()
    weighted_mean_loss: float | None = None
    reasons: tuple[str, ...]


class ClassScreening(Model):
    symmetry_class: str
    positions: tuple[str, ...]
    groups: tuple[str, ...]
    screened_member: str | None = None
    stress: dict
    ranked: tuple[PositionAssessment, ...]
    excluded: tuple[PositionAssessment, ...]
    ranking_rule: str = RANKING_RULE


class PositionScreeningReport(Model):
    screening_schema: str = Field(default=POSITION_SCHEMA, alias="schema")
    settings: ScreeningSettings
    parallel_options: tuple[int, ...]
    stress_id: str
    topology_label: str | None
    classes: tuple[ClassScreening, ...]
    pool: tuple[str, ...]
    notes: tuple[str, ...]

    model_config = {
        "extra": "forbid",
        "frozen": True,
        "allow_inf_nan": False,
        "populate_by_name": True,
    }


def requirement_from_core(stress, label: str | None = None) -> Requirement:
    """The demand of a position from an ``aipe_core.SwitchStress``."""

    def events(kind):
        return tuple(
            Event(current=e.current, voltage=e.voltage, soft=e.commutation == "soft", time=e.time)
            for e in stress.events_of(kind)
        )

    turn_on = events("turn_on")
    return Requirement(
        label=label or stress.symmetry_class,
        reference_voltage=stress.blocking_voltage,
        peak_voltage=stress.blocking_voltage,
        current_rms=stress.current_rms(),
        current_peak=max(abs(stress.current_peak_forward()), abs(stress.current_peak_reverse())),
        turn_off=events("turn_off"),
        turn_on=turn_on,
        all_turn_on_soft=bool(turn_on) and all(e.soft for e in turn_on),
        mean_power=lambda energy: energy / stress.period,
    )


class PositionScreening:
    """Screen devices for every switch class of a Component Stress document or set.

    The number of devices in parallel is a search variable: ``parallel_options`` are
    tried in ascending order for each device. The topology label is never read.
    """

    def __init__(self, settings: ScreeningSettings, parallel_options=(1, 2, 3, 4, 6, 8)):
        from aipe_devices.services.thermal import ThermalEvaluator

        options = tuple(sorted(set(int(n) for n in parallel_options)))
        if not options or options[0] < 1:
            raise ValueError("parallel_options must be positive integers")
        self.settings = settings
        self.parallel_options = options
        self.thermal = ThermalEvaluator()

    # -- losses ------------------------------------------------------------------------
    def _operating_point(self, tj, with_gate_resistance=True):
        from aipe_devices.services.loss.switch import operating_point

        s = self.settings
        return operating_point(
            junction_temperature=tj,
            gate_resistance_on=s.gate_resistance_on if with_gate_resistance else None,
            gate_resistance_off=s.gate_resistance_off if with_gate_resistance else None,
            gate_voltage_on=s.gate_voltage_on,
            gate_voltage_off=s.gate_voltage_off,
        )

    def canonical_loss(self, device, stress, tj, n):
        from aipe_devices.services.interpolation import EnvelopePolicy
        from aipe_devices.services.loss.switch import SwitchLossEvaluator

        evaluator = SwitchLossEvaluator(
            stress,
            n_parallel=n,
            policy=EnvelopePolicy(allow_extrapolation=self.settings.allow_extrapolation),
        )
        try:
            return evaluator.evaluate_detailed(
                device=device, operating_point=self._operating_point(tj)
            ), []
        except ValueError as exc:
            if "PLECS model range" not in str(exc):
                raise
            flags = [f"gate_resistance_outside_model_range_table_reference_used: {exc}"]
            return evaluator.evaluate_detailed(
                device=device, operating_point=self._operating_point(tj, False)
            ), flags

    def _loss(self, pool, stress, req, tj, n, derating_pass) -> tuple[LossEstimate, list[str]]:
        reasons = []
        has_tensors = bool(
            pool.canonical is not None
            and pool.canonical.switching.curves
            and pool.canonical.conduction.curves
        )
        recovery = len(stress.events_of("reverse_recovery", "hard")) + len(
            stress.events_of("reverse_recovery", "unknown")
        )
        recovery_gap = (
            (f"reverse_recovery_energy ({recovery} events per period, not evaluated)",)
            if recovery
            else ()
        )
        if derating_pass is False:
            return LossEstimate(
                evidence="canonical_tensor"
                if has_tensors
                else ("datasheet_point" if pool.candidate else "missing"),
                method="not evaluated: the device fails the voltage derating gate",
                flags=("not_evaluated_derating_failed",),
            ), reasons
        if has_tensors:
            try:
                result, flags = self.canonical_loss(pool.canonical, stress, tj, n)
            except ValueError as exc:
                reasons.append(f"Loss not evaluated with {n} in parallel: {exc}")
                return LossEstimate(
                    evidence="canonical_tensor",
                    method=f"tensor evaluation failed: {exc}",
                    flags=("tensor_envelope_violation",),
                    coverage_gaps=("operating point outside the manufacturer tensor envelope",),
                ), reasons
            parts = result.breakdown()
            primary = [parts.get(k) for k in ("conduction_loss", "turn_off_loss", "turn_on_loss")]
            loss = LossEstimate(
                evidence="canonical_tensor",
                conduction=primary[0],
                turn_off=primary[1],
                turn_on=primary[2],
                total=result.total_loss,
                complete=all(v is not None for v in primary),
                method=f"SwitchLossEvaluator on canonical tensors, {n} in parallel",
                flags=tuple(dict.fromkeys(flags + [f for c in result.components for f in c.flags])),
                evidence_ids=tuple(result.evidence_origins),
                coverage_gaps=tuple(
                    dict.fromkeys(
                        f"{c.quantity} ({c.status})" for c in result.coverage if c.status != "exact"
                    )
                ),
            )
            if loss.complete:
                reasons.append(
                    f"Position loss from canonical tensors at {tj - 273.15:.0f} degC with {n} in "
                    f"parallel: conduction {loss.conduction:.2f} W, turn-off {loss.turn_off:.2f} W, "
                    f"turn-on {loss.turn_on:.2f} W"
                )
            return loss, reasons
        if pool.candidate is not None:
            loss = datasheet_loss(self.settings, pool.candidate.device, req, tj, n)
            loss = loss.model_copy(update={"coverage_gaps": loss.coverage_gaps + recovery_gap})
            if loss.complete:
                reasons.append(
                    f"Datasheet-point estimate at {tj - 273.15:.0f} degC with {n} in parallel: "
                    f"conduction {loss.conduction:.2f} W, turn-off {loss.turn_off:.2f} W, turn-on "
                    f"{loss.turn_on:.2f} W (linear V/I scaling; flagged estimate)"
                )
            else:
                reasons.append(f"Loss estimate incomplete: missing {', '.join(loss.coverage_gaps)}")
            return loss, reasons
        reasons.append("No loss evidence")
        return LossEstimate(evidence="missing", method="no evidence"), reasons

    # -- one device, one count -----------------------------------------------------------
    def assess(self, pool: DevicePool, class_id, stress, positions: int, n: int):
        s = self.settings
        tj = s.junction_temperature
        req = requirement_from_core(stress, class_id)
        reasons = []
        electrical = electrical_check(s, pool, req, n)
        if electrical.derating_pass is not None:
            reasons.append(
                f"VDS utilisation {electrical.voltage_utilisation:.1%} "
                f"{'<=' if electrical.derating_pass else '>'} {s.derating_limit:.0%} of "
                f"{electrical.vds_rating:g} V"
            )
        else:
            reasons.append("No VDS rating available; derating cannot be checked")
        if electrical.id_rating is not None:
            reasons.append(
                f"Continuous current rating {electrical.id_rating:g} A "
                f"({electrical.id_rating_condition}) vs {req.current_rms / n:.2f} A rms per device "
                f"with {n} in parallel (margin {electrical.rms_current_margin:.2f})"
            )
        loss, loss_reasons = self._loss(pool, stress, req, tj, n, electrical.derating_pass)
        reasons.extend(loss_reasons)
        thermal = thermal_check(s, self.thermal, pool, loss.total, None, tj, n)
        if thermal.tj_at_fixed_loss is not None:
            reasons.append(
                f"Tj {thermal.tj_at_fixed_loss - 273.15:.1f} degC at {loss.total / n:.2f} W per "
                f"device; headroom to the {s.design_tj_limit - 273.15:.0f} degC design limit "
                f"{thermal.headroom_to_design_limit:.1f} K"
            )
        else:
            reasons.append(
                "Junction temperature not estimated (missing loss or thermal resistance)"
            )
        confidence = confidence_of(pool, electrical, loss, thermal)
        eligible = bool(
            electrical.derating_pass
            and (electrical.current_pass is not False)
            and loss.complete
            and confidence.tier != "C_insufficient"
            and (thermal.headroom_to_design_limit is None or thermal.headroom_to_design_limit > 0)
        )
        failure = None
        if electrical.derating_pass is False:
            failure = "voltage derating limit exceeded"
        elif electrical.current_pass is False:
            failure = "continuous current rating below the rms current per device"
        elif "tensor_envelope_violation" in loss.flags:
            failure = "device current outside the manufacturer tensor envelope"
        elif thermal.headroom_to_design_limit is not None and thermal.headroom_to_design_limit <= 0:
            failure = "no junction-temperature headroom at the design limit"
        elif confidence.tier == "C_insufficient":
            failure = "insufficient evidence (" + "; ".join(confidence.reasons) + ")"
        if failure:
            reasons.append(("Unranked: " if "insufficient" in failure else "Excluded: ") + failure)
        device = pool.candidate.device if pool.candidate else pool.canonical
        return PositionAssessment(
            candidate_id=pool.candidate.device.device_id if pool.candidate else None,
            canonical_id=pool.canonical.device_id if pool.canonical else None,
            manufacturer=pool.manufacturer,
            part_number=pool.part_number,
            package=(pool.candidate.device.package.name if pool.candidate else None)
            or (pool.canonical.package.name if pool.canonical else None),
            integration=device.classification.integration,
            symmetry_class=class_id,
            n_parallel=n,
            devices_in_class=n * positions,
            electrical=electrical,
            loss=loss,
            loss_per_device=None if loss.total is None else loss.total / n,
            thermal=thermal,
            confidence=confidence,
            eligible=eligible,
            reasons=tuple(reasons),
        ), failure

    def search(self, pool: DevicePool, class_id, stress, positions: int) -> PositionAssessment:
        """The smallest parallel count that qualifies; the last attempt when none does."""
        attempts = []
        last = None
        for n in self.parallel_options:
            assessment, failure = self.assess(pool, class_id, stress, positions, n)
            last = assessment
            if assessment.eligible:
                break
            attempts.append(f"{n} in parallel: {failure}")
            if failure and ("derating" in failure or "insufficient" in failure):
                break  # more devices in parallel cannot change this
        return last.model_copy(update={"attempts": tuple(attempts)})

    # -- documents and sets --------------------------------------------------------------
    def _screen_class(self, class_id, stress, slots, pool, member_id=None, score=None):
        from aipe_devices.services.loss.switch import position_from_core

        assessments = [self.search(p, class_id, stress, len(slots)) for p in pool]
        if score is not None:
            assessments = [
                a.model_copy(update={"weighted_mean_loss": score(p, a)}) if a.eligible else a
                for p, a in zip(pool, assessments)
            ]
        eligible = sorted(
            (a for a in assessments if a.eligible), key=lambda a: (a.confidence.tier, a.loss.total)
        )
        return ClassScreening(
            symmetry_class=class_id,
            positions=tuple(slot.id for slot in slots),
            groups=tuple(dict.fromkeys(slot.group for slot in slots if slot.group)),
            screened_member=member_id,
            stress=position_from_core(stress).summary,
            ranked=tuple(a.model_copy(update={"rank": k + 1}) for k, a in enumerate(eligible)),
            excluded=tuple(a for a in assessments if not a.eligible),
        )

    def _notes(self, extra=()):
        return (
            "Confidence tiers are never interleaved in the ranking; datasheet-point estimates "
            "(tier B) are flagged and not comparable with canonical tensor evaluations (tier A).",
            "Soft events cost no switching energy; where the stress decides softness from the "
            "current direction only, a charge-based verification needs Coss/Eoss evidence.",
            "Reverse-recovery events are not evaluated for any device: the records carry no "
            "recovery energy.",
            "The junction temperature is estimated at the fixed evaluation loss; the "
            "electro-thermal loop is not part of this screening.",
            "With several devices in parallel the current is assumed to share equally.",
            "All evidence is manufacturer model or datasheet data; no laboratory measurement "
            "backs any ranking.",
            *extra,
        )

    def screen_document(self, document, pool: tuple[DevicePool, ...]) -> PositionScreeningReport:
        classes = tuple(
            self._screen_class(class_id, stress, document.members(class_id), pool)
            for class_id, stress in document.switch_classes.items()
        )
        return PositionScreeningReport(
            settings=self.settings,
            parallel_options=self.parallel_options,
            stress_id=document.id,
            topology_label=document.topology,
            classes=classes,
            pool=tuple(p.label for p in pool),
            notes=self._notes(),
        )

    def screen_set(self, stress_set, pool: tuple[DevicePool, ...]) -> PositionScreeningReport:
        """Screen each class on the member with its highest rms current; score on the weighted mean."""
        first = stress_set.members[0].stress
        classes = []
        for class_id in first.switch_classes:
            member, _ = stress_set.worst(
                lambda stress, cid=class_id: stress.switch_classes[cid].current_rms()
            )
            weighted = [m for m in stress_set.members if m.weight]

            def score(pool_entry, assessment, cid=class_id, weighted=weighted):
                if not weighted:
                    return None
                try:
                    values = []
                    for m in weighted:
                        stress = m.stress.switch_classes[cid]
                        loss, _ = self._loss(
                            pool_entry,
                            stress,
                            requirement_from_core(stress, cid),
                            self.settings.junction_temperature,
                            assessment.n_parallel,
                            True,
                        )
                        if loss.total is None:
                            return None
                        values.append((m.weight, loss.total))
                except (ValueError, KeyError):
                    return None
                return sum(w * v for w, v in values) / sum(w for w, _ in values)

            classes.append(
                self._screen_class(
                    class_id,
                    member.stress.switch_classes[class_id],
                    member.stress.members(class_id),
                    pool,
                    member_id=member.id,
                    score=score,
                )
            )
        return PositionScreeningReport(
            settings=self.settings,
            parallel_options=self.parallel_options,
            stress_id=stress_set.id,
            topology_label=first.topology,
            classes=tuple(classes),
            pool=tuple(p.label for p in pool),
            notes=self._notes(
                (
                    "Each class is screened on the set member with its highest rms current; "
                    "weighted_mean_loss is the position loss averaged over the members that "
                    f"carry a weight (basis: {stress_set.weight_basis}).",
                )
            ),
        )
