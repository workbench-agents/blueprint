import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from blueprint.shared.reply import RefusalError
from blueprint.repo import pin as pin_file

BIN = Path(__file__).parents[3] / "plugin" / "bin"


SYSTEM_PATH = "/usr/bin:/bin"


def blueprint(
    *args: str, path: str, cwd: Path | None = None, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["blueprint", *args],
        check=False,
        env={**os.environ, "PATH": f"{BIN}:{path}"},
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
    )


def test_the_command_runs_by_name_from_any_folder(tmp_path):
    result = blueprint("status", "show", path=os.environ["PATH"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "ok"


def test_standard_input_reaches_the_command(tmp_path):
    (tmp_path / ".git").mkdir()
    new = json.dumps({"name": "Sign-in", "short_name": "auth", "types": ["code"]})
    result = blueprint("tree", "init", path=os.environ["PATH"], cwd=tmp_path, stdin=new)
    assert result.returncode == 0, result.stdout
    assert json.loads((tmp_path / "blueprint" / "auth" / "record.json").read_text())["name"] == "Sign-in"


def test_a_refusal_exits_with_1(tmp_path):
    result = blueprint("nope", path=os.environ["PATH"], cwd=tmp_path)
    assert result.returncode == 1
    assert json.loads(result.stdout)["error"] == "unknown_command"


def test_an_argument_with_spaces_and_a_backslash_reaches_the_command_and_comes_back_as_it_is(tmp_path):
    result = blueprint("two  words", r"a\nb", path=os.environ["PATH"], cwd=tmp_path)
    assert json.loads(result.stdout)["message"] == f"There is no command named {r'two  words a\nb'!r}."


def test_without_uv_the_reply_is_an_environment_error():
    assert shutil.which("uv", path=SYSTEM_PATH) is None
    result = blueprint("status", "show", path=SYSTEM_PATH)
    reply = json.loads(result.stdout)
    assert result.returncode == 1
    assert set(reply) == {"status", "error", "message", "hint", "next"}
    assert reply["status"] == "failed"
    assert reply["error"] == "environment"
    assert "install uv" in reply["hint"]


@pytest.mark.parametrize("status", [1, 2, 143])
def test_when_the_cli_gives_no_reply_the_launcher_answers(tmp_path, status):
    fake_uv = tmp_path / "uv"
    fake_uv.write_text(f"#!/bin/sh\necho 'error: no network' >&2\nexit {status}\n")
    fake_uv.chmod(0o755)
    result = blueprint("status", "show", path=f"{tmp_path}:{SYSTEM_PATH}")
    reply = json.loads(result.stdout)
    assert result.returncode == 1
    assert reply["error"] == "environment"
    assert str(status) in reply["message"]
    assert "no network" in result.stderr


def test_the_launchers_own_reply_starts_with_status_and_names_no_next_command():
    reply = json.loads(blueprint("status", "show", path=SYSTEM_PATH).stdout)
    assert next(iter(reply)) == "status"
    assert reply["next"] == []


def test_the_command_runs_through_a_symlink(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "blueprint").symlink_to(BIN / "blueprint")
    result = subprocess.run(
        ["blueprint", "status", "show"],
        check=False,
        env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "ok"


def test_the_command_runs_through_a_relative_link_to_a_link(tmp_path):
    for folder in ("bin", "opt"):
        (tmp_path / folder).mkdir()
    (tmp_path / "opt" / "blueprint").symlink_to(BIN / "blueprint")
    (tmp_path / "bin" / "blueprint").symlink_to("../opt/blueprint")
    result = subprocess.run(
        [tmp_path / "bin" / "blueprint", "status", "show"],
        check=False,
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "ok"


def copied_plugin(tmp_path: Path) -> Path:
    plugin = tmp_path / "plugin"
    shutil.copytree(BIN.parent, plugin, ignore=shutil.ignore_patterns("__pycache__", ".venv"))
    return plugin


def uv_cache() -> str:
    return subprocess.run(["uv", "cache", "dir"], check=True, capture_output=True, text=True).stdout.strip()


def launch(plugin: Path, tmp_path: Path, **env: str) -> subprocess.CompletedProcess[str]:
    """Runs the copied plugin's launcher from tmp_path. uv keeps its own cache, so packages are not fetched again."""
    return subprocess.run(
        [plugin / "bin" / "blueprint", "status", "show"],
        check=False,
        env={**os.environ, "UV_CACHE_DIR": uv_cache(), "XDG_CACHE_HOME": str(tmp_path / "cache"), **env},
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )


def test_a_lock_out_of_step_with_the_project_is_refused_not_rewritten(tmp_path):
    plugin = copied_plugin(tmp_path)
    project = plugin / "cli" / "pyproject.toml"
    project.write_text(project.read_text().replace("pydantic>=2.12", "pydantic>=2.13"))
    lock = plugin / "cli" / "uv.lock"
    before = lock.read_text()

    result = launch(plugin, tmp_path)

    assert json.loads(result.stdout)["error"] == "environment"
    assert lock.read_text() == before


def test_the_environment_is_kept_in_the_cache_of_a_read_only_plugin(tmp_path):
    plugin = copied_plugin(tmp_path)
    files = sorted(plugin.rglob("*"))
    for path in [plugin, *files]:
        path.chmod(path.stat().st_mode & ~0o222)
    try:
        result = launch(plugin, tmp_path)
    finally:
        for path in [plugin, *plugin.rglob("*")]:
            path.chmod(path.stat().st_mode | 0o200)

    assert json.loads(result.stdout)["status"] == "ok", result.stderr
    assert [p.name for p in (tmp_path / "cache" / "blueprint" / "env").iterdir()] != []


def test_nothing_is_written_into_a_writable_plugin(tmp_path):
    plugin = copied_plugin(tmp_path)
    files = sorted(plugin.rglob("*"))

    result = launch(plugin, tmp_path)

    assert json.loads(result.stdout)["status"] == "ok", result.stderr
    assert sorted(plugin.rglob("*")) == files


def test_a_run_writes_only_the_environment_and_the_compiled_files_and_only_in_the_cache(tmp_path):
    plugin = copied_plugin(tmp_path)

    result = launch(plugin, tmp_path)

    assert json.loads(result.stdout)["status"] == "ok", result.stderr
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache", "plugin"]
    assert sorted(p.name for p in (tmp_path / "cache" / "blueprint").iterdir()) == ["env", "pycache"]


def test_a_relative_cache_home_is_ignored(tmp_path):
    plugin = copied_plugin(tmp_path)
    files = sorted(plugin.rglob("*"))
    home = tmp_path / "home"

    result = launch(plugin, tmp_path, XDG_CACHE_HOME="relative", HOME=str(home))

    assert json.loads(result.stdout)["status"] == "ok", result.stderr
    assert sorted(plugin.rglob("*")) == files
    assert (home / ".cache" / "blueprint" / "env").is_dir()


def test_a_first_run_fetches_what_the_cli_needs(tmp_path):
    result = launch(copied_plugin(tmp_path), tmp_path, UV_CACHE_DIR=str(tmp_path / "uv"))

    assert json.loads(result.stdout)["status"] == "ok", result.stderr


def test_each_lock_has_an_environment_of_its_own(tmp_path):
    plugin = copied_plugin(tmp_path)
    lock = plugin / "cli" / "uv.lock"
    text = lock.read_text()
    # Two locks of one length, as those of two releases may be.
    for release in ("1.2.3", "1.2.4"):
        lock.write_text(f"{text}# {release}\n")
        result = launch(plugin, tmp_path)
        assert json.loads(result.stdout)["status"] == "ok", result.stderr

    assert len(list((tmp_path / "cache" / "blueprint" / "env").iterdir())) == 2


@pytest.mark.parametrize(
    "setting",
    [{"UV_DEFAULT_INDEX": "https://index.invalid/simple"}, {"UV_NO_SYNC": "1"}, {"UV_NO_PROJECT": "1"}],
)
def test_the_users_uv_settings_do_not_stop_the_cli(tmp_path, setting):
    plugin = copied_plugin(tmp_path)

    result = launch(plugin, tmp_path, **setting)

    assert json.loads(result.stdout)["status"] == "ok", result.stderr


def test_an_unreadable_lock_is_an_environment_error(tmp_path):
    plugin = copied_plugin(tmp_path)
    (plugin / "cli" / "uv.lock").unlink()

    result = launch(plugin, tmp_path)

    assert json.loads(result.stdout)["error"] == "environment"
    assert not (tmp_path / "cache" / "blueprint" / "env").exists()


OWN = json.loads((BIN.parent / ".claude-plugin" / "plugin.json").read_text())["version"]
SOURCE_URL = "https://github.com/workbench-agents/blueprint"


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()  # fmt: skip


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """A stand-in for Blueprint's repository, with release 9.9.9 tagged as Blueprint tags its releases."""
    folder = tmp_path / "source"
    folder.mkdir()
    plugin = copied_plugin(folder)
    manifest = plugin / ".claude-plugin" / "plugin.json"
    manifest.write_text(manifest.read_text().replace(f'"version": "{OWN}"', '"version": "9.9.9"'))
    git("init", "-q", cwd=folder)
    git("add", ".", cwd=folder)
    git("commit", "-qm", "release", cwd=folder)
    git("tag", "blueprint--v9.9.9", cwd=folder)
    return folder


def pinned(
    tmp_path: Path, source: Path, text: str | None, *args: str, stdin: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    """Runs this plugin's launcher in a repository whose .workbench.toml holds text, with GitHub sent to source."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True, exist_ok=True)
    (repo / "sub").mkdir(exist_ok=True)
    if text is not None:
        (repo / ".workbench.toml").write_text(text)
    return subprocess.run(
        [BIN / "blueprint", *(args or ("status", "show"))],
        check=False,
        env={
            **os.environ, "UV_CACHE_DIR": uv_cache(), "XDG_CACHE_HOME": str(tmp_path / "cache"),
            # Sent to source through the user's own git config in the environment, which the launcher must keep.
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{source}.insteadOf", "GIT_CONFIG_VALUE_0": SOURCE_URL,
            **env,
        },
        cwd=repo / "sub",
        input=stdin,
        capture_output=True,
        text=True,
        timeout=300,  # a launcher that called itself would never end
    )  # fmt: skip


def looked_up(tmp_path: Path) -> list[str]:
    folder = tmp_path / "cache" / "blueprint"
    return sorted(p.name for p in folder.iterdir() if p.name.startswith("blueprint--v")) if folder.exists() else []


def test_a_pin_to_another_release_runs_that_release(tmp_path, source):
    result = pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n')

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr
    assert (tmp_path / "cache" / "blueprint" / "blueprint--v9.9.9").read_text().strip() == git(
        "rev-parse", "blueprint--v9.9.9", cwd=source
    )


def test_a_pin_to_an_older_release_is_not_answered_by_the_newer_one_installed(tmp_path, source):
    git("tag", "blueprint--v0.0.1", cwd=source)

    result = pinned(tmp_path, source, '[blueprint]\nversion = "0.0.1"\n')

    assert json.loads(result.stdout)["version"] == "0.0.1", result.stdout + result.stderr


@pytest.mark.parametrize(
    "text",
    [
        '[blueprint]\nversion = "9.9.9"\n[caliper]\nversion = "1.0.0"\n[level]\nversion = "2.0.0"\n',
        '[caliper]\nversion = "1.0.0"\n[caliper.release]\nversion = "3.0.0"\n[blueprint]\nversion = "9.9.9"\n',
    ],
)
def test_the_pin_is_blueprints_own_among_the_other_tools_sections(tmp_path, source, text):
    result = pinned(tmp_path, source, text)

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr


PIN = BIN.parent / "lib" / "pin.sh"


def read_by_the_shell(path: Path) -> list[str]:
    script = f'. "{PIN}"; pin_of blueprint <"$1"; has_section blueprint <"$1" && echo section'
    return subprocess.run(["sh", "-c", script, "sh", path], capture_output=True, text=True, check=False).stdout.split()


@pytest.mark.parametrize(
    "text",
    [
        '[other]\nx = \'say """hi\'  # see """\n[blueprint]\nversion = "9.9.9"\n',
        '[other]\nx = """\na [blueprint] b\n"""\n[blueprint]\nversion = "9.9.9"\n',
        '[other]\nx = [\n["blueprint"],\n]\nversion = "8.8.8"\n[blueprint]\nversion = "9.9.9"\n',
        '[[other]]\nx = [[1], [2]]\n[blueprint]\nversion = "9.9.9"\n',
        '[blueprint]\n# version = "8.8.8"\nversion = "9.9.9"  # "8.8.8"\n',
        '  [blueprint]\nversion = "9.9.9"\n',
    ],
)
def test_the_shell_and_the_python_read_the_same_pin(tmp_path: Path, text: str) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_text(text)

    assert read_by_the_shell(path) == ["9.9.9", "section"]
    assert pin_file.read(path) == "9.9.9"


def test_a_pin_in_a_file_with_windows_line_ends_is_read(tmp_path: Path) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_bytes(pin_file.with_pin('[caliper]\r\nversion = "1.0.0"\r\n', "9.9.9").encode())

    assert read_by_the_shell(path) == ["9.9.9", "section"]
    assert pin_file.read(path) == "9.9.9"


def test_a_pin_of_numbers_with_two_digits_is_read_whole(tmp_path: Path) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_text('[blueprint]\nversion = "10.20.30"\n')

    assert read_by_the_shell(path) == ["10.20.30", "section"]


# TOML the shell reads otherwise, or not at all: the shell still finds the section, and Python refuses the file.
@pytest.mark.parametrize(
    ("text", "shell"),
    [
        ('["blueprint"]\nversion = "9.9.9"\n', None),
        ('[ blueprint ]\nversion = "9.9.9"\n', None),
        ("[blueprint]\nversion = '9.9.9'\n", None),
        ('[blueprint]\nversion="9.9.9"\n', None),
        ('[blueprint]\n  version = "9.9.9"\n', None),
        ('[blueprint]# ours\nversion = "9.9.9"\n', None),
        ('[other]\nx = """\n[blueprint]\nversion = "8.8.8"\n"""\n[blueprint]\nversion = "9.9.9"\n', "8.8.8"),
        ('[other]\nx = """\n[blueprint]\nversion = "8.8.8"\n"""\n', "8.8.8"),
    ],
)
def test_a_pin_in_a_form_the_shell_does_not_follow_is_refused(tmp_path: Path, text: str, shell: str | None) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_text(text)

    assert read_by_the_shell(path) == [*([shell] if shell else []), "section"]
    with pytest.raises(RefusalError, match="cannot be read as a Blueprint pin"):
        pin_file.read(path)


def test_a_list_that_names_the_tool_is_not_its_section(tmp_path: Path) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_text('[other]\nx = [\n["blueprint"],\n]\nversion = "8.8.8"\n')

    assert read_by_the_shell(path) == []


def test_the_version_of_the_next_tool_is_not_taken_for_a_missing_pin(tmp_path: Path) -> None:
    path = tmp_path / ".workbench.toml"
    path.write_text('[blueprint]\n\n[caliper]\nversion = "9.9.9"\n')

    assert read_by_the_shell(path) == ["section"]


def spy_on(tmp_path: Path, name: str, line: str) -> Path:
    """A stand-in for a tool on the PATH that logs line, with the shell's expansions, and runs the real one."""
    real = shutil.which(name)
    spy = tmp_path / "spy"
    spy.mkdir(exist_ok=True)
    (spy / name).write_text(f'#!/bin/sh\n{line} >> "$SPY_LOG"\nexec {real} "$@"\n')
    (spy / name).chmod(0o755)
    return spy


def test_a_pinned_release_runs_again_offline_without_asking_the_network(tmp_path, source):
    spy = spy_on(tmp_path, "uvx", 'echo "offline=${UV_OFFLINE-}"')
    log = tmp_path / "uvx.log"
    env = {"PATH": f"{spy}:{os.environ['PATH']}", "SPY_LOG": str(log)}
    pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', **env)
    log.unlink()
    shutil.rmtree(source)

    result = pinned(tmp_path, source, None, **env)

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr
    assert log.read_text().splitlines() == ["offline=1"]


def with_fake_uvx(
    tmp_path: Path, script: str, *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Runs the launcher in a repository pinned to 9.9.9, whose commit is known, with a uvx that only runs script."""
    cache = tmp_path / "cache" / "blueprint"
    cache.mkdir(parents=True)
    (cache / "blueprint--v9.9.9").write_text("0123456789abcdef\n")
    fake = tmp_path / "fake" / "uvx"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\n{script}\n")
    fake.chmod(0o755)
    path = f"{fake.parent}:{os.environ['PATH']}"
    return pinned(tmp_path, tmp_path, '[blueprint]\nversion = "9.9.9"\n', *args, stdin=stdin, PATH=path)


def test_a_pinned_release_that_gives_no_reply_is_answered_for(tmp_path):
    result = with_fake_uvx(tmp_path, "echo 'error: no network' >&2\nexit 3")

    reply = json.loads(result.stdout)
    assert (result.returncode, reply["status"], reply["error"]) == (1, "failed", "environment")
    assert "Blueprint 9.9.9, the release this repository pins, stopped without a reply" in reply["message"]
    assert "(exit status 3)" in reply["message"]
    assert "no network" in result.stderr


@pytest.mark.parametrize("answers", ['[ -n "${UV_OFFLINE-}" ]', '[ -z "${UV_OFFLINE-}" ]'], ids=["fetched", "new"])
def test_a_pinned_release_is_given_the_whole_call_fetched_before_or_not(tmp_path, answers):
    result = with_fake_uvx(tmp_path, f'{answers} && echo "$*"', "record", "show", "auth", "--links")

    assert result.stdout.endswith(" blueprint record show auth --links\n")


def test_a_refusal_of_a_pinned_release_fetched_before_is_not_asked_for_again_with_the_network(tmp_path):
    log = tmp_path / "uvx.log"
    result = with_fake_uvx(tmp_path, f'echo "offline=${{UV_OFFLINE-}}" >> "{log}"\necho refused\nexit 1')

    assert (result.returncode, result.stdout) == (1, "refused\n")
    assert log.read_text().splitlines() == ["offline=1"]


def test_an_argument_with_spaces_and_a_backslash_reaches_a_pinned_release_and_comes_back_as_it_is(tmp_path):
    last = 'for word; do :; done; printf "%s\\n" "$word"'
    result = with_fake_uvx(tmp_path, last, "record", r"two  words\nhere")

    assert result.stdout == "two  words\\nhere\n"


@pytest.mark.parametrize("answers", ['[ -n "${UV_OFFLINE-}" ]', '[ -z "${UV_OFFLINE-}" ]'], ids=["fetched", "new"])
def test_standard_input_reaches_a_pinned_release_fetched_before_or_not(tmp_path, answers):
    result = with_fake_uvx(tmp_path, f"{answers} && cat", "tree", "init", stdin='{"name": "Sign-in"}')

    assert result.stdout == '{"name": "Sign-in"}\n'


@pytest.mark.parametrize("status", [0, 1])
@pytest.mark.parametrize("fetched", [True, False])
def test_the_exit_status_of_a_pinned_release_is_passed_through(tmp_path, source, fetched, status):
    fake = tmp_path / "bin" / "uvx"
    fake.parent.mkdir()
    offline = "" if fetched else '[ -z "${UV_OFFLINE-}" ] || exit 2\n'  # not in uv's cache: no reply while offline
    fake.write_text(f'#!/bin/sh\n{offline}echo \'{{"status": "any"}}\'\nexit {status}\n')
    fake.chmod(0o755)

    result = pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', PATH=f"{fake.parent}:{os.environ['PATH']}")

    assert result.returncode == status
    assert json.loads(result.stdout) == {"status": "any"}


def test_the_text_of_a_skill_is_the_pinned_releases(tmp_path, source):
    guide = source / "plugin" / "cli" / "blueprint" / "guide" / "records.md"
    guide.write_text("# As 9.9.9 does it\n")
    git("commit", "-qam", "other text", cwd=source)
    git("tag", "-f", "blueprint--v9.9.9", cwd=source)

    result = pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', "guide", "show", "records")

    assert json.loads(result.stdout)["text"] == "# As 9.9.9 does it\n", result.stdout + result.stderr


@pytest.mark.parametrize("setting", ["UV_INDEX", "UV_DEFAULT_INDEX"])
def test_an_index_the_user_set_is_not_asked_for_a_pinned_releases_packages(tmp_path, source, setting):
    # A cache of its own: with the packages in it already, uv would ask no index.
    env = {setting: "https://index.invalid/simple", "UV_CACHE_DIR": str(tmp_path / "uv-cache")}
    result = pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', **env)

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr


def test_the_users_uv_settings_choose_the_version_of_a_package_but_never_its_index(tmp_path, source):
    config = tmp_path / "config" / "uv" / "uv.toml"
    config.parent.mkdir(parents=True)
    # With this strategy uv asks every index it knows, not only the first that has the package.
    config.write_text(
        'resolution = "lowest"\nindex-strategy = "unsafe-best-match"\n[[index]]\nurl = "https://index.invalid/simple"\n'
    )
    uv_cache = tmp_path / "uv-cache"

    result = pinned(
        tmp_path, source, '[blueprint]\nversion = "9.9.9"\n',
        UV_CACHE_DIR=str(uv_cache), XDG_CONFIG_HOME=str(tmp_path / "config"),
    )  # fmt: skip

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr
    lowest = re.search(r"pydantic>=([\d.]+)", (BIN.parent / "cli" / "pyproject.toml").read_text())
    assert lowest
    assert list(uv_cache.rglob(f"pydantic-{lowest[1]}.0.dist-info"))


def test_a_pinned_release_that_is_not_a_package_is_refused_and_does_not_call_itself(tmp_path, source):
    project = source / "plugin" / "cli" / "pyproject.toml"
    text = project.read_text()
    project.write_text(text.replace('[project.scripts]\nblueprint = "blueprint.cli.main:run"\n', ""))
    assert project.read_text() != text
    git("commit", "-qam", "a release from before the package", cwd=source)
    git("tag", "-f", "blueprint--v9.9.9", cwd=source)

    result = pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', PATH=f"{BIN}:{os.environ['PATH']}")

    reply = json.loads(result.stdout)
    assert reply["error"] == "environment"
    assert "Blueprint 9.9.9, the release this repository pins, cannot run as a pinned release" in reply["message"]


def test_from_a_git_hook_git_is_never_pointed_at_the_users_repository(tmp_path, source):
    # A git hook runs with git's variables naming the repository it runs for; a fetch must not inherit them.
    names = (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE",
        "GIT_IMPLICIT_WORK_TREE", "GIT_NO_REPLACE_OBJECTS", "GIT_REPLACE_REF_BASE",
    )  # fmt: skip
    spy = spy_on(tmp_path, "git", f'echo "{"".join(f"${{{name}-}}" for name in names)}|"')
    log = tmp_path / "git.log"

    result = pinned(
        tmp_path, source, '[blueprint]\nversion = "9.9.9"\n',
        **dict.fromkeys(names, str(tmp_path / "repo" / ".git")), PATH=f"{spy}:{os.environ['PATH']}", SPY_LOG=str(log),
    )  # fmt: skip

    assert json.loads(result.stdout)["version"] == "9.9.9", result.stdout + result.stderr
    calls = log.read_text().splitlines()
    assert calls
    assert set(calls) == {"|"}


@pytest.mark.parametrize(
    ("text", "env"),
    [
        (f'[blueprint]\nversion = "{OWN}"\n', {}),  # the pin is this release
        (None, {}),  # no pin
        ('[blueprint]\nversion = "9.9.9"\n', {"BLUEPRINT_RELEASE": "bundled"}),  # the pin is set aside
        ('[other]\nversion = "9.9.9"\n[blueprint] # the release\nversion = "' + OWN + '"\n', {}),
        ('[caliper]\nversion = "9.9.9"\n[level]\nversion = "9.9.9"\n', {}),  # a repository that uses other tools only
    ],
)
def test_the_bundled_cli_runs_with_no_lookup(tmp_path, source, text, env):
    result = pinned(tmp_path, source, text, **env)

    assert json.loads(result.stdout)["version"] == OWN, result.stdout
    assert looked_up(tmp_path) == []


def test_a_pin_file_below_the_repository_root_is_not_read(tmp_path, source):
    (tmp_path / "repo" / "sub").mkdir(parents=True)
    (tmp_path / "repo" / "sub" / ".workbench.toml").write_text('[blueprint]\nversion = "9.9.9"\n')

    result = pinned(tmp_path, source, None)

    assert json.loads(result.stdout)["version"] == OWN, result.stdout


def test_in_its_own_checkout_the_launcher_runs_its_own_cli_whatever_the_pin(tmp_path):
    checkout = tmp_path / "blueprint"
    (checkout / ".git").mkdir(parents=True)
    plugin = copied_plugin(checkout)
    (checkout / ".workbench.toml").write_text('[blueprint]\nversion = "0.0.1"\n')

    result = launch(plugin, checkout)

    assert json.loads(result.stdout)["version"] == OWN, result.stdout
    assert looked_up(checkout) == []


def test_from_a_folder_below_its_own_checkouts_root_the_launcher_runs_its_own_cli_too(tmp_path):
    checkout = tmp_path / "blueprint"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "src").mkdir()
    plugin = copied_plugin(checkout)
    (checkout / ".workbench.toml").write_text('[blueprint]\nversion = "0.0.1"\n')

    result = launch(plugin, checkout / "src")

    assert json.loads(result.stdout)["version"] == OWN, result.stdout


def test_in_its_own_checkout_reached_through_a_link_the_launcher_runs_its_own_cli_too(tmp_path):
    checkout = tmp_path / "blueprint"
    (checkout / ".git").mkdir(parents=True)
    copied_plugin(checkout)
    (checkout / ".workbench.toml").write_text('[blueprint]\nversion = "0.0.1"\n')
    link = tmp_path / "link"
    link.symlink_to(checkout)

    result = launch(link / "plugin", link)

    assert json.loads(result.stdout)["version"] == OWN, result.stdout


def test_a_pin_to_a_release_that_does_not_exist_is_an_environment_error(tmp_path, source):
    result = pinned(tmp_path, source, '[blueprint]\nversion = "1.2.3"\n')

    reply = json.loads(result.stdout)
    assert result.returncode == 1
    assert reply["error"] == "environment"
    assert "Blueprint 1.2.3, the release this repository pins" in reply["message"]
    assert "blueprint--v*" in reply["hint"]
    assert looked_up(tmp_path) == []


def test_a_pin_file_that_names_no_release_is_an_environment_error(tmp_path, source):
    result = pinned(tmp_path, source, '[blueprint]\nversion = "latest"\n')

    reply = json.loads(result.stdout)
    assert reply["error"] == "environment"
    assert ".workbench.toml names no Blueprint release" in reply["message"]
    assert 'version = "1.2.3"' in reply["hint"]


def test_help_too_is_refused_where_the_pin_names_no_release(tmp_path, source):
    result = pinned(tmp_path, source, '[blueprint]\nversion = "latest"\n', "--help")

    assert json.loads(result.stdout)["error"] == "environment"


def test_a_pin_file_that_cannot_be_read_is_named_and_stays_quiet(tmp_path, source):
    pinned(tmp_path, source, '[blueprint]\nversion = "9.9.9"\n', "status", "show", BLUEPRINT_RELEASE="bundled")
    pin = tmp_path / "repo" / ".workbench.toml"
    pin.chmod(0)
    try:
        result = pinned(tmp_path, source, None)
    finally:
        pin.chmod(0o644)

    reply = json.loads(result.stdout)
    assert reply["error"] == "environment"
    assert ".workbench.toml cannot be read" in reply["message"]
    assert not result.stderr


@pytest.mark.parametrize(
    ("fails", "version", "env", "hint"),
    [
        ("uv", OWN, {"BLUEPRINT_PINNED": "9.9.9"}, "has to move to a newer release"),
        ("cat", OWN, {}, "that file has to be readable"),
        ("uvx", "9.9.9", {}, "the first run of a pinned release needs network access"),
        ("cksum", OWN, {}, "tell the user to reinstall Blueprint"),
        ("uv", OWN, {}, "the first run needs network access"),
    ],
    ids=["a release from before the package", "settings", "a pinned release", "the lock", "the bundled CLI"],
)
def test_when_something_the_launcher_needs_fails_the_hint_says_what_can_be_done(tmp_path, fails, version, env, hint):
    commit = tmp_path / "cache" / "blueprint" / "blueprint--v9.9.9"
    commit.parent.mkdir(parents=True)
    commit.write_text("0123456789abcdef\n")
    fake = tmp_path / "fake" / fails
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)

    path = f"{fake.parent}:{os.environ['PATH']}"
    result = pinned(tmp_path, tmp_path, f'[blueprint]\nversion = "{version}"\n', PATH=path, **env)

    reply = json.loads(result.stdout)
    assert (result.returncode, reply["error"]) == (1, "environment")
    assert hint in reply["hint"]


def test_a_tab_in_a_path_keeps_the_refusal_json(tmp_path, source):
    odd = tmp_path / "odd\tdir"
    odd.mkdir()

    result = pinned(odd, source, '[blueprint]\nversion = "latest"\n')

    assert "odd\tdir" in json.loads(result.stdout)["message"]


def test_a_control_character_in_a_path_keeps_the_refusal_json(tmp_path, source):
    odd = tmp_path / "odd\r\x01dir"
    odd.mkdir()

    result = pinned(odd, source, '[blueprint]\nversion = "latest"\n')

    assert "odd??dir" in json.loads(result.stdout)["message"]


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS has no file name that is not UTF-8")
def test_a_byte_in_a_path_that_is_not_utf_8_keeps_the_refusal_json(tmp_path):
    odd = tmp_path / os.fsdecode(b"\xc3\xa9\xffdir")
    (odd / ".git").mkdir(parents=True)
    (odd / ".workbench.toml").write_text('[blueprint]\nversion = "latest"\n')
    env = {name: value for name, value in os.environ.items() if name != "BLUEPRINT_RELEASE"}

    result = subprocess.run([BIN / "blueprint", "status", "show"], cwd=odd, env=env, capture_output=True, check=False)

    assert "/édir/.workbench.toml names no" in json.loads(result.stdout.decode("utf-8"))["message"]


@pytest.mark.skipif(
    not os.environ.get("BLUEPRINT_LIVE"),
    reason="starts a real Claude Code session; set BLUEPRINT_LIVE=1 to run",
)
def test_claude_code_puts_the_plugin_bin_folder_on_the_path(tmp_path):
    assert shutil.which("blueprint") is None, "the session must be the one to add it"
    result = subprocess.run(
        [
            "claude",
            "-p",
            "Run the shell command `blueprint status show` and reply with its exact output and nothing else.",
            "--plugin-dir",
            str(BIN.parent),
            "--allowedTools",
            "Bash(blueprint status show)",
            "--model",
            "haiku",
        ],
        check=False,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
    assert '"status": "ok"' in result.stdout
