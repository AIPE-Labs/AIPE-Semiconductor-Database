"""The manufacturer register (``data/manufacturers.json``): who makes power semiconductors,
whether their datasheets can be read, what their own terms say, and how many records of
theirs this repository holds. Data layer; nothing here fetches anything.
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from aipe_devices.domain.base import Model

REGISTER_SCHEMA = "aipe-manufacturer-register/0.1"
Status = Literal[
    "placeholder",
    "needs_another_host",
    "site_reachable_datasheets_not_located",
    "robots_not_readable",
    "source_not_retrievable_automatically",
    "source_reachable",
    "pilot",
    "in_progress",
]
TechnologyName = Literal[
    "Si MOSFET",
    "superjunction MOSFET",
    "IGBT",
    "SiC MOSFET",
    "SiC diode",
    "GaN",
    "thyristor/diode",
    "modules",
]
COLLECTION_DIRS = {
    "canonical": "canonical",
    "candidate": "candidates/records",
    "datasheet": "datasheets/records",
}


class Access(Model):
    checked_on: str | None
    result: str


class Terms(Model):
    status: Literal["read", "not_read"]
    url: str | None
    read_on: str | None
    quotation: str | None
    note: str | None = None

    @model_validator(mode="after")
    def quoted_with_source(self):
        if self.status == "read" and not (self.url and self.read_on and self.quotation):
            raise ValueError("terms that were read need the URL, the date and the quotation")
        if self.status == "not_read" and self.quotation:
            raise ValueError("no quotation without having read the terms")
        return self


class HostNeeded(Model):
    host: str
    evidence: str


class Records(Model):
    canonical: int = Field(ge=0)
    candidate: int = Field(ge=0)
    datasheet: int = Field(ge=0)


class Manufacturer(Model):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    name_source: str | None
    includes: tuple[str, ...]
    country: str | None
    technologies: tuple[TechnologyName, ...]
    official_site: str | None
    datasheets_at: str | None
    parametric_tables_at: str | None
    access: Access
    terms_of_reuse: Terms
    rights_status: Literal[
        "not_established", "source_terms_restrict_reuse_no_consent", "stated_by_owner"
    ]
    status: Status
    not_verified: tuple[str, ...]
    manual_download_links: tuple[str, ...]
    hosts_needed: tuple[HostNeeded, ...]
    records: Records
    notes: str | None

    @model_validator(mode="after")
    def honest(self):
        if self.status == "placeholder" and self.access.checked_on is not None:
            raise ValueError(f"{self.id}: a place-holder has not been checked")
        restrict = self.rights_status == "source_terms_restrict_reuse_no_consent"
        if restrict and self.terms_of_reuse.status != "read":
            raise ValueError(f"{self.id}: this rights status needs the terms that were read")
        if self.name_source is None and "name" not in self.not_verified:
            raise ValueError(f"{self.id}: a name without a source is not verified")
        return self


class Register(Model):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, populate_by_name=True
    )
    register_schema: Literal["aipe-manufacturer-register/0.1"] = Field(alias="schema")
    about: str
    checked_on: str
    environment_note: str
    technologies: tuple[TechnologyName, ...]
    statuses: dict[Status, str]
    manufacturers: tuple[Manufacturer, ...]

    @model_validator(mode="after")
    def unique(self):
        ids = [m.id for m in self.manufacturers]
        if len(ids) != len(set(ids)):
            raise ValueError("manufacturer ids must be unique")
        return self


def load_register(path: str | Path) -> Register:
    return Register.model_validate_json(Path(path).read_bytes())


def _same_maker(maker: Manufacturer, name: str) -> bool:
    key = name.casefold()
    names = (maker.id.replace("-", " "), maker.name.casefold())
    return any(key == n or n.startswith(key + " ") or key.startswith(n) for n in names)


def count_records(register: Register, data_root: str | Path) -> dict[str, dict[str, int]]:
    """Records per maker and collection, counted from the record files."""
    counts = {m.id: dict.fromkeys(COLLECTION_DIRS, 0) for m in register.manufacturers}

    def add(collection: str, name: str, where: str) -> None:
        owners = [m for m in register.manufacturers if _same_maker(m, name)]
        if len(owners) != 1:
            raise ValueError(f"{where}: manufacturer '{name}' is not in the register")
        counts[owners[0].id][collection] += 1

    for collection, folder in COLLECTION_DIRS.items():
        if collection == "datasheet":  # its records are generated; the index is committed
            index = Path(data_root) / "datasheets/index.json"
            if index.is_file():
                for row in json.loads(index.read_text(encoding="utf-8"))["records"]:
                    add(collection, row["manufacturer"], row["device_id"])
            continue
        for path in sorted((Path(data_root) / folder).glob("*.json")):
            if path.name.endswith(".dossier.json") or path.name == "index.json":
                continue
            name = json.loads(path.read_text(encoding="utf-8"))["identity"]["manufacturer"]
            add(collection, name, path.name)
    return counts


def render(register: Register) -> str:
    """The human-readable page ``docs/manufacturers.md``."""
    makers = register.manufacturers
    lines = [
        "# Manufacturers",
        "",
        "Generated by `python scripts/generate_manufacturers.py` from `data/manufacturers.json`; "
        "do not edit by hand.",
        "",
        register.about,
        "",
        register.environment_note,
        "",
        f"{len(makers)} makers, checked on {register.checked_on}. Rights in the makers' datasheet "
        "values are in no case established. `source_terms_restrict_reuse_no_consent` means the "
        "maker's published terms were read, they restrict reuse of its site content, and no "
        "consent was obtained; `not_established` means its terms were not read. A rights holder "
        "can ask for correction or removal through an issue on this repository.",
        "",
        "| Status | Meaning | Makers |",
        "| --- | --- | --- |",
    ]
    for status, meaning in register.statuses.items():
        n = sum(1 for m in makers if m.status == status)
        lines.append(f"| `{status}` | {meaning} | {n} |")
    lines += [
        "",
        "## Overview",
        "",
        "Records: canonical (maker's model files) / candidate (hand-curated datasheet "
        "transcriptions) / datasheet tier. A `?` marks a company fact that has not been "
        "checked on an official page.",
        "",
        "| Maker | Country | Technologies | Status | Records | Terms read |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for m in makers:
        q = lambda field, m=m: "?" if field in m.not_verified else ""  # noqa: E731
        r = m.records
        lines.append(
            f"| [{m.name}](#{m.id}){q('name')} | {m.country or 'not known'}{q('country')} | "
            f"{', '.join(m.technologies) or 'none listed'}{q('technologies')} | `{m.status}` | "
            f"{r.canonical} / {r.candidate} / {r.datasheet} | "
            f"{'yes' if m.terms_of_reuse.status == 'read' else 'not_read'} |"
        )
    lines += ["", "## Makers", ""]
    for m in makers:
        lines += [f'<a id="{m.id}"></a>', "", f"### {m.name}", ""]
        if m.includes:
            lines.append(f"- Includes: {', '.join(m.includes)}")
        lines.append(f"- Official site: {m.official_site or 'not known'}")
        lines.append(f"- Datasheets: {m.datasheets_at or 'not known'}")
        lines.append(f"- Parametric tables: {m.parametric_tables_at or 'not known'}")
        lines.append(f"- Access ({m.access.checked_on or 'not checked'}): {m.access.result}")
        t = m.terms_of_reuse
        if t.status == "read":
            lines.append(
                f'- The maker\'s terms, read on {t.read_on} at {t.url}: "{t.quotation}" {t.note}'
            )
        else:
            lines.append(f"- The maker's terms: `not_read`. {t.note or ''}".rstrip())
        lines.append(f"- Rights status: `{m.rights_status}`")
        if m.not_verified:
            lines.append(f"- Not verified on an official page: {', '.join(m.not_verified)}")
        for need in m.hosts_needed:
            lines.append(f"- Host needed: `{need.host}`. Evidence: {need.evidence}")
        if m.manual_download_links:
            lines.append("- Official links for a download by hand:")
            lines += [f"  - {link}" for link in m.manual_download_links]
        if m.notes:
            lines.append(f"- Note: {m.notes}")
        lines.append("")
    return "\n".join(lines)
