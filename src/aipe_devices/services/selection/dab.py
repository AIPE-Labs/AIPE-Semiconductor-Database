"""Dual-active-bridge layer over the topology-free screening checks.

Reads the DAB waveform summary (``aipe-dab-waveform-summary/0.1``), picks the worst
switch of each bridge and reports in the ``aipe-dab-screening/0.1`` shape that existing
consumers record. The checks themselves are in
:mod:`aipe_devices.services.selection.position`; new code should screen an AIPE-Core
Component Stress with ``PositionScreening`` instead.
"""

from pydantic import Field

from aipe_devices.domain.base import Model
from aipe_devices.services.interpolation import EnvelopePolicy
from aipe_devices.services.loss.dab import DABLossEvaluator, DABLossResult, operating_point
from aipe_devices.services.loss.stress import SwitchStress, stress_from_summary
from aipe_devices.services.loss.switch import Event
from aipe_devices.services.thermal import ThermalEvaluator

from .position import (
    Confidence,
    DevicePool,
    ElectricalCheck,
    LossEstimate,
    Requirement,
    ScreeningSettings,
    ThermalCheck,
    build_pool,
    confidence_of,
    datasheet_loss,
    electrical_check,
    thermal_check,
)

SCHEMA = "aipe-dab-screening/0.1"

__all__ = [
    "SCHEMA",
    "BridgeScreening",
    "CandidateAssessment",
    "DABScreening",
    "DevicePool",
    "ScreeningReport",
    "ScreeningSettings",
    "build_pool",
]


class CandidateAssessment(Model):
    candidate_id: str | None
    canonical_id: str | None
    manufacturer: str
    part_number: str
    package: str | None
    integration: str
    bridge: str
    electrical: ElectricalCheck
    loss: LossEstimate
    thermal: ThermalCheck
    confidence: Confidence
    eligible: bool
    rank: int | None = None
    reasons: tuple[str, ...]


class BridgeScreening(Model):
    bridge: str
    dc_bus_voltage: float
    worst_case_switch: str
    stress: SwitchStress
    ranked: tuple[CandidateAssessment, ...]
    excluded: tuple[CandidateAssessment, ...]
    ranking_rule: str = (
        "Eligible devices sorted by confidence tier (A before B), then by estimated total "
        "loss at the evaluation temperature; tier B values are datasheet-point estimates "
        "and are not comparable with tier A tensor evaluations"
    )


class ScreeningReport(Model):
    screening_schema: str = Field(default=SCHEMA, alias="schema")
    settings: ScreeningSettings
    dataset_sha256: str | None
    switching_frequency: float
    bridges: tuple[BridgeScreening, ...]
    pool: tuple[str, ...]
    notes: tuple[str, ...]

    model_config = {
        "extra": "forbid",
        "frozen": True,
        "allow_inf_nan": False,
        "populate_by_name": True,
    }


class DABScreening:
    def __init__(self, summary: dict, settings: ScreeningSettings):
        self.summary = summary
        self.settings = settings
        self.thermal = ThermalEvaluator()
        window = summary.get("window") or {}
        if window.get("cycles") and window.get("t1") is not None:
            frequency = window["cycles"] / (float(window["t1"]) - float(window["t0"]))
            self.frequency = float(f"{frequency:.9g}")
        else:
            raise ValueError("Summary window is required to derive the switching frequency")

    # -- bridge stress -----------------------------------------------------------------
    def bridge_stress(self, bridge: str) -> tuple[SwitchStress, float]:
        switches = [s for s in self.summary["switches"] if s.get("bridge") == bridge]
        if not switches:
            raise ValueError(f"No switches of bridge {bridge} in the summary")
        worst = max(switches, key=lambda s: s["current_rms"]["value"])
        stress = stress_from_summary(self.summary, worst["id"])
        port = self.summary.get("ports", {}).get("port1" if bridge == "primary" else "port2", {})
        voltage = port.get("voltage_avg", {}).get("value")
        if voltage is None:
            voltage = max(stress.blocking_voltages) if stress.blocking_voltages else None
        if voltage is None:
            raise ValueError(f"Cannot determine the {bridge} bus voltage from the summary")
        return stress, float(round(voltage, 3))

    def requirement(self, stress: SwitchStress, vdc: float) -> Requirement:
        """The demand of one DAB switch as the topology-free checks read it."""
        return Requirement(
            label=stress.switch_id,
            reference_voltage=vdc,
            peak_voltage=max(
                [vdc]
                + list(stress.blocking_voltages)
                + ([stress.v_ds_max] if stress.v_ds_max else [])
            ),
            current_rms=stress.current_rms,
            current_peak=max(
                abs(stress.current_peak_forward or 0), abs(stress.current_peak_reverse or 0)
            ),
            turn_off=tuple(Event(current=c) for c in stress.turn_off_currents),
            turn_on=tuple(Event(current=c) for c in stress.turn_on_currents),
            all_turn_on_soft=all(stress.zvs_turn_on) if stress.zvs_turn_on else False,
            mean_power=lambda energy: self.frequency * energy / stress.periods,
        )

    # -- loss from canonical tensors ---------------------------------------------------
    def canonical_loss(self, device, stress, vdc, tj) -> tuple[DABLossResult, list[str]]:
        flags = []
        s = self.settings
        policy = EnvelopePolicy(allow_extrapolation=s.allow_extrapolation)
        op = operating_point(
            junction_temperature=tj,
            dc_bus_voltage=vdc,
            switching_frequency=self.frequency,
            gate_resistance_on=s.gate_resistance_on,
            gate_resistance_off=s.gate_resistance_off,
            gate_voltage_on=s.gate_voltage_on,
            gate_voltage_off=s.gate_voltage_off,
        )
        evaluator = DABLossEvaluator(stress, policy=policy)
        try:
            return evaluator.evaluate_detailed(device=device, operating_point=op), flags
        except ValueError as exc:
            if "PLECS model range" not in str(exc):
                raise
            flags.append(f"gate_resistance_outside_model_range_table_reference_used: {exc}")
            op = operating_point(
                junction_temperature=tj,
                dc_bus_voltage=vdc,
                switching_frequency=self.frequency,
                gate_voltage_on=s.gate_voltage_on,
                gate_voltage_off=s.gate_voltage_off,
            )
            return evaluator.evaluate_detailed(device=device, operating_point=op), flags

    # -- assessment --------------------------------------------------------------------
    def assess(self, pool: DevicePool, bridge: str, stress: SwitchStress, vdc: float):
        s = self.settings
        tj = s.junction_temperature
        reasons = []
        req = self.requirement(stress, vdc)
        electrical = electrical_check(s, pool, req)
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
                f"Continuous current rating {electrical.id_rating:g} A ({electrical.id_rating_condition}) "
                f"vs I_rms {stress.current_rms:.2f} A (margin {electrical.rms_current_margin:.2f})"
            )
        loss_at = None
        loss_flags = []
        result = None
        has_tensors = (
            pool.canonical is not None
            and pool.canonical.switching.curves
            and pool.canonical.conduction.curves
        )
        if electrical.derating_pass is False:
            loss = LossEstimate(
                evidence="canonical_tensor"
                if has_tensors
                else ("datasheet_point" if pool.candidate else "missing"),
                method="not evaluated: the device fails the voltage derating gate for this bridge",
                flags=("not_evaluated_derating_failed",),
            )
        elif has_tensors:
            try:
                result, loss_flags = self.canonical_loss(pool.canonical, stress, vdc, tj)
            except ValueError as exc:
                result = None
                loss = LossEstimate(
                    evidence="canonical_tensor",
                    method=f"tensor evaluation failed: {exc}",
                    flags=("tensor_envelope_violation",),
                    coverage_gaps=("operating point outside the manufacturer tensor envelope",),
                )
                reasons.append(f"Loss not evaluated: {exc}")
        if result is not None:
            breakdown = result.breakdown()
            loss = LossEstimate(
                evidence="canonical_tensor",
                conduction=breakdown.get("conduction_loss"),
                turn_off=breakdown.get("turn_off_loss"),
                turn_on=breakdown.get("turn_on_loss"),
                total=result.total_loss,
                complete=result.complete,
                method="DABLossEvaluator on canonical tensors (summary metrics path)",
                flags=tuple(
                    dict.fromkeys(loss_flags + [f for c in result.components for f in c.flags])
                ),
                evidence_ids=tuple(result.evidence_origins),
                coverage_gaps=tuple(
                    dict.fromkeys(
                        f"{n.quantity} ({n.status})" for n in result.coverage if n.status != "exact"
                    )
                ),
            )
            reasons.append(
                f"Losses from canonical tensors at {tj - 273.15:.0f} degC: conduction "
                f"{loss.conduction:.2f} W, turn-off {loss.turn_off:.2f} W, turn-on {loss.turn_on:.2f} W"
            )
            canonical = pool.canonical

            def loss_at(t, _canonical=canonical, _flags=loss_flags):
                evaluated, _ = self.canonical_loss(_canonical, stress, vdc, t)
                if evaluated.total_loss is None:
                    raise ValueError("incomplete loss evaluation")
                return evaluated.total_loss

        elif electrical.derating_pass is False or (has_tensors and result is None):
            pass
        elif pool.candidate is not None:
            loss = datasheet_loss(s, pool.candidate.device, req, tj)
            if loss.complete:
                reasons.append(
                    f"Datasheet-point estimate at {tj - 273.15:.0f} degC: conduction "
                    f"{loss.conduction:.2f} W, turn-off {loss.turn_off:.2f} W, turn-on {loss.turn_on:.2f} W "
                    "(linear V/I scaling; flagged estimate)"
                )
                device = pool.candidate.device

                def loss_at(t, _device=device):
                    estimate = datasheet_loss(s, _device, req, t)
                    if estimate.total is None:
                        raise ValueError("incomplete datasheet estimate")
                    return estimate.total

            else:
                reasons.append(f"Loss estimate incomplete: missing {', '.join(loss.coverage_gaps)}")
        else:
            loss = LossEstimate(evidence="missing", method="no evidence")
            reasons.append("No loss evidence")
        thermal = thermal_check(s, self.thermal, pool, loss.total, loss_at, tj)
        if thermal.tj_at_fixed_loss is not None:
            reasons.append(
                f"Tj {thermal.tj_at_fixed_loss - 273.15:.1f} degC at {loss.total:.2f} W with Rth(j-a) "
                f"{thermal.rth_total:.2f} K/W; headroom to the {s.design_tj_limit - 273.15:.0f} degC "
                f"design limit {thermal.headroom_to_design_limit:.1f} K"
            )
            if thermal.fixed_point is not None and thermal.fixed_point.converged:
                reasons.append(
                    f"Electro-thermal fixed point: Tj {thermal.fixed_point.junction_temperature - 273.15:.1f} "
                    f"degC, {thermal.fixed_point.loss:.2f} W after {len(thermal.fixed_point.iterations)} iterations"
                )
            elif thermal.fixed_point is not None:
                reasons.append(
                    f"Electro-thermal fixed point did not converge: {thermal.fixed_point.reason}"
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
        if electrical.derating_pass is False:
            reasons.append("Excluded: voltage derating limit exceeded")
        if electrical.current_pass is False:
            reasons.append("Excluded: continuous current rating below I_rms")
        if thermal.headroom_to_design_limit is not None and thermal.headroom_to_design_limit <= 0:
            reasons.append("Excluded: no junction-temperature headroom at the design limit")
        if confidence.tier == "C_insufficient":
            reasons.append(
                "Unranked: insufficient evidence (" + "; ".join(confidence.reasons) + ")"
            )
        return CandidateAssessment(
            candidate_id=pool.candidate.device.device_id if pool.candidate else None,
            canonical_id=pool.canonical.device_id if pool.canonical else None,
            manufacturer=pool.manufacturer,
            part_number=pool.part_number,
            package=(pool.candidate.device.package.name if pool.candidate else None)
            or (pool.canonical.package.name if pool.canonical else None),
            integration=(
                pool.candidate.device.classification.integration
                if pool.candidate
                else pool.canonical.classification.integration
            ),
            bridge=bridge,
            electrical=electrical,
            loss=loss,
            thermal=thermal,
            confidence=confidence,
            eligible=eligible,
            reasons=tuple(reasons),
        )

    def screen_bridge(self, bridge: str, pool: tuple[DevicePool, ...]) -> BridgeScreening:
        stress, vdc = self.bridge_stress(bridge)
        assessments = [self.assess(p, bridge, stress, vdc) for p in pool]
        eligible = [a for a in assessments if a.eligible]
        eligible.sort(key=lambda a: (a.confidence.tier, a.loss.total))
        ranked = tuple(a.model_copy(update={"rank": i + 1}) for i, a in enumerate(eligible))
        excluded = tuple(a for a in assessments if not a.eligible)
        return BridgeScreening(
            bridge=bridge,
            dc_bus_voltage=vdc,
            worst_case_switch=stress.switch_id,
            stress=stress,
            ranked=ranked,
            excluded=excluded,
        )

    def screen(
        self, pool: tuple[DevicePool, ...], bridges=("primary", "secondary")
    ) -> ScreeningReport:
        notes = [
            "Confidence tiers are never interleaved in the ranking; datasheet-point estimates "
            "(tier B) are flagged and not comparable with canonical tensor evaluations (tier A).",
            "Turn-on loss is zero where the waveform satisfies the ZVS current condition; a "
            "charge-based verification needs Coss/Eoss evidence.",
            "All evidence is manufacturer model or datasheet data; no laboratory measurement "
            "backs any ranking.",
        ]
        return ScreeningReport(
            settings=self.settings,
            dataset_sha256=self.summary.get("dataset_sha256"),
            switching_frequency=self.frequency,
            bridges=tuple(self.screen_bridge(b, pool) for b in bridges),
            pool=tuple(p.label for p in pool),
            notes=tuple(notes),
        )
