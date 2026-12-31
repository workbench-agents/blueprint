import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import (
    AUTH,
    CLI,
    LINKED_LINKS,
    add_unit,
    code_fingerprint,
    commit_all,
    write_links,
)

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


# What the uvx of a test does, by the noun it is called with: runs this checkout's CLI, or gives no answer.
REAL = f'while [ "$1" != blueprint ]; do shift; done; shift\nexec "{sys.executable}" "{CLI / "run.py"}" "$@"\n'
NONE = "echo 'no such release' >&2\nexit 1\n"
VALID = """echo '{"status": "ok", "valid": true, "checked": 1}'\n"""


def check(root: Path, records: str = REAL, links: str = REAL) -> tuple[int, str, str]:
    # The step as GitHub runs it, with a uvx that does as given for each of the two checks, and what it was called with.
    commit_all(root)
    uvx = root.parent / "bin" / "uvx"
    uvx.parent.mkdir()
    called = root.parent / "called"
    uvx.write_text(
        f'#!/bin/sh\necho "$BLUEPRINT_VERSION $*" >> "{called}"\n'
        f'case " $* " in\n*" record validate "*)\n{records};;\n*)\n{links};;\nesac\n'
    )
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


def link(project: Path, links: str) -> None:
    record = AUTH | {"schema_version": 1, "next_number": {"D": 2, "C": 1, "R": 1}}
    (project / "blueprint" / "auth" / "record.json").write_text(json.dumps(record))
    add_unit(project, "D001")
    write_links(project, "D001", links)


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


def test_an_invalid_record_whose_folder_has_a_space_is_asked_about_whole(project):
    folder = project / "blueprint" / "my rec"
    folder.mkdir()
    (folder / "record.json").write_text((project / "blueprint" / "auth" / "record.json").read_text())
    status, said, called = check(project)
    assert status == 1
    assert "::group::Issues of my rec\n" in said
    assert "blueprint record validate my rec\n" in called


def test_a_stale_unit_alone_fails_it_with_its_reasons_and_the_lines_that_changed_or_were_lost(project):
    code = "def login(user):\n    return check(user)\n"
    anchor = {"file": "a.py", "lines": 2, "fingerprint": code_fingerprint(code), "name": "login"}
    for file in ("a.py", "b.py"):
        (project / file).write_text(code)
    link(project, json.dumps(LINKED_LINKS | {"anchors": [anchor, anchor | {"file": "b.py"}], "proofs": []}))
    commit_all(project)
    (project / "a.py").write_text(code.replace("check", "find"))
    (project / "b.py").unlink()
    status, said, _ = check(project, records=VALID)
    assert ALL_VALID in said
    assert status == 1, said
    assert "::error::auth:D001 is stale: anchor_changed, anchor_lost, unit_revised\n" in said
    assert "::error file=a.py,line=1,endLine=2::auth:D001: anchor changed (login)\n" in said
    assert "::error file=b.py,line=1,endLine=2::auth:D001: anchor lost (login)\n" in said
    assert "blueprint:sync" in said


def test_every_stale_unit_is_printed(project):
    link(project, json.dumps(LINKED_LINKS))
    add_unit(project, "D002")
    write_links(project, "D002", json.dumps(LINKED_LINKS))
    _, said, _ = check(project)
    assert "::error::auth:D001 is stale: " in said
    assert "::error::auth:D002 is stale: " in said


def test_a_unit_that_a_stale_one_cites_is_printed_as_reworded_or_gone(project):
    link(project, json.dumps(LINKED_LINKS | {"references": {"auth:D002": "0" * 16, "auth:D003": "0" * 16}}))
    add_unit(project, "D002")
    _, said, _ = check(project)
    assert "\n  it cites auth:D002, which is reworded\n" in said
    assert "\n  it cites auth:D003, which is gone\n" in said


def test_a_links_file_that_cannot_be_read_fails_it_alone(project):
    link(project, "{")
    status, said, _ = check(project, records=VALID)
    assert status == 1
    assert "::error::blueprint links check could not check every unit, or did not answer." in said


def test_no_answer_to_the_first_check_fails_it_and_the_second_is_made(project):
    status, said, _ = check(project, records=NONE)
    assert status == 1
    assert "::error::blueprint record validate found records with issues, or did not answer." in said
    assert "no such release" in said
    assert NONE_STALE in said


def test_no_answer_to_the_second_check_fails_it(project):
    status, said, _ = check(project, links=NONE)
    assert status == 1
    assert ALL_VALID in said
    assert "::error::blueprint links check could not check every unit, or did not answer." in said
    assert "no such release" in said


@pytest.mark.parametrize(
    "section", ['[blueprint]\r\nversion = "1.2.3"\r\n', '  [blueprint]  # ours\nversion = "1.2.3"\n']
)
def test_the_pin_is_read_whatever_its_line_endings_and_under_an_indented_header(project, section):
    (project / ".workbench.toml").write_text(f'[caliper]\nversion = "9.9.9"\n\n{section}', newline="")
    status, _, called = check(project)
    assert status == 0
    assert called.startswith("1.2.3 ")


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
