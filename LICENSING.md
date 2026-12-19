# Licensing and data rights

Three things are licensed separately.

**Code** (the Python package `aipe-devices`, importers, exporters, services, schemas in `docs/schemas/`, scripts,
examples and tests) is released under the [MIT licence](LICENSE). The wheel also carries the device records listed
below as bundled; the MIT licence of the code does not extend to them.

**Manufacturer data** keep whatever rights their owners gave. Nothing is relicensed, normalisation does not change
the rights in the underlying data, and public visibility is not a grant of reuse rights. Each record's source metadata
states what the source said; where a source said nothing, `license`, `redistribution_allowed` and
`commercial_use_allowed` are `null`.

- **Wolfspeed model data** (the PLECS model files, the records normalised from them and the earlier conversions):
  redistribution is permitted according to the repository owner's determination of 2026-12-08, recorded in
  [`data/rights.json`](data/rights.json). The sessions that maintain this repository have not read the manufacturer's
  terms at their source (the host was not reachable from them). No licence is named, and no permission by the
  manufacturer is recorded. Wolfspeed is the source and owner of the model data; AIPE is not affiliated with or
  endorsed by Wolfspeed. The normalised values are AIPE's rearrangement of the manufacturer's model data in SI units;
  they are model values, not measurements. Commercial-use rights are not stated.
- **Datasheet candidates** (values transcribed from the datasheets of several manufacturers): rights **not
  established**. They are not covered by the determination above.
- **Datasheet tier** (`data/datasheets/`, values transcribed by machine from the datasheets of several manufacturers):
  rights **not established**, for every manufacturer. Two cases are told apart: `source_terms_restrict_reuse_no_consent`
  (the manufacturer's published terms were read, they restrict reuse of its site content, and no consent was obtained)
  and `not_established` (its terms were not read). The same labels apply to the datasheet candidates. The terms of use that the manufacturers publish on their own
  sites were read where reachable and are quoted, with URL and date, in [`data/manufacturers.json`](data/manufacturers.json)
  ([docs/manufacturers.md](docs/manufacturers.md)); the quotations are not an interpretation and not a permission. Not
  covered by the determination above.

**AIPE's own data layer** (the selection and arrangement of the records, the normalisation to domain schema 3.0.0,
quality flags, coverage and migration reports, and the documentation) is offered under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) to the extent that AIPE holds rights in it. This adds no
restriction to the manufacturer data and cannot grant rights that their owners did not give. Attribution: "AIPE
Semiconductor Database, Fulong Li and contributors", with the repository URL and the version or commit used.

The names "AIPE", "AIPE Labs" and "AI for Power Engineering" and their logos are not covered by these licences. Forks
and redistributions are welcome under the terms above, but must not suggest that they are the AIPE project or are
endorsed by it.

| Data | Licence | Notes |
| --- | --- | --- |
| `data/raw/wolfspeed/` (163 Wolfspeed PLECS XML model files and the "PLECS Model User Guide Rev1.pdf", byte-identical, SHA-256 in `data/raw/manifest.json`) | none named; redistribution permitted by the repository owner's determination of 2026-12-08 | Each XML file carries Wolfspeed's "as is" warranty disclaimer and no licence text. Kept unmodified as the import evidence. Not bundled into the wheel. |
| `data/canonical/` (163 device records normalised from those files) | none named for the values; same determination. CC BY 4.0 for AIPE's own layer | Every record names Wolfspeed as owner and is flagged `manufacturer_model_not_measurement`. Bundled into the wheel. |
| `legacy/v1/`, `legacy/v2/` (326 JSON files, earlier conversions of the same Wolfspeed models) | none named; same determination | Kept byte-identical as fixtures for the V1/V2 migration tests; not the official corpus. Not bundled. |
| `data/candidates/` (datasheet transcriptions and candidate records for Wolfspeed, Infineon and other manufacturers' parts) | not established | Individual values transcribed with datasheet URL and locator; no datasheet PDF or vendor model file is stored. Unreviewed, never canonical. The records are bundled into the wheel. |
| `data/datasheets/` (one transcription and one generated record per datasheet) | not established | Individual table values with document number, revision, page and table; no datasheet PDF, figure, image or descriptive text is stored. Each record states who checked it (`machine_transcribed`, `sample_checked`, `reviewed`). Never canonical. The generated records are not committed and not in the wheel; a release carries them in its data asset `aipe-semiconductor-data-<version>.zip`, which holds records and registers only, no original manufacturer file and no datasheet. |
| `data/datasheets/partlists/` (what each maker lists, from its own site, with URL and date) | CC BY 4.0 for AIPE's own compilation | Part names, voltage class and listed status; the basis of "listed against held" in the coverage report. |
| `data/manufacturers.json` (the manufacturer register) | CC BY 4.0 for AIPE's own compilation; the quoted terms remain their owners' | Short quotations from the manufacturers' published terms, each with URL and date. |
| `data/contributed/<id>/` (community contributions; none yet) | CC BY 4.0 or CC0, as declared in each `contribution.json` | The contributor declares the right to share; attribution text is in the declaration. See [CONTRIBUTING.md](CONTRIBUTING.md). |
| `examples/`, `tests/golden/fixtures/` | MIT | Synthetic or illustrative data written for this repository; not device characterisation. |

Rights holders may request correction or removal of values through an issue on this repository.

## Historical code

The repository once contained a file `transistor.py` that appeared to be substantially inherited from UPB-LEA's
[`transistordatabase`](https://github.com/upb-lea/transistordatabase) and imported that package. It was removed from
the working tree in the 3.0.0 refactor and no implementation from it was copied into `aipe_devices`. It remains in
this repository's git history (commits `9ebd0cf` and `406379f`); the history has not been rewritten. The MIT licence
above is granted by the AIPE contributors for their own work and does not relicense that historical file; its
distribution and attribution questions are not resolved by its removal.

## Rights metadata in records

`AccessMetadata` (on every `Source`) records owner, licence, redistribution permission, commercial-use permission,
visibility and a category (manufacturer, AIPE, partner, licensed, customer). `null` means the source stated nothing,
never "allowed". Contributors must supply these fields explicitly. This is metadata, not an authorisation system.

A determination of the repository owner about third-party data is not written into the records: it is kept in
`data/rights.json` with its date, what it covers and what was not verified. The query interface reports it as the
rights status `redistribution_permitted_by_repository_owner`, next to `stated_by_owner` (the data owner said so, in
the record), `open_licence` (contributed data), `source_terms_restrict_reuse_no_consent` (the owner's published terms were
read and restrict reuse; see the manufacturer register) and `not_established`.

Third-party code dependencies (pydantic MIT; optional scipy and h5py BSD-3-Clause, openpyxl MIT, PyYAML MIT) keep
their licences.
