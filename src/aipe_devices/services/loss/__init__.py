from typing import Protocol, runtime_checkable

from aipe_devices.domain.conditions import OperatingCondition
from aipe_devices.domain.curves import ScalarRecord
from aipe_devices.domain.device import PowerSemiconductorDevice


@runtime_checkable
class LossEvaluator(Protocol):
    """Loss contract; converter topology and switching policy must be explicit.

    ``aipe_devices.services.loss.switch.SwitchLossEvaluator`` implements it for a switch
    position of any topology from an AIPE-Core Component Stress;
    ``aipe_devices.services.loss.dab.DABLossEvaluator`` is its layer for a DAB waveform summary.
    """

    def evaluate(
        self, *, device: PowerSemiconductorDevice, operating_point: OperatingCondition
    ) -> tuple[ScalarRecord, ...]: ...
