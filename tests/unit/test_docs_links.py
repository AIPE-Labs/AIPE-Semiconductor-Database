"""Relative links in the Markdown files resolve to files in the repository."""

import re

from conftest import ROOT

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SKIP = ("http://", "https://", "mailto:", "#")


def markdown_files():
    for path in sorted(ROOT.rglob("*.md")):
        relative = path.relative_to(ROOT).parts
        if relative[0] in {
            ".git",
            "legacy",
            "_site",
            ".pytest_cache",
            "node_modules",
            "build",
            "dist",
        }:
            continue
        if any(part.endswith(".egg-info") for part in relative):
            continue
        yield path


def test_relative_links_resolve():
    broken = []
    for path in markdown_files():
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"```.*?```", "", text, flags=re.S)
        for target in LINK.findall(text):
            if target.startswith(SKIP):
                continue
            file = target.split("#")[0]
            if file and not (path.parent / file).exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    assert broken == []


def test_no_link_to_the_pre_transfer_address_of_this_repository():
    for path in markdown_files():
        assert "FulongLi/AIPE-Semiconductor-Database" not in path.read_text(encoding="utf-8")
