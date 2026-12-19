# AGENTS.md

Guidance for people and coding agents working in this repository. (Agents that only want
to *read* the data use the MCP server: [docs/agents.md](docs/agents.md).)

## What this repository is

Power semiconductor device records with provenance (the data layer), and loss evaluation
and device screening computed from them (the evaluation layer). It contains no topology
model: the electrical stress arrives as an AIPE-Core Component Stress.

## Layout

| Path | Content |
| --- | --- |
| `data/raw/` | Original manufacturer files, byte-identical, SHA-256 in `data/raw/manifest.json`. Never edit |
| `data/canonical/` | The corpus: 163 records built from `data/raw/` by the importer. Regenerated, not hand-edited |
| `data/candidates/` | Datasheet transcriptions (`*.yaml`) and the unreviewed records generated from them |
| `data/datasheets/` | The datasheet tier: one transcription per datasheet (`transcriptions/<maker>/<part>.yaml`), the makers' part lists (`partlists/`) and `index.json`. The records (`records/`) are generated, git-ignored and shipped in the release data asset; see its README |
| `data/manufacturers.json` | The manufacturer register: makers, access, their terms as quoted, record counts |
| `data/contributed/` | Community contributions, one directory each; see `CONTRIBUTING.md` |
| `legacy/` | V1/V2 conversions kept as fixtures for the migration tests |
| `src/aipe_devices/` | The package; the two layers are listed in [docs/layers.md](docs/layers.md) |
| `scripts/` | Generators (`generate_*.py`), the site builder, the Core check, the plugin skill sync |
| `examples/` | Generated examples and format demonstrations |
| `tests/fixtures/` | Includes byte-identical copies from AIPE-Core and AIPE-Workflows; see its README |
| `site/`, `skills/`, `plugins/` | The Data Explorer, the lookup skill and the Claude Code / Codex plugins |
| `docs/` | Documentation; `wanted-measurements.md`, `inverter-100kw-evaluation.md`, `manufacturers.md` and `datasheet-coverage.md` are generated |
| `aipe.yaml` | Capability manifest read by AIPE-Registry |

## Commands

```sh
python -m pip install -e '.[dev]'
ruff check src tests scripts examples && ruff format --check src tests scripts examples
pytest -q
python scripts/generate_wanted.py --check
python scripts/generate_inverter_report.py --check
python scripts/generate_datasheet_records.py        # writes the git-ignored tier records
python scripts/generate_datasheet_records.py --check
python scripts/generate_manufacturers.py --check
aipe-devices self-test
python scripts/sync_plugin_skills.py --check
aipe-devices validate-contribution --allow-synthetic examples/contribution/*/
```

## Rules

- **Rights.** Manufacturer data keep their owners' rights. The Wolfspeed model data may be
  redistributed by the repository owner's determination of 2026-12-08 (`data/rights.json`,
  `LICENSING.md`); the rights in the datasheet candidates and in the datasheet tier are not
  established. No datasheet file, figure or descriptive text is stored, only values and
  locators. Do not name a
  licence for manufacturer data, do not write that a manufacturer granted permission, and
  do not change a rights field or the rights register without a statement from the owner.
  Nothing with unclear rights is imported. Not decided, so not to be started: a dataset
  on another host and publication on a package index.
- **Never invent device data.** A missing value stays missing; nothing is estimated,
  interpolated into a record, or filled from memory. Model values are never labelled as
  measurements. Contributed data are never labelled reviewed before a named person has
  looked at them. In the datasheet tier every expected quantity is present or absent with a
  reason from the closed list, a curve printed only as a figure is not digitised, and a
  record's review status says who checked it (`machine_transcribed`, `sample_checked`,
  `reviewed`); a machine check is never called a review.
- **Original files** under `data/raw/` and in accepted contributions are evidence: never
  modify them; checksums must keep matching.
- **Layers.** Data-layer modules do not import evaluation-layer modules; evaluation code
  reads records through the data layer's public interface and never branches on the
  topology of a stress document (`tests/unit/test_layers.py`).
- **The DAB results must not change.** `dab-losses` and `dab-screen` are recorded by
  AIPE-Workflows. `tests/integration/test_switch_loss.py` reproduces those records; keep
  it green, and keep the capability ids and output schemas that mention `dab`.
- **Generated files** (`docs/wanted-measurements.md`, `docs/inverter-100kw-evaluation.md`,
  `docs/manufacturers.md`, `docs/datasheet-coverage.md`, `data/datasheets/records/`,
  `examples/`, the plugin copies of the skill) are changed through their generator.
- **Units.** SI and kelvin in records and results; quantities are `{value, unit}`.
- **Schema.** Domain schema 3.0.0 is the format of every record in the tree. A change of
  shape needs a new schema version and a migration.
- The MCP server and the Data Explorer are read-only. The Pages deployment is manual and
  is the repository owner's decision.

## Releasing

Set the version in `pyproject.toml`, `src/aipe_devices/__init__.py`, the two plugin
manifests and the two marketplace files (and the install lines that name the tag in `README.md`,
`docs/agents.md` and `aipe.yaml`); add a `## <version>` section to `CHANGELOG.md`.
After CI succeeds on `main`, `.github/workflows/release.yml` creates the tag `v<version>`
and the GitHub Release from that section, if the tag does not exist yet, and attaches the data
asset built by `scripts/build_data_asset.py`.
