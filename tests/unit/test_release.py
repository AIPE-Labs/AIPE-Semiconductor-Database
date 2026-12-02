"""Release workflow: version and changelog section, and what the workflow may do."""

import importlib.util

from conftest import ROOT

from aipe_devices import __version__


def load():
    spec = importlib.util.spec_from_file_location(
        "release_notes", ROOT / "scripts/release_notes.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_version_is_the_same_everywhere():
    notes = load()
    assert notes.project_version((ROOT / "pyproject.toml").read_text()) == __version__


def test_changelog_section_is_found_by_version_only():
    notes = load()
    changelog = "# Changelog\n\n## Unreleased\n\n- next\n\n## 1.2.0 — title (date)\n\n- a\n- b\n\n## 1.1.0\n\n- c\n"
    assert notes.changelog_section(changelog, "1.2.0") == "- a\n- b\n"
    assert notes.changelog_section(changelog, "1.1.0") == "- c\n"
    assert notes.changelog_section(changelog, "1.2") is None
    assert notes.changelog_section(changelog, "2.0.0") is None
    # A released version always has a section; "Unreleased" never makes a release.
    real = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert notes.changelog_section(real, "3.2.0")


def test_release_workflow_only_tags_and_publishes_a_github_release():
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "workflows: ['V3 checks']" in text and "branches: [main]" in text
    assert "contents: write" in text and "pages" not in text.split("jobs:")[1]
    assert "ls-remote --exit-code --tags" in text
    for forbidden in ("huggingface", "twine", "pypi", "deploy-pages", "workflow_dispatch"):
        assert forbidden not in text.lower().split("jobs:")[1]
    checks = (ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8")
    assert checks.startswith("name: V3 checks")
    pages = (ROOT / ".github/workflows/pages.yml").read_text(encoding="utf-8")
    assert "release" not in pages.split("permissions:")[0].split("on:")[1]
