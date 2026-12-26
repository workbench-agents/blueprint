import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.support import AUTH, CLI

WORKFLOW = Path(__file__).parents[3] / ".github" / "workflows" / "records.yml"
STEP = "      - name: Validate every record\n        run: |\n"


def script() -> str:
    _, found, rest = WORKFLOW.read_text(encoding="utf-8").partition(STEP)
    assert found, "the step that validates the records was renamed or moved"
    # The script is the rest of the file only while no other step or key follows it.
    assert all(line.startswith(" " * 10) for line in rest.splitlines() if line), "the script no longer ends the file"
    return textwrap.dedent(rest)


def checked(repo: Path, exit_status: int) -> subprocess.CompletedProcess[str]:
    # The step as GitHub runs it, with the CLI's own reply and, in place of its exit status, the one given.
    launcher = repo / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f'#!/bin/sh\n"{sys.executable}" "{CLI / "run.py"}" "$@"\nexit {exit_status}\n')
    launcher.chmod(0o755)
    return subprocess.run(
        ["bash", "-e", "-c", script()], cwd=repo, env=os.environ, capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize("exit_status", [0, 1])
@pytest.mark.parametrize("valid", [True, False])
def test_the_check_passes_when_the_reply_says_valid_whatever_the_exit_status(tmp_path, valid, exit_status):
    (tmp_path / ".git").mkdir()
    folder = tmp_path / "blueprint" / "auth"
    folder.mkdir(parents=True)
    record = AUTH | {"schema_version": 1, "next_number": {"D": 1, "C": 1, "R": 1}}
    (folder / "record.json").write_text(json.dumps(record))
    if not valid:
        (folder / "notes.md").write_text("")
    result = checked(tmp_path, exit_status)
    assert result.returncode == (0 if valid else 1), result.stdout + result.stderr
    assert ("All 1 records are valid." in result.stdout) == valid
    assert ("notes.md is no part of the record" in result.stdout) == (not valid)
