# The two layers of this repository

One repository, two layers. The boundary is a rule about imports, checked by
`tests/unit/test_layers.py`; the package is not split.

## Data layer: records, provenance, query

What a device record is, where it came from, and how to read it. Nothing here computes a
loss or chooses a device.

| Path under `src/aipe_devices/` | Content |
| --- | --- |
| `domain/`, `schema/` | The record format (domain schema 3.0.0): devices, quantities, conditions, curves, provenance, rights, measurement packages; enums and constants |
| `normalizers/`, `importers/`, `exporters/`, `migration/` | Into and out of the record format: PLECS XML, library files, datasheet transcriptions; PLECS, MATLAB, JSON, Core candidate |
| `repository/`, `storage/` | Reading and writing record files and artifacts |
| `services/validation/`, `services/coverage/`, `services/lineage.py` | Checks on records: shape, engineering rules, what evidence is present, what depends on what |
| `importers/datasheet/tier.py`, `manufacturers.py` | The datasheet tier (one transcription per datasheet, review status, absent reasons) and the manufacturer register |
| `measurement/`, `contribution.py` | Measurement requests and packages; community contributions and their status |
| `api.py`, `mcp/` | The read-only query interface and its MCP server |
| `visualization/`, `explorer.py` | Chart specifications of stored curves |

Data: `data/raw/` (original files), `data/canonical/` (the corpus), `data/candidates/`
(hand-curated datasheet transcriptions), `data/datasheets/` (the datasheet tier),
`data/contributed/` (community data), `data/rights.json` (the repository owner's
determinations about third-party data), `data/manufacturers.json` (the manufacturer
register). A built wheel carries the canonical, candidate and datasheet records, the rights
register and the manufacturer register as `aipe_devices/_bundled`.

## Evaluation layer: loss and screening

What a device would dissipate in a given switch position, and which devices qualify.
It reads records; it never writes them.

| Path under `src/aipe_devices/` | Content |
| --- | --- |
| `services/interpolation/` | Bounded interpolation in a record's tables, with the envelope policy |
| `services/loss/switch.py` | Loss of one switch position from an AIPE-Core `SwitchStress`; no topology |
| `services/loss/document.py` | All switch classes of a Component Stress document; worst case and weighted mean over a set |
| `services/loss/dab.py`, `services/loss/stress.py` | Thin layer and reader for the older DAB waveform summary |
| `services/loss/plecs_formula.py` | Gate-resistance scaling formulas stored with a record |
| `services/selection/position.py` | Screening checks and `PositionScreening` (parallel count as a search variable) |
| `services/selection/dab.py` | Thin layer for the DAB summary |
| `services/thermal/` | Thermal impedance of a record's network, steady junction temperature |
| `services/measurement_requests.py` | Which measurements would reduce the uncertainty of an evaluation |
| `cli_dab.py` | The evaluation commands of the command line |

## The rule

1. A data-layer module does not import an evaluation-layer module.
2. An evaluation-layer module reads the data layer only through its public interface:
   `domain`, `schema`, `repository`, `importers.datasheet` (candidate records),
   `measurement` (requests), `storage.artifact_store` and `api`. It does not open files
   under `data/` itself.
3. The electrical stress comes from AIPE-Core (`aipe_core.SwitchStress`,
   `ComponentStress`, `StressSet`). Evaluation code does not read the topology label of
   a stress document. The two `dab.py` modules exist only to read the older DAB
   summary; they contain no loss physics and no screening rule of their own.
4. `cli.py` and `selftest.py` are the two modules that know both layers: the first
   dispatches the commands, the second checks an installation (records present, one loss
   point reproduced).

Why it matters: the data layer can be served, published and reviewed without the
evaluation code being correct, and the evaluation code can be replaced or moved without
touching a record.
