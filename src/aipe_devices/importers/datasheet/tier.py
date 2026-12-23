"""The datasheet tier: one transcription file per datasheet, generated records, honest status.

A transcription (``aipe-datasheet-transcription/0.2``) holds the values one manufacturer
datasheet prints for one part: minimum, typical and maximum kept apart, the unit as
printed, the test conditions as printed and in structured form, and where each value
stands in the document. The builder converts it to a domain schema 3.0.0 record with
``manufacturer_datasheet`` origin. It never estimates: every quantity the technology
profile expects is either present or listed as absent with one reason from a closed list.

The record's ``quality.review_status`` says who checked what:

``machine_transcribed``  one automated reading of the datasheet; nobody compared it.
``sample_checked``       an independent second reading re-read this datasheet and found no
                         difference left open (a datasheet with one stays
                         machine_transcribed). Not a person.
``reviewed``             a named person compared the transcription with the datasheet.

A datasheet record is never merged with a canonical model record of the same part; it
carries a link to it. No datasheet file, figure or text is stored: values and locators only.
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from aipe_devices.domain.base import Model
from aipe_devices.domain.conditions import CONDITION_UNITS, ConditionParameter, OperatingCondition
from aipe_devices.domain.curves import CharacteristicData, ScalarRecord
from aipe_devices.domain.device import PowerSemiconductorDevice
from aipe_devices.domain.identity import Classification, DeviceIdentity
from aipe_devices.domain.module import DevicePackage
from aipe_devices.domain.provenance import AccessMetadata, Provenance, Source, SourceLocator
from aipe_devices.domain.quality import Quality
from aipe_devices.domain.quantities import Quantity
from aipe_devices.importers.plecs import device_key
from aipe_devices.normalizers.units import normalize
from aipe_devices.schema.enums import Availability, Lifecycle, Origin, Statistic, Technology
from aipe_devices.services.validation import validate_device
from aipe_devices.storage.artifact_store import atomic_write

TIER_SCHEMA = "aipe-datasheet-transcription/0.3"
# 0.3 adds, for modules: the header fields `topology` and `switch_count`, and per value
# `element` (which part of the module the value belongs to) and `basis` (per switch, per arm
# or per module, as the datasheet prints it). 0.2 files stay valid.
Element = Literal[
    "transistor",
    "diode",
    "brake_transistor",
    "brake_diode",
    "rectifier_diode",
    "ntc",
    "module",
]
Basis = Literal["per_switch", "per_arm", "per_leg", "per_module", "per_device", "not_stated"]
ID_PREFIX = "datasheet_"

AbsentReason = Literal[
    "not_stated_in_source",
    "stated_only_as_figure",
    "not_applicable_to_technology",
    "source_not_retrievable",
    "not_yet_transcribed",
]
ABSENT_REASONS = {
    "not_stated_in_source": "The datasheet does not print this quantity.",
    "stated_only_as_figure": "The datasheet shows it only as a curve; curves are not digitised.",
    "not_applicable_to_technology": "The quantity does not exist for this kind of device.",
    "source_not_retrievable": "The document or page could not be read.",
    "not_yet_transcribed": "Printed in the datasheet, not transcribed yet.",
}
ReviewStatus = Literal["machine_transcribed", "sample_checked", "reviewed"]
REVIEW_STATUSES = {
    "machine_transcribed": "One automated reading of the datasheet. Nobody has compared it "
    "with the document.",
    "sample_checked": "An independent automated second reading re-read this datasheet and "
    "found no difference left open; the check recorded in the transcription says what was "
    "compared and what, if anything, was entered afterwards. A datasheet with an open "
    "difference stays machine_transcribed and its differences are listed, not resolved. "
    "No person has checked it.",
    "reviewed": "A named person compared the transcription with the datasheet; the review "
    "says what was checked.",
}

# quantity key -> (device group, record name, SI unit, meaning). Gate voltage limits are kept
# with the gate records, as the candidate importer does: a rating must be positive, and the
# lower gate limit is not.
QUANTITIES = {
    # absolute maximum ratings
    "vds_max": ("ratings", "vds_max", "V", "Drain-source voltage rating"),
    "vces_max": ("ratings", "vces_max", "V", "Collector-emitter voltage rating"),
    "vrrm": ("ratings", "vrrm", "V", "Repetitive peak reverse voltage rating (diode)"),
    "id_max": ("ratings", "id_max", "A", "Continuous drain current rating"),
    "id_pulse_max": ("ratings", "id_pulse_max", "A", "Pulsed drain current rating"),
    "ic_max": ("ratings", "ic_max", "A", "Continuous (DC or nominal) collector current rating"),
    "ic_pulse_max": ("ratings", "ic_pulse_max", "A", "Pulsed / repetitive peak collector current"),
    "if_max": (
        "ratings",
        "if_max",
        "A",
        "Continuous forward current rating of the diode (diode product, antiparallel diode or body diode)",
    ),
    "if_pulse_max": ("ratings", "if_pulse_max", "A", "Pulsed / repetitive peak diode current"),
    "ifsm": ("ratings", "ifsm", "A", "Surge (non-repetitive) forward current"),
    "pd_max_diode": (
        "ratings",
        "pd_max_diode",
        "W",
        "Power dissipation rating of the diode of an IGBT product",
    ),
    "vgs_max": ("gate_charge", "vgs_rating_max", "V", "Highest permitted gate-source voltage"),
    "vgs_min": ("gate_charge", "vgs_rating_min", "V", "Lowest permitted gate-source voltage"),
    "vges_max": ("gate_charge", "vges_max", "V", "Gate-emitter voltage rating (printed as +/-)"),
    "pd_max": ("ratings", "pd_max", "W", "Power dissipation rating"),
    "tj_max": ("ratings", "tj_max", "K", "Highest junction temperature"),
    "tj_min": ("ratings", "tj_min", "K", "Lowest junction temperature"),
    "eas": ("ratings", "eas", "J", "Single-pulse avalanche energy rating"),
    "ear": ("ratings", "ear", "J", "Repetitive avalanche energy rating"),
    "ias": ("ratings", "ias", "A", "Avalanche current rating"),
    "dv_dt_max": ("ratings", "dv_dt_max", "V/s", "dv/dt ruggedness rating"),
    "tsc": ("ratings", "tsc", "s", "Short-circuit withstand time"),
    "isc": ("ratings", "isc", "A", "Short-circuit current (printed with its withstand time)"),
    "ic_nom": ("ratings", "ic_nom", "A", "Nominal collector current of an IGBT module"),
    "v_isolation_rms": ("ratings", "v_isolation_rms", "V", "Isolation test voltage (RMS)"),
    # static
    "rds_on": ("conduction", "rds_on", "Ohm", "On-state resistance"),
    "vce_sat": ("conduction", "vce_sat", "V", "Collector-emitter saturation voltage"),
    "vds_on": (
        "conduction",
        "vds_on",
        "V",
        "Drain-source on-state voltage (printed instead of, or beside, RDS(on))",
    ),
    "vbr_dss": ("conduction", "vbr_dss", "V", "Drain-source breakdown voltage"),
    "vbr_ces": ("conduction", "vbr_ces", "V", "Collector-emitter breakdown voltage"),
    "vgs_th": ("conduction", "vgs_th", "V", "Gate threshold voltage (MOSFET, GaN)"),
    "vge_th": ("conduction", "vge_th", "V", "Gate threshold voltage (IGBT)"),
    "idss": ("conduction", "idss", "A", "Drain leakage current, gate off"),
    "ices": ("conduction", "ices", "A", "Collector leakage current, gate off"),
    "igss": ("conduction", "igss", "A", "Gate leakage current (MOSFET, GaN)"),
    "iges": ("conduction", "iges", "A", "Gate leakage current (IGBT)"),
    "vf": ("conduction", "vf", "V", "Forward voltage of a diode product"),
    "ir": ("conduction", "ir", "A", "Reverse leakage current of a diode product"),
    # capacitances and charges
    "ciss": ("capacitance", "ciss", "F", "Input capacitance (MOSFET, GaN)"),
    "coss": ("capacitance", "coss", "F", "Output capacitance (MOSFET, GaN)"),
    "crss": ("capacitance", "crss", "F", "Reverse transfer capacitance (MOSFET, GaN)"),
    "cies": ("capacitance", "cies", "F", "Input capacitance (IGBT)"),
    "coes": ("capacitance", "coes", "F", "Output capacitance (IGBT)"),
    "cres": ("capacitance", "cres", "F", "Reverse transfer capacitance (IGBT)"),
    "eoss": ("capacitance", "Eoss", "J", "Energy stored in the output capacitance"),
    "qoss": ("capacitance", "qoss", "C", "Output charge"),
    "co_er": ("capacitance", "co_er", "F", "Effective output capacitance, energy related"),
    "co_tr": ("capacitance", "co_tr", "F", "Effective output capacitance, time related"),
    "cj": ("capacitance", "cj", "F", "Total / junction capacitance of a diode product"),
    "qc": ("capacitance", "qc", "C", "Total capacitive charge of a diode product"),
    "qg_total": ("gate_charge", "qg_total", "C", "Total gate charge"),
    "qgs": ("gate_charge", "qgs", "C", "Gate-source (gate-emitter) charge"),
    "qgd": ("gate_charge", "qgd", "C", "Gate-drain (gate-collector) charge"),
    "rg_internal": ("gate_charge", "rg_internal", "Ohm", "Internal gate resistance"),
    "vgs_on_recommended": (
        "gate_charge",
        "vgs_on_recommended",
        "V",
        "Recommended turn-on gate voltage",
    ),
    "vgs_off_recommended": (
        "gate_charge",
        "vgs_off_recommended",
        "V",
        "Recommended turn-off gate voltage",
    ),
    # switching
    "eon": ("switching", "Eon", "J", "Turn-on energy"),
    "eoff": ("switching", "Eoff", "J", "Turn-off energy"),
    "td_on": ("switching", "td_on", "s", "Turn-on delay time"),
    "tr": ("switching", "tr", "s", "Rise time"),
    "td_off": ("switching", "td_off", "s", "Turn-off delay time"),
    "tf": ("switching", "tf", "s", "Fall time"),
    # body diode / antiparallel diode
    "vsd": (
        "reverse_conduction",
        "voltage_drop",
        "V",
        "Body-diode forward voltage (MOSFET, GaN reverse conduction)",
    ),
    "vf_diode": (
        "reverse_conduction",
        "vf",
        "V",
        "Forward voltage of the antiparallel diode (IGBT products)",
    ),
    "qrr": ("reverse_conduction", "Qrr", "C", "Reverse recovery charge"),
    "trr": ("reverse_conduction", "trr", "s", "Reverse recovery time"),
    "irrm": ("reverse_conduction", "Irrm", "A", "Peak reverse recovery current"),
    "err": ("reverse_conduction", "Err", "J", "Reverse recovery energy"),
    # thermal and package
    "rth_jc": ("package", "rth_jc", "K/W", "Thermal resistance junction to case (switch)"),
    "rth_jc_diode": (
        "package",
        "rth_jc_diode",
        "K/W",
        "Thermal resistance junction to case (diode of an IGBT product)",
    ),
    "rth_ch_diode": (
        "package",
        "rth_ch_diode",
        "K/W",
        "Thermal resistance case to heatsink (diode of an IGBT product)",
    ),
    "rth_jhs_diode": (
        "package",
        "rth_jhs_diode",
        "K/W",
        "Thermal resistance junction to heatsink (diode of an IGBT product)",
    ),
    "rth_ja": ("package", "rth_ja", "K/W", "Thermal resistance junction to ambient"),
    "rth_ch": ("package", "rth_ch", "K/W", "Thermal resistance case to heatsink"),
    "rth_jhs": ("package", "rth_jhs", "K/W", "Thermal resistance junction to heatsink"),
    "lstray": ("package", "lstray", "H", "Stray inductance of the module"),
    "r_lead": ("package", "r_lead", "Ohm", "Internal lead resistance of the module"),
    "ntc_r25": ("package", "ntc_r25", "Ohm", "Rated resistance of the module's NTC at 25 degC"),
    "ntc_b": ("package", "ntc_b", "K", "B value of the module's NTC"),
}

_MOS = (
    "vds_max", "id_max", "id_pulse_max", "vgs_max", "vgs_min", "pd_max", "tj_max",
    "rds_on", "vgs_th", "idss", "igss",
    "ciss", "coss", "crss", "eoss", "qg_total", "qgs", "qgd", "rg_internal",
    "eon", "eoff", "td_on", "tr", "td_off", "tf",
    "vsd", "qrr", "trr", "irrm", "rth_jc",
    "vbr_dss", "if_max", "if_pulse_max", "eas",
)  # fmt: skip
_IGBT = (
    "vces_max", "ic_max", "ic_pulse_max", "vges_max", "pd_max", "tj_max",
    "vce_sat", "vge_th", "ices", "iges", "cies", "coes", "cres", "qg_total",
    "eon", "eoff", "td_on", "tr", "td_off", "tf",
    "vf_diode", "qrr", "trr", "irrm", "err", "rth_jc", "rth_jc_diode",
)  # fmt: skip
_DIODE = ("vrrm", "if_max", "ifsm", "pd_max", "tj_max", "vf", "ir", "qc", "cj", "rth_jc")
_MODULE = ("v_isolation_rms", "lstray")
EXPECTED = {
    Technology.SIC_MOSFET: _MOS,
    Technology.SI_MOSFET: _MOS,
    Technology.GAN: _MOS,
    Technology.IGBT: _IGBT,
    Technology.DIODE: _DIODE,
}

# Structured condition names beyond the schema's own condition fields, with their SI unit.
EXTENSION_UNITS = {
    "drain_source_voltage": "V",
    "collector_emitter_voltage": "V",
    "gate_voltage": "V",
    "reverse_voltage": "V",
    "forward_current": "A",
    "measurement_frequency": "Hz",
    "test_inductance": "H",
    "stray_inductance": "H",
    "di_dt": "A/s",
    "dv_dt": "V/s",
    "heatsink_temperature": "K",
    "test_duration": "s",
}
CONDITION_NAMES = (*CONDITION_UNITS, "source_current", "gate_resistance", *EXTENSION_UNITS)


def expected_quantities(technology: Technology, integration: str) -> tuple[str, ...]:
    """What a complete datasheet record of this kind states: present, or absent with a reason."""
    base = EXPECTED.get(technology, ())
    return (*base, *_MODULE) if integration == "module" and base else base


class TQuantity(Model):
    value: float
    unit: str


class Locator(Model):
    """Where the value stands in the datasheet named in the header."""

    page: int = Field(ge=1)
    table: str | None = None


class TValue(Model):
    quantity: str
    symbol: str | None = None
    min: float | None = None
    typ: float | None = None
    max: float | None = None
    value: float | None = None  # printed without a min/typ/max column; stays unspecified
    unit: str = Field(min_length=1)
    conditions: dict[str, TQuantity] = {}
    conditions_printed: str | None = None
    locator: Locator
    element: Element | None = None
    basis: Basis | None = None
    flags: tuple[str, ...] = ()
    note: str | None = None

    @model_validator(mode="after")
    def checks(self):
        if self.quantity not in QUANTITIES:
            raise ValueError(f"unknown quantity '{self.quantity}'")
        if self.min is None and self.typ is None and self.max is None and self.value is None:
            raise ValueError(f"{self.quantity}: a value needs min, typ, max or value")
        if self.value is not None and not (
            self.min is None and self.typ is None and self.max is None
        ):
            raise ValueError(f"{self.quantity}: a bare value has no min, typ or max beside it")
        for name in self.conditions:
            if name not in CONDITION_NAMES:
                raise ValueError(f"{self.quantity}: unknown condition '{name}'")
        return self


class TAbsent(Model):
    quantity: str
    reason: AbsentReason
    note: str | None = None

    @model_validator(mode="after")
    def known(self):
        if self.quantity not in QUANTITIES:
            raise ValueError(f"unknown quantity '{self.quantity}'")
        return self


class TDocument(Model):
    url: str = Field(pattern=r"^https://")
    document_id: str | None = None
    revision: str | None = None
    date: str | None = None
    pages: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    retrieved_on: str


class ReviewCheck(Model):
    kind: Literal["independent_machine_reread", "person"]
    on: str
    by: str
    scope: str
    values_compared: int | None = Field(default=None, ge=0)
    differences: int | None = Field(default=None, ge=0)
    outcome: str


class TReview(Model):
    status: ReviewStatus = "machine_transcribed"
    checks: tuple[ReviewCheck, ...] = ()

    @model_validator(mode="after")
    def truthful(self):
        kinds = {c.kind for c in self.checks}
        if self.status == "sample_checked" and not kinds:
            raise ValueError("sample_checked needs the check that was made")
        if self.status == "reviewed" and "person" not in kinds:
            raise ValueError("reviewed needs a check by a named person")
        return self


class DatasheetTranscription(Model):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, populate_by_name=True
    )
    transcription_schema: Literal[
        "aipe-datasheet-transcription/0.2", "aipe-datasheet-transcription/0.3"
    ] = Field(alias="schema")
    manufacturer: str = Field(min_length=1)
    part_number: str = Field(min_length=1)
    technology: Technology
    integration: Literal["discrete", "module"]
    package: str | None = None
    configuration: str | None = None
    # Other part names the same datasheet covers, as its ordering table prints them.
    also_covers: tuple[str, ...] = ()
    topology: str | None = None  # as the datasheet names it: half-bridge, six-pack, chopper, ...
    switch_count: int | None = Field(default=None, ge=1)
    datasheet: TDocument
    transcribed_on: str
    method: str
    review: TReview = TReview()
    values: tuple[TValue, ...] = ()
    absent: tuple[TAbsent, ...] = ()
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def complete(self):
        present = {v.quantity for v in self.values}
        absent = [a.quantity for a in self.absent]
        if len(absent) != len(set(absent)):
            raise ValueError("a quantity is listed absent twice")
        both = present & set(absent)
        if both:
            raise ValueError(f"both present and absent: {sorted(both)}")
        missing = [
            q
            for q in expected_quantities(self.technology, self.integration)
            if q not in present and q not in absent
        ]
        if missing:
            raise ValueError(
                f"expected quantities neither transcribed nor marked absent: {missing}"
            )
        if not self.values and any(a.reason != "source_not_retrievable" for a in self.absent):
            raise ValueError(
                "a transcription without values is an identity-only record: every expected "
                "quantity must be absent as source_not_retrievable"
            )
        if not self.values and self.review.status != "machine_transcribed":
            raise ValueError("an identity-only record cannot have been checked")
        return self


class DatasheetDossier(Model):
    """What a reviewer needs and the device schema has no place for."""

    device_id: str
    manufacturer: str
    part_number: str
    configuration: str | None
    topology: str | None = None
    switch_count: int | None = None
    also_covers: tuple[str, ...] = ()
    datasheet: TDocument
    transcribed_on: str
    method: str
    review: TReview
    review_status_meaning: str
    expected: tuple[str, ...]
    present: tuple[str, ...]
    absent: tuple[TAbsent, ...]
    canonical_link: dict | None
    rights: str = "not_established"
    notes: tuple[str, ...]


class DatasheetRecord(Model):
    device: PowerSemiconductorDevice
    dossier: DatasheetDossier


def load_tier_transcription(path: str | Path) -> DatasheetTranscription:
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise ImportError("YAML transcriptions need the optional pyyaml package") from exc
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    return DatasheetTranscription.model_validate(data)


def _convert(number: float, unit: str, what: str) -> Quantity:
    try:
        return normalize(number, unit)
    except ValueError:
        raise ValueError(
            f"{what}: the unit '{unit}' is not in the unit registry and does not convert"
        ) from None


def _condition(value: TValue, flags: list[str]) -> OperatingCondition:
    fields, extensions = {}, []
    for name, raw in value.conditions.items():
        quantity = _convert(raw.value, raw.unit, f"{value.quantity} condition {name}")
        if name == "source_current":
            quantity = Quantity(value=-quantity.value, unit=quantity.unit)
            name = "drain_current"
            flags.append("sign_convention:source_current_stored_as_negative_drain_current")
        if name == "gate_resistance":
            fields["gate_resistance_on"] = fields["gate_resistance_off"] = quantity
            flags.append("single_gate_resistance_printed")
            continue
        unit = CONDITION_UNITS.get(name) or EXTENSION_UNITS[name]
        if quantity.unit != unit:
            raise ValueError(
                f"{value.quantity}: condition {name} in '{raw.unit}' does not convert to {unit}"
            )
        if name in CONDITION_UNITS:
            fields[name] = quantity
        else:
            extensions.append(ConditionParameter(name=name, quantity=quantity))
    return OperatingCondition(**fields, extensions=tuple(extensions))


def build_record(
    transcription: DatasheetTranscription, canonical_repository=None
) -> DatasheetRecord:
    t = transcription
    key = device_key(t.manufacturer, t.part_number)
    device_id = f"{ID_PREFIX}{key}"
    doc = t.datasheet
    label = ", ".join(x for x in (doc.document_id, doc.revision, doc.date) if x)
    datasheet = Source(
        id=f"datasheet:{key}",
        kind="manufacturer",
        name=f"{t.manufacturer} datasheet {t.part_number}" + (f" ({label})" if label else ""),
        url=doc.url,
        access=AccessMetadata(owner=t.manufacturer, category="manufacturer", visibility="public"),
    )
    sources = [datasheet]
    link = None
    if canonical_repository is not None and key in canonical_repository.list():
        canonical = canonical_repository.get(key)
        uri = f"urn:aipe:semiconductor:{canonical.device_id}:revision:{canonical.revision}"
        link = {"device_id": canonical.device_id, "revision": canonical.revision, "uri": uri}
        sources.append(
            Source(
                id=f"canonical:{canonical.device_id}",
                kind="AIPE",
                name=f"AIPE canonical record {canonical.device_id} revision {canonical.revision}",
                url=uri,
                access=AccessMetadata(category="aipe", visibility="public"),
            )
        )
    groups: dict[str, list] = {
        g: []
        for g in (
            "ratings",
            "package",
            "conduction",
            "switching",
            "capacitance",
            "gate_charge",
            "reverse_conduction",
        )
    }
    serial = 0
    for row, value in enumerate(t.values, start=1):
        group, name, unit, _ = QUANTITIES[value.quantity]
        for statistic, number in (
            (Statistic.MINIMUM, value.min),
            (Statistic.TYPICAL, value.typ),
            (Statistic.MAXIMUM, value.max),
            (Statistic.UNSPECIFIED, value.value),
        ):
            if number is None:
                continue
            flags = list(value.flags)
            quantity = _convert(number, value.unit, value.quantity)
            if quantity.unit != unit:
                raise ValueError(
                    f"{t.part_number}: {value.quantity} in '{value.unit}' does not convert to {unit}"
                )
            if value.quantity == "vsd":
                quantity = Quantity(value=-quantity.value, unit=unit)
                flags.append("sign_convention:third_quadrant_negative_voltage_drop")
            condition = _condition(value, flags)
            if value.element:
                flags.append(f"element:{value.element}")
            if value.basis:
                flags.append(
                    f"value_basis:{value.basis}"
                )  # not "basis:", which names the source of a candidate value
            if value.conditions_printed:
                flags.append(f"conditions_printed:{value.conditions_printed}")
            if value.note:
                flags.append(f"note:{value.note}")
            serial += 1
            place = f"p.{value.locator.page}" + (
                f" {value.locator.table}" if value.locator.table else ""
            )
            groups[group].append(
                ScalarRecord(
                    id=f"{device_id}:{name}:{serial}",
                    name=name,
                    quantity=quantity,
                    condition=condition,
                    statistic=statistic,
                    quality=Quality(flags=tuple(flags), review_status=t.review.status),
                    provenance=Provenance(
                        origin=Origin.DATASHEET,
                        source_ids=(datasheet.id,),
                        lifecycle=Lifecycle.NORMALIZED,
                        source_locators=(
                            SourceLocator(
                                sheet=place,
                                column=value.symbol or value.quantity,
                                row=row,
                                original_value=number,
                                original_unit=value.unit,
                                canonical_value=quantity.value,
                                canonical_unit=quantity.unit,
                            ),
                        ),
                    ),
                )
            )
    flags = ["datasheet_tier", "not_canonical", f"review:{t.review.status}"]
    if not t.values:
        flags.append("identity_only:datasheet_not_retrievable")
    if t.topology:
        flags.append(f"topology:{t.topology}")
    if t.switch_count:
        flags.append(f"switch_count:{t.switch_count}")
    flags.extend(f"absent:{a.quantity}:{a.reason}" for a in t.absent)
    if link:
        flags.append(f"linked_canonical:{link['device_id']}")
    device = PowerSemiconductorDevice(
        device_id=device_id,
        identity=DeviceIdentity(
            manufacturer=t.manufacturer, part_number=t.part_number, aliases=t.also_covers
        ),
        classification=Classification(technology=t.technology, integration=t.integration),
        ratings=tuple(groups["ratings"]),
        package=DevicePackage(name=t.package, parasitics=tuple(groups["package"])),
        provenance=tuple(sources),
        quality=Quality(flags=tuple(flags), review_status=t.review.status),
        **{
            g: CharacteristicData(
                availability=Availability.PARTIAL if groups[g] else Availability.UNKNOWN,
                scalars=tuple(groups[g]),
            )
            for g in ("conduction", "switching", "capacitance", "gate_charge", "reverse_conduction")
        },
    )
    validate_device(device).raise_for_errors()
    present = tuple(dict.fromkeys(v.quantity for v in t.values))
    dossier = DatasheetDossier(
        device_id=device_id,
        manufacturer=t.manufacturer,
        part_number=t.part_number,
        configuration=t.configuration,
        topology=t.topology,
        switch_count=t.switch_count,
        also_covers=t.also_covers,
        datasheet=doc,
        transcribed_on=t.transcribed_on,
        method=t.method,
        review=t.review,
        review_status_meaning=REVIEW_STATUSES[t.review.status],
        expected=expected_quantities(t.technology, t.integration),
        present=present,
        absent=t.absent,
        canonical_link=link,
        notes=t.notes,
    )
    return DatasheetRecord(device=device, dossier=dossier)


def tier_index(records) -> dict:
    """The committed overview of the tier: what exists, who checked it, what is missing."""
    index = []
    for item in sorted(records, key=lambda r: r.device.device_id):
        d = item.dossier
        index.append(
            {
                "device_id": d.device_id,
                "manufacturer": d.manufacturer,
                "part_number": d.part_number,
                "technology": str(item.device.classification.technology),
                "integration": item.device.classification.integration,
                "package": item.device.package.name,
                "topology": d.topology,
                "also_covers": list(d.also_covers),
                "review_status": d.review.status,
                "datasheet": d.datasheet.model_dump(mode="json", exclude_none=True),
                "values": sum(1 for _ in _scalars(item.device)),
                "present": list(d.present),
                "absent": {a.quantity: a.reason for a in d.absent},
                "canonical_link": d.canonical_link["device_id"] if d.canonical_link else None,
            }
        )
    return {
        "schema": "aipe-datasheet-tier-index/0.2",
        "status": "Values transcribed from manufacturers' datasheets. Not canonical evidence; "
        "see each record's review_status and the rights status of its source.",
        "records_are": "generated from data/datasheets/transcriptions by "
        "scripts/generate_datasheet_records.py; not committed and not in the wheel. A release "
        "carries them in its data asset.",
        "review_statuses": REVIEW_STATUSES,
        "absent_reasons": ABSENT_REASONS,
        "records": index,
    }


def _scalars(device: PowerSemiconductorDevice):
    yield from device.ratings
    yield from device.package.parasitics
    for group in ("conduction", "switching", "capacitance", "gate_charge", "reverse_conduction"):
        yield from getattr(device, group).scalars


def write_tier(records, directory: str | Path) -> dict:
    """Write ``<id>.json`` and ``<id>.dossier.json`` (compact JSON) and remove stale files."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    keep = set()
    for item in records:
        d = item.dossier
        for name, model in (
            (f"{d.device_id}.json", item.device),
            (f"{d.device_id}.dossier.json", d),
        ):
            keep.add(name)
            atomic_write(directory / name, (model.model_dump_json() + "\n").encode())
    for path in directory.glob("*.json"):
        if path.name not in keep:
            path.unlink()
    return tier_index(records)


def load_tier(directory: str | Path) -> tuple[DatasheetRecord, ...]:
    """Read the persisted datasheet records with their dossiers."""
    out = []
    for path in sorted(Path(directory).glob("*.dossier.json")):
        dossier = DatasheetDossier.model_validate_json(path.read_bytes())
        device = PowerSemiconductorDevice.model_validate_json(
            path.with_name(f"{dossier.device_id}.json").read_bytes()
        )
        out.append(DatasheetRecord(device=device, dossier=dossier))
    return tuple(out)


def coverage(records) -> dict:
    """Per manufacturer and per quantity: present, or absent by reason. Counted from the records."""
    makers: dict[str, dict] = {}
    for item in records:
        d = item.dossier
        maker = makers.setdefault(d.manufacturer, {"records": 0, "quantities": {}})
        maker["records"] += 1
        absent = {a.quantity: a.reason for a in d.absent}
        for quantity in dict.fromkeys((*d.expected, *d.present, *absent)):
            cell = maker["quantities"].setdefault(quantity, {"present": 0, "absent": {}})
            if quantity in d.present:
                cell["present"] += 1
            elif quantity in absent:
                cell["absent"][absent[quantity]] = cell["absent"].get(absent[quantity], 0) + 1
    return makers
