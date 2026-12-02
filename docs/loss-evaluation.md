# Loss evaluation and screening from a Component Stress

The evaluation layer answers two questions for a switch position of any converter: what
would this device dissipate here, and which devices qualify. Its input is the
[Component Stress](https://github.com/AIPE-Labs/AIPE-Core/blob/v0.2.0/docs/component-stress.md)
of AIPE-Core 0.2.0. It never reads the topology label.

All device values are manufacturer model tables or datasheet points. None is a
measurement. Whatever the records cannot support is reported in `coverage`, not estimated.

## Loss of a position

```python
import aipe_core
from aipe_devices.repository.json_repository import JsonDeviceRepository
from aipe_devices.services.loss.switch import SwitchLossEvaluator, operating_point

document = aipe_core.load_component_stress("component-stress.json")
stress = document.switch_classes["class.bridge-switch"]          # aipe_core.SwitchStress
device = JsonDeviceRepository("data/canonical").get("wolfspeed_cab450m12xm3")
result = SwitchLossEvaluator(stress, n_parallel=1).evaluate_detailed(
    device=device,
    operating_point=operating_point(junction_temperature=398.15, gate_resistance_on=2.5,
                                    gate_resistance_off=2.5),
    profile_windows=12,
)
result.breakdown()      # W per position: conduction (forward, reverse), turn-off, turn-on, total
result.coverage         # what was interpolated, approximated or unavailable
result.profile          # loss in 12 equal parts of the period, in time order
```

| Term | How it is evaluated |
| --- | --- |
| Conduction | Exact integral of `v(Tj, i/n) * i` over the piecewise-linear current of the stress. Forward current: gate-on table. Reverse current with the gate on: the negative-current part of the gate-on table (channel). Reverse current with the gate off: the gate-off (body diode) table |
| Turn-off, turn-on | One energy per event from the Eoff / Eon table at the event's voltage and `current / n`, scaled for the gate resistance where the record allows. Soft events cost nothing; unknown commutation counts as hard |
| Reverse recovery | Not evaluated: the records carry no recovery energy. The events are counted and reported as a gap, and the total is flagged `reverse_recovery_not_included` |
| `n_parallel` | The stress belongs to the position. `n` devices share the current equally; every table is read at `current / n`; all results are those of the whole position (`loss_per_device` is given too) |
| Junction temperature | An argument. The electro-thermal loop is not part of this evaluation |
| Envelope | A current, voltage or temperature outside a table raises an error unless `EnvelopePolicy(allow_extrapolation=True)`; then the result is flagged |

`profile_windows` gives the loss over time that a thermal model needs for the
junction-temperature ripple at the fundamental frequency of an inverter.

## A document, and a set of operating points

```python
from aipe_devices.services.loss.document import Realisation, evaluate_document, evaluate_set

loss = evaluate_document(document, Realisation(device, n_parallel=1), op)
loss.total_loss                       # all positions of all switch classes

stress_set = aipe_core.load_stress_set("component-stress-set.json")
result = evaluate_set(stress_set, {"class.primary-bridge-switch": Realisation(a),
                                   "class.secondary-bridge-switch": Realisation(b, 2)}, op)
result.worst_member, result.worst_total_loss      # for sizing: over all members
result.weighted_mean_loss                         # for scoring: over the weighted members
```

A class is evaluated once and multiplied by its number of positions. For a set, the worst
case and the weighted mean use `StressSet.worst` and `StressSet.weighted_mean` of AIPE-Core.

## Screening

```python
from aipe_devices.services.selection import PositionScreening, ScreeningSettings, build_pool

report = PositionScreening(settings, parallel_options=(1, 2, 3, 4, 6, 8)).screen_document(document, pool)
```

For every switch class and every device of the pool, the parallel counts are tried in
ascending order. The first count that passes every gate is reported, with the reason
each smaller count failed:

1. voltage derating: blocking voltage of the stress against the rating;
2. current: continuous rating against the rms current per device;
3. loss: tier A from model tables, tier B from datasheet points scaled linearly in voltage and current;
4. junction temperature at that loss, with the given case-to-sink resistance per device and sink-to-ambient resistance per position;
5. confidence tier: a device without a voltage rating or a complete loss is never ranked.

Ranking: tier A before tier B, then by position loss. The count is the smallest that
qualifies, not an optimum. A set is screened on the member with the highest rms current
of the class; `weighted_mean_loss` scores each ranked realisation over the weighted members.

## Hand-over to a thermal model

```python
from aipe_devices.services.loss.document import thermal_handover

handover = thermal_handover(document, Realisation(device, 3), (298.15, 398.15, 448.15), windows=12)
handover["classes"][0]["loss"]    # {"profile_at_tj": {"period_s": 0.02, "rows": [{"tj_C": 25.0, "power_W": [...]}, ...]}}
```

The loss is **per device** (the position loss divided by the number in parallel), at each
junction temperature asked for, as the mean (`power_W_at_tj`) or, with `windows`, over
the repetition period (`profile_at_tj`). The `loss` object has the keys that
AIPE-Thermal-Design 0.3.0 reads. Temperatures outside a table are left out and listed
under `skipped`. Switch and diode are not separated: see
[high-power-coverage.md](high-power-coverage.md). Command line:
`aipe-devices switch-losses --stress FILE --device ID --parallel N --tj K --handover-tj K K K [--profile N]`.

## Command line

```sh
aipe-devices switch-losses --stress FILE --device ID [--parallel N] --tj K [--rg-on R --rg-off R] [--profile N]
aipe-devices switch-losses --stress FILE --assign CLASS=DEVICE[:N] [--assign ...] --tj K
aipe-devices switch-screen --stress FILE --rth-cs K/W --rth-sa K/W [--parallel 1 2 3 4 6 8] [--tj K]
```

`FILE` is a Component Stress document or a Component Stress Set. Output schemas:
`aipe-switch-loss-evaluation/0.1` and `aipe-position-screening/0.1`.

## The DAB commands

`dab-losses`, `dab-screen` and `measurement-requests` read the older DAB waveform summary
and keep their output shapes (`aipe-dab-loss-evaluation/0.1`, `aipe-dab-screening/0.1`).
They run the same code: `services/loss/dab.py` and `services/selection/dab.py` only read
the summary and shape the report. Tests reproduce the committed `examples/dab` files and
the screening that AIPE-Workflows recorded for the 10 kW DAB to a relative tolerance of
1e-12. Exact equality across interpreters is not possible, because Python 3.12 changed
the accuracy of the built-in `sum()`; on one interpreter the output is byte-identical.

Two differences between the summary path and the Component Stress path, on the same
converter: the summary without a waveform has only the rms current, so its conduction
loss uses the secant resistance at the rms current (a few percent from the integral);
and the summary uses one bus voltage for all events where the stress gives each event
its own.

## A worked example

`python scripts/generate_inverter_report.py` writes a report of all of this on AIPE-Core's
100 kW three-phase inverter example, with the places where the data stop. The report is
generated locally and is not committed while the rights in the manufacturer model data
are being clarified.
