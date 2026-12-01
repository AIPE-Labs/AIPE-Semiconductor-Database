"""Dual-active-bridge layer over the topology-free switch-position loss evaluator.

Everything physical is in :mod:`aipe_devices.services.loss.switch`. This module only
reads the DAB waveform summary (``aipe-dab-waveform-summary/0.1``) or a sampled DAB
waveform, checks it against the operating point, and returns the result in the
``aipe-dab-loss-evaluation/0.1`` shape that existing consumers record. New code should
pass an AIPE-Core Component Stress to ``SwitchLossEvaluator`` instead.
"""

from aipe_devices.domain.base import Model
from aipe_devices.domain.conditions import OperatingCondition
from aipe_devices.domain.curves import ScalarRecord
from aipe_devices.domain.device import PowerSemiconductorDevice
from aipe_devices.services.interpolation import EnvelopePolicy

from .stress import SwitchStress
from .switch import (
    CoverageNote,
    CoverageStatus,
    LossComponent,
    ReversePolicy,
    SwitchLossEvaluator,
    operating_point,
)

RECIPE = ("dab-switch-loss", "1.0")

__all__ = [
    "RECIPE",
    "CoverageNote",
    "CoverageStatus",
    "DABLossEvaluator",
    "DABLossResult",
    "LossComponent",
    "ReversePolicy",
    "operating_point",
]


class DABLossResult(Model):
    device_id: str
    device_revision: int
    switch_id: str
    operating_point: OperatingCondition
    stress: SwitchStress
    components: tuple[LossComponent, ...]
    total_loss: float | None
    complete: bool
    records: tuple[ScalarRecord, ...]
    coverage: tuple[CoverageNote, ...]
    warnings: tuple[str, ...]
    evidence_origins: dict[str, str]
    recipe: dict[str, str] = {"id": RECIPE[0], "version": RECIPE[1]}

    def breakdown(self) -> dict[str, float | None]:
        return {c.name: c.value for c in self.components}


class DABLossEvaluator(SwitchLossEvaluator):
    """LossEvaluator for a DAB switch position described by a waveform summary."""

    recipe = RECIPE

    def __init__(
        self,
        stress: SwitchStress,
        *,
        policy: EnvelopePolicy | None = None,
        reverse_conduction: ReversePolicy = "gate_aware",
        events_per_period: int = 1,
        zvs_turn_on: bool | None = None,
        threshold_fraction: float = 0.01,
    ):
        super().__init__(
            stress,
            policy=policy,
            reverse_conduction=reverse_conduction,
            events_per_period=events_per_period,
            zvs_turn_on=zvs_turn_on,
            threshold_fraction=threshold_fraction,
        )
        self.stress = stress

    def evaluate_detailed(
        self, *, device: PowerSemiconductorDevice, operating_point: OperatingCondition
    ) -> DABLossResult:
        op = operating_point
        for name in ("junction_temperature", "dc_bus_voltage", "switching_frequency"):
            if getattr(op, name) is None:
                raise ValueError(f"Operating point requires {name}")
        vdc = op.dc_bus_voltage.value
        fsw = op.switching_frequency.value
        stress = self.stress
        warnings = list(stress.notes)
        if stress.switching_frequency and abs(stress.switching_frequency - fsw) > 0.01 * fsw:
            warnings.append(
                f"Operating point frequency {fsw:g} Hz differs from the waveform window "
                f"({stress.switching_frequency:g} Hz)"
            )
        if stress.blocking_voltages:
            worst = max(abs(v - vdc) for v in stress.blocking_voltages)
            if worst > 0.02 * vdc:
                warnings.append(
                    f"Blocking voltage after turn-off deviates from dc_bus_voltage by {worst:g} V"
                )
        if stress.v_ds_max is not None and stress.v_ds_max > 1.05 * vdc:
            warnings.append(f"Waveform v_ds_max {stress.v_ds_max:g} V exceeds the bus by >5 %")
        result = self._compute(device, op, warnings)
        return DABLossResult(
            device_id=device.device_id,
            device_revision=device.revision,
            switch_id=stress.switch_id,
            operating_point=op,
            stress=stress.without_waveform(),
            components=tuple(result.components),
            total_loss=result.total,
            complete=result.complete,
            records=self._records(device, op, result.components, result.used),
            coverage=tuple(dict.fromkeys(result.coverage)),
            warnings=tuple(dict.fromkeys(result.warnings)),
            evidence_origins={cid: str(c.provenance.origin) for cid, c in result.used.items()},
        )
