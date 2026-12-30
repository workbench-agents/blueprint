import json
import subprocess
from pathlib import Path

import pytest

from tests.plugin.skills.support import commands_named

PLUGIN = Path(__file__).parents[3] / "plugin"
HOOK = PLUGIN / "hooks" / "records-note.sh"
# The hook needs nothing beyond the system's own tools: no uv, no Python.
SYSTEM_PATH = "/usr/bin:/bin"
STARTUP = json.dumps({"session_id": "s", "hook_event_name": "SessionStart", "source": "startup"})


def note(folder: Path, *args: str) -> str:
    result = subprocess.run(
        [HOOK, *args],
        check=False,
        cwd=folder,
        env={"PATH": SYSTEM_PATH},
        input=STARTUP,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return result.stdout


def repo_with_records(tmp_path: Path) -> Path:
    repo = tmp_path / "a repo"
    record = repo / "blueprint" / "top" / "part"
    record.mkdir(parents=True)
    (repo / ".git").mkdir()
    (record / "record.json").write_text("{}", encoding="utf-8")
    return repo


def test_claude_is_told_that_records_change_only_through_the_cli(tmp_path):
    output = json.loads(note(repo_with_records(tmp_path)))["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    assert "change only through the blueprint command" in output["additionalContext"]
    assert "blueprint:records" in output["additionalContext"]
    # The commands are the pinned release's, which the note is not.
    assert commands_named(output["additionalContext"].replace("blueprint command", "")) == set()


@pytest.mark.parametrize("event", ["SessionStart", "SubagentStart"])
def test_claude_is_told_to_link_what_it_builds(tmp_path, event):
    output = json.loads(note(repo_with_records(tmp_path), event))["hookSpecificOutput"]
    assert "link the unit to its code and tests in the same pull request" in output["additionalContext"]
    assert "start the skill blueprint:sync with the name of the unit" in output["additionalContext"]


def test_the_note_is_given_in_a_folder_below_the_root(tmp_path):
    below = repo_with_records(tmp_path) / "src" / "deep"
    below.mkdir(parents=True)
    assert note(below)


def test_a_worktree_whose_git_is_a_file_counts_as_a_repository(tmp_path):
    repo = repo_with_records(tmp_path)
    (repo / ".git").rmdir()
    (repo / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    assert note(repo)


def test_a_repository_without_records_gets_no_note(tmp_path):
    repo = tmp_path / "repo"
    (repo / "blueprint" / "notes").mkdir(parents=True)
    (repo / ".git").mkdir()
    assert not note(repo)


def test_only_a_record_json_beneath_the_blueprint_folder_brings_the_note(tmp_path):
    repo = tmp_path / "repo"
    for path in (".git/HEAD", "blueprint/notes/plan.json", "music/record.json"):
        (repo / path).parent.mkdir(parents=True)
        (repo / path).write_text("{}", encoding="utf-8")
    assert not note(repo)


def test_a_folder_outside_any_repository_gets_no_note(tmp_path):
    (tmp_path / "blueprint" / "top").mkdir(parents=True)
    (tmp_path / "blueprint" / "top" / "record.json").write_text("{}", encoding="utf-8")
    assert not note(tmp_path)


def test_records_of_an_enclosing_repository_do_not_count_for_a_nested_one(tmp_path):
    nested = repo_with_records(tmp_path) / "vendor" / "lib"
    (nested / ".git").mkdir(parents=True)
    assert not note(nested)


def test_a_subagent_gets_the_note_under_its_own_event(tmp_path):
    output = json.loads(note(repo_with_records(tmp_path), "SubagentStart"))["hookSpecificOutput"]
    assert output["hookEventName"] == "SubagentStart"
    assert "change only through the blueprint command" in output["additionalContext"]
