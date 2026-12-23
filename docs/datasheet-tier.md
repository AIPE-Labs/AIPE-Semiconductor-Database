# The datasheet tier: design and what the pilot showed

Status: batch 2 (2026-12-23). 998 records from 8 manufacturers: the pilot's 27, the discrete
SiC MOSFETs of five makers (batch 1), and SiC MOSFET modules, discrete IGBTs and IGBT modules
of five makers (batch 2). IGBT is covered in part, by a written selection rule; the rest is not started.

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
  (`aipe-datasheet-transcription/0.3`, which reads 0.2 files unchanged; JSON Schema in `docs/schemas/`). Rules:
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
  the Wolfspeed model records get ratings: by link (59 of the 163 so far).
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

## Batch 1: discrete SiC MOSFETs (2026-12-19)

- **Part lists first.** One list per maker from its own site (`data/datasheets/partlists/`): 837
  parts listed by Infineon, onsemi, ROHM, Wolfspeed and Vishay. Collected: 482 parts of the
  1200 V and 650/750 V classes that are not automotive variants and not marked other than
  active. 480 datasheets were retrieved; 2 were not and are identity-only records. The parts
  left out are listed with the reason. The ROHM list comes from ordering codes on a page that is
  not a clean product table and may be incomplete; Infineon's, ROHM's, Wolfspeed's and Vishay's
  lists state no product status.
- **Second reading.** 97 datasheets (20 % per maker, seed 20261219) re-read from the rendered
  pages: 5 501 values compared, 61 (1.1 %) present in one reading only or in another column, no
  number read differently from the same cell. The remaining differences are of three kinds: a
  second junction-temperature limit that one reader entered and the other noted, a recommended
  gate voltage printed in a column without a heading, and body-diode ratings printed in two
  tables. 74 datasheets without a difference are `sample_checked`. Both readers are automated
  and of the same kind; no person has checked a value.
- **Corrected before release.** 110 Infineon parts print their voltage rating only in the
  key-parameter table; it had been left out as "not stated". It is entered from that table as
  a bare value with the flag `printed_in_summary_table_only`, and the rule now says that
  `not_stated_in_source` means no table of the document prints the quantity.
- **Cost.** About 21 million tokens for 480 transcriptions and 97 second readings (about 36 000
  per transcription), and about two hours.
- **Record size, settled.** The transcriptions (14 MB) and the index stay in git. The generated
  records (38 MB) are git-ignored, regenerated in CI and shipped in the release data asset
  (6.5 MB compressed); the wheel carries the index. Compact records with one provenance per
  datasheet would need a change of domain schema 3.0.0 and were not made.


## Batch 2: SiC modules and IGBT (2026-12-23)

- **Part lists.** Eleven lists from the makers' own sites (`data/datasheets/partlists/<maker>-<scope>.json`):
  2 016 names listed by Infineon, onsemi, ROHM, Wolfspeed and Mitsubishi Electric for SiC MOSFET
  modules, discrete IGBTs and IGBT modules. 562 names were selected; they are printed in 493
  datasheets, which were all retrieved (8 of them were already held from the pilot), and 12 names
  whose datasheet could not be retrieved are identity-only records. The batch adds 497 records.
- **Selection.** SiC MOSFET modules: every listed part that is not an automotive variant.
  IGBT, within the budget: discretes of the 650 V and 1200 V classes, newest generation first,
  spread over Infineon, onsemi and ROHM in proportion to what they list; modules of 1200 V, then
  650 V, half-bridge and six-pack first, newest generation first, with Infineon, Mitsubishi
  Electric and onsemi each represented. Where a rule left more parts than the budget, the draw
  was random with seed 20261223. Each list file states its rule, and every part left out has
  its reason (automotive variant, other voltage class, other topology, not drawn, product
  status). Bare dies are not discretes and are not listed.
- **One record per datasheet.** A datasheet that covers several part names (variants of one
  module, for example with and without pre-applied thermal material) is one record with the
  names in `also_covers`; the coverage report counts datasheets and part names apart.
- **Format 0.3.** A module's values carry the element they belong to and the basis they are
  printed on (rules 27 to 37 of the [transcription guide](datasheet-transcription.md)). The
  topology is the word the datasheet prints; 165 of the 307 module datasheets print none in
  their tables and carry none. Domain schema 3.0.0 is unchanged: element and basis are record
  flags (`element:`, `value_basis:`). I²t and transconductance have no place in the record
  format and are named in notes only.
- **No conversion, no screening.** No code converts a value between per switch and per module,
  and no evaluation code reads the tier; a test holds both
  (`test_no_evaluation_code_reads_the_datasheet_tier_or_its_basis`).
- **Second reading.** 110 datasheets re-read from the rendered pages: the 11 of the module
  pilot and 99 drawn at random (20 % per maker and scope, seed 20261223). 6 952 values
  compared, 129 (1.9 %) present in one reading only, in another column or under another
  quantity of the field list; no number read differently from the same cell. The element agreed
  for 4 519 of 4 589 values both readings hold. 59 datasheets without a difference are
  `sample_checked`; the 51 others stay `machine_transcribed` and their differences are listed,
  unresolved, in `data/datasheets/second-reading-2026-12-23.json`. Both readers are automated
  and of the same kind; no person has checked a value.
- **Part number against rating.** `scripts/check_part_number_encoding.py` compares the voltage
  class and the current a part name encodes with the transcribed ratings. Voltage: 481 of 481
  agree. Current: 174 of 292 agree; the 118 others are 114 discrete Infineon IGBTs, whose
  datasheets rate the continuous current at 25 and 100 degC case temperature and do not print the
  number of the name as a rating, and 4 ROHM modules that print a slightly lower drain current
  than the name's number (for example 291 A for "300"). The transcriptions were not changed.
- **Makers not reached.** Unchanged: Fuji Electric, Microchip, Toshiba, Nexperia, Littelfuse,
  STMicroelectronics and Semikron Danfoss are place-holders in the register with the reason;
  Vishay's IGBT list was not found on its site. ROHM's module list is incomplete.
- **Cost.** About 25 million tokens for 485 transcriptions and 110 second readings.

## Still open

1. **Screening** does not read the tier; the proposal above stands.
2. **No unit for siemens and A²s** in domain schema 3.0.0: transconductance and I²t are not
   entered. Adding the units is a schema change.
3. **Curves.** Most switching-energy and capacitance information is in figures
   (`stated_only_as_figure`); digitising is a separate decision with its own rights question.
4. **The 27 pilot records** were not re-read for the quantities added with batch 1; they mark
   them `not_yet_transcribed`. Pilot records and some batch records differ in two conventions
   that the rules now fix (breakdown voltage under `vbr_dss`, a summary-box value as `typ`).
5. **Makers not reached**: see the register. STMicroelectronics (robots.txt unreadable), Fuji
   Electric and Microchip (download by a person only) hold many parts of this class.
