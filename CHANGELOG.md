# Changelog

## 3.6.0 — Datasheet tier, batch 2: SiC modules and IGBT (2026-12-23)

No change to the domain schema (3.0.0), to any canonical or candidate record, or to the DAB results. The 501
datasheet records of 3.5.x keep their ids and values.

**What the datasheet tier is and is not.** 998 records of 8 manufacturers: 483 discrete SiC MOSFETs, 186 SiC
MOSFET modules, 198 discrete IGBTs, 121 IGBT modules and 10 others. They are machine transcriptions of the tables
of the manufacturers' datasheets: 859 are `machine_transcribed` (one automated reading, nobody compared it with the
datasheet) and 139 are `sample_checked` (an independent automated second reading found no difference); **no record
has been reviewed by a person**. Curves printed as figures are not digitised. The rights in the values are not
established: where a manufacturer's published terms were read, they restrict reuse of its site content and no
consent was obtained (`source_terms_restrict_reuse_no_consent`). The 497 new records are published under that same
label by the repository owner's decision at the merge of this release; `data/rights.json` is unchanged.

- **Batch 2.** Eleven part lists from the makers' own sites (2 016 names of Infineon, onsemi, ROHM, Wolfspeed and
  Mitsubishi Electric). SiC MOSFET modules: every listed part that is not an automotive variant. IGBT discretes
  and modules: a part chosen by a written rule (voltage class, topology, newest generation first, random draw with
  seed 20261223 where the budget ended); the rule and the reason of every part left out are in the list files and
  counted in `docs/datasheet-coverage.md`. 562 names selected, printed in 493 datasheets, all retrieved; 12 names
  without a retrievable datasheet are identity-only records.
- **Transcription format 0.3** (0.2 files stay valid): `topology` as printed, `switch_count`, `also_covers` (one
  record per datasheet, with every part name it covers), and per value the `element` (transistor, diode, brake
  transistor, NTC, module ...) and the `basis` it is printed on (per switch, per arm, per leg, per module, per
  device, not stated). New quantities `ic_nom`, `isc`, `vds_on`; units kΩ, V rms, °C/kW. Records carry the flags
  `element:`, `value_basis:`, `topology:`, `switch_count:`.
- **Nothing is converted.** No code converts a module value between bases, and no evaluation or screening code
  reads the datasheet tier; a test holds both. A value whose basis is `not_stated` must not be compared per switch.
- **Second reading.** 110 datasheets (the 11 of the module pilot and 20 % per maker and scope, seed 20261223):
  6 952 values compared, 129 present in one reading only or filed differently, none a different number from the
  same cell. 59 datasheets without a difference are `sample_checked`; the differences of the others are listed in
  `data/datasheets/second-reading-2026-12-23.json` and were not resolved.
- **Part number against rating** (`scripts/check_part_number_encoding.py`): the voltage class agrees for 481 of 481
  names that encode one; the current for 174 of 292. The differences are reported in `docs/datasheet-tier.md`; no
  transcription was changed to fit a name.
- **Manufacturer register.** Mitsubishi Electric is read and its terms are quoted; notes say why Vishay's IGBTs
  and Semikron Danfoss are not collected and that ROHM's module list is incomplete.
- `aipe.yaml` declares `data_rights` (AIPE-Registry v0.4.0): the model tables by the owner's determination, the
  datasheet tier and the candidates as their sources' terms were read or not. CI validates the manifest with the
  Registry validator of v0.4.0.
- The description of `sample_checked` now says what is done: a second automated reading found no difference; a
  datasheet with a difference stays `machine_transcribed` and its differences are listed, not resolved.
- Not held: I²t and transconductance (no place in the record format; named in notes). 165 of the 307 module
  datasheets print no topology word in their tables and carry none.

## 3.5.1 — Manifest in line with 3.5.0 (2026-12-19)

No change to code behaviour, to the domain schema or to any record; the data asset holds the same 501 datasheet
records.

- `aipe.yaml` now says what 3.5.0 added: the datasheet tier and the manufacturer register as outputs; the
  limitation that the tier is transcribed by machine, that a fifth of the batch was re-read by a second machine
  reading, that no person has reviewed any record and that values printed only as curves are not included; that
  the full records are in the release data asset; the rights sentence as in `LICENSING.md`; the first task names
  what the collections hold.
- README: the counts are checked against the data by a test (163 canonical, 19 candidates, 501 datasheet records,
  43 makers in the register), as are the counts the manifest states.

## 3.5.0 — Manufacturer register and datasheet tier: SiC MOSFET discretes, batch 1 (2026-12-19)

No change to the domain schema (3.0.0), to any canonical or candidate record, or to the DAB results.

**What the datasheet tier is and is not.** 501 records of 8 manufacturers, 484 of them discrete SiC MOSFETs of
Infineon, Wolfspeed, onsemi, ROHM and Vishay. They are machine transcriptions of the tables of the manufacturers'
datasheets: 421 are `machine_transcribed` (one automated reading, nobody compared it with the datasheet) and 80 are
`sample_checked` (an independent automated second reading found no difference); **no record has been reviewed by a
person**. Curves printed as figures are not digitised. The rights in the values are not established: where a
manufacturer's published terms were read, they restrict reuse of its site content and no consent was obtained
(`source_terms_restrict_reuse_no_consent`). This label is a more exact name for the state the records were already
published in, not a new decision.

- **Batch 1.** Part lists of five makers taken from their own sites (`data/datasheets/partlists/`, 837 parts
  listed). Collected: the 482 parts of the 1200 V and 650/750 V classes that are not automotive variants and not
  marked other than active; 480 datasheets were retrieved and transcribed, 2 could not be retrieved and are
  identity-only records with every quantity absent as `source_not_retrievable`. Left out and listed with the reason:
  282 automotive variants, 67 parts of other voltage classes, 6 parts marked obsolete, last shipments or not
  recommended. 59 Wolfspeed datasheet records link to the canonical model record of the same part.
- **Voltage rating from the summary table.** 110 parts (Infineon 650 V and 750 V families) carry their
  drain-source voltage rating from the datasheet's key-parameter table only, because the maximum-ratings table
  has no such row; the value is entered without a min/typ/max column and flagged
  `printed_in_summary_table_only`. `not_stated_in_source` is used only when no table of the document prints the
  quantity.
- **Second reading.** 97 of the 480 datasheets (20 % per maker, drawn with the recorded seed 20261219) were re-read
  from the rendered pages by an independent automated reader. 5 501 values were compared, 61 (1.1 %) were present
  in one reading only or in another column; no number was read differently from the same cell. The 74 datasheets
  without a difference are `sample_checked`; the 23 others stay `machine_transcribed`. The summary-table voltage
  ratings were entered after this reading (24 of them in sampled datasheets) and were not part of it; the
  affected records say so.
- **Records are generated, not committed.** The transcriptions are the source and stay in git with
  `data/datasheets/index.json`. The generated records (38 MB) are neither committed nor in the wheel: a release
  carries them in the data asset `aipe-semiconductor-data-<version>.zip`, a complete `data/` root for
  `AIPE_DEVICES_DATA`. Without it the query interface, the command line and the MCP server answer from the index
  and say where the values are; `aipe-devices self-test` and the first commands need no asset.
- **More keys** in the transcription format: breakdown voltage, avalanche ratings, dv/dt ruggedness, module lead
  resistance, NTC; the body-diode current ratings, the breakdown voltage and the avalanche energy are expected for
  a MOSFET. The 27 pilot records mark the newly expected quantities `not_yet_transcribed`. Transconductance and I²t
  have no unit in domain schema 3.0.0 and are not entered.

The following was merged on 2026-12-19 without a release and is part of 3.5.0:

- **Manufacturer register.** `data/manufacturers.json` and the generated `docs/manufacturers.md` list 43 makers
  of power semiconductors: whether their site could be read automatically on 2026-12-19, where their datasheets
  are, a short quotation from their own terms with URL and date where those could be read, how many records the
  repository holds, and a status. Makers nothing was collected from are place-holders; company facts not checked
  on an official page are marked. Rights status is `not_established` for every maker.
- **Datasheet tier (pilot).** `data/datasheets/`: one transcription per datasheet and a generated schema 3.0.0
  record with its dossier, for 27 parts of 8 manufacturers. Minimum, typical and maximum are kept apart, with the
  printed unit, the printed conditions, page and table. Every quantity the technology expects is present or
  absent with one reason from a closed list. A record's review status is `machine_transcribed`, `sample_checked`
  or `reviewed`; none is `reviewed`. Records of parts that have a canonical record link to it and are never
  merged with it. No datasheet file, figure or descriptive text is stored. The values are transcribed from
  manufacturers' datasheets whose reuse rights are not established.
- The query interface, the command line, the MCP server and the Data Explorer know the collection `datasheet`
  and show its review status; the Explorer's count "Reviewed by a person" now counts only records a person
  reviewed. (The wheel carried the tier's records at that commit; since batch 1 it carries their index.)
- New: `scripts/generate_datasheet_records.py`, `scripts/generate_manufacturers.py`,
  `scripts/compare_datasheet_reread.py`, `docs/datasheet-tier.md`, `docs/datasheet-transcription.md`,
  `docs/datasheet-coverage.md`. The unit registry gained µA, nA, kA, pC, K/kW, % and a few rate units.

## 3.4.1 — Core from PyPI, manifest follow-ups (2026-12-09)

No change to code behaviour, to the domain schema or to any record.

- `aipe-core` is now taken from PyPI (`aipe-core[validation]>=0.2.2,<0.3`) instead of its git tag, so the
  dependency no longer needs git and follows the 0.2.x contract line. The self-test reproduces the stored loss
  point with aipe-core 0.2.2.
- `aipe.yaml`: the documentation entry point names the release tag instead of `main`; the plugin commands were
  run with the Claude Code CLI in an isolated configuration directory (both exit 0).
- CI validates the manifest with the plain validator of AIPE-Registry `v0.3.1`, together with AIPE-Core's
  manifest; `scripts/check_manifest.py`, a workaround for a defect of Registry 0.3.0, is removed.

## 3.4.0 — One-line start, rights record of the Wolfspeed model data, inverter report (2026-12-08)

No change to the domain schema (3.0.0) or to any record. The DAB commands and their outputs are unchanged.

- **Rights record.** According to the repository owner's determination of 2026-12-08, the Wolfspeed model data
  (the PLECS model files, the records normalised from them and the earlier conversions) may be redistributed.
  The determination is recorded in `data/rights.json` and `LICENSING.md`, with what it does not say: the
  maintaining sessions have not read the manufacturer's terms at their source, no licence is named and no
  permission by the manufacturer is recorded. Wolfspeed remains the named source and owner; AIPE is not
  affiliated with or endorsed by Wolfspeed. The records are unchanged (their rights fields keep what the source
  stated, which is nothing); the query interface, the MCP server and the Data Explorer report the new rights
  status `redistribution_permitted_by_repository_owner`. The datasheet candidates stay `not_established`.
- **The package carries the records.** A built wheel bundles the 163 canonical records, the candidate records
  and the rights register (`setup.py`; wheel about 1.4 MB, about 11 MB installed). The original manufacturer
  files and `legacy/` are not bundled. Records are looked for in `$AIPE_DEVICES_DATA`, then in the installed
  package, then in a checkout.
- **`aipe-devices self-test`**: records present, a known device found, one loss point reproduced against a
  stored value; fails when the records are absent or a table has changed. **`aipe-devices devices`** lists
  devices with data class, collection and rights status. Reading commands (`switch-losses`, `switch-screen`,
  `dab-losses`, `dab-screen`, `measurement-requests`, `explore`) no longer need to run inside a checkout.
- `aipe.yaml`: `quickstart` (one-line install from the release tag, self-test, first command, MCP server,
  plugin, entry points) and `tasks`, for AIPE-Registry 0.3.0; CI validates the manifest against the Registry
  index at `v0.3.0` (`scripts/check_manifest.py`).
- `docs/inverter-100kw-evaluation.md` (generated, checked in CI): the evaluation and screening on AIPE-Core's
  100 kW inverter example with the places where the data stop.
- Package licence expression: `MIT AND LicenseRef-AIPE-Manufacturer-Data` (the wheel is no longer code only).

## 3.3.0 — Topology-free loss evaluation and screening on AIPE-Core 0.2.0 (2026-12-02)

No change to the domain schema (3.0.0) or to any data file. The DAB commands and their outputs are unchanged.

- Topology-free loss evaluation. `services/loss/switch.py` (`SwitchLossEvaluator`) evaluates one switch position
  from an AIPE-Core 0.2.0 Component Stress record (`aipe_core.SwitchStress`) without reading the topology: exact
  conduction integral over the piecewise-linear current (channel and gate-off diode conduction told apart by the
  gate flag), switching energy per event at the event's own voltage, and the loss over time
  (`profile_windows`) that a thermal model needs for junction-temperature ripple. `n_parallel` devices share the
  position current. Reverse-recovery events are reported as a coverage gap: the records carry no Err or Qrr.
- `services/loss/document.py`: `evaluate_document` (every switch class of a document, times its positions) and
  `evaluate_set` (worst case and weighted mean over an AIPE-Core `StressSet`). CLI `aipe-devices switch-losses`.
- `services/loss/dab.py` is now a thin layer over the same evaluator for the DAB waveform summary. Its results
  are unchanged: tests reproduce the committed `examples/dab` files and the screening recorded by AIPE-Workflows
  for the 10 kW DAB to a relative tolerance of 1e-12 (the last digit depends on the Python version, because
  Python 3.12 changed the accuracy of `sum()`).
- Topology-free screening. `services/selection/position.py`: the checks (voltage derating, current rating,
  loss, junction temperature, confidence tier) read a `Requirement` of one switch position instead of a DAB
  bridge, and `PositionScreening` screens every switch class of a Component Stress document or set. The number
  of devices in parallel is a search variable: for each device the smallest count that passes every gate is
  reported, with the reason each smaller count failed. A set is screened on the member with the highest rms
  current and scored on the weighted mean. CLI `aipe-devices switch-screen`. `services/selection/dab.py` is a
  thin layer over the same checks; its output is byte-identical on one interpreter.
- `scripts/generate_inverter_report.py` writes a report of the evaluation and screening on AIPE-Core's 100 kW
  inverter fixture. The report itself is not committed while the rights in the manufacturer model data are
  being clarified.
- The two layers are documented and checked: `docs/layers.md`, `tests/unit/test_layers.py` (data-layer
  modules do not import evaluation modules; evaluation code reads only the data layer's public interface and
  never branches on a topology). `GUARD_TEMPERATURE_K` moved to `schema/constants.py`.
- New documentation: `AGENTS.md`, `docs/loss-evaluation.md`; README rewritten for the repository as it is.
  `tests/unit/test_docs_links.py` checks every relative Markdown link.
- Removed, because nothing used them: the session reports `docs/phase2-report.md`, `docs/refactor-report.md`,
  `docs/audit.md`, `docs/deletions.md`; `images/logo.png`; the placeholder modules `services/comparison`,
  `services/fitting`, `importers/spice`, `importers/measurement` and `measurement/processing.py` (interfaces
  without an implementation or a caller). Git history keeps them.
- Capability ids added to `aipe.yaml`: `semiconductor-switch-loss-evaluation`,
  `semiconductor-position-screening`. The DAB ids are unchanged.
- Release workflow (`.github/workflows/release.yml`, `scripts/release_notes.py`): after CI succeeds on `main`,
  if `v<version>` has no tag and this file has a section for the version, the tag and a GitHub Release with
  that section as notes are created. It publishes nothing else and does not deploy the Data Explorer.
- `thermal_handover` (`services/loss/document.py`, CLI `switch-losses --handover-tj`): the loss per device over
  junction temperature, as a mean or over the repetition period, in the form AIPE-Thermal-Design 0.3.0 reads.
- `docs/high-power-coverage.md`: a report on covering the high-power end (rights of manufacturer models and
  open datasets, what the record format lacks for a module). Nothing was imported.
- `aipe.yaml`: `compatibility.core` and the `aipe.core` dependency are `0.2.x` (the evaluation layer reads the
  Core 0.2.0 Component Stress); `compatibility.engineering_state` stays `0.1.x`, because the Core candidate
  export still writes the 0.1.0 Engineering State entry.
- New dependency: `aipe-core` 0.2.0 (installed from its git tag).

## 3.2.0 — Graduation: licence, agent and people entry points, contribution window (2026-11-28)

No change to the domain schema (3.0.0) or to any data file. Nothing in the existing Python API is removed.

- MIT `LICENSE` for the code, declared in `pyproject.toml` and `aipe.yaml`; `LICENSING.md` rewritten (code MIT,
  manufacturer data rights not established and not relicensed, AIPE's own data layer CC BY 4.0). Repository and
  AIPE-Core schema addresses point at `AIPE-Labs`; CI checks all Core projections against AIPE-Core `v0.1.0`.
- Entry point for agents: `aipe_devices.api.Database` (read-only queries) and a local stdio MCP server
  (`aipe-devices-mcp`, extra `mcp`) with the tools `database_summary`, `list_sources`, `list_devices`,
  `get_device`, `get_values` and `provenance`. Every value carries unit, stated conditions, data class, source and
  rights status. Claude Code and Codex plugins with the `semiconductor-data-lookup` skill.

- Entry point for people: a static, read-only Data Explorer (`site/`, `scripts/build_site.py`) with an overview, a
  device list, device pages with charts of the stored grid points, and a sources-and-rights page. Every device page
  states the source of the data and that its redistribution rights are not established. The GitHub Pages workflow
  is manual only.

- Contribution window: `aipe_devices.contribution` (declaration model, acceptance rules, status), CLI
  `aipe-devices validate-contribution`, `data/contributed/`, a synthetic format example, issue forms for data
  contributions and for rights holders, `CONTRIBUTING.md`, `docs/wanted-measurements.md` (generated) and
  `docs/dataset-layout.md` (intention only; nothing is published). Contributed data are served by the API, the MCP
  tools `list_contributions` / `get_contribution` and the explorer with their status: submitted, validated, reviewed.
- `docs/conventions-comparison.md`: conventions compared with AIPE-Core 0.1.0 and the magnetics schema v0.2.

## 3.1.0 — DAB loss evaluation, screening and measurement requests

- Python 3.10 support: `StrEnum` backport in `schema/enums.py`, `requires-python >= 3.10`,
  CI matrix 3.10/3.11/3.12. Package version 3.1.0; domain schema stays 3.0.0.
- `services/interpolation`: `NDInterpolator`/`PreparedTensor` multilinear evaluation of
  N-D curves with `EnvelopePolicy` (guard rows >= 773.15 K dropped, extrapolation only
  with `allow_extrapolation=True`, flagged and recorded as `extrapolated` origin).
- `services/loss/dab.py`: `DABLossEvaluator` implementing `LossEvaluator` for a DAB
  switch position from summary metrics or sampled waveforms (HDF5 loader), with
  conduction (forward/reverse, gate-aware third-quadrant policy), turn-off, ZVS-aware
  turn-on, PLECS gate-resistance formula scaling through a restricted grammar
  (`plecs_formula.py`), `physics_derived` records with tensor lineage and a `coverage` list.
- `services/thermal`: Zth(t) step response, exact Cauer -> Foster conversion, junction
  temperature with user-supplied case-to-sink resistance, electro-thermal fixed point.
- `importers/datasheet`: transcription importer (`aipe-datasheet-transcription/0.1`) that
  builds unreviewed candidate records with datasheet URL evidence, `absent` flags and
  canonical-record links; `data/candidates/` with the 2026-10-21 SiC DAB shortlist
  (17 devices + 2 TI reference-design parts) and generated records.
- `services/selection/dab.py`: evidence-tiered DAB screening (derating, current margin,
  losses at Tj, junction-temperature headroom, confidence score; tiers never interleave).
- `services/measurement_requests.py`: prioritised draft `MeasurementRequest`s from
  coverage gaps (static I-V, Rds(on) vs Tj, DPT, reverse conduction, Coss/Eoss, Zth,
  package thermal) with questions, uncertainty targets and benefit x uncertainty scores.
- CLI: `dab-losses`, `dab-screen`, `measurement-requests`, `import-candidates`;
  `examples/dab/` holds outputs generated from the nominal run summary.
- Unit registry: uH/nH/mH, uC, A/us, A/ns, V/us, V/ns, kV, kW/mW, degC/W.
- `aipe.yaml`: capabilities `semiconductor-loss-evaluation`, `semiconductor-dab-screening`,
  `semiconductor-measurement-requests`, `candidate-device-import`.

## 3.0.0 — Foundation refactor

- Added versioned canonical models, SI units, conditions, provenance, lineage and quality.
- Added JSON repository, artifact storage, PLECS importer/exporter, JSON/MATLAB exports,
  and explicit V1/V2 migrations.
- Preserved 164 raw files and 326 legacy JSON files. Rebuilt 163 devices, including
  90 four-dimensional switching tables lost by old converters.
- Added DPT campaign/run/instrument/protocol/recipe/metric metadata, measurement
  schemas, examples and validation; module, reliability and market extensions.
- Added coverage, invalidation, bounded interpolation, thermal resistance, tests and CI.

### Breaking changes

Old root scripts and the monolithic `Transistor` API are retired. V3 does not import
`transistordatabase`. `DUTs/` moved to `data/raw/wolfspeed/`; `standard_database*`
moved to `legacy/v1/` and `legacy/v2/`. `data/canonical/` is the sole official corpus.
The V3 CLI replaces preprocessing/router scripts. PDF/HTML reports and legacy plots
are retired without a V3 replacement in this phase. New services do not implement
all historical working-point, fitting or lifetime methods.

Energy is J, resistance Ohm, absolute temperature K; `C` means electrical charge.
No source temperature/voltage points are removed and no unknown ratings/gate voltages
are synthesized. V2 rating/static assumptions remain derived/inferred records.
