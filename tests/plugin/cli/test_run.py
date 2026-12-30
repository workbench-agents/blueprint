import ast
import json
import runpy
import sys
import tomllib
from pathlib import Path

import pytest

CLI = Path(__file__).parents[3] / "plugin" / "cli"
REPO = CLI.parents[1]


def locked_versions(lock: Path) -> dict[str, str]:
    packages = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    # The project itself is in its own lock, with no source on an index; only what is installed counts.
    return {p["name"]: p["version"] for p in packages if "version" in p and "registry" in p.get("source", {})}


def test_the_tests_run_against_the_dependency_versions_the_plugin_ships():
    shipped = locked_versions(CLI / "uv.lock")
    tested = locked_versions(REPO / "uv.lock")
    assert "pydantic" in shipped
    assert shipped.items() <= tested.items()


@pytest.mark.parametrize(("argv", "status"), [(["status", "show"], 0), (["status", "show", "extra"], 1)])
def test_run_exits_with_the_status_of_the_reply(monkeypatch, capsys, argv, status):
    monkeypatch.setattr(sys, "argv", [str(CLI / "run.py"), *argv])
    with pytest.raises(SystemExit) as exited:
        runpy.run_path(str(CLI / "run.py"), run_name="__main__")
    assert exited.value.code == status
    assert json.loads(capsys.readouterr().out)["status"] == ("ok" if status == 0 else "failed")


PACKAGE = CLI / "blueprint"
# What a file of Blueprint holds and how it is read and written: the lowest of the three layers of rule C1.
FILES = {"model", "places", "store"}


def spelled(module: Path) -> str:
    # The dotted name of a module, or of a package by its __init__.py.
    parts = module.relative_to(CLI).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


MODULES = {spelled(module): module for module in PACKAGE.rglob("*.py")}


def imports_of(module: Path) -> set[str]:
    # The modules of the CLI that a module imports; ruff refuses the relative form.
    names = []
    for node in ast.walk(ast.parse(module.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    # A name that is no module is something a module holds.
    named = {name if name in MODULES else name.rpartition(".")[0] for name in names}
    return {name for name in named if name in MODULES}


IMPORTS = {name: imports_of(module) for name, module in MODULES.items()}


def package_of(name: str) -> str:
    return name.partition(".")[2].partition(".")[0]


def last(name: str) -> str:
    return name.rpartition(".")[2]


def test_shared_imports_no_other_package_and_no_other_package_imports_the_entry_point():
    assert {package_of(of) for name in MODULES if package_of(name) == "shared" for of in IMPORTS[name]} == {"shared"}
    assert {package_of(name) for name in MODULES if "cli" in map(package_of, IMPORTS[name])} == {"cli"}


def test_only_the_entry_point_imports_commands():
    users = {package_of(name) for name in MODULES if "commands" in map(last, IMPORTS[name])}
    assert users == {"cli"}


def test_a_module_about_files_imports_only_such_modules():
    above = {
        f"{name} imports {of}"
        for name in MODULES
        if last(name) in FILES or package_of(name) == "topics"
        for of in IMPORTS[name]
        if last(of) not in FILES and package_of(of) not in {"shared", "topics"}
    }
    assert above == set()


def test_no_two_modules_need_each_other():
    left = dict(IMPORTS)
    while free := {name for name, of in left.items() if not of & left.keys()}:
        left = {name: of for name, of in left.items() if name not in free}
    assert left == {}
