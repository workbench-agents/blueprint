import json
import os
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import commit, git

TEMPLATE = Path(__file__).parents[5] / "plugin" / "cli" / "blueprint" / "badge" / "workflow.yml"
BADGES = {"units": "<svg>units</svg>\n", "spec": "<svg>spec</svg>\n"}


def script(after: str) -> str:
    # The script of the step whose name or id is given, as bash gets it.
    _, found, rest = TEMPLATE.read_text(encoding="utf-8").partition(after)
    assert found, f"no step {after!r}"
    lines = rest.partition("run: |\n")[2].splitlines()
    end = next((at for at, line in enumerate(lines) if line and not line.startswith(" " * 10)), len(lines))
    return textwrap.dedent("\n".join(lines[:end]))


def run(script: str, at: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-e", "-c", script], cwd=at, env=os.environ | env, capture_output=True, text=True, check=False
    )


@pytest.fixture
def drawn(tmp_path):
    # The step that draws, with a uvx that answers as given and keeps what it was called with.
    def draw(reply: dict, status: int, pin: str = '[blueprint]\nversion = "1.2.3"\n') -> tuple[int, str, str]:
        (tmp_path / ".workbench.toml").write_text(f'[caliper]\nversion = "9.9.9"\n\n{pin}', newline="")
        uvx = tmp_path / "bin" / "uvx"
        uvx.parent.mkdir()
        uvx.write_text(
            f"#!/bin/sh\necho \"$BLUEPRINT_VERSION $*\" > called\ncat <<'E'\n{json.dumps(reply)}\nE\nexit {status}\n"
        )
        uvx.chmod(0o755)
        called = tmp_path / "called"
        output = tmp_path / "output"
        output.touch()
        path = f"{uvx.parent}:{os.environ['PATH']}"
        done = run(script("- id: badges"), tmp_path, PATH=path, GITHUB_OUTPUT=str(output))
        return done.returncode, output.read_text(), called.read_text() if called.exists() else ""

    return draw


def test_the_badges_are_drawn_by_the_release_the_repository_pins(drawn):
    status, output, called = drawn({"units": {"svg": BADGES["units"]}, "spec": None}, 0)
    assert status == 0
    assert json.loads(output.removeprefix("badges=")) == {"units": BADGES["units"], "spec": None}
    assert called.startswith("1.2.3 ")
    assert "blueprint@blueprint--v1.2.3#subdirectory=plugin/cli blueprint badge show" in called


def test_the_picture_alone_of_each_badge_is_handed_over(drawn):
    _, output, _ = drawn(
        {"units": {"svg": BADGES["units"], "stale": 0}, "spec": {"svg": BADGES["spec"], "share": 56}}, 0
    )
    assert json.loads(output.removeprefix("badges=")) == BADGES


def test_a_pin_is_read_whatever_its_line_endings(drawn):
    _, _, called = drawn({"units": {"svg": BADGES["units"]}}, 0, '[blueprint]\r\nversion = "1.2.3"\r\n')
    assert called.startswith("1.2.3 ")


def test_a_pin_is_read_under_an_indented_header_with_a_comment(drawn):
    _, _, called = drawn({"units": {"svg": BADGES["units"]}}, 0, '  [blueprint]  # ours\nversion = "1.2.3"\n')
    assert called.startswith("1.2.3 ")


def test_the_release_is_fetched_from_blueprints_repository(drawn):
    _, _, called = drawn({"units": {"svg": BADGES["units"]}}, 0)
    source = "git+https://github.com/workbench-agents/blueprint@blueprint--v1.2.3#subdirectory=plugin/cli"
    assert f"--from {source} blueprint badge show\n" in called


def test_with_no_pin_nothing_is_fetched_or_handed_over(drawn):
    assert drawn({}, 0, "") == (1, "", "")


def test_a_count_that_is_refused_hands_over_no_badge(drawn):
    status, output, _ = drawn({"status": "failed"}, 1)
    assert (status, output) == (1, "")


@pytest.fixture
def write(tmp_path):
    # The step that writes, against a repository on this machine in place of GitHub's.
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    work = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "trunk", str(work))
    tip = commit(work, "first")
    git(work, "push", "-q", str(origin), "trunk")
    git(work, "checkout", "-q", "--orphan", "badges")
    (work / "coverage.json").write_text("{}")
    commit(work, "another badge")
    git(work, "push", "-q", str(origin), "badges")
    (tmp_path / "gitconfig").write_text(
        f'[url "{origin}"]\n\tinsteadOf = https://x-access-token:t@github.com/acme/billing.git\n'
    )

    def write(badges: str, sha: str = tip) -> tuple[int, dict[str, str]]:
        runner = tmp_path / f"runner{len(list(tmp_path.iterdir()))}"
        runner.mkdir()
        done = run(
            script("- name: Write units.svg"),
            runner,
            BADGES=badges,
            GH_TOKEN="t",
            GITHUB_REPOSITORY="acme/billing",
            GITHUB_SHA=sha,
            GITHUB_REF="refs/heads/trunk",
            GITHUB_REF_NAME="trunk",
            GIT_CONFIG_GLOBAL=str(tmp_path / "gitconfig"),
        )
        names = git(origin, "ls-tree", "--name-only", "badges").splitlines()
        return done.returncode, {name: git(origin, "show", f"badges:{name}") for name in names}

    return write


def test_the_badges_are_written_to_their_branch_and_the_rest_of_it_is_kept(write):
    held = {"coverage.json": "{}", "units.svg": "<svg>units</svg>", "spec.svg": "<svg>spec</svg>"}
    assert write(json.dumps(BADGES)) == (0, held)
    assert write(json.dumps(BADGES)) == (0, held)
    assert write(json.dumps(BADGES | {"units": "<svg>more</svg>"})) == (0, held | {"units.svg": "<svg>more</svg>"})


def test_the_first_run_starts_the_branch(write, tmp_path):
    git(tmp_path / "origin.git", "branch", "-D", "badges")
    assert write(json.dumps(BADGES)) == (0, {"units.svg": "<svg>units</svg>", "spec.svg": "<svg>spec</svg>"})


def test_a_repository_that_no_longer_names_its_code_loses_the_spec_badge_alone(write):
    write(json.dumps(BADGES))
    assert write(json.dumps(BADGES | {"spec": None})) == (0, {"coverage.json": "{}", "units.svg": "<svg>units</svg>"})


@pytest.mark.parametrize("badges", ["", "junk", '{"units": null, "spec": null}'])
def test_with_no_units_badge_the_ones_there_stay(write, badges):
    _, held = write(json.dumps(BADGES))
    assert write(badges) == (1, held)


def test_a_commit_that_is_no_longer_the_tip_writes_nothing(write):
    assert write(json.dumps(BADGES), sha="0" * 40) == (0, {"coverage.json": "{}"})


def test_only_the_job_that_runs_no_code_of_the_repository_can_write():
    draw, _, write = TEMPLATE.read_text(encoding="utf-8").partition("\n  write:\n")
    assert "\npermissions:\n  contents: read\n" in draw
    assert "contents: write" not in draw
    assert "contents: write" in write
    assert "uses:" not in write


def test_a_failure_of_either_job_fails_no_run():
    draw, _, write = TEMPLATE.read_text(encoding="utf-8").partition("\n  write:\n")
    assert "\n    continue-on-error: true" in draw
    assert "\n    continue-on-error: true" in write
