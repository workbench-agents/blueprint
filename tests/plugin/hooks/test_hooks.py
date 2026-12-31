import json
import os
import re
import subprocess
from pathlib import Path

import pytest

PLUGIN = Path(__file__).parents[3] / "plugin"
HOOKS = PLUGIN / "hooks" / "hooks.json"


def groups(event: str) -> list[dict]:
    return json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"][event]


def group_running(event: str, script: str) -> dict:
    [group] = [group for group in groups(event) if group["hooks"][0]["command"].endswith(f"/hooks/{script}")]
    return group


def run_registered(group: dict, tmp_path: Path, stdin: str) -> subprocess.CompletedProcess[str]:
    [hook] = group["hooks"]
    assert hook["type"] == "command"
    # Exec form: Claude Code puts the plugin's folder in place of the variable and runs the command with no shell,
    # so a path with a space stays one argument. The only arguments a hook takes are event names.
    assert set(hook["args"]) <= {"SessionStart", "SubagentStart", "PreToolUse", "PostToolUse", "PostToolUseFailure"}
    root = tmp_path / "plugin root"
    root.symlink_to(PLUGIN)
    command = hook["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(root))
    # Away from this repository, which pins a release, and from the user's cache: no hook reaches the network.
    home = tmp_path / "home"
    home.mkdir()
    return subprocess.run(
        [command, *hook["args"]], check=False, input=stdin, capture_output=True, text=True, timeout=10,
        cwd=tmp_path, env={"PATH": os.environ["PATH"], "HOME": str(home)},
    )  # fmt: skip


def test_the_plugin_registers_its_hooks():
    assert set(json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]) == {
        "SessionStart",
        "SubagentStart",
        "PreToolUse",
        "PostToolUse",
        "PostToolUseFailure",
    }
    assert [group["hooks"][0]["command"] for group in groups("SessionStart")] == [
        "${CLAUDE_PLUGIN_ROOT}/hooks/session-start.sh",
        "${CLAUDE_PLUGIN_ROOT}/hooks/records-note.sh",
        "${CLAUDE_PLUGIN_ROOT}/hooks/requirements.sh",
        "${CLAUDE_PLUGIN_ROOT}/hooks/linked-units.sh",
        "${CLAUDE_PLUGIN_ROOT}/hooks/release-note.sh",
    ]


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_the_warning_runs_when_a_session_starts(source):
    assert re.fullmatch(group_running("SessionStart", "session-start.sh")["matcher"], source)


def test_the_warning_does_not_run_again_after_a_compaction():
    assert not re.fullmatch(group_running("SessionStart", "session-start.sh")["matcher"], "compact")


def test_the_registered_command_runs_the_hook_from_the_plugin_root(tmp_path):
    result = run_registered(group_running("SessionStart", "session-start.sh"), tmp_path, "{}")
    assert result.returncode == 0, result.stderr
    assert "not ready for real work" in json.loads(result.stdout)["systemMessage"]


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact", "fork"])
def test_the_records_note_runs_when_a_session_starts_and_after_a_compaction(source):
    assert re.fullmatch(group_running("SessionStart", "records-note.sh")["matcher"], source)


@pytest.mark.parametrize("script", ["records-note.sh", "requirements.sh", "release-note.sh"])
def test_each_other_registered_hook_runs_from_the_plugin_root(tmp_path, script):
    result = run_registered(group_running("SessionStart", script), tmp_path, "{}")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_the_requirements_check_runs_when_a_session_starts_but_not_after_a_compaction(source):
    matcher = group_running("SessionStart", "requirements.sh")["matcher"]
    assert re.fullmatch(matcher, source)
    assert not re.fullmatch(matcher, "compact")


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_the_release_note_runs_when_a_session_starts_but_not_after_a_compaction(source):
    matcher = group_running("SessionStart", "release-note.sh")["matcher"]
    assert re.fullmatch(matcher, source)
    assert not re.fullmatch(matcher, "compact")


def test_each_subagent_is_told_that_records_change_only_through_the_cli(tmp_path):
    [group] = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SubagentStart"]
    assert group["hooks"][0]["command"] == "${CLAUDE_PLUGIN_ROOT}/hooks/records-note.sh"
    assert group["hooks"][0]["args"] == ["SubagentStart"]
    assert group_running("SessionStart", "records-note.sh")["hooks"][0]["args"] == ["SessionStart"]
    repo = tmp_path / "repo"
    (repo / "blueprint" / "top").mkdir(parents=True)
    (repo / ".git").mkdir()
    (repo / "blueprint" / "top" / "record.json").write_text("{}", encoding="utf-8")
    result = run_registered(group, repo, "{}")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["hookSpecificOutput"]["hookEventName"] == "SubagentStart"


@pytest.mark.parametrize("event", ["PostToolUse", "PostToolUseFailure"])
def test_the_stale_warning_is_registered_for_git_commands_that_worked_and_that_failed(tmp_path, event):
    group = group_running(event, "stale-warning.sh")
    assert group["hooks"][0]["args"] == [event]
    assert group["matcher"] == "Bash"
    assert group["hooks"][0]["if"] == "Bash(git *)"
    result = run_registered(group, tmp_path, '{"tool_input": {"command": "git push"}}')
    assert (result.returncode, result.stdout) == (0, "")


@pytest.mark.parametrize(
    ("event", "matched", "passed_over"),
    [
        ("PreToolUse", ["Read", "Edit", "Write"], ["Bash", "Grep"]),
        # A resumed or forked session still holds what it was shown.
        ("SessionStart", ["startup", "clear", "compact"], ["resume", "fork"]),
    ],
)
def test_the_linked_units_are_registered_for_a_file_touched_and_a_context_emptied(
    tmp_path, event, matched, passed_over
):
    group = group_running(event, "linked-units.sh")
    assert group["hooks"][0]["args"] == [event]
    assert all(re.fullmatch(group["matcher"], name) for name in matched)
    assert not any(re.fullmatch(group["matcher"], name) for name in passed_over)
    result = run_registered(group, tmp_path, '{"session_id": "s", "tool_input": {"file_path": "/nowhere/x.py"}}')
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
