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
