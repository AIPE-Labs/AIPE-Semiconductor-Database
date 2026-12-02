"""Loss of one switch position from canonical tensors, independent of the topology.

The evaluator combines a device record (conduction, third-quadrant and Eon/Eoff tensors,
PLECS gate-resistance bindings) with the electrical stress of one switch position. The
stress is an ``aipe_core.SwitchStress`` (AIPE-Core Component Stress, any topology) or,
through :mod:`aipe_devices.services.loss.dab`, the older DAB waveform summary. Nothing
here reads a topology name.

The stress belongs to the position: currents are position totals. ``n_parallel`` devices
share the current equally; every tensor is read at ``current / n_parallel`` and the
result is the loss of the whole position. Every quantity that the record does not carry
is listed in ``coverage`` instead of being estimated. Results are derived records with
``physics_derived`` origin and lineage to the tensor IDs.

This module belongs to the evaluation layer: it reads device records through the data
layer's public models and never writes them.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from typing import Any, Literal

from aipe_devices.domain.base import Model
from aipe_devices.domain.conditions import OperatingCondition
from aipe_devices.domain.curves import Curve, ScalarRecord
from aipe_devices.domain.device import PowerSemiconductorDevice
from aipe_devices.domain.provenance import Dependency, Provenance
from aipe_devices.domain.quality import Quality
from aipe_devices.domain.quantities import Quantity
from aipe_devices.schema.enums import Lifecycle, Origin
from aipe_devices.services.interpolation import EnvelopePolicy, PreparedTensor

from .plecs_formula import FormulaError, formula_variables, gate_resistance_factor
from .stress import SwitchStress as LegacySwitchStress
from .stress import trapezoid

RECIPE = ("switch-position-loss", "1.0")
ReversePolicy = Literal["gate_aware", "body_diode", "channel"]
CoverageStatus = Literal[
    "unavailable", "approximated", "interpolated", "extrapolated", "not_evaluated", "exact"
]


@dataclass(frozen=True)
class Event:
    """One switching event of the position. ``voltage`` None means the operating point's bus voltage."""

    current: float
    voltage: float | None = None
    soft: bool | None = None  # None: decided from the current (summary path)
    time: float | None = None


@dataclass(frozen=True)
class PositionStress:
    """Neutral form of the stress of one switch position, whatever produced it."""

    switch_id: str
    current_rms: float
    conduction: Literal["scalars", "samples", "intervals"]
    turn_off: tuple[Event, ...]
    turn_on: tuple[Event, ...]
    recovery: tuple[Event, ...] = ()
    period: float | None = None  # s; the repetition period of an interval stress
    notes: tuple[str, ...] = ()
    soft_basis: str | None = None
    dataset_sha256: str | None = None
    legacy: LegacySwitchStress | None = None
    core: Any = None  # aipe_core.SwitchStress
    summary: dict = field(default_factory=dict)


def position_from_core(stress, *, switch_id: str | None = None) -> PositionStress:
    """Read an ``aipe_core.SwitchStress``; the producing topology is not consulted."""

    def events(kind):
        return tuple(
            Event(current=e.current, voltage=e.voltage, soft=e.commutation == "soft", time=e.time)
            for e in stress.events_of(kind)
        )

    notes = [f"Stress obtained by {stress.provenance.method} ({stress.provenance.fidelity})"]
    unknown = len(stress.events_of(commutation="unknown"))
    if unknown:
        notes.append(f"{unknown} events with unknown commutation are evaluated as hard")
    kinds = {}
    for e in stress.events:
        key = f"{e.kind}:{e.commutation}"
        kinds[key] = kinds.get(key, 0) + 1
    return PositionStress(
        switch_id=switch_id or stress.symmetry_class,
        current_rms=stress.current_rms(),
        conduction="intervals",
        turn_off=events("turn_off"),
        turn_on=events("turn_on"),
        recovery=events("reverse_recovery"),
        period=stress.period,
        notes=tuple(notes),
        soft_basis=f"stress commutation flags, basis {stress.commutation_basis}",
        core=stress,
        summary={
            "symmetry_class": stress.symmetry_class,
            "period": stress.period,
            "blocking_voltage": stress.blocking_voltage,
            "current_rms": stress.current_rms(),
            "current_avg": stress.current_avg(),
            "current_peak_forward": stress.current_peak_forward(),
            "current_peak_reverse": stress.current_peak_reverse(),
            "conduction_fraction": stress.conduction_fraction(),
            "conduction_intervals": len(stress.intervals),
            "events": dict(sorted(kinds.items())),
            "commutation_basis": stress.commutation_basis,
            "method": stress.provenance.method,
            "fidelity": stress.provenance.fidelity,
        },
    )


def position_from_legacy(stress: LegacySwitchStress) -> PositionStress:
    """Read the stress of a DAB waveform summary or sampled waveform (pre-Core form)."""
    blocking = stress.blocking_voltages
    return PositionStress(
        switch_id=stress.switch_id,
        current_rms=stress.current_rms,
        conduction="samples" if stress.waveform is not None else "scalars",
        turn_off=tuple(Event(current=c) for c in stress.turn_off_currents),
        turn_on=tuple(Event(current=c) for c in stress.turn_on_currents),
        notes=stress.notes,
        dataset_sha256=stress.dataset_sha256,
        legacy=stress,
        summary={"blocking_voltages": blocking},
    )


class _CurrentTable:
    """v(i) of one conduction tensor at a fixed junction temperature; piecewise linear in i."""

    def __init__(self, tensor: PreparedTensor, tj: float):
        if set(tensor.names) != {"junction_temperature", "current"}:
            raise ValueError(
                f"{tensor.curve.id}: conduction tensor axes {tensor.names} not supported"
            )
        self.tensor = tensor
        self.tj = tj
        self.grid = tensor.grids["current"]
        self.values = tuple(
            tensor.value({"junction_temperature": tj, "current": i}).value for i in self.grid
        )
        self.extrapolated = False

    def _segment(self, i: float) -> tuple[float, float]:
        """(a, b) with v = a + b * i on the grid segment that holds ``i``."""
        grid, values = self.grid, self.values
        if not grid[0] <= i <= grid[-1]:
            # Raises unless the envelope policy permits extrapolation.
            self.tensor.value({"junction_temperature": self.tj, "current": i})
            self.extrapolated = True
            if self.tensor.policy.extrapolation == "hold_nearest" or len(grid) == 1:
                return (values[0] if i < grid[0] else values[-1]), 0.0
        k = min(max(bisect_right(grid, i) - 1, 0), len(grid) - 2)
        slope = (values[k + 1] - values[k]) / (grid[k + 1] - grid[k])
        return values[k] - slope * grid[k], slope

    def mean_power(self, ia: float, ib: float) -> float:
        """Mean of v(i) * i for a device current that runs linearly from ``ia`` to ``ib`` (exact)."""
        if ia == ib:
            a, b = self._segment(ia)
            return (a + b * ia) * ia
        low, high = min(ia, ib), max(ia, ib)
        cuts = [low] + [g for g in self.grid if low < g < high] + [high]
        total = 0.0
        for x0, x1 in zip(cuts, cuts[1:]):
            a, b = self._segment(0.5 * (x0 + x1))
            total += a * (x1 * x1 - x0 * x0) / 2.0 + b * (x1**3 - x0**3) / 3.0
        return total / (high - low)


class CoverageNote(Model):
    quantity: str
    status: CoverageStatus
    detail: str
    affects: tuple[str, ...] = ()


class LossComponent(Model):
    name: str
    value: float | None = None
    unit: Literal["W"] = "W"
    available: bool = True
    method: str
    flags: tuple[str, ...] = ()
    energies_per_event: tuple[float, ...] = ()
    evidence: tuple[str, ...] = ()


class LossWindow(Model):
    t_start: float
    t_end: float
    conduction: float
    switching: float
    total: float


class SwitchLossResult(Model):
    """Loss of one switch position realised with ``n_parallel`` devices of one type."""

    device_id: str
    device_revision: int
    switch_id: str
    n_parallel: int
    operating_point: OperatingCondition
    stress: dict
    components: tuple[LossComponent, ...]
    total_loss: float | None
    loss_per_device: float | None
    complete: bool
    records: tuple[ScalarRecord, ...]
    coverage: tuple[CoverageNote, ...]
    warnings: tuple[str, ...]
    evidence_origins: dict[str, str]
    recipe: dict[str, str] = {"id": RECIPE[0], "version": RECIPE[1]}
    profile: tuple[LossWindow, ...] = ()

    def breakdown(self) -> dict[str, float | None]:
        return {c.name: c.value for c in self.components}


@dataclass
class _Computation:
    components: list
    coverage: list
    warnings: list
    used: dict
    total: float | None
    complete: bool
    conduction_energy: Any = None  # (t0, t1) -> J of the position
    event_energies: tuple = ()  # (time, J of the position)


def _select_curve(curves, name, required, prefer=None):
    matches = [
        c
        for c in curves
        if c.name == name and required <= {a.name for a in c.axes} and c.unit in {"J", "V"}
    ]
    if not matches:
        return None
    if prefer:
        with_axis = [c for c in matches if prefer in {a.name for a in c.axes}]
        if with_axis:
            return with_axis[0]
    return min(matches, key=lambda c: len(c.axes))


def _axis_note(quantity, evaluation, affects):
    axis = evaluation.axes
    for a in axis:
        if a.extrapolated:
            return CoverageNote(
                quantity=quantity,
                status="extrapolated",
                detail=f"{a.axis} {a.coordinate} {a.unit} outside source [{a.lower}, {a.upper}]",
                affects=affects,
            )
    inexact = [a for a in axis if not a.exact]
    if inexact:
        detail = "; ".join(
            f"{a.axis} {a.coordinate:g} {a.unit} between source points {a.bracket[0]:g} and "
            f"{a.bracket[1]:g}"
            for a in inexact
        )
        return CoverageNote(
            quantity=quantity, status="interpolated", detail=detail, affects=affects
        )
    return CoverageNote(
        quantity=quantity,
        status="exact",
        detail="All coordinates coincide with source points",
        affects=affects,
    )


def _events_note(quantity, points, affects):
    """One note for all events of an interval stress instead of one per event."""
    notes = [_axis_note(quantity, point, affects) for point in points]
    counts = {
        status: sum(n.status == status for n in notes)
        for status in ("exact", "interpolated", "extrapolated")
    }
    status = next(k for k in ("extrapolated", "interpolated", "exact") if counts[k])
    currents = [a.coordinate for point in points for a in point.axes if a.axis == "current"]
    return CoverageNote(
        quantity=quantity,
        status=status,
        detail=f"{len(points)} events at device currents {min(currents):.4g} to "
        f"{max(currents):.4g} A: {counts['exact']} on source points, "
        f"{counts['interpolated']} interpolated, {counts['extrapolated']} extrapolated",
        affects=affects,
    )


class SwitchLossEvaluator:
    """Loss of one switch position; the stress is supplied at construction.

    ``stress`` is an ``aipe_core.SwitchStress`` or a :class:`PositionStress`. With
    ``n_parallel`` devices every tensor is read at ``current / n_parallel`` and all
    returned losses are those of the whole position.
    """

    recipe = RECIPE

    def __init__(
        self,
        stress,
        *,
        n_parallel: int = 1,
        policy: EnvelopePolicy | None = None,
        reverse_conduction: ReversePolicy = "gate_aware",
        events_per_period: int = 1,
        zvs_turn_on: bool | None = None,
        threshold_fraction: float = 0.01,
        switch_id: str | None = None,
    ):
        if n_parallel < 1 or int(n_parallel) != n_parallel:
            raise ValueError("n_parallel must be a positive integer")
        if isinstance(stress, PositionStress):
            self.view = stress
        elif isinstance(stress, LegacySwitchStress):
            self.view = position_from_legacy(stress)
        else:
            self.view = position_from_core(stress, switch_id=switch_id)
        self.n = int(n_parallel)
        self.policy = policy or EnvelopePolicy()
        self.reverse_conduction = reverse_conduction
        self.events_per_period = events_per_period
        self.zvs_override = zvs_turn_on
        self.threshold_fraction = threshold_fraction

    def evaluate(
        self, *, device: PowerSemiconductorDevice, operating_point: OperatingCondition
    ) -> tuple[ScalarRecord, ...]:
        return self.evaluate_detailed(device=device, operating_point=operating_point).records

    def _mean_power(self, energy: float, op: OperatingCondition) -> float:
        """Mean power of the position for an energy summed over the stress window."""
        legacy = self.view.legacy
        if legacy is not None:
            return op.switching_frequency.value * energy / legacy.periods
        return energy / self.view.period

    def _event_voltage(self, event: Event, op: OperatingCondition) -> float:
        if event.voltage is not None:
            return event.voltage
        return op.dc_bus_voltage.value

    # -- helpers -----------------------------------------------------------------------
    def _rg_factor(self, device, curve, operating_point, metric, warnings, coverage):
        parameter = "gate_resistance_on" if metric == "Eon" else "gate_resistance_off"
        requested = getattr(operating_point, parameter)
        axis_names = {a.name for a in curve.axes}
        if parameter in axis_names:
            if requested is None:
                raise ValueError(f"{curve.id} has a {parameter} axis; the operating point needs it")
            return 1.0, "tensor_axis", ()
        if requested is None:
            coverage.append(
                CoverageNote(
                    quantity=f"rg_dependence_{metric}",
                    status="not_evaluated",
                    detail="Operating point does not specify the external gate resistance; "
                    "table reference gate resistance applies",
                    affects=(metric,),
                )
            )
            return 1.0, "table_reference_rg", ()
        for model in device.models:
            if model.format != "plecs":
                continue
            metadata = model.adapter_metadata
            for binding in metadata.get("bindings", ()):
                if binding.get("curve_id") != curve.id or not binding.get("formula"):
                    continue
                formula = binding["formula"]
                try:
                    names = formula_variables(formula) - {"E"}
                except FormulaError as exc:
                    warnings.append(f"{metric}: stored formula not usable ({exc})")
                    break
                if len(names) != 1:
                    warnings.append(f"{metric}: formula variables {sorted(names)} not understood")
                    break
                variable = names.pop()
                limits = next(
                    (v for v in metadata.get("variables", ()) if v.get("Name") == variable), {}
                )
                flags = ["rg_scaling:plecs_formula"]
                try:
                    low = float(limits.get("MinValue", "nan"))
                    high = float(limits.get("MaxValue", "nan"))
                except ValueError:
                    low = high = float("nan")
                if low == low and high == high and not low <= requested.value <= high:
                    if not self.policy.allow_extrapolation:
                        raise ValueError(
                            f"{parameter} {requested.value} Ohm is outside the PLECS model range "
                            f"[{low}, {high}] for {curve.id}; set allow_extrapolation=True"
                        )
                    flags.append(f"extrapolated:{parameter}")
                    warnings.append(
                        f"{metric}: gate resistance {requested.value} Ohm outside model range "
                        f"[{low}, {high}]"
                    )
                try:
                    factor = gate_resistance_factor(formula, variable, requested.value)
                except FormulaError as exc:
                    warnings.append(f"{metric}: stored formula not usable ({exc})")
                    break
                coverage.append(
                    CoverageNote(
                        quantity=f"rg_dependence_{metric}",
                        status="approximated",
                        detail=f"Manufacturer PLECS formula {formula!r} scales the table by "
                        f"{factor:.4f} at {requested.value} Ohm",
                        affects=(metric,),
                    )
                )
                return factor, "plecs_formula", tuple(flags)
        coverage.append(
            CoverageNote(
                quantity=f"rg_dependence_{metric}",
                status="unavailable",
                detail="No gate-resistance axis or scaling formula; energy evaluated at the "
                "table's unspecified reference gate resistance",
                affects=(metric,),
            )
        )
        return 1.0, "no_rg_dependence", ("rg_dependence_unavailable",)

    def _energy_tensor(self, device, metric, operating_point):
        parameter = "gate_resistance_on" if metric == "Eon" else "gate_resistance_off"
        prefer = parameter if getattr(operating_point, parameter) is not None else None
        curve = _select_curve(
            device.switching.curves, metric, {"junction_temperature", "dc_bus_voltage", "current"}
        )
        if prefer:
            curve = _select_curve(
                device.switching.curves,
                metric,
                {"junction_temperature", "dc_bus_voltage", "current"},
                prefer=prefer,
            )
        return curve

    # -- evaluation --------------------------------------------------------------------
    def _compute(self, device, op, warnings) -> _Computation:
        view = self.view
        tj = op.junction_temperature.value
        coverage: list[CoverageNote] = []
        used: dict[str, Curve] = {}
        components: list[LossComponent] = []
        forward = _select_curve(
            device.conduction.curves, "voltage_drop", {"junction_temperature", "current"}
        )
        reverse = _select_curve(
            device.reverse_conduction.curves, "voltage_drop", {"junction_temperature", "current"}
        )
        if view.conduction == "intervals":
            conduction_energy = self._conduction_intervals(
                forward, reverse, tj, used, components, coverage, warnings
            )
        else:
            conduction_energy = None
            self._conduction(
                device, forward, reverse, tj, view.legacy, used, components, coverage, warnings
            )
        event_energies: list[tuple[float | None, float]] = []
        self._turn_off(device, op, tj, used, components, coverage, warnings, event_energies)
        self._turn_on(device, op, tj, used, components, coverage, warnings, event_energies)
        if view.recovery:
            self._recovery(device, components, coverage)
        self._static_coverage(device, op, used, coverage)

        by_name = {c.name: c for c in components}
        switching = [by_name["turn_off_loss"], by_name["turn_on_loss"]]
        if all(c.available for c in switching):
            components.append(
                LossComponent(
                    name="switching_loss",
                    value=sum(c.value for c in switching),
                    method="turn_off_loss + turn_on_loss",
                    evidence=tuple(sorted({e for c in switching for e in c.evidence})),
                )
            )
        primary = [by_name["conduction_loss"], by_name["turn_off_loss"], by_name["turn_on_loss"]]
        complete = all(c.available for c in primary)
        total = (
            sum(c.value for c in primary if c.available)
            if any(c.available for c in primary)
            else None
        )
        flags = () if complete else ("total_incomplete",)
        method = "conduction_loss + turn_off_loss + turn_on_loss" + (
            "" if complete else " (incomplete: unavailable terms excluded)"
        )
        if view.recovery:
            complete = False
            flags += ("reverse_recovery_not_included",)
            method += "; reverse recovery not included (no Err/Qrr evidence)"
        components.append(
            LossComponent(
                name="total_loss",
                value=total,
                available=total is not None,
                method=method,
                flags=flags,
                evidence=tuple(sorted({e for c in primary for e in c.evidence})),
            )
        )
        return _Computation(
            components=components,
            coverage=coverage,
            warnings=warnings,
            used=used,
            total=total,
            complete=complete,
            conduction_energy=conduction_energy,
            event_energies=tuple(event_energies),
        )

    def evaluate_detailed(
        self,
        *,
        device: PowerSemiconductorDevice,
        operating_point: OperatingCondition,
        profile_windows: int = 0,
    ) -> SwitchLossResult:
        """Loss of the position at the junction temperature of ``operating_point``.

        Only ``junction_temperature`` is required for a Core stress (the events carry
        their own voltage); gate resistances are used when given. ``profile_windows``
        > 0 adds the loss in that many equal parts of the period, in time order.
        """
        op = operating_point
        view = self.view
        if op.junction_temperature is None:
            raise ValueError("Operating point requires junction_temperature")
        if view.legacy is not None:
            raise ValueError("Use DABLossEvaluator for a waveform-summary stress")
        result = self._compute(device, op, list(view.notes))
        profile = ()
        if profile_windows:
            profile = self._profile(result, profile_windows)
        return SwitchLossResult(
            device_id=device.device_id,
            device_revision=device.revision,
            switch_id=view.switch_id,
            n_parallel=self.n,
            operating_point=op,
            stress=view.summary,
            components=tuple(result.components),
            total_loss=result.total,
            loss_per_device=None if result.total is None else result.total / self.n,
            complete=result.complete,
            records=self._records(device, op, result.components, result.used),
            coverage=tuple(dict.fromkeys(result.coverage)),
            warnings=tuple(dict.fromkeys(result.warnings)),
            evidence_origins={cid: str(c.provenance.origin) for cid, c in result.used.items()},
            recipe={"id": self.recipe[0], "version": self.recipe[1]},
            profile=profile,
        )

    def _profile(self, result: _Computation, windows: int) -> tuple[LossWindow, ...]:
        if result.conduction_energy is None or result.total is None:
            raise ValueError("A loss profile needs an interval stress and a complete evaluation")
        period = self.view.period
        width = period / windows
        out = []
        for k in range(windows):
            t0, t1 = k * width, (k + 1) * width
            last = k == windows - 1
            switching = sum(
                e for t, e in result.event_energies if t0 <= t < t1 or (last and t == period)
            )
            conduction = result.conduction_energy(t0, period if last else t1)
            out.append(
                LossWindow(
                    t_start=t0,
                    t_end=period if last else t1,
                    conduction=conduction / width,
                    switching=switching / width,
                    total=(conduction + switching) / width,
                )
            )
        return tuple(out)

    def _conduction_intervals(self, forward, reverse, tj, used, components, cov, warn):
        """Exact integral of v(Tj, i/n) * i over the piecewise-linear current of the position."""
        if forward is None:
            cov.append(
                CoverageNote(
                    quantity="conduction_voltage_drop",
                    status="unavailable",
                    detail="No gate-on voltage_drop tensor over (junction_temperature, current)",
                    affects=("conduction_loss",),
                )
            )
            for name in ("conduction_loss_forward", "conduction_loss_reverse", "conduction_loss"):
                components.append(
                    LossComponent(name=name, available=False, method="no conduction evidence")
                )
            return None
        fwd_tensor = PreparedTensor(forward, self.policy)
        used[forward.id] = forward
        fwd = _CurrentTable(fwd_tensor, tj)
        rev = None
        if reverse is not None:
            used[reverse.id] = reverse
            rev = _CurrentTable(PreparedTensor(reverse, self.policy), tj)
        flags = ["method:interval_integral"]
        if fwd_tensor.dropped.get("junction_temperature"):
            flags.insert(0, "guard_rows_dropped:junction_temperature")
        probe = fwd_tensor.value({"junction_temperature": tj, "current": fwd.grid[-1]})
        cov.append(_axis_note("conduction_voltage_drop_at_tj", probe, ("conduction_loss",)))
        policy = self.reverse_conduction
        n = self.n
        counts = {"body": 0, "fallback": 0}

        def table(negative: bool, gate: str):
            if not negative:
                return fwd
            if policy == "body_diode" or (policy == "gate_aware" and gate == "off"):
                counts["body"] += 1
                if rev is not None:
                    return rev
                counts["fallback"] += 1
                return fwd
            if fwd.grid[0] < 0:
                return fwd
            if rev is not None:
                counts["fallback"] += 1
                return rev
            raise ValueError("No tensor covers negative switch current")

        def energy(t0: float, t1: float) -> tuple[float, float]:
            e_fwd = e_rev = 0.0
            for x in self.view.core.intervals:
                a, b = max(x.t_start, t0), min(x.t_end, t1)
                if b <= a:
                    continue
                slope = (x.i_end - x.i_start) / x.duration
                ia = x.i_start + slope * (a - x.t_start)
                ib = x.i_start + slope * (b - x.t_start)
                pieces = [(a, ia, b, ib)]
                if ia * ib < 0:  # split at the zero crossing
                    tz = a + (b - a) * ia / (ia - ib)
                    pieces = [(a, ia, tz, 0.0), (tz, 0.0, b, ib)]
                for ta, ja, tb, jb in pieces:
                    negative = (ja + jb) < 0
                    power = n * table(negative, x.gate).mean_power(ja / n, jb / n)
                    if negative:
                        e_rev += power * (tb - ta)
                    else:
                        e_fwd += power * (tb - ta)
            return e_fwd, e_rev

        period = self.view.period
        e_fwd, e_rev = energy(0.0, period)
        value_fwd, value_rev = e_fwd / period, e_rev / period
        if value_fwd < 0 or value_rev < 0:
            warn.append("Negative conduction power from tensor sign convention; check tables")
        if fwd.extrapolated or (rev is not None and rev.extrapolated):
            flags.append("extrapolated:current")
            cov.append(
                CoverageNote(
                    quantity="conduction_voltage_drop",
                    status="extrapolated",
                    detail="Device current leaves the current range of the conduction tensor",
                    affects=("conduction_loss",),
                )
            )
        method = (
            f"interval_integral: mean(v(Tj, i(t)/{n}) * i(t)) over the stress period; "
            f"reverse policy {policy}"
        )
        evidence = (forward.id,) + ((reverse.id,) if reverse is not None else ())
        for name, value, ids in (
            ("conduction_loss_forward", value_fwd, (forward.id,)),
            ("conduction_loss_reverse", value_rev, evidence),
            ("conduction_loss", value_fwd + value_rev, evidence),
        ):
            components.append(
                LossComponent(
                    name=name, value=value, method=method, flags=tuple(flags), evidence=ids
                )
            )
        if counts["fallback"]:
            warn.append("Reverse current partly evaluated with the other conduction table")
        if reverse is None:
            cov.append(
                CoverageNote(
                    quantity="third_quadrant_voltage_drop",
                    status="unavailable",
                    detail="No gate-off reverse-conduction tensor; negative current evaluated "
                    "with the gate-on table",
                    affects=("conduction_loss_reverse",),
                )
            )
        gate_off = any(x.gate == "off" for x in self.view.core.intervals)
        if not gate_off and policy == "gate_aware":
            fidelity = self.view.summary.get("fidelity")
            cov.append(
                CoverageNote(
                    quantity="dead_time_body_diode_conduction",
                    status="not_evaluated"
                    if fidelity in {"averaged", "ideal_switching"}
                    else "exact",
                    detail="The stress has no gate-off interval"
                    + (
                        f" ({fidelity} model: dead time is not represented); reverse current "
                        "is evaluated as channel conduction"
                        if fidelity in {"averaged", "ideal_switching"}
                        else ""
                    ),
                    affects=("conduction_loss_reverse",),
                )
            )
        return lambda t0, t1: sum(energy(t0, t1))

    def _recovery(self, device, components, cov):
        """Reverse-recovery events of the position: evaluated only when the record has Err/Qrr."""
        count = len(self.view.recovery)
        hard = sum(1 for e in self.view.recovery if not e.soft)
        components.append(
            LossComponent(
                name="reverse_recovery_loss",
                available=False,
                method=f"{hard} hard reverse-recovery events per period ({count} in total) "
                "but no Err or Qrr evidence in the record",
                flags=("reverse_recovery_unavailable",),
            )
        )
        cov.append(
            CoverageNote(
                quantity="reverse_recovery_energy",
                status="unavailable",
                detail=f"{hard} hard reverse-recovery events per period are not evaluated. The "
                "manufacturer model files do not state whether their turn-on energy already "
                "contains the recovery of the complementary device",
                affects=("reverse_recovery_loss", "total_loss"),
            )
        )

    def _conduction(self, device, forward, reverse, tj, stress, used, components, cov, warn):
        unavailable = []
        if forward is None:
            cov.append(
                CoverageNote(
                    quantity="conduction_voltage_drop",
                    status="unavailable",
                    detail="No gate-on voltage_drop tensor over (junction_temperature, current)",
                    affects=("conduction_loss",),
                )
            )
            for name in ("conduction_loss_forward", "conduction_loss_reverse", "conduction_loss"):
                unavailable.append(
                    LossComponent(name=name, available=False, method="no conduction evidence")
                )
            components.extend(unavailable)
            return
        fwd = PreparedTensor(forward, self.policy)
        used[forward.id] = forward
        rev = None
        if reverse is not None:
            rev = PreparedTensor(reverse, self.policy)
            used[reverse.id] = reverse
        flags = []
        if fwd.dropped.get("junction_temperature"):
            flags.append("guard_rows_dropped:junction_temperature")
        probe = fwd.value({"junction_temperature": tj, "current": fwd.grids["current"][-1]})
        cov.append(_axis_note("conduction_voltage_drop_at_tj", probe, ("conduction_loss",)))
        policy = self.reverse_conduction
        if stress.waveform is None:
            if policy == "body_diode":
                raise ValueError(
                    "The body_diode reverse-conduction policy needs a sampled waveform; "
                    "summary metrics cannot separate reverse-current intervals"
                )
            irms = stress.current_rms
            if irms <= 0:
                value = 0.0
            else:
                point = fwd.value({"junction_temperature": tj, "current": irms})
                value = point.value / irms * irms**2
                flags.extend(f for f in point.flags if f.startswith("extrapolated"))
            components.append(
                LossComponent(
                    name="conduction_loss_forward",
                    available=False,
                    method="not separable from summary metrics",
                    evidence=(forward.id,),
                )
            )
            components.append(
                LossComponent(
                    name="conduction_loss_reverse",
                    available=False,
                    method="not separable from summary metrics",
                    evidence=(forward.id,),
                )
            )
            components.append(
                LossComponent(
                    name="conduction_loss",
                    value=value,
                    method="rms_equivalent_secant_resistance: v(Tj, I_rms)/I_rms * I_rms^2 "
                    "from the gate-on voltage_drop tensor",
                    flags=tuple(flags + ["method:rms_equivalent_resistance"]),
                    evidence=(forward.id,),
                )
            )
            cov.append(
                CoverageNote(
                    quantity="conduction_waveform_integral",
                    status="approximated",
                    detail="Summary metrics only: conduction loss uses the secant on-resistance at "
                    "I_rms; reverse-current intervals are assumed channel-conducted "
                    "(synchronous rectification)",
                    affects=("conduction_loss",),
                )
            )
            cov.append(
                CoverageNote(
                    quantity="dead_time_body_diode_conduction",
                    status="not_evaluated",
                    detail="No gate timing in summary metrics; dead-time third-quadrant "
                    "conduction is not evaluated",
                    affects=("conduction_loss_reverse",),
                )
            )
            return
        waveform = stress.waveform
        t, i = waveform.time, waveform.current
        gate = waveform.gate
        level = None
        if gate is not None:
            level = 0.5 * (max(gate) + min(gate))
        lower_fwd, _ = fwd.envelope("current")
        p_fwd = []
        p_rev = []
        body_samples = 0
        channel_fallback = 0
        forward_while_off = 0.0
        peak = max(abs(x) for x in i) or 1.0
        threshold = self.threshold_fraction * peak
        for k, current in enumerate(i):
            gate_on = None if gate is None else gate[k] >= level
            if abs(current) <= 1e-15:
                p_fwd.append(0.0)
                p_rev.append(0.0)
                continue
            if current > 0:
                if gate_on is False and current > threshold and k + 1 < len(t):
                    forward_while_off += t[k + 1] - t[k]
                drop = fwd.value({"junction_temperature": tj, "current": current}).value
                p_fwd.append(drop * current)
                p_rev.append(0.0)
                continue
            use_body = policy == "body_diode" or (policy == "gate_aware" and gate_on is False)
            if use_body:
                if rev is not None:
                    body_samples += 1
                    drop = rev.value({"junction_temperature": tj, "current": current}).value
                else:
                    channel_fallback += 1
                    drop = fwd.value({"junction_temperature": tj, "current": current}).value
            elif lower_fwd < 0:
                drop = fwd.value({"junction_temperature": tj, "current": current}).value
            elif rev is not None:
                channel_fallback += 1
                drop = rev.value({"junction_temperature": tj, "current": current}).value
            else:
                raise ValueError("No tensor covers negative switch current")
            p_rev.append(drop * current)
            p_fwd.append(0.0)
        window = waveform.window
        value_fwd = trapezoid(t, p_fwd) / window
        value_rev = trapezoid(t, p_rev) / window
        if value_fwd < 0 or value_rev < 0:
            warn.append("Negative conduction power from tensor sign convention; check tables")
        method = f"waveform_integral: mean(v(Tj, i(t)) * i(t)); reverse policy {policy}"
        flags.append("method:waveform_integral")
        if forward_while_off > 0.005 * window:
            warn.append(
                f"Forward current flows while the gate is off for {forward_while_off / window:.1%}"
                " of the window; evaluated with the gate-on table"
            )
        if channel_fallback:
            warn.append(f"{channel_fallback} samples used the other conduction table as fallback")
        evidence = (forward.id,) + ((reverse.id,) if reverse is not None else ())
        components.append(
            LossComponent(
                name="conduction_loss_forward",
                value=value_fwd,
                method=method,
                flags=tuple(flags),
                evidence=(forward.id,),
            )
        )
        components.append(
            LossComponent(
                name="conduction_loss_reverse",
                value=value_rev,
                method=method,
                flags=tuple(flags),
                evidence=evidence,
            )
        )
        components.append(
            LossComponent(
                name="conduction_loss",
                value=value_fwd + value_rev,
                method=method,
                flags=tuple(flags),
                evidence=evidence,
            )
        )
        if reverse is None:
            cov.append(
                CoverageNote(
                    quantity="third_quadrant_voltage_drop",
                    status="unavailable",
                    detail="No gate-off reverse-conduction tensor; negative current evaluated "
                    "with the gate-on table",
                    affects=("conduction_loss_reverse",),
                )
            )
        if gate is None and policy == "gate_aware":
            cov.append(
                CoverageNote(
                    quantity="dead_time_body_diode_conduction",
                    status="not_evaluated",
                    detail="Waveform has no gate signal; reverse current treated as channel "
                    "conduction",
                    affects=("conduction_loss_reverse",),
                )
            )
        elif body_samples == 0 and policy == "gate_aware":
            cov.append(
                CoverageNote(
                    quantity="dead_time_body_diode_conduction",
                    status="exact",
                    detail="No gate-off reverse-current samples in the window (zero dead time)",
                    affects=("conduction_loss_reverse",),
                )
            )

    def _turn_off(self, device, op, tj, used, components, cov, warn, event_energies):
        view = self.view
        n = self.n
        curve = self._energy_tensor(device, "Eoff", op)
        if curve is None:
            cov.append(
                CoverageNote(
                    quantity="Eoff",
                    status="unavailable",
                    detail="No Eoff tensor over (junction_temperature, dc_bus_voltage, current)",
                    affects=("turn_off_loss",),
                )
            )
            components.append(
                LossComponent(name="turn_off_loss", available=False, method="no Eoff evidence")
            )
            return
        factor, rg_method, rg_flags = self._rg_factor(device, curve, op, "Eoff", warn, cov)
        tensor = PreparedTensor(curve, self.policy)
        used[curve.id] = curve
        energies = []
        points = []
        flags = list(rg_flags)
        soft_events = 0
        peak = max([abs(e.current) for e in view.turn_off] + [view.current_rms, 1e-12])
        threshold = self.threshold_fraction * peak
        for event in view.turn_off:
            soft = event.current <= threshold if event.soft is None else event.soft
            if soft:
                energies.append(0.0)
                soft_events += 1
                continue
            coords = {
                "junction_temperature": tj,
                "dc_bus_voltage": self._event_voltage(event, op),
                "current": event.current / n if n > 1 else event.current,
            }
            if event.soft is not None:
                coords["current"] = max(coords["current"], 0.0)
            if "gate_resistance_off" in tensor.names:
                coords["gate_resistance_off"] = op.gate_resistance_off.value
            point = tensor.value(coords)
            energies.append(point.value * factor * n if n > 1 else point.value * factor)
            flags.extend(point.flags)
            if view.legacy is not None:
                cov.append(_axis_note("Eoff_at_operating_point", point, ("turn_off_loss",)))
            else:
                points.append(point)
        if points:
            cov.append(_events_note("Eoff_at_operating_point", points, ("turn_off_loss",)))
        if soft_events:
            warn.append(f"Eoff: {soft_events} of {len(view.turn_off)} events soft")
        if view.legacy is not None:
            expected = view.legacy.periods * self.events_per_period
            if view.turn_off and abs(len(view.turn_off) - expected) > 0.5:
                warn.append(
                    f"{len(view.turn_off)} turn-off events in {view.legacy.periods:g} periods "
                    f"(expected {expected:g})"
                )
            method = f"f_sw * sum(Eoff(Tj, Vdc, I_off) * k_rg) / periods; Rg: {rg_method}"
        else:
            method = (
                f"sum(Eoff(Tj, V_event, I_off / {n}) * k_rg * {n}) / period over "
                f"{len(view.turn_off)} events; Rg: {rg_method}"
            )
        value = self._mean_power(sum(energies), op) if view.turn_off else 0.0
        if not view.turn_off:
            warn.append("No turn-off events in the window; turn-off loss is zero by construction")
        event_energies.extend((e.time, energy) for e, energy in zip(view.turn_off, energies))
        components.append(
            LossComponent(
                name="turn_off_loss",
                value=value,
                method=method,
                flags=tuple(dict.fromkeys(flags)),
                energies_per_event=tuple(energies),
                evidence=(curve.id,),
            )
        )

    def _zvs_flags(self, op):
        view = self.view
        count = len(view.turn_on)
        if self.zvs_override is not None:
            return [self.zvs_override] * count, "constructor override"
        if view.legacy is None:
            return [e.soft for e in view.turn_on], view.soft_basis
        if view.legacy.zvs_turn_on:
            return list(view.legacy.zvs_turn_on), "waveform current condition"
        for extension in op.extensions:
            if extension.name == "zvs_turn_on":
                flag = bool(extension.quantity.value)
                return [flag] * count, "operating point extension"
        return [None] * count, "unknown"

    def _turn_on(self, device, op, tj, used, components, cov, warn, event_energies):
        view = self.view
        n = self.n
        zvs, basis = self._zvs_flags(op)
        curve = self._energy_tensor(device, "Eon", op)
        energies = []
        points = []
        flags = []
        hard_events = 0
        peak = max([abs(e.current) for e in view.turn_on] + [view.current_rms, 1e-12])
        threshold = self.threshold_fraction * peak
        factor, rg_method, rg_flags = 1.0, "not_needed", ()
        tensor = None
        for event, flag in zip(view.turn_on, zvs):
            current = event.current
            soft = flag is True or (flag is None and current < -threshold)
            if soft:
                energies.append(0.0)
                continue
            if flag is None and abs(current) <= threshold:
                warn.append("Turn-on at ~zero current without a ZVS flag: Eon(0 A) used")
            hard_events += 1
            if curve is None:
                energies.append(None)
                continue
            if tensor is None:
                factor, rg_method, rg_flags = self._rg_factor(device, curve, op, "Eon", warn, cov)
                tensor = PreparedTensor(curve, self.policy)
                used[curve.id] = curve
                flags.extend(rg_flags)
            coords = {
                "junction_temperature": tj,
                "dc_bus_voltage": self._event_voltage(event, op),
                "current": max(current / n if n > 1 else current, 0.0),
            }
            if "gate_resistance_on" in tensor.names:
                coords["gate_resistance_on"] = op.gate_resistance_on.value
            point = tensor.value(coords)
            energies.append(point.value * factor * n if n > 1 else point.value * factor)
            flags.extend(point.flags)
            if view.legacy is not None:
                cov.append(_axis_note("Eon_at_operating_point", point, ("turn_on_loss",)))
            else:
                points.append(point)
        if points:
            cov.append(_events_note("Eon_at_operating_point", points, ("turn_on_loss",)))
        if hard_events == 0:
            cov.append(
                CoverageNote(
                    quantity="turn_on_loss_under_zvs",
                    status="approximated",
                    detail=f"All turn-on events satisfy the ZVS condition ({basis}); turn-on "
                    "loss set to zero. Residual loss from incomplete Coss charge transfer "
                    "needs Coss/Eoss/Qoss, which are unavailable",
                    affects=("turn_on_loss",),
                )
            )
            flags.append("zvs_turn_on_assumed_lossless")
            method = f"ZVS on every event ({basis}): 0 W"
        elif curve is None:
            cov.append(
                CoverageNote(
                    quantity="Eon",
                    status="unavailable",
                    detail=f"{hard_events} hard turn-on events but no Eon tensor",
                    affects=("turn_on_loss",),
                )
            )
            components.append(
                LossComponent(
                    name="turn_on_loss",
                    available=False,
                    method="hard turn-on without Eon evidence",
                    flags=("eon_unavailable",),
                )
            )
            return
        else:
            if view.legacy is not None:
                method = f"f_sw * sum(Eon(Tj, Vdc, I_on) * k_rg) / periods; Rg: {rg_method}"
            else:
                method = (
                    f"sum(Eon(Tj, V_event, I_on / {n}) * k_rg * {n}) / period over "
                    f"{hard_events} hard events; Rg: {rg_method}"
                )
            if hard_events < len(energies):
                method += f"; {len(energies) - hard_events} ZVS events at 0 J ({basis})"
                if view.legacy is None and "current_direction" in (basis or ""):
                    cov.append(
                        CoverageNote(
                            quantity="soft_turn_on_events",
                            status="approximated",
                            detail=f"{len(energies) - hard_events} turn-on events are soft by "
                            "current direction only (a necessary condition); a charge-based "
                            "check needs Coss/Eoss/Qoss, which are unavailable",
                            affects=("turn_on_loss",),
                        )
                    )
        if not view.turn_on:
            warn.append("No turn-on events in the window; turn-on loss is zero by construction")
            method = "no turn-on events: 0 W"
        value = self._mean_power(sum(e for e in energies if e is not None), op)
        event_energies.extend((e.time, energy or 0.0) for e, energy in zip(view.turn_on, energies))
        components.append(
            LossComponent(
                name="turn_on_loss",
                value=value,
                method=method,
                flags=tuple(dict.fromkeys(flags)),
                energies_per_event=tuple(e if e is not None else 0.0 for e in energies),
                evidence=(curve.id,) if tensor is not None else (),
            )
        )

    def _static_coverage(self, device, op, used, cov):
        names = {r.name for group in ("capacitance",) for r in getattr(device, group).scalars} | {
            c.name for c in device.capacitance.curves
        }
        for quantity in ("coss", "Eoss", "qoss"):
            if quantity not in names:
                cov.append(
                    CoverageNote(
                        quantity=quantity,
                        status="unavailable",
                        detail="Not in the record; charge-based ZVS verification and Coss-related "
                        "turn-on residuals cannot be evaluated",
                        affects=("turn_on_loss",),
                    )
                )
        rating_names = {r.name for r in device.ratings}
        for quantity in ("vds_max", "id_max", "tj_max"):
            if quantity not in rating_names:
                cov.append(
                    CoverageNote(
                        quantity=quantity,
                        status="unavailable",
                        detail="No rating record; voltage/current derating and junction limit "
                        "checks need a datasheet or candidate record",
                        affects=("suitability",),
                    )
                )
        if "rds_on" not in {r.name for r in device.conduction.scalars}:
            cov.append(
                CoverageNote(
                    quantity="rds_on_vs_tj",
                    status="unavailable" if not used else "approximated",
                    detail="No Rds(on) scalar records; on-resistance follows the voltage_drop "
                    "tensor at the evaluated temperature",
                    affects=("conduction_loss",),
                )
            )
        if any(c.condition.gate_voltage_on is None for c in used.values()) and (
            op.gate_voltage_on is not None or op.gate_voltage_off is not None
        ):
            cov.append(
                CoverageNote(
                    quantity="gate_voltage_dependence",
                    status="unavailable",
                    detail="Tensors carry no gate-voltage condition; the requested gate drive "
                    f"({op.gate_voltage_on.value if op.gate_voltage_on else '?'} V / "
                    f"{op.gate_voltage_off.value if op.gate_voltage_off else '?'} V) is not "
                    "represented",
                    affects=("conduction_loss", "turn_off_loss", "turn_on_loss"),
                )
            )
        if not any(r.name in {"Err", "Qrr"} for r in device.reverse_conduction.scalars) and not any(
            c.name in {"Err", "Qrr"} for c in device.reverse_conduction.curves
        ):
            cov.append(
                CoverageNote(
                    quantity="reverse_recovery",
                    status="unavailable",
                    detail="No Qrr/Err evidence; diode recovery energy during hard commutation "
                    "is not evaluated",
                    affects=("turn_on_loss",),
                )
            )
        if not device.thermal:
            cov.append(
                CoverageNote(
                    quantity="thermal_network",
                    status="unavailable",
                    detail="No junction-to-case network; junction temperature cannot be derived",
                    affects=("junction_temperature",),
                )
            )
        if used and all(str(c.provenance.origin) != "measured" for c in used.values()):
            origins = sorted({str(c.provenance.origin) for c in used.values()})
            cov.append(
                CoverageNote(
                    quantity="measured_evidence",
                    status="unavailable",
                    detail=f"All tensors originate from {', '.join(origins)}; no laboratory "
                    "measurement backs the evaluated losses",
                    affects=("conduction_loss", "turn_off_loss", "turn_on_loss"),
                )
            )

    def _records(self, device, op, components, used):
        view = self.view
        periods = view.legacy.periods if view.legacy is not None else 1.0
        source_ids = tuple(s.id for s in device.provenance)
        dependencies = [Dependency(id=c.id, version=str(device.revision)) for c in used.values()]
        dependencies.append(Dependency(id=self.recipe[0], version=self.recipe[1]))
        if view.dataset_sha256:
            dependencies.append(
                Dependency(
                    id=f"waveform-dataset:{view.dataset_sha256[:16]}",
                    version="1",
                    checksum=view.dataset_sha256,
                )
            )
        provenance = Provenance(
            origin=Origin.PHYSICS,
            source_ids=source_ids,
            lifecycle=Lifecycle.DERIVED,
            recipe_id=self.recipe[0],
            recipe_version=self.recipe[1],
            dependencies=tuple(dependencies),
        )
        records = []
        for component in components:
            if not component.available or component.value is None:
                continue
            records.append(
                ScalarRecord(
                    id=f"{device.device_id}:{view.switch_id}:{component.name}",
                    name=component.name,
                    quantity=Quantity(value=component.value, unit="W"),
                    condition=op,
                    provenance=provenance,
                    quality=Quality(flags=component.flags),
                )
            )
            if component.energies_per_event and component.name in {
                "turn_off_loss",
                "turn_on_loss",
            }:
                energy_name = component.name.replace("_loss", "_energy_per_period")
                records.append(
                    ScalarRecord(
                        id=f"{device.device_id}:{view.switch_id}:{energy_name}",
                        name=energy_name,
                        quantity=Quantity(
                            value=sum(component.energies_per_event) / periods, unit="J"
                        ),
                        condition=op,
                        provenance=provenance,
                        quality=Quality(flags=component.flags),
                    )
                )
        return tuple(records)


def operating_point(
    *,
    junction_temperature: float,
    dc_bus_voltage: float | None = None,
    switching_frequency: float | None = None,
    gate_resistance_on: float | None = None,
    gate_resistance_off: float | None = None,
    gate_voltage_on: float | None = None,
    gate_voltage_off: float | None = None,
) -> OperatingCondition:
    """Convenience constructor with SI units (K, V, Hz, Ohm, V)."""

    def q(value, unit):
        return None if value is None else Quantity(value=value, unit=unit)

    return OperatingCondition(
        junction_temperature=q(junction_temperature, "K"),
        dc_bus_voltage=q(dc_bus_voltage, "V"),
        switching_frequency=q(switching_frequency, "Hz"),
        gate_resistance_on=q(gate_resistance_on, "Ohm"),
        gate_resistance_off=q(gate_resistance_off, "Ohm"),
        gate_voltage_on=q(gate_voltage_on, "V"),
        gate_voltage_off=q(gate_voltage_off, "V"),
    )
