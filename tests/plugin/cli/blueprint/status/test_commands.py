import json
from pathlib import Path

from tests.plugin.cli.blueprint.support import run

MANIFEST = Path(__file__).parents[5] / "plugin" / ".claude-plugin" / "plugin.json"


def test_status_show_returns_the_plugin_version(capsys):
    code, reply = run(capsys, "status", "show")
    assert code == 0
    assert reply["version"] == json.loads(MANIFEST.read_text())["version"]


def test_unexpected_arguments_are_invalid_input(capsys):
    code, reply = run(capsys, "status", "show", "extra")
    assert code == 1
    assert reply["error"] == "invalid_input"
    assert "extra" in reply["message"]


def test_the_plugin_manifest_names_the_plugin():
    assert json.loads(MANIFEST.read_text())["name"] == "blueprint"


def test_a_release_run_as_a_package_takes_its_version_from_the_launcher(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr("blueprint.status.release.PLUGIN_MANIFEST", tmp_path / "none.json")
    monkeypatch.setenv("BLUEPRINT_VERSION", "9.9.9")

    code, reply = run(capsys, "status", "show")

    assert code == 0
    assert reply["version"] == "9.9.9"


def test_with_no_manifest_and_no_version_named_it_is_an_environment_error(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr("blueprint.status.release.PLUGIN_MANIFEST", tmp_path / "none.json")
    monkeypatch.delenv("BLUEPRINT_VERSION", raising=False)

    code, reply = run(capsys, "status", "show")

    assert code == 1
    assert reply["error"] == "environment"
    assert "BLUEPRINT_VERSION" in reply["message"]
