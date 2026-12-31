import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import AUTH, CLI, LINKED_LINKS, add_unit, commit_all, write_links

TEMPLATE = CLI / "blueprint" / "ci" / "workflow.yml"
OWN = Path(__file__).parents[5] / ".github" / "workflows"
STEP = "      - name: Check the records and their links\n        run: |\n"
ALL_VALID = "All 1 records are valid."
NONE_STALE = "No unit is stale; "


def script() -> str:
    _, found, rest = TEMPLATE.read_text(encoding="utf-8").partition(STEP)
    assert found, "the step that checks the records was renamed or moved"
    # The script is the rest of the file only while no other step or key follows it.
    assert all(line.startswith(" " * 10) for line in rest.splitlines() if line), "the script no longer ends the file"
    return textwrap.dedent(rest)


@pytest.fixture
def project(tmp_path) -> Path:
    # A repository with one valid record, whose unit is planned.
    root = tmp_path / "project"
    folder = root / "blueprint" / "auth"
    folder.mkdir(parents=True)
    record = AUTH | {"schema_version": 1, "next_number": {"D": 1, "C": 1, "R": 1}}
    (folder / "record.json").write_text(json.dumps(record))
    (root / "a.py").write_text("edited = True\n")
    (root / ".workbench.toml").write_text('[caliper]\nversion = "9.9.9"\n\n[blueprint]\nversion = "1.2.3"\n')
    return root


def check(root: Path, answers: str = "") -> tuple[int, str, str]:
    # The step as GitHub runs it, with a uvx that runs this checkout's CLI, or answers as given, and what uvx was
    # called with.
    commit_all(root)
    uvx = root.parent / "bin" / "uvx"
    uvx.parent.mkdir()
    called = root.parent / "called"
    real = f'while [ "$1" != blueprint ]; do shift; done; shift\nexec "{sys.executable}" "{CLI / "run.py"}" "$@"\n'
    uvx.write_text(f'#!/bin/sh\necho "$BLUEPRINT_VERSION $*" >> "{called}"\n{answers or real}')
    uvx.chmod(0o755)
    done = subprocess.run(
        ["bash", "-e", "-c", script()],
        cwd=root,
        env=os.environ | {"PATH": f"{uvx.parent}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr, called.read_text() if called.exists() else ""


def test_valid_records_with_no_stale_unit_pass(project):
    status, said, _ = check(project)
    assert status == 0, said
    assert ALL_VALID in said
    assert NONE_STALE in said


@pytest.mark.parametrize("folder", [True, False])
def test_a_repository_with_no_record_yet_passes(project, folder):
    (project / "blueprint" / "auth" / "record.json").unlink()
    (project / "blueprint" / "auth").rmdir()
    if not folder:
        (project / "blueprint").rmdir()
    status, said, _ = check(project)
    assert status == 0, said
    assert "All 0 records are valid." in said


def test_an_invalid_record_fails_it_and_the_links_are_still_checked(project):
    (project / "blueprint" / "auth" / "notes.md").write_text("x")
    status, said, _ = check(project)
    assert status == 1
    assert "::group::Issues of auth" in said
    assert "notes.md is no part of the record" in said
    assert NONE_STALE in said


def test_the_issues_of_every_invalid_record_are_printed_a_refused_one_too(project):
    record = json.loads((project / "blueprint" / "auth" / "record.json").read_text())
    for parent in ("one", "two"):
        # Two folders share the name twin, so the CLI refuses to say which is meant.
        for name in (parent, f"{parent}/twin"):
            folder = project / "blueprint" / "auth" / name
            folder.mkdir()
            (folder / "record.json").write_text(json.dumps(record | {"name": name, "short_name": folder.name}))
    (project / "blueprint" / "auth" / "one" / "notes.md").write_text("x")
    status, said, _ = check(project)
    assert status == 1
    assert "notes.md is no part of the record" in said.partition("::group::Issues of one")[2]
    refused = said.partition("::group::Issues of twin")[2].partition("::endgroup::")[0]
    assert '"status": "failed"' in refused


def test_a_stale_unit_fails_it_with_its_reasons_and_its_lines(project):
    record = AUTH | {"schema_version": 1, "next_number": {"D": 2, "C": 1, "R": 1}}
    (project / "blueprint" / "auth" / "record.json").write_text(json.dumps(record))
    add_unit(project, "D001")
    write_links(project, "D001", json.dumps(LINKED_LINKS))
    status, said, _ = check(project)
    assert status == 1
    assert "::error::auth:D001 is stale: " in said
    assert "::error file=" in said
    assert "blueprint:sync" in said


def test_a_links_file_that_cannot_be_read_fails_it(project):
    record = AUTH | {"schema_version": 1, "next_number": {"D": 2, "C": 1, "R": 1}}
    (project / "blueprint" / "auth" / "record.json").write_text(json.dumps(record))
    add_unit(project, "D001")
    write_links(project, "D001", "{")
    status, said, _ = check(project)
    assert status == 1
    assert "::error::blueprint links check could not check every unit, or did not answer." in said


def test_no_answer_from_the_command_fails_it(project):
    status, said, _ = check(project, "echo 'no such release' >&2; exit 1\n")
    assert status == 1
    assert "or did not answer." in said
    assert "no such release" in said


def test_it_runs_the_release_the_repository_pins_from_blueprints_repository(project):
    _, _, called = check(project)
    source = "git+https://github.com/workbench-agents/blueprint@blueprint--v1.2.3#subdirectory=plugin/cli"
    assert called.splitlines() == [
        f"1.2.3 --quiet --from {source} blueprint record validate",
        f"1.2.3 --quiet --from {source} blueprint links check",
    ]


def test_with_no_pin_it_fails_and_fetches_nothing(project):
    (project / ".workbench.toml").write_text('[caliper]\nversion = "9.9.9"\n')
    status, said, called = check(project)
    assert (status, called) == (1, "")
    assert "No Blueprint release is pinned" in said


def test_it_can_read_the_repository_alone_and_fetches_the_whole_history():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "\npermissions:\n  contents: read\n" in text
    assert text.count("permissions:") == 1
    assert "fetch-depth: 0" in text


def test_the_actions_it_runs_are_those_of_blueprints_own_checks():
    used = re.compile(r"uses: (.*)")
    own = {action for name in ("records.yml", "stale-units.yml") for action in used.findall((OWN / name).read_text())}
    assert set(used.findall(TEMPLATE.read_text())) == own
