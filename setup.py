"""Build hook: bundle the device records into the wheel as ``aipe_devices/_bundled`` so that
an installed package works without a checkout.

Bundled: ``data/canonical`` (the 163 records), ``data/candidates/records`` (the datasheet
candidates), ``data/datasheets/index.json`` (the index of the datasheet tier; its records ship in the
release data asset), ``data/contributed``,
``data/rights.json`` and ``data/manufacturers.json``. Not bundled: the original
manufacturer files under ``data/raw`` and the ``legacy`` conversions.
"""

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

ROOT = Path(__file__).resolve().parent
BUNDLED = (
    "canonical",
    "candidates/records",
    "datasheets/index.json",
    "contributed",
    "rights.json",
    "manufacturers.json",
)


class BuildWithData(build_py):
    def run(self):
        super().run()
        target = Path(self.build_lib) / "aipe_devices" / "_bundled"
        if target.exists():
            shutil.rmtree(target)
        for name in BUNDLED:
            source = ROOT / "data" / name
            if source.is_dir():
                shutil.copytree(source, target / name, ignore=shutil.ignore_patterns(".write-lock", "README.md"))
            elif source.is_file():
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target / name)


setup(cmdclass={"build_py": BuildWithData})
