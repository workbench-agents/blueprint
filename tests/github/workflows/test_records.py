import json
import os
import re
import shutil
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


def test_the_issues_of_every_invalid_record_are_printed_each_with_its_fix(tmp_path):
    (tmp_path / ".git").mkdir()
    folder = tmp_path / "blueprint" / "auth"
    for name in ("auth", "billing"):
        record = AUTH | {"short_name": name, "types": ["system"], "schema_version": 1}
        (folder if name == "auth" else folder / name).mkdir(parents=True)
        path = (folder if name == "auth" else folder / name) / "record.json"
        path.write_text(json.dumps(record | {"next_number": {"D": 1, "C": 1, "R": 1}}))
        (path.parent / f"{name}.md").write_text("")
    result = checked(tmp_path, 0)
    assert result.returncode == 1, result.stdout + result.stderr
    for name in ("auth", "billing"):
        _, found, issues = result.stdout.partition(f"::group::Issues of {name}\n")
        assert found, result.stdout
        [issue] = json.loads(issues.partition("::endgroup::")[0])
        assert f"{name}.md is no part of the record" in issue["problem"]
        assert issue["fix"]


@pytest.mark.parametrize("answer", ["no JSON", '{"status": "failed", "message": "it stopped"}'])
def test_an_answer_that_cannot_be_used_fails_the_check_and_is_printed(tmp_path, answer):
    launcher = tmp_path / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(f"#!/bin/sh\nprintf '%s\\n' '{answer}'\n")
    launcher.chmod(0o755)
    result = subprocess.run(["bash", "-e", "-c", script()], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 1, result.stdout + result.stderr
    assert ("no JSON" if answer == "no JSON" else "it stopped") in result.stdout


def test_a_record_the_cli_refuses_is_printed_with_the_refusal_and_the_others_with_their_issues(tmp_path):
    (tmp_path / ".git").mkdir()
    top = tmp_path / "blueprint" / "auth"
    # In the order they are printed: a name that is no short name and holds a space, one two records share, and "last".
    for folder, name in ((top, "auth"), (top / "My folder", "mine"), (top / "last", "last")):
        folder.mkdir(parents=True)
        record = AUTH | {"short_name": name, "types": ["system"], "schema_version": 1}
        (folder / "record.json").write_text(json.dumps(record | {"next_number": {"D": 1, "C": 1, "R": 1}}))
    shutil.copytree(top / "last", top / "group" / "billing")
    shutil.copytree(top / "last", top / "billing")
    (top / "last" / "notes.md").write_text("")
    result = checked(tmp_path, 1)
    assert result.returncode == 1, result.stdout + result.stderr
    printed = dict(re.findall(r"(?s)::group::Issues of ([^\n]*)\n(.*?)::endgroup::", result.stdout))
    assert {"My folder", "billing", "last"} <= set(printed), result.stdout
    assert not {"My", "folder"} & set(printed)
    for name in ("My folder", "billing"):
        refusal = json.loads(printed[name])
        assert name in refusal["message"]
        assert refusal["hint"]
    assert "notes.md is no part of the record" in printed["last"]


def test_what_the_cli_said_of_a_record_is_printed_when_it_is_no_json_and_the_others_still_are(tmp_path):
    launcher = tmp_path / "plugin" / "bin" / "blueprint"
    launcher.parent.mkdir(parents=True)
    whole = json.dumps({"status": "ok", "valid": False, "invalid": {"auth": {}, "billing": {}}})
    launcher.write_text(f'#!/bin/sh\n[ -n "$3" ] && echo "no JSON for $3" || echo \'{whole}\'\n')
    launcher.chmod(0o755)
    result = subprocess.run(["bash", "-e", "-c", script()], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "no JSON for auth" in result.stdout
    assert "no JSON for billing" in result.stdout


def test_a_refusal_of_the_whole_check_is_printed_with_its_error_and_its_hint(tmp_path):
    # No git repository, so the CLI refuses before it reads a record.
    result = checked(tmp_path, 1)
    assert result.returncode == 1, result.stdout + result.stderr
    refusal = json.loads(result.stdout[result.stdout.index("{") :])
    assert (refusal["status"], refusal["error"]) == ("failed", "environment")
    assert "not inside a git repository" in refusal["message"]
    assert "inside the repository" in refusal["hint"]


def test_the_check_runs_on_every_pull_request_and_on_each_push_to_main():
    assert "\non:\n  pull_request:\n  push:\n    branches: [main]\n\n" in WORKFLOW.read_text(encoding="utf-8")
