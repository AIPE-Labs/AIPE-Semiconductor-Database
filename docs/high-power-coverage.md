# Covering the high-power end: what it would take

Status: report only, 2026-12-01. Nothing was imported and no rights status was changed by
this report. Update of 2026-12-08: the repository owner has since determined that the
Wolfspeed model data may be redistributed (`LICENSING.md`, `data/rights.json`); the
section "A finding about the data already here" below records what was found before that
determination and is kept as written.
The rule stays: nothing with unclear rights is imported.

## How the survey was done, and its limit

The session that wrote this could open github.com only. Every other statement about a
licence below comes from a search-engine excerpt of the named page, not from the page
itself. They are leads to confirm at the source before anything is decided on them.

## Where the database stands

- 163 model records, all Wolfspeed SiC: 119 discretes and 44 modules. The modules reach
  the high-power end already (current tables up to 1600 A; 1.2 kV, 1.7 kV and 2.3 kV parts).
- Each module record describes **one switch** of the module, as the manufacturer's PLECS
  file does. Nothing in a record says how many switches the package holds.
- No model record has a rating; 19 datasheet candidates do, three of them modules.
- No IGBT, no Si device, no second manufacturer among the model records.
- On AIPE-Core's 100 kW inverter example, 35 records can be evaluated with one device per
  position (28 modules) and none of the 44 modules can be ranked, for lack of ratings
  ([inverter-100kw-evaluation.md](inverter-100kw-evaluation.md)).

## Rights: what was found

### A finding about the data already here

Search excerpts of Wolfspeed's "Terms and Conditions" for model downloads
(`go.wolfspeed.com/all-models`) read: "The Model, or any portion of the Model, is for
your own use and may not be distributed outside your organization", and that the model
is "only for the purpose of evaluating the performance of Wolfspeed products in proposed
circuits". The excerpt names models in general; whether the PLECS files are under
exactly this text was not confirmed.

If that is the text under which the 163 files were downloaded, their status is not
"not established" but "redistribution restricted by the owner", and it bears on keeping
the files in a public repository and on the public Data Explorer. This is for the
repository owner to check at the source and decide; the request to Wolfspeed for
permission is the way to resolve it. `LICENSING.md` and the records are unchanged.

### Manufacturer simulation models

| Manufacturer | What was found (search excerpts) | Reading |
| --- | --- | --- |
| Wolfspeed | Model terms: own use, not to be distributed outside the organisation | restricted |
| Infineon | Model terms of use in each file; site terms forbid reproduction or distribution without written consent | restricted |
| Hitachi Energy | SEMIS models: no reproduction or modification for commercial purposes without written consent; all rights reserved | restricted |
| ROHM | Site terms forbid duplication and distribution without written consent; a model licence gate exists, text not read | restricted |
| STMicroelectronics | Site terms forbid reproduction and distribution without written permission; no model-specific licence found | restricted |
| onsemi | Site terms and content-use agreement forbid copying and distribution; no simulator-specific terms found | restricted |
| Semikron Danfoss | Site terms: personal, non-commercial use; nothing model-specific found | restricted |
| Mitsubishi Electric | General site terms forbid commercial use; Melcosim's own terms not found | restricted (general terms) |
| Microchip | A licence agreement gates the download; text not read | not found |
| Fuji Electric | Simulator licence grants no rights; nothing found for the model files | not found |
| Qorvo, Toshiba, Navitas/GeneSiC, Littelfuse/IXYS, Nexperia, CISSOID, Leapers, BASiC | No model licence text found | not found |
| Plexim | Its thermal-model page links to the manufacturers and states no licence of its own | not found |

No manufacturer was found that publishes model or characterisation data under an open
licence. Datasheets are under the same site terms. "Not found" is not permission.

### Measured or compiled datasets

| Dataset | Content | Licence as excerpted | Use here |
| --- | --- | --- | --- |
| Zhang, Wang (Aalborg), gEOL power cycling, DOI 10.21227/ksrt-zq09 | On-state voltage against cycles, 8 IGBT module samples | CC BY | Open, but degradation data, not loss maps; part number not shown |
| Zhang (Aalborg), CMT#10-3 IGBT power cycling, DOI 10.21227/zx0k-ky08 | One power-cycling run | CC BY 4.0 in one excerpt, blank in another | Confirm first |
| Zappulla, Cougo et al., Zenodo 10125285 | Switching energy of wide-bandgap devices at low current | CC BY 4.0 | Open; low current, contents not inspected |
| Peroutka et al., Zenodo 20395811 | 3.3 kV SiC traction converter test rig (Mitsubishi modules) | not shown | The only hit in the voltage and power class; licence must be read |
| Negri et al. (Bologna), DOI 10.21227/qtbj-0z69 | JSON per part compiled from manufacturer files and price data | unclear | A label by the compilers would not clear the manufacturers' rights |
| UPB-LEA transistordatabase File Exchange (GitHub, opened) | Device JSON for GaN, IGBT, Si and SiC parts | no licence file, no rights statement | Not importable; the tool itself is GPLv3 |

No double-pulse or loss dataset of a 100 A to 1000 A SiC or IGBT module with a confirmed
open licence was found. Zenodo, IEEE DataPort, Mendeley Data, figshare and 4TU could not
be searched directly, so this list is incomplete.

## What follows for coverage

1. **Manufacturer models cannot be the route** unless a manufacturer grants permission.
   The contribution window already has the form for that
   (`.github/ISSUE_TEMPLATE/grant-rights.yml`): a manufacturer states the terms for its
   own data. One grant from one module maker would do more than any import.
2. **Measured data under CC BY or CC0** is the route that needs nobody's permission but
   the measurer's: the contribution window, and open datasets once their licence is
   confirmed at the source. The partner laboratory's measurements belong here.
3. **Numeric facts from open-access papers** (CC BY) can be transcribed with a locator,
   as the datasheet candidates are, after checking each paper's licence.
4. **Ratings.** Screening needs voltage, current and temperature ratings. For the 44
   modules they exist only in datasheets, which are under restrictive site terms; today's
   candidate records transcribe individual values with a locator and store no document.
   Extending that to the modules is the cheapest step towards ranking them, and carries
   the same unresolved rights question as the existing 19 candidates.

## What the record format lacks for a module

Observed on the 44 module records: `package.name` is empty, `package.components`,
`package.parasitics` and `package.thermal_coupling` are empty, and one thermal network
runs from junction to case.

| Need | Today (domain schema 3.0.0) | Gap |
| --- | --- | --- |
| Several switches per package | `ModuleComponent{id, role, device_id, die_count, terminals}` exists but is unused; no field for the internal circuit (half bridge, six-pack, full bridge, chopper) | A screening cannot know that one half-bridge module serves two positions. Needed: a circuit kind and the list of switch positions a package provides |
| Which die a curve belongs to | Characteristic groups belong to the device as a whole | An IGBT module needs separate conduction, recovery and thermal data for the transistor and the diode dies; a record cannot say which component a curve describes |
| Thermal coupling | `ThermalCoupling{from_component, to_component, thermal_model_id}`; `ThermalNetwork` has free-text `from_node` and `to_node` | No coupling values between dies, no case-to-sink value with its interface material, no baseplate or NTC sensor, no statement of what "case" means for a baseplate-less module |
| Internal layout inductance | `package.parasitics` can hold named scalars (one candidate has a stray inductance) | No structure for the commutation loop a value refers to (terminal pair, switch pair), so an overvoltage estimate cannot tell which inductance applies |
| Ratings | `ratings` is a list of scalars with conditions | Present in the format, absent from every model record |
| Recovery | `reverse_conduction` can hold Err or Qrr | Absent from every model record |
| Mixed technology | One `classification.technology` per device | A hybrid module (Si IGBT with SiC diode) cannot be described |
| Isolation, mounting, cooling | None | Isolation voltage, baseplate or pin-fin, mounting are not representable except as free flags |

A format change is a new schema version with a migration. It should be designed together
with AIPE-Core (its semiconductor entry has the same one-device shape) and with
AIPE-Thermal-Design, which needs the die-level split and the coupling.

## Would the data support a switch / diode split of the loss?

Partly. Forward and reverse conduction are already evaluated separately, and reverse
current with the gate off uses its own table. But the records give one junction-to-case
network per switch, do not say whether reverse current flows in the same die (the body
diode of a SiC MOSFET) or in a separate diode, and carry no recovery energy. So the loss
hand-over to the thermal model is one loss per device. A split becomes possible when a
record names its dies, which is the second row of the table above.
