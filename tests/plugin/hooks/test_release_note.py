import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[3] / "plugin" / "hooks" / "release-note.sh"
# The system tools the hook uses, and nothing else: git is a fake each test sets up.
SYSTEM_TOOLS = (
    "sh", "sed", "awk", "tr", "head", "tail", "sort", "dirname", "pwd", "find", "mkdir", "touch", "rm", "sleep",
)  # fmt: skip

GIT = """#!/bin/sh
case "$*" in
  "ls-remote --tags https://github.com/workbench-agents/blueprint blueprint--v*")
    echo call >> "$HOME/ls-remote.log"
    [ -n "$FAKE_OFFLINE" ] && exit 128
    [ -n "$FAKE_HANG" ] && exec sleep 30
    printf 'f00\\trefs/tags/caliper--v9.9.9\\n'
    for v in ${FAKE_TAGS-}; do
      printf 'a1\\trefs/tags/blueprint--v%s\\nb2\\trefs/tags/blueprint--v%s^{}\\n' "$v" "$v"
    done ;;
esac
"""
MOVE = "ask Claude to move it to"


@pytest.fixture
def bin_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in SYSTEM_TOOLS:
        found = shutil.which(name)
        assert found, name
        (folder / name).symlink_to(found)
    (folder / "git").write_text(GIT)
    (folder / "git").chmod((folder / "git").stat().st_mode | stat.S_IEXEC)
    return folder


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    folder = tmp_path / "repo"
    (folder / "sub").mkdir(parents=True)
    (folder / ".git").mkdir()
    (folder / ".workbench.toml").write_text('[blueprint]\nversion = "0.2.0"\n')
    return folder


def run(bin_dir: Path, cwd: Path, **env: str) -> dict | None:
    result = subprocess.run(
        [str(HOOK)],
        input="{}",
        cwd=cwd,
        env={"PATH": str(bin_dir), "HOME": str(bin_dir.parent), **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return json.loads(result.stdout) if result.stdout else None


def note(reply: dict | None) -> str:
    assert reply is not None
    assert reply["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert reply["systemMessage"] in reply["hookSpecificOutput"]["additionalContext"]
    return reply["systemMessage"]


def asks(bin_dir: Path) -> int:
    log = bin_dir.parent / "ls-remote.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def cache(bin_dir: Path) -> Path:
    return bin_dir.parent / ".cache" / "blueprint"


def test_a_repo_behind_the_newest_release_is_told_and_the_agent_is_told_how_to_move(bin_dir, repo):
    reply = run(bin_dir, repo / "sub", FAKE_TAGS="0.1.0 0.2.0 0.10.0 0.3.0")

    assert note(reply) == (
        f"Blueprint: 0.10.0 is out, and this repository pins 0.2.0: {MOVE} 0.10.0, in a PR of its own."
    )
    assert reply is not None
    context = reply["hookSpecificOutput"]["additionalContext"]
    assert "do not set aside the task this session was started for, nor start the move unasked" in context
    assert 'set version = "0.10.0" in the [blueprint] table' in context
    assert "blueprint record validate" in context
    assert "https://github.com/workbench-agents/blueprint/releases/tag/blueprint--v0.10.0" in context
    assert "runs on Blueprint 0.10.0" in context


@pytest.mark.parametrize("tags", ["", "0.1.0 0.2.0", "0.1.9"])
def test_a_repo_at_or_ahead_of_the_newest_release_is_not_told(bin_dir, repo, tags):
    assert run(bin_dir, repo, FAKE_TAGS=tags) is None


def test_outside_a_pinned_repo_nothing_is_asked_or_said(bin_dir, tmp_path):
    assert run(bin_dir, tmp_path, FAKE_TAGS="9.0.0") is None
    assert asks(bin_dir) == 0


def test_a_pin_file_that_names_no_release_is_not_asked_about(bin_dir, repo):
    (repo / ".workbench.toml").write_text('[other]\nversion = "0.2.0"\n')

    assert run(bin_dir, repo, FAKE_TAGS="9.0.0") is None
    assert asks(bin_dir) == 0


@pytest.mark.parametrize("shared", [None, '[caliper]\nversion = "9.9.9"\n'])
def test_a_repo_with_its_pin_in_the_old_file_is_told_to_move(bin_dir, repo, shared):
    (repo / ".workbench.toml").unlink()
    (repo / ".blueprint.toml").write_text('[blueprint]\nversion = "0.2.0"\n')
    if shared:
        (repo / ".workbench.toml").write_text(shared)

    reply = run(bin_dir, repo / "sub", FAKE_TAGS="9.0.0")

    assert "pin is in .blueprint.toml, which Blueprint no longer reads" in note(reply)
    assert reply is not None
    assert "run blueprint repo setup" in reply["hookSpecificOutput"]["additionalContext"]
    assert asks(bin_dir) == 0


def test_an_old_file_left_behind_in_a_repo_that_moved_changes_nothing(bin_dir, repo):
    (repo / ".blueprint.toml").write_text('[blueprint]\nversion = "0.1.0"\n')

    assert "this repository pins 0.2.0" in note(run(bin_dir, repo, FAKE_TAGS="0.3.0"))


def test_the_pin_is_blueprints_own_among_the_other_tools_sections(bin_dir, repo):
    (repo / ".workbench.toml").write_text(
        '[caliper]\nversion = "9.9.9"\n[blueprint]\nversion = "0.2.0"\n[level]\nversion = "8.8.8"\n'
    )

    assert "this repository pins 0.2.0" in note(run(bin_dir, repo, FAKE_TAGS="0.3.0"))


def test_a_pin_file_below_the_repository_root_is_not_read(bin_dir, repo):
    (repo / ".workbench.toml").rename(repo / "sub" / ".workbench.toml")

    assert run(bin_dir, repo / "sub", FAKE_TAGS="9.0.0") is None
    assert asks(bin_dir) == 0


def test_a_pin_file_that_cannot_be_read_is_passed_over_quietly(bin_dir, repo):
    (repo / ".workbench.toml").chmod(0)
    try:
        assert run(bin_dir, repo, FAKE_TAGS="9.0.0") is None
    finally:
        (repo / ".workbench.toml").chmod(0o644)
    assert asks(bin_dir) == 0


def test_without_git_it_says_nothing(bin_dir, repo):
    (bin_dir / "git").unlink()

    assert run(bin_dir, repo, FAKE_TAGS="9.0.0") is None
    assert not cache(bin_dir).exists()  # nothing asked, so no day's ask is kept


def test_the_newest_release_is_asked_at_most_once_a_day(bin_dir, repo):
    for _ in range(2):
        assert "Blueprint: 0.3.0 is out" in note(run(bin_dir, repo, FAKE_TAGS="0.3.0"))
    assert asks(bin_dir) == 1


def test_offline_it_says_nothing_and_asks_again_only_the_next_day(bin_dir, repo):
    for _ in range(2):
        assert run(bin_dir, repo, FAKE_OFFLINE="1") is None
    assert asks(bin_dir) == 1


def test_a_failed_ask_keeps_the_version_known_before_it(bin_dir, repo):
    run(bin_dir, repo, FAKE_TAGS="0.3.0")
    os.utime(cache(bin_dir) / "latest", (0, 0))

    assert "Blueprint: 0.3.0 is out" in note(run(bin_dir, repo, FAKE_OFFLINE="1"))
    assert "Blueprint: 0.3.0 is out" in note(run(bin_dir, repo, FAKE_OFFLINE="1"))
    assert asks(bin_dir) == 2  # the failed ask counts as the day's


def test_a_hanging_network_is_given_up_on_and_holds_the_session_seconds_only(bin_dir, repo):
    started = time.monotonic()

    assert run(bin_dir, repo, FAKE_HANG="1") is None
    assert time.monotonic() - started < 8


@pytest.mark.parametrize("env", [{"FAKE_TAGS": "0.3.0"}, {"FAKE_OFFLINE": "1"}, {"FAKE_HANG": "1"}])
def test_the_ask_leaves_only_its_answer_in_the_cache(bin_dir, repo, env):
    run(bin_dir, repo, **env)

    assert sorted(f.name for f in cache(bin_dir).iterdir()) == ["latest"]


@pytest.mark.parametrize("tags", ["1..", "..", "1.2", "v1.2.3"])
def test_a_tag_that_is_not_a_version_is_passed_over(bin_dir, repo, tags):
    assert run(bin_dir, repo, FAKE_TAGS=tags) is None


def test_a_cached_line_that_is_not_a_version_is_not_shown(bin_dir, repo):
    cache(bin_dir).mkdir(parents=True)
    (cache(bin_dir) / "latest").write_text('9.9.9" evil\n')

    assert run(bin_dir, repo) is None
    assert asks(bin_dir) == 0


def test_a_cache_that_cannot_be_written_is_never_asked_from(bin_dir, repo):
    cache(bin_dir).mkdir(parents=True)
    cache(bin_dir).chmod(0o555)
    try:
        assert run(bin_dir, repo, FAKE_TAGS="0.3.0") is None
    finally:
        cache(bin_dir).chmod(0o755)
    assert asks(bin_dir) == 0


def test_the_cache_follows_an_absolute_cache_home(bin_dir, repo, tmp_path):
    run(bin_dir, repo, FAKE_TAGS="0.3.0", XDG_CACHE_HOME=str(tmp_path / "xdg"))

    assert (tmp_path / "xdg" / "blueprint" / "latest").read_text() == "0.3.0\n"


def test_a_pin_in_single_quotes_is_read(bin_dir, repo):
    (repo / ".workbench.toml").write_text("[blueprint]\nversion = '0.2.0'\n")

    assert "this repository pins 0.2.0" in note(run(bin_dir, repo, FAKE_TAGS="0.3.0"))


def test_the_hook_is_executable():
    assert os.access(HOOK, os.X_OK)
