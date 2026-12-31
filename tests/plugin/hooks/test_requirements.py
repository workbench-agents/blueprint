import json
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).parents[3] / "plugin" / "hooks" / "requirements.sh"
# The system tools the hook uses, and nothing else, so a uv the machine happens to have never reaches it.
SYSTEM_TOOLS = ("sh", "dirname", "sed", "awk", "iconv")


def tool(folder: Path, name: str, text: str) -> None:
    (folder / name).write_text(text)
    (folder / name).chmod((folder / name).stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def bin_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in SYSTEM_TOOLS:
        found = shutil.which(name)
        assert found, name
        (folder / name).symlink_to(found)
    tool(folder, "git", "#!/bin/sh\n")
    return folder


def run(bin_dir: Path, system: str = "Darwin") -> dict | None:
    tool(bin_dir, "uname", f"#!/bin/sh\necho {system}\n")
    result = subprocess.run(
        ["sh", str(HOOK)], input="{}", env={"PATH": str(bin_dir)}, capture_output=True, text=True, check=False,
        timeout=10,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert not result.stderr
    return json.loads(result.stdout) if result.stdout else None


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_with_uv_on_a_supported_system_it_says_nothing(bin_dir: Path, system: str) -> None:
    tool(bin_dir, "uv", "#!/bin/sh\n")

    assert run(bin_dir, system) is None


def test_without_uv_it_says_how_to_install_it(bin_dir: Path) -> None:
    reply = run(bin_dir)

    assert reply is not None
    assert "uv is not installed" in reply["systemMessage"]
    assert "https://docs.astral.sh/uv/" in reply["systemMessage"]
    assert reply["systemMessage"] in reply["hookSpecificOutput"]["additionalContext"]
    assert reply["hookSpecificOutput"]["hookEventName"] == "SessionStart"


def test_on_another_system_it_says_so_and_names_both_problems_in_one_note(bin_dir: Path) -> None:
    reply = run(bin_dir, "MINGW64_NT-10.0")

    assert reply is not None
    message = reply["systemMessage"]
    assert "MINGW64_NT-10.0; Blueprint runs on macOS and Linux only" in message
    assert message.count("\n- ") == 2


def test_without_git_it_says_how_to_get_it(bin_dir: Path) -> None:
    tool(bin_dir, "uv", "#!/bin/sh\n")
    (bin_dir / "git").unlink()

    reply = run(bin_dir)

    assert reply is not None
    assert "git is not installed" in reply["systemMessage"]
    assert reply["systemMessage"].endswith(": install it.")
    assert reply["systemMessage"].count("\n- ") == 1
