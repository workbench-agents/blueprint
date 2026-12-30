from tests.plugin.cli.blueprint.support import run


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
