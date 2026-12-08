"""The import rule between the data layer and the evaluation layer (docs/layers.md)."""

import ast

from conftest import ROOT

PACKAGE = ROOT / "src/aipe_devices"
EVALUATION = (
    "services.interpolation",
    "services.loss",
    "services.selection",
    "services.thermal",
    "services.measurement_requests",
    "cli_dab",
)
# What evaluation code may read of the data layer.
PUBLIC = (
    "domain",
    "schema",
    "repository",
    "importers.datasheet",
    "measurement",
    "storage.artifact_store",
    "api",
)
BOTH = {"cli", "selftest"}  # the command-line dispatcher and the installation self-test


def inside(module, prefixes):
    return any(module == p or module.startswith(p + ".") for p in prefixes)


def imports():
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = path.relative_to(PACKAGE).with_suffix("").parts
        module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.level:
                base = list(parts[:-1])
                base = base[: len(base) - (node.level - 1)]
                target = ".".join(base + ([node.module] if node.module else []))
            elif node.module and node.module.split(".")[0] == "aipe_devices":
                target = node.module.partition(".")[2]
            else:
                continue
            yield module, target


def test_data_layer_does_not_import_the_evaluation_layer():
    violations = [
        (module, target)
        for module, target in imports()
        if module not in BOTH and not inside(module, EVALUATION) and inside(target, EVALUATION)
    ]
    assert violations == []


def test_evaluation_layer_reads_only_the_public_data_interface():
    violations = [
        (module, target)
        for module, target in imports()
        if inside(module, EVALUATION)
        and target
        and not inside(target, EVALUATION)
        and not inside(target, PUBLIC)
    ]
    assert violations == []


def test_evaluation_code_never_branches_on_the_topology():
    for prefix in ("services/loss", "services/selection"):
        for path in (PACKAGE / prefix).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, (ast.If, ast.IfExp, ast.Match, ast.Compare)):
                    assert "topology" not in ast.unparse(node), (
                        f"{path.name}: {ast.unparse(node)[:80]}"
                    )


def test_evaluation_layer_opens_no_data_files():
    for prefix in EVALUATION:
        target = PACKAGE / (prefix.replace(".", "/"))
        paths = [target.with_suffix(".py")] if not target.is_dir() else list(target.rglob("*.py"))
        for path in paths:
            text = path.read_text(encoding="utf-8")
            assert "data/canonical" not in text.replace('default=Path("data/canonical")', "")
            assert "data/raw" not in text
