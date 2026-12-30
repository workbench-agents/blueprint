import pytest

from blueprint.outline.model import Outline
from blueprint.outline.places import applied
from blueprint.topics.model import Topic, TypeName

from tests.plugin.cli.blueprint.support import AUTH, NO_DATA, RETRIES, outline_file


@pytest.mark.parametrize(
    ("outline", "problem"),
    [
        (
            {"declared_sections": [RETRIES | {"topic": "flow"}]},
            "declared_sections.0: the record's types do not require the topic flow",
        ),
        (
            {"declared_sections": [RETRIES | {"section": "failure"}]},
            "declared_sections.0: interface / failure is required by the types",
        ),
        ({"not_applicable": [NO_DATA | {"topic": "flow"}]}, "not_applicable.0: flow is not required"),
        (
            {"not_applicable": [NO_DATA | {"topic": "interface", "section": "trigger"}]},
            "not_applicable.0: interface / trigger is not required",
        ),
        (
            {
                "declared_sections": [RETRIES],
                "not_applicable": [NO_DATA | {"topic": "interface", "section": "retries"}],
            },
            "not_applicable.0: interface / retries is not required",
        ),
    ],
)
def test_what_the_types_do_not_require_is_refused_and_nothing_is_written(repo, auth, cli, outline, problem):
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert problem in reply["message"]
    assert "(code) require: purpose, scope, interface, interface / failure, data." in reply["hint"]
    assert not outline_file(repo).exists()


def test_every_problem_is_named_at_once(repo, auth, cli):
    outline = {
        "declared_sections": [RETRIES, RETRIES | {"topic": "flow"}],
        "not_applicable": [NO_DATA | {"topic": "conventions"}, NO_DATA],
    }
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "declared_sections.1:" in reply["message"]
    assert "not_applicable.0:" in reply["message"]
    assert "declared_sections.0:" not in reply["message"]
    assert "not_applicable.1:" not in reply["message"]


def test_a_wrong_entry_is_found_between_right_ones(repo, auth, cli):
    outline = {
        "declared_sections": [RETRIES, RETRIES | {"section": "failure"}, RETRIES | {"section": "timeouts"}],
        "not_applicable": [NO_DATA, NO_DATA | {"topic": "flow"}, NO_DATA | {"topic": "scope"}],
    }
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "declared_sections.1: interface / failure is required" in reply["message"]
    assert "not_applicable.1: flow is not required" in reply["message"]


def test_a_required_topic_or_section_may_be_marked_and_a_section_declared_under_a_required_topic(repo, cli):
    cli("tree", "init", stdin=AUTH | {"types": ["system", "agent"]})
    outline = {
        "declared_sections": [{"topic": "conventions", "section": "naming", "description": "How things are named."}],
        "not_applicable": [
            {"topic": "scope", "section": "context", "reason": "Nothing sits around it."},
            {"topic": "interface", "section": "handoff", "reason": "It leaves nothing."},
            {"topic": "flow", "reason": "It has one step."},
        ],
    }
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert code == 0, reply
    assert reply["outline"] == outline


def test_a_declared_section_under_a_topic_marked_not_applicable_is_refused(repo, auth, cli):
    outline = {"declared_sections": [RETRIES], "not_applicable": [NO_DATA | {"topic": "interface"}]}
    code, reply = cli("outline", "revise", "auth", stdin=outline)
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "declared_sections.0: interface / retries is under interface, marked not applicable" in reply["message"]
    assert not outline_file(repo).exists()


def test_applied_adds_the_declared_sections_and_a_mark_on_a_topic_covers_its_sections():
    outline = Outline.model_validate(
        {
            "declared_sections": [RETRIES],
            "not_applicable": [NO_DATA, {"topic": "interface", "section": "failure", "reason": "No."}],
        }
    )
    places = applied([TypeName.CODE], outline)
    assert [(slot.name, slot.required) for slot in places.topics[Topic.INTERFACE]] == [
        ("failure", True),
        ("retries", False),
    ]
    assert places.marked(Topic.DATA, None) == "It stores nothing."
    assert places.marked(Topic.INTERFACE, "failure") == "No."
    # A mark on a section does not cover its topic, nor the topic's other sections.
    assert places.marked(Topic.INTERFACE, None) is None
    assert places.marked(Topic.INTERFACE, "retries") is None
    topic_marked = applied(
        [TypeName.CODE], Outline.model_validate({"not_applicable": [{"topic": "interface", "reason": "No."}]})
    )
    assert topic_marked.marked(Topic.INTERFACE, "failure") == "No."
