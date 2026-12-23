# AIPE — Semiconductor Database

AIPE Semiconductor Database is the power-semiconductor part of **AI for Power Engineering**. The Python
package `aipe-devices` does two things, kept apart inside the repository:

- a **data layer**: device records with explicit units, operating conditions, source and rights status,
  served to people (a read-only web page) and to AI agents (a read-only MCP server) from the same files;
- an **evaluation layer**: loss of a switch position and device screening, computed from those records and
  from the electrical stress that AIPE-Core's Component Stress contract describes, for any topology.

Its `aipe.yaml` advertises the capabilities to AIPE-Registry. The domain schema is 3.0.0.

## What is in it

- 163 canonical device records (Wolfspeed SiC: 119 discrete, 44 module models), rebuilt from the manufacturer's
  simulation model files, which are kept byte-identical under `data/raw/`. They are model values, not
  measurements. Their redistribution is permitted by the repository owner's determination of 2026-12-08; no
  licence is named ([LICENSING.md](LICENSING.md)).
- 19 unreviewed datasheet transcriptions (Infineon, onsemi, ROHM, STMicroelectronics, Microchip, Wolfspeed)
  under `data/candidates/`.
- 998 datasheet records of 8 manufacturers in the [datasheet tier](docs/datasheet-tier.md)
  (`data/datasheets/`): 483 discrete SiC MOSFETs, 186 SiC MOSFET modules, 198 discrete IGBTs, 121 IGBT modules
  and 10 others, of Infineon, Wolfspeed, onsemi, ROHM, Mitsubishi Electric and Vishay. Table values
  transcribed by machine, with ratings, each record stating who checked it. 859 are
  `machine_transcribed`, 139 `sample_checked` by a second machine reading; no person has reviewed any. For a
  module, each value says which element it belongs to and on what basis it is printed (per switch, per
  module, not stated); nothing is converted. Rights not
  established; the makers' published terms restrict reuse. What the makers list, what is held and what is missing
  is counted in [docs/datasheet-coverage.md](docs/datasheet-coverage.md). The package carries the tier's index;
  the values are in the data asset of the release (see below).
- A [register of 43 manufacturers](docs/manufacturers.md): which sites can be read, what their own terms say,
  and place-holders for the makers nothing has been collected from yet.
- No laboratory measurement yet. A [contribution window](CONTRIBUTING.md) is open.
- Loss evaluation of one switch position from a Component Stress record: conduction, switching, the loss
  over time, any number of devices in parallel; evaluation over a set of operating points (worst case and
  weighted mean); device screening with the parallel count as a search variable. Every quantity the records
  cannot support is reported as a gap, never estimated.
- Importers (PLECS XML, Excel/CSV/JSON libraries, datasheet transcriptions), exporters (PLECS, MATLAB,
  JSON), coverage analysis, thermal network services and a measurement-package format.

## Installation

Python 3.10 or newer. Runtime dependencies: Pydantic, and AIPE-Core 0.2.x (from PyPI) for the evaluation
layer. A release carries the device records (not the original manufacturer files), so it works
without a clone:

```sh
python -m pip install "aipe-devices[mcp] @ git+https://github.com/AIPE-Labs/AIPE-Semiconductor-Database@v3.6.0"
aipe-devices self-test
aipe-devices devices --query C3M0040120K
```

The datasheet tier's values are not in the package. To read them, download
`aipe-semiconductor-data-3.6.0.zip` from the
[release](https://github.com/AIPE-Labs/AIPE-Semiconductor-Database/releases), unpack it and set
`AIPE_DEVICES_DATA` to its `data/` directory; in a checkout, run `python scripts/generate_datasheet_records.py`.


For development, from a clone:

```sh
python -m pip install -e '.[dev]'
```

## Usage

```python
from aipe_devices.repository.json_repository import JsonDeviceRepository
from aipe_devices.services.coverage import CoverageAnalyzer

repo = JsonDeviceRepository("data/canonical")
device = repo.get("wolfspeed_c2m0025120d")
print(device.identity.part_number)
print(CoverageAnalyzer().analyze(device))
print([d.device_id for d in repo.search("C2M0025")])
```

Loss of every switch position of a Component Stress file, and a screening that searches the number of
devices in parallel (any topology; the files below are AIPE-Core's examples):

```sh
aipe-devices switch-losses --stress tests/fixtures/core-0.2.0/inverter-100kw/component-stress.json \
    --device wolfspeed_cab450m12xm3 --tj 398.15 --profile 12
aipe-devices switch-screen --stress tests/fixtures/core-0.2.0/inverter-100kw/component-stress.json \
    --rth-cs 0.1 --rth-sa 0.05
```

### For AI agents (Claude Code, Codex, any MCP client)

A local, read-only MCP server gives agents the same records. Every value it returns carries its unit, the
operating conditions the source stated, its data class (manufacturer model, datasheet transcription or
measurement), its source and its rights status. After the install line above:

```sh
aipe-devices-mcp --self-test

claude plugin marketplace add AIPE-Labs/AIPE-Semiconductor-Database
claude plugin install aipe-semiconductor-database@aipe-semiconductor-database
```

Codex uses `codex plugin marketplace add` and `codex plugin add` with the same names. Tools, result fields and
setup are described in [docs/agents.md](docs/agents.md).

A read-only web page shows the same records to people:
<https://aipe-labs.github.io/AIPE-Semiconductor-Database/>.

Export, PLECS import, legacy migration, library import and the DAB commands are described in
[docs/usage.md](docs/usage.md); the evaluation layer in [docs/loss-evaluation.md](docs/loss-evaluation.md).

## Contributing data

The database holds no laboratory measurement yet. Universities, companies, laboratories and device manufacturers can
contribute measured data under CC BY 4.0 or CC0, by a form with a DOI link (no git needed) or by a pull request with
a data package. Every contribution keeps its contributor, licence, original files and a status (submitted,
validated, reviewed). See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[wanted measurements](docs/wanted-measurements.md).

## Project Information

- Version: 3.6.0 (`pyproject.toml`, package `aipe-devices`; domain schema 3.0.0)
- Status: Alpha (`aipe.yaml`: status `active`, maturity `usable`; no measured evidence backs any loss
  result)
- Developer: Fulong Li
- Organisation: Spirit Connect / AIPE Labs
- License: code [MIT](LICENSE). Manufacturer data keep their owners' rights and nothing is relicensed. Wolfspeed
  model data: redistribution permitted by the repository owner's determination of 2026-12-08, no licence named,
  AIPE not affiliated with or endorsed by Wolfspeed. Datasheet values (candidates and datasheet tier): rights not established; where the makers' published terms
  were read they restrict reuse and no consent was obtained. AIPE's own data
  layer is CC BY 4.0 to the extent AIPE holds rights. See [LICENSING.md](LICENSING.md).
- Repository: <https://github.com/AIPE-Labs/AIPE-Semiconductor-Database>

## Documentation

- [The two layers: data and evaluation](docs/layers.md) · [Guidance for agents working here](AGENTS.md)
- [Agents: MCP server, plugins and skill](docs/agents.md) · [Data Explorer (static site)](site/README.md)
- [Loss evaluation and screening from a Component Stress](docs/loss-evaluation.md)
- [Usage: query, export, import, migration, measurement packages, Device Explorer, DAB commands](docs/usage.md)
- [Limitations and roadmap](docs/limitations.md)
- [Architecture and invariants](docs/architecture.md) · [Core integration](docs/core-integration.md) ·
  [Conventions compared with Core and the magnetics schema](docs/conventions-comparison.md)
- [100 kW inverter: evaluation and data limits](docs/inverter-100kw-evaluation.md) ·
  [Covering the high-power end: rights and format gaps](docs/high-power-coverage.md) ·
  [DAB loss evaluation and screening](docs/dab-loss-screening.md) ·
  [Phase-2 library import and Explorer](docs/phase2.md) ·
  [Measurement partner interface](docs/measurement.md) · [Migration](docs/migration.md)
- [JSON Schemas](docs/schemas/) · [Candidate records](data/candidates/README.md)
- [Contributing data](CONTRIBUTING.md) · [Wanted measurements](docs/wanted-measurements.md) ·
  [Intended dataset layout](docs/dataset-layout.md)
- [CHANGELOG.md](CHANGELOG.md) · [LICENSING.md](LICENSING.md) · [Capability manifest](aipe.yaml)
