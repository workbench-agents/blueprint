import json
import os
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

WORKFLOW = Path(__file__).parents[3] / ".github" / "workflows" / "stale-units.yml"
STEP = "      - name: Refuse stale units\n        run: |\n"


def script() -> str:
    _, found, rest = WORKFLOW.read_text(encoding="utf-8").partition(STEP)
    assert found, "the step that refuses stale units was renamed or moved"
    # The script is the rest of the file only while no other step or key follows it.
    assert all(line.startswith(" " * 10) for line in rest.splitlines() if line), "the script no longer ends the file"
    return textwrap.dedent(rest)


@pytest.mark.parametrize(
    ("links", "exit_status", "said"),
    [
        (None, 0, "No unit is stale; 1 are planned."),
        (json.dumps(LINKED_LINKS), 1, "::error::auth:D001 is stale: "),
        ("{", 1, "::error::blueprint links check could not check every unit."),
    ],
)
def test_the_check_fails_on_a_stale_unit_and_on_a_file_it_cannot_read(tmp_path, links, exit_status, said):
    folder = tmp_path / "blueprint" / "auth"
    folder.mkdir(parents=True)
    record = AUTH | {"schema_version": 1, "next_number": {"D": 2, "C": 1, "R": 1}}
    (folder / "record.json").write_text(json.dumps(record))
    add_unit(tmp_path, "D001")
    (tmp_path / "a.py").write_text("edited = True\n")
    if links is not None:
        write_links(tmp_path, "D001", links)
    commit_all(tmp_path)  # a changed place is looked for in the commits
    launcher = tmp_path / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{CLI / "run.py"}" "$@"\n')
    launcher.chmod(0o755)

    # The step as GitHub runs it.
    result = subprocess.run(
        ["bash", "-e", "-c", script()], cwd=tmp_path, env=os.environ, capture_output=True, text=True, check=False
    )

    assert result.returncode == exit_status, result.stdout + result.stderr
    assert said in result.stdout


def test_every_stale_unit_is_printed_with_its_reasons_and_the_lines_that_changed_or_were_lost(tmp_path):
    folder = tmp_path / "blueprint" / "auth"
    folder.mkdir(parents=True)
    record = AUTH | {"schema_version": 1, "next_number": {"D": 3, "C": 1, "R": 1}}
    (folder / "record.json").write_text(json.dumps(record))
    code = "def login(user):\n    return check(user)\n"
    anchor = {"file": "a.py", "lines": 2, "fingerprint": code_fingerprint(code), "name": "login"}
    for file in ("a.py", "b.py"):
        (tmp_path / file).write_text(code)
    for number in ("D001", "D002"):
        add_unit(tmp_path, number)
        write_links(
            tmp_path, number, json.dumps(LINKED_LINKS | {"anchors": [anchor, anchor | {"file": "b.py"}], "proofs": []})
        )
    commit_all(tmp_path)
    (tmp_path / "a.py").write_text(code.replace("check", "find"))
    (tmp_path / "b.py").unlink()
    launcher = tmp_path / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{CLI / "run.py"}" "$@"\n')
    launcher.chmod(0o755)

    result = subprocess.run(["bash", "-e", "-c", script()], cwd=tmp_path, capture_output=True, text=True, check=False)

    assert result.returncode == 1, result.stdout + result.stderr
    for unit in ("auth:D001", "auth:D002"):
        assert f"::error::{unit} is stale: anchor_changed, anchor_lost, unit_revised\n" in result.stdout
        assert f"::error file=a.py,line=1,endLine=2::{unit}: anchor changed (login)\n" in result.stdout
        assert f"::error file=b.py,line=1,endLine=2::{unit}: anchor lost (login)\n" in result.stdout


def test_a_unit_that_a_stale_one_cites_is_printed_as_reworded_or_gone(tmp_path):
    folder = tmp_path / "blueprint" / "auth"
    folder.mkdir(parents=True)
    record = AUTH | {"schema_version": 1, "next_number": {"D": 4, "C": 1, "R": 1}}
    (folder / "record.json").write_text(json.dumps(record))
    add_unit(tmp_path, "D001")
    add_unit(tmp_path, "D002")
    cited = {"auth:D002": "0" * 16, "auth:D003": "0" * 16}
    write_links(tmp_path, "D001", json.dumps(LINKED_LINKS | {"references": cited}))
    commit_all(tmp_path)
    launcher = tmp_path / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{CLI / "run.py"}" "$@"\n')
    launcher.chmod(0o755)

    result = subprocess.run(["bash", "-e", "-c", script()], cwd=tmp_path, capture_output=True, text=True, check=False)

    assert "\n  it cites auth:D002, which is reworded\n" in result.stdout, result.stdout + result.stderr
    assert "\n  it cites auth:D003, which is gone\n" in result.stdout


def test_the_check_runs_on_every_pull_request_and_on_each_push_to_main():
    assert "\non:\n  pull_request:\n  push:\n    branches: [main]\n\n" in WORKFLOW.read_text(encoding="utf-8")
