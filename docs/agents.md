# Entry point for agents

Agents read the database through a local, read-only MCP server. It serves the same JSON records that are in
`data/`; it does not calculate, interpolate or write.

## Setup

A release of the package carries the device records (the canonical records, the datasheet candidates, the index
of the datasheet tier and the rights register; not the original manufacturer files), so one line is enough. The
values of the datasheet tier are in the release data asset `aipe-semiconductor-data-<version>.zip`: unpack it and
set `AIPE_DEVICES_DATA` to its `data/` directory. Without it, the tools list the tier from its index and answer
`data_not_installed` for its values.

```sh
python -m pip install "aipe-devices[mcp] @ git+https://github.com/AIPE-Labs/AIPE-Semiconductor-Database@v3.5.1"
aipe-devices self-test            # records present, a known device found, one loss point reproduced
aipe-devices-mcp --self-test      # lists the tools and exits
```

In a clone, `python -m pip install -e '.[mcp]'` reads the clone's `data/` directory. `AIPE_DEVICES_DATA` set to a
`data/` directory overrides both.

| Host | Commands |
| --- | --- |
| Claude Code | `claude plugin marketplace add AIPE-Labs/AIPE-Semiconductor-Database` then `claude plugin install aipe-semiconductor-database@aipe-semiconductor-database` |
| Codex | `codex plugin marketplace add AIPE-Labs/AIPE-Semiconductor-Database` then `codex plugin add aipe-semiconductor-database@aipe-semiconductor-database` |
| Any MCP client | run `aipe-devices-mcp` (stdio), or `python -m aipe_devices.mcp.server` |

The plugins start `python -m aipe_devices.mcp.server` and add the skill
[`semiconductor-data-lookup`](../skills/semiconductor-data-lookup/SKILL.md). `skills/` is the source; the copies
under `plugins/` are kept identical by `python scripts/sync_plugin_skills.py` (CI runs `--check`).

## Tools

| Tool | Returns |
| --- | --- |
| `database_summary` | Devices and records per collection and data class, number of measured records, rights statement |
| `list_sources` | Data owners per collection, their rights status, whether original files are archived |
| `list_devices` | Devices filtered by `query`, `manufacturer`, `technology`, `integration`, `collection` |
| `get_device` | Identity, sources, review status, every record (values with conditions, curves with axes), groups without data |
| `get_values` | Stored values of one record; for a curve, grid points filtered with `where` |
| `provenance` | Source file and SHA-256 or datasheet locator, data class, lifecycle, review status, flags, rights |
| `list_contributions` | Contributed data with contributor, licence and `contribution_status` |
| `get_contribution` | One contribution: device identity to lot and sample, setup, original files, every value with conditions, uncertainty and instruments |

Filter values need a unit: `where={"junction_temperature": "25 degC..150 degC", "dc_bus_voltage": "800 V"}`.
Bare numbers, unknown axes and misspelled tool arguments are refused.

## What every value carries

| Field | Meaning |
| --- | --- |
| `unit` / `columns[].unit` | SI unit (K, V, A, J, Ohm, F, C, K/W, J/K ...) |
| `condition` | Operating conditions the source stated. A condition that is not listed was not stated |
| `data_class` | `manufacturer_model`, `manufacturer_datasheet`, `measured`, or a derived class such as `fitted` |
| `collection` | `canonical` (from archived manufacturer model files) or `candidate` (unreviewed datasheet transcription) |
| `review_status` | `unreviewed` until a person has checked the record |
| `quality_flags` | For example `manufacturer_model_not_measurement`, `candidate_not_canonical`, `absent:...` |
| `sources[]` | Name, kind, URL or archived file with SHA-256 |
| `sources[].rights` | `status` (`not_established`, `stated_by_owner`, `redistribution_permitted_by_repository_owner` or, for contributed data, `open_licence`), owner, licence, redistribution and commercial-use permission; a `determination` block (who, when, basis) where the status rests on the repository owner's determination in `data/rights.json` |
| `uncertainty`, `statistic` | Present where the source gives them; otherwise `null` / `unspecified` |

Model tables from simulation files contain guard points outside the operating range. `get_values` leaves out
rows at or above 773.15 K (the threshold used by the interpolation service) and reports how many in
`guard_rows_excluded`; `include_guard_rows=true` returns them.

## Contributed data

Data contributed by laboratories, manufacturers and individuals ([CONTRIBUTING.md](../CONTRIBUTING.md)) are a class of
their own (`collection: contributed`). They are never merged into the manufacturer records; `get_device` lists the
contributions for the same part under `contributions`. Each carries:

| `contribution_status` | Meaning |
| --- | --- |
| `submitted` | Received; it does not pass the automatic checks yet |
| `validated` | Format, licence, declaration and file checksums pass. No person has confirmed the values |
| `reviewed` | A named maintainer has looked at it; `review.scope` says what was checked |

Their rights status is `open_licence` (CC BY 4.0 or CC0); CC BY data must be credited with `rights.attribution`.

## Python

The same queries are available without MCP:

```python
from aipe_devices.api import Database

db = Database()                      # or Database("path/to/data")
db.list_devices(query="C3M0040120K")
db.get_values("C2M0025120D", "wolfspeed_c2m0025120d:Eon:0",
              where={"junction_temperature": "25 degC", "dc_bus_voltage": "800 V"})
```
