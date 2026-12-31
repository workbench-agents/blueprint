import json
import shutil
import subprocess
from pathlib import Path

import pytest

PLUGIN = Path(__file__).parents[3] / "plugin"
HOOK = Path("hooks") / "session-start.sh"
# The hook needs nothing beyond the system's own tools: no uv, no Python.
SYSTEM_PATH = "/usr/bin:/bin"
# What Claude Code sends a SessionStart hook on standard input.
STARTUP = json.dumps({"session_id": "s", "cwd": "/", "hook_event_name": "SessionStart", "source": "startup"})

WARNING = (
    "It is a work in progress, not ready for real work. You can try recording decisions and linking them to code; "
    "a new version may break the records an earlier one wrote."
)


def manifest_version(plugin: Path) -> str:
    return json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


def session_start(plugin: Path = PLUGIN) -> dict:
    result = subprocess.run(
        [plugin / HOOK],
        check=False,
        env={"PATH": SYSTEM_PATH},
        input=STARTUP,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def plugin_copy(tmp_path) -> Path:
    copy = tmp_path / "plugin"
    shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def test_the_user_is_warned_that_the_installed_release_is_a_work_in_progress_and_told_what_can_be_tried():
    output = session_start()
    version = manifest_version(PLUGIN)
    assert output["systemMessage"] == f"This is Blueprint release {version}. {WARNING}"


def test_claude_is_told_the_same_in_its_context():
    output = session_start()["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    assert f"Blueprint release {manifest_version(PLUGIN)}." in output["additionalContext"]
    assert "a work in progress, not ready for real work" in output["additionalContext"]
    assert "Recording decisions and linking them to code can be tried" in output["additionalContext"]
    assert "a new version may break the records" in output["additionalContext"]


def test_claude_is_told_that_no_skill_guides_a_design_yet():
    context = session_start()["hookSpecificOutput"]["additionalContext"]
    assert "no skill guides a design session yet" in context


def test_the_version_is_read_from_the_manifest_when_the_hook_runs(plugin_copy):
    manifest = plugin_copy / ".claude-plugin" / "plugin.json"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(manifest_version(PLUGIN), "7.8.9-rc.1"))
    assert "release 7.8.9-rc.1." in session_start(plugin_copy)["systemMessage"]


@pytest.mark.parametrize(
    "manifest",
    [
        None,
        '{\n  "name": "blueprint"\n}\n',
        '{\n  "version": 1\n}\n',
        '{\n  "version": "1.0\\"; rm -rf /"\n}\n',
    ],
    ids=["missing", "no version", "not a string", "not a plain version"],
)
def test_without_a_plain_version_the_warning_still_shows(plugin_copy, manifest):
    path = plugin_copy / ".claude-plugin" / "plugin.json"
    if manifest is None:
        path.unlink()
    else:
        path.write_text(manifest, encoding="utf-8")
    assert session_start(plugin_copy)["systemMessage"] == f"This is a Blueprint release of unknown version. {WARNING}"


def test_the_hook_runs_from_a_folder_whose_path_has_spaces(tmp_path):
    copy = tmp_path / "with space" / "plugin"
    shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
    assert manifest_version(PLUGIN) in session_start(copy)["systemMessage"]
