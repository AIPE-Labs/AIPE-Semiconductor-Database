# The datasheet tier: design and what the pilot showed

Status: pilot (2026-12-19). 27 records from 8 manufacturers are in the tree; the batches that
would follow are not started.

## Why a tier of its own

The 163 canonical records come from the manufacturer's model files and carry no ratings. The
19 candidates under `data/candidates/` are curated by hand, many parts per file. Thousands of
parts need something in between: generated, uniform, and honest about who checked it.

| | Canonical | Candidates | Datasheet tier |
| --- | --- | --- | --- |
| Source | maker's model files, kept byte-identical | datasheets, hand-curated shortlist | datasheets, one transcription per datasheet |
| Source file stored | yes | no | no (URL, document number, revision, date, SHA-256) |
| `device_id` | `<maker>_<part>` | `candidate_<maker>_<part>` | `datasheet_<maker>_<part>` |
| Review status | `unreviewed` | `unreviewed` | `machine_transcribed`, `sample_checked`, `reviewed` |
| Missing values | not applicable | free-text `absent:` flags | every expected quantity present or absent with a reason from a closed list |

## The parts

- **One source per datasheet**: `data/datasheets/transcriptions/<maker>/<part>.yaml`
  (`aipe-datasheet-transcription/0.2`, JSON Schema in `docs/schemas/`). Rules:
  [datasheet-transcription.md](datasheet-transcription.md).
- **Generated records** in domain schema 3.0.0, unchanged: `python scripts/generate_datasheet_records.py`.
  Minimum, typical and maximum are separate scalar records; the printed value and unit, the
  page and the table are in the record's source locator; the printed condition text is kept as
  a `conditions_printed:` flag next to the structured condition. No schema change was needed.
- **Review status that cannot overstate.** The importer refuses `sample_checked` without the
  check that was made and `reviewed` without a named person. A second machine reading is never
  called a review.
- **Link, never merge.** A datasheet record of a part that has a canonical record carries the
  canonical record's URN as an `AIPE` source and the flag `linked_canonical:<id>`. This is how
  the Wolfspeed model records get ratings: by link (3 of the 163 so far).
- **Coverage from the records**: [datasheet-coverage.md](datasheet-coverage.md), per
  manufacturer and quantity, with the reason for every gap.
- **Second reading**: `python scripts/compare_datasheet_reread.py` compares a transcription
  with an independent reading value by value. It decides nothing; differences are resolved
  against the datasheet.
- **Manufacturer register**: `data/manufacturers.json`, [manufacturers.md](manufacturers.md).

## How the records are presented

- **Query interface and MCP server.** The tier is the collection `datasheet`, next to
  `canonical` and `candidate`. Every device and every value carries `review_status`; the
  collection description spells out what `machine_transcribed` means; `summary` counts devices
  per review status; the rights status of every datasheet source is `not_established`. This is
  implemented.
- **Data Explorer.** A record of the tier is labelled "Machine-transcribed, not checked by a
  person"; the count "Reviewed by a person" counts only `reviewed`. Implemented.
- **Screening (not implemented, proposed for the first batch).** Screening reads canonical
  records and, on request, the candidates. For the tier it should: take ratings from a linked
  datasheet record only when asked (`--datasheet-ratings`), name in its output the record,
  page and review status each rating came from, and mark any verdict that rests on a
  `machine_transcribed` value as provisional. It must not fall back silently from a missing
  canonical value to a datasheet value.

## What the pilot measured

- **Access.** Of 20 allowed hosts, datasheets could be read from 9 makers; 4 makers refuse
  automated reading, 1 forbids it in robots.txt, 1 (Fuji Electric) hands out datasheets only
  after the reader agrees to a licence agreement, 2 build their pages in the browser, and for 1 the robots.txt could not be read.
  Details per maker are in the register.
- **Second reading.** 12 of the 30 transcribed datasheets were re-read by a reader that saw
  the pages and the field list only. 623 values were compared. No number read from the same
  cell differed. 26 values (4.2 %) were present in one reading only: 4 because the importer
  refused a printed unit or sign (fixed in the importer, then entered), 4 because one printed
  value had been entered twice (fixed, rule 12), 18 because the two readers chose differently
  what to enter (body-diode current ratings, a second gate rating, a summary-box value); rules
  11 to 23 of the transcription guide now settle these. Both readers are automated and of the
  same kind, so shared mistakes would not show; a person has checked nothing.
- **What the text layer gets wrong.** Units: µ, Ω and ° are lost or replaced in the text
  layer of several makers. Columns were read correctly from the text layer in this sample.
- **Cost.** About 35 000 tokens and about one minute of machine time per datasheet for the
  transcription, and about 38 000 tokens for an independent reading from the page images.

## What has to change before thousands of parts

1. **Record size.** A generated record is about 100 kB, because every scalar repeats its
   provenance. 27 records are 3 MB; 5 000 would be about 500 MB. The wheel cannot carry that.
   Proposal: the wheel bundles the tier's index only, and the records ship as a separate data
   release asset read through `$AIPE_DEVICES_DATA`; or the records are written compactly. This
   needs a decision before the first batch.
2. **Finding the datasheets.** The pilot used links found on product pages. A batch needs a
   part list per maker and technology from the maker's own parametric pages or sitemap, within
   each site's robots rules.
3. **Second reading as a rule.** Every batch: an independent reading of a fixed share (the
   pilot used 40 %), units confirmed on the page image for all, and the status
   `sample_checked` only for the datasheets actually re-read.
4. **Keys still missing**, listed in the `notes` of the transcriptions: breakdown voltage,
   transconductance, avalanche current, dv/dt ratings, I²t, module lead resistance, NTC.
   Adding a key is a change of the transcription format, not of the domain schema.
5. **Curves.** Most switching-energy and capacitance information is in figures. The tier marks
   it `stated_only_as_figure`; digitising is a separate decision with its own rights question.
