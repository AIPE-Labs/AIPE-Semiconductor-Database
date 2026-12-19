import importlib.util
from pathlib import Path

import pytest

from aipe_devices.importers.plecs import PlecsImporter
from aipe_devices.schema.enums import Technology

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/wolfspeed"


@pytest.fixture
def device():
    path = next(RAW.rglob("C2M0025120D.xml"))
    return PlecsImporter().load(path, technology=Technology.SIC_MOSFET, integration="discrete")


@pytest.fixture(scope="session", autouse=True)
def datasheet_records():
    """The datasheet tier's records are generated, not committed: build them once per run."""
    spec = importlib.util.spec_from_file_location(
        "generate_datasheet_records", ROOT / "scripts/generate_datasheet_records.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.write_tier(module.build_all(), module.RECORDS)
