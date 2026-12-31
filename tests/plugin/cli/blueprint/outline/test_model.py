import json

import pytest

from tests.plugin.cli.blueprint.support import NO_DATA, RETRIES, outline_file


def revised(cli, outline: object) -> tuple[int, dict]:
    return cli("outline", "revise", "auth", stdin=outline)


def test_the_schema_holds_the_sections_and_the_marks_with_their_limits(cli):
    code, reply = cli("outline", "schema")
    assert code == 0, reply
    assert set(reply["schema"]["properties"]) == {"declared_sections", "not_applicable"}
    assert reply["detail"].startswith("declared_sections holds only the record's own sections.")
    assert "record schema --type <name>" in reply["detail"]
    told = json.dumps(reply["schema"])
    assert '"maxLength": 300' in told
    for trace in ("330", "toleran", "trim", "strip"):
        assert trace not in told


def test_the_schema_reply_says_that_both_lists_are_sent(cli):
    assert "replaces the whole file, so send both lists" in cli("outline", "schema")[1]["detail"]


@pytest.mark.parametrize(
    ("outline", "named"),
    [
        ({"not_applicable": [{"topic": "data"}]}, "not_applicable.0.reason"),
        ({"not_applicable": [NO_DATA | {"reason": "   "}]}, "not_applicable.0.reason"),
        ({"not_applicable": [NO_DATA | {"reason": "two\nlines"}]}, "not_applicable.0.reason"),
        ({"not_applicable": [NO_DATA | {"reason": "x" * 331}]}, "not_applicable.0.reason"),
        ({"declared_sections": [RETRIES | {"description": "x" * 331}]}, "declared_sections.0.description"),
        ({"declared_sections": [RETRIES | {"section": "Retries"}]}, "declared_sections.0.section"),
        ({"declared_sections": [RETRIES | {"section": "../retries"}]}, "declared_sections.0.section"),
        ({"declared_sections": [RETRIES | {"section": "a" * 41}]}, "declared_sections.0.section"),
        ({"declared_sections": [RETRIES | {"topic": "testing"}]}, "declared_sections.0.topic"),
        ({"declared_sections": [RETRIES, RETRIES | {"description": "Another."}]}, "declared_sections"),
        ({"not_applicable": [NO_DATA, NO_DATA | {"reason": "Another."}]}, "not_applicable"),
        ({"declared_sections": [RETRIES | {"extra": 1}]}, "declared_sections.0.extra"),
        # A misspelt key is refused, not read as a mark on the whole topic.
        ({"not_applicable": [NO_DATA | {"topic": "interface", "sectoin": "failure"}]}, "not_applicable.0.sectoin"),
        ({"marks": []}, "marks"),
        ([], "input"),
    ],
)
def test_an_outline_that_does_not_fit_the_model_is_refused_and_nothing_is_written(repo, auth, cli, outline, named):
    code, reply = revised(cli, outline)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert f"{named}:" in reply["message"]
    assert "outline schema" in reply["hint"]
    assert not outline_file(repo).exists()


@pytest.mark.parametrize(("name", "entry"), [("declared_sections", RETRIES), ("not_applicable", NO_DATA)])
def test_an_entry_without_its_topic_is_refused(repo, auth, cli, name, entry):
    code, reply = revised(cli, {name: [{key: value for key, value in entry.items() if key != "topic"}]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert f"{name}.0.topic:" in reply["message"]


def test_a_mark_under_a_marked_topic_is_refused_since_the_topic_mark_covers_it(repo, auth, cli):
    marks = [{"topic": "interface", "reason": "It has no caller."}, {"topic": "interface", "section": "failure"}]
    code, reply = revised(cli, {"not_applicable": [marks[0], marks[1] | {"reason": "Nothing fails."}]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "already covers interface / failure" in reply["message"]


def test_a_text_a_little_over_its_limit_is_accepted_and_trimmed(repo, auth, cli):
    long = "x" * 330
    code, reply = revised(
        cli, {"declared_sections": [RETRIES | {"description": f"  {long} "}], "not_applicable": [NO_DATA]}
    )
    assert code == 0, reply
    assert reply["outline"]["declared_sections"][0]["description"] == long


def test_the_reason_of_a_mark_a_little_over_its_limit_is_accepted_too(auth, cli):
    code, reply = revised(cli, {"not_applicable": [NO_DATA | {"reason": "x" * 330}]})
    assert code == 0, reply
