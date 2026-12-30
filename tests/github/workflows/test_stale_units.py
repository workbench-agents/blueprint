import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import AUTH, CLI, LINKED_LINKS, add_unit, commit_all, write_links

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
