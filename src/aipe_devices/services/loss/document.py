"""Loss of every switch position of an AIPE-Core Component Stress document or set.

A document describes one operating point of any topology; a set describes one design at
several operating points. Each symmetry class of switches is evaluated once with the
device and the number of parallel devices assigned to it, and multiplied by the number
of positions in the class. Evaluation layer: reads device records, writes nothing.
"""

from dataclasses import dataclass

from aipe_devices.domain.base import Model
from aipe_devices.domain.conditions import OperatingCondition
from aipe_devices.domain.device import PowerSemiconductorDevice
from aipe_devices.services.interpolation import EnvelopePolicy

from .switch import ReversePolicy, SwitchLossEvaluator, SwitchLossResult

SCHEMA = "aipe-switch-loss-evaluation/0.1"


@dataclass(frozen=True)
class Realisation:
    """How the positions of one symmetry class are built: a device type and how many in parallel."""

    device: PowerSemiconductorDevice
    n_parallel: int = 1


class ClassLoss(Model):
    symmetry_class: str
    positions: tuple[str, ...]
    groups: tuple[str, ...]
    result: SwitchLossResult
    class_loss: float | None


class DocumentLoss(Model):
    stress_id: str
    topology_label: str | None
    classes: tuple[ClassLoss, ...]
    total_loss: float | None
    complete: bool
    note: str = (
        "topology_label is copied from the stress document for the reader; the evaluation "
        "does not use it"
    )


class MemberLoss(Model):
    member_id: str
    role: str
    weight: float | None
    loss: DocumentLoss


class SetLoss(Model):
    set_id: str
    weight_basis: str | None
    members: tuple[MemberLoss, ...]
    worst_member: str | None
    worst_total_loss: float | None
    worst_by_class: dict[str, dict]
    weighted_mean_loss: float | None
    weighted_mean_by_class: dict[str, float]
    complete: bool
    notes: tuple[str, ...]


def _realisations(document, realisation) -> dict[str, Realisation]:
    classes = list(document.switch_classes)
    if isinstance(realisation, Realisation):
        return {class_id: realisation for class_id in classes}
    unknown = sorted(set(realisation) - set(classes))
    missing = sorted(set(classes) - set(realisation))
    if unknown or missing:
        raise ValueError(
            f"Realisations must name every switch class once; missing {missing}, unknown "
            f"{unknown}; the document declares {classes}"
        )
    return dict(realisation)


def evaluate_document(
    document,
    realisation: Realisation | dict[str, Realisation],
    operating_point: OperatingCondition,
    *,
    policy: EnvelopePolicy | None = None,
    reverse_conduction: ReversePolicy = "gate_aware",
    profile_windows: int = 0,
) -> DocumentLoss:
    """Evaluate every switch class of an ``aipe_core.ComponentStress``."""
    classes = []
    for class_id, chosen in _realisations(document, realisation).items():
        slots = document.members(class_id)
        result = SwitchLossEvaluator(
            document.switch_classes[class_id],
            n_parallel=chosen.n_parallel,
            policy=policy,
            reverse_conduction=reverse_conduction,
        ).evaluate_detailed(
            device=chosen.device, operating_point=operating_point, profile_windows=profile_windows
        )
        classes.append(
            ClassLoss(
                symmetry_class=class_id,
                positions=tuple(slot.id for slot in slots),
                groups=tuple(dict.fromkeys(slot.group for slot in slots if slot.group)),
                result=result,
                class_loss=None if result.total_loss is None else result.total_loss * len(slots),
            )
        )
    totals = [c.class_loss for c in classes]
    return DocumentLoss(
        stress_id=document.id,
        topology_label=document.topology,
        classes=tuple(classes),
        total_loss=None if any(t is None for t in totals) else sum(totals),
        complete=all(c.result.complete for c in classes),
    )


def evaluate_set(
    stress_set,
    realisation: Realisation | dict[str, Realisation],
    operating_point: OperatingCondition,
    *,
    policy: EnvelopePolicy | None = None,
    reverse_conduction: ReversePolicy = "gate_aware",
) -> SetLoss:
    """Worst case and weighted mean over an ``aipe_core.StressSet``.

    The worst member (for sizing) is taken over all members; the weighted mean (for
    scoring) over the members that carry a weight, as ``StressSet`` defines them. The
    same junction temperature is used for every member: the electro-thermal loop is
    not part of this repository.
    """
    losses = {
        member.id: evaluate_document(
            member.stress,
            realisation,
            operating_point,
            policy=policy,
            reverse_conduction=reverse_conduction,
        )
        for member in stress_set.members
    }
    by_stress = {id(member.stress): losses[member.id] for member in stress_set.members}
    notes = []

    def total(stress):
        value = by_stress[id(stress)].total_loss
        if value is None:
            raise ValueError("A member has no evaluable total loss")
        return value

    def class_total(class_id):
        def value(stress):
            entry = next(c for c in by_stress[id(stress)].classes if c.symmetry_class == class_id)
            if entry.result.total_loss is None:
                raise ValueError(f"{class_id} has no evaluable loss in one member")
            return entry.result.total_loss

        return value

    class_ids = list(dict.fromkeys(c.symmetry_class for d in losses.values() for c in d.classes))
    shared = [
        cid
        for cid in class_ids
        if all(any(c.symmetry_class == cid for c in d.classes) for d in losses.values())
    ]
    if len(shared) != len(class_ids):
        notes.append("Members declare different switch classes; only shared classes are compared")
    worst_member = worst_total = mean = None
    worst_by_class: dict[str, dict] = {}
    mean_by_class: dict[str, float] = {}
    try:
        member, worst_total = stress_set.worst(total)
        worst_member = member.id
        for cid in shared:
            m, value = stress_set.worst(class_total(cid))
            worst_by_class[cid] = {"member": m.id, "position_loss": value}
    except ValueError as exc:
        notes.append(f"Worst case not evaluated: {exc}")
    weighted = [m for m in stress_set.members if m.weight]
    if not weighted:
        notes.append("No member carries a weight; no weighted mean")
    else:
        try:
            mean = stress_set.weighted_mean(total)
            for cid in shared:
                mean_by_class[cid] = stress_set.weighted_mean(class_total(cid))
        except ValueError as exc:
            notes.append(f"Weighted mean not evaluated: {exc}")
        unweighted = [m.id for m in stress_set.members if not m.weight]
        if unweighted:
            notes.append(f"Members without weight take no part in the mean: {unweighted}")
    return SetLoss(
        set_id=stress_set.id,
        weight_basis=stress_set.weight_basis,
        members=tuple(
            MemberLoss(member_id=m.id, role=m.role, weight=m.weight, loss=losses[m.id])
            for m in stress_set.members
        ),
        worst_member=worst_member,
        worst_total_loss=worst_total,
        worst_by_class=worst_by_class,
        weighted_mean_loss=mean,
        weighted_mean_by_class=mean_by_class,
        complete=all(d.complete for d in losses.values()),
        notes=tuple(notes),
    )
