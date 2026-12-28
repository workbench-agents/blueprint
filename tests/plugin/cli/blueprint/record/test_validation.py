import json

import pytest

from blueprint.record.state import RecordState
from blueprint.record.validation import IssueKind

from tests.plugin.cli.blueprint.record.support import issues, kinds, validated
from tests.plugin.cli.blueprint.support import (
    AUTH,
    NO_DATA,
    PLANNED_LINKS,
    SYSTEM,
    add_unit,
    edit_record,
    links_file,
    outline_file,
    record_file,
    unit_file,
)

REVISE = "unit revise auth --unit D001"
PLACES = [("purpose", None), ("scope", None), ("interface", "failure"), ("data", None)]


def cover_all(cli, short_name: str = "auth") -> None:
    for index, (topic, section) in enumerate(PLACES):
        unit = {"title": f"unit {index}", "statement": "A statement.", "why": "A reason.", "topic": topic}
        code, reply = cli(
            "unit", "create", short_name, "--kind", "D", stdin=unit | ({"section": section} if section else {})
        )
        assert code == 0, reply


def test_a_new_planned_record_is_valid(repo, auth, cli):
    reply = validated(cli, "auth")
    assert set(reply) == {"status", "folder", "valid", "issues", "next"}
    assert (reply["folder"], reply["valid"], reply["issues"]) == (str(repo / "blueprint" / "auth"), True, [])


def test_a_built_record_that_covers_its_outline_is_valid(repo, auth, cli, built):
    cover_all(cli)
    assert issues(cli) == []


def test_the_kinds_of_issue_are_the_fixed_list():
    assert [kind.value for kind in IssueKind] == [
        "record_file",
        "outline",
        "unit_file",
        "file_name",
        "counter",
        "reference",
        "place",
        "coverage",
        "structure",
        "links",
    ]


def test_a_faulty_unit_covers_no_topic_and_no_section_when_shown_and_when_validated(repo, auth, cli, built):
    cover_all(cli)
    assert cli("record", "show", "auth")[1]["missing"] == []
    assert issues(cli) == []

    for path in (repo / "blueprint" / "auth").glob("D*.json"):
        # The file still names its topic and section, but no longer fits the model.
        path.write_text(json.dumps(json.loads(path.read_text()) | {"title": ""}))
    _, shown = cli("record", "show", "auth")
    uncovered = [" / ".join(place.values()) for place in shown["missing"]]
    assert uncovered == ["purpose", "scope", "interface", "interface / failure", "data"]
    assert all(topic["units"] == [] for topic in shown["outline"])
    assert all(section["units"] == [] for topic in shown["outline"] for section in topic["sections"])
    found = [issue["problem"] for issue in issues(cli) if issue["kind"] == "coverage"]
    assert [problem.split(",")[0] for problem in found] == [f"No unit covers {place}" for place in uncovered]


def test_a_valid_unit_file_written_by_hand_passes(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="purpose")
    assert issues(cli) == []


def test_a_built_record_names_each_place_nothing_covers_and_a_planned_one_none(repo, auth, cli, monkeypatch):
    outline_file(repo).write_text(json.dumps({"not_applicable": [NO_DATA]}))
    assert issues(cli) == []

    monkeypatch.setattr("blueprint.record.state.computed", lambda counts: RecordState.BUILT)
    found = issues(cli)
    assert kinds(found) == ["coverage"] * 4
    assert [issue["problem"].split(",")[0] for issue in found] == [
        "No unit covers purpose",
        "No unit covers scope",
        "No unit covers interface",
        "No unit covers interface / failure",
    ]
    assert "unit create auth" in found[0]["fix"]
    assert "outline revise auth" in found[0]["fix"]
    assert "file" not in found[0]

    monkeypatch.setattr("blueprint.record.state.computed", lambda counts: RecordState.PARTLY_BUILT)
    assert kinds(issues(cli)) == ["coverage"] * 4


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("{", "is not valid JSON"),
        (
            json.dumps(AUTH | {"schema_version": 1, "next_number": {"D": 1, "C": 1, "R": 1}, "status": "planned"}),
            "status",
        ),
        (json.dumps(AUTH | {"schema_version": 1, "next_number": {"D": 1, "C": 1, "R": 1}, "short_name": "b"}), "'b'"),
    ],
)
def test_a_faulty_record_file_is_an_issue_and_the_units_are_still_checked(repo, auth, cli, text, named):
    record_file(repo).write_text(text)
    add_unit(repo, "D001", title="")
    first, second = issues(cli)
    assert (first["file"], first["kind"]) == ("record.json", "record_file")
    assert named in first["problem"] + first["fix"]
    assert (
        "The counters, outline.json, the units' places, the coverage, the links files and whether the record "
        "may hold records were not checked" in first["fix"]
    )
    # The counter is unknown, so D001 is no counter issue; its own fault is still found.
    assert (second["file"], second["unit"], second["kind"]) == ("D001.json", "D001", "unit_file")


def test_the_fix_of_a_record_file_that_does_not_fit_reads_as_separate_sentences(repo, auth, cli):
    edit_record(repo, parent=None)
    [issue] = issues(cli)
    assert issue["kind"] == "record_file"
    assert "To fix in it: parent: remove this field. The counters, outline.json" in issue["fix"]
    assert "outside Blueprint" not in issue["fix"]


def test_a_unit_at_or_above_its_counter_is_an_issue_for_each_kind(repo, auth, cli):
    add_unit(repo, "D002")
    add_unit(repo, "R001")
    found = issues(cli)
    assert kinds(found) == ["counter", "counter"]
    assert [issue["file"] for issue in found] == ["record.json", "record.json"]
    assert "record.json was changed outside Blueprint: next_number.D has to be 3" in found[0]["fix"]
    assert "next_number.R has to be 2" in found[1]["fix"]


@pytest.mark.parametrize(
    ("fields", "named", "fix"),
    [
        ({"title": "t" * 89}, "title: String should have at most 80 characters (it has 89)", REVISE),
        ({"statement": 5}, "statement", REVISE),
        ({"extra": 1}, "extra", REVISE),
        ({"topic": "weather"}, "topic", REVISE),
        ({"id": "D002.01"}, "D002.01 is not a revision of D001", "repaired by hand"),
    ],
)
def test_a_unit_file_that_does_not_fit_the_model_is_an_issue_with_its_repair(repo, auth, cli, fields, named, fix):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", **fields)
    add_unit(repo, "D002")
    [issue] = issues(cli)
    assert (issue["file"], issue["unit"], issue["kind"]) == ("D001.json", "D001", "unit_file")
    assert named in issue["problem"]
    assert fix in issue["fix"]


def test_a_unit_file_that_is_not_json_is_an_issue(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    # A faulty unit with no links file is repaired first: its unit_file issue is its only one.
    unit_file(repo, "D001").write_text("{")
    [issue] = issues(cli)
    assert (issue["unit"], issue["kind"]) == ("D001", "unit_file")
    assert "repaired by hand" in issue["fix"]


@pytest.mark.parametrize("name", ["d001.json", "D001.JSON", "c012.Json"])
def test_a_file_named_as_a_unit_in_another_case_is_an_issue(repo, auth, cli, name):
    (repo / "blueprint" / "auth" / name).write_text("{}")
    [issue] = issues(cli)
    assert (issue["file"], issue["kind"]) == (name, "file_name")
    assert "unit" not in issue
    assert f"{name[:4].upper()}.json" in issue["fix"]


def test_other_files_in_the_folder_are_no_file_name_issue(repo, auth, cli):
    folder = repo / "blueprint" / "auth"
    (folder / "D0001.json").write_text("{}")
    (folder / "d001.json").mkdir()
    assert "file_name" not in kinds(issues(cli))


@pytest.mark.parametrize(("name", "meant"), [("Record.json", "record.json"), ("OUTLINE.json", "outline.json")])
def test_the_record_or_outline_file_in_another_case_is_a_file_name_issue_and_no_structure_one(
    repo, auth, cli, name, meant
):
    # Where the filesystem ignores case, the file is read as the record's own: it is renamed, never removed.
    folder = repo / "blueprint" / "auth"
    if name == "Record.json":
        (folder / "record.json").rename(folder / "Record.tmp")
        (folder / "Record.tmp").rename(folder / name)
        if not (folder / "record.json").is_file():
            pytest.skip("this filesystem tells Record.json from record.json, so the folder holds no record")
    else:
        (folder / name).write_text(json.dumps({"not_applicable": [NO_DATA]}))
    [issue] = issues(cli)
    assert (issue["file"], issue["kind"]) == (name, "file_name")
    assert f"differs from {meant} only in case" in issue["problem"]
    assert issue["fix"] == f"Tell the user to rename it to {meant} with `git mv`."


def test_of_has_to_name_another_unit_that_is_there_and_not_lead_back(repo, auth, cli):
    edit_record(repo, next_number={"D": 6, "C": 1, "R": 1})
    add_unit(repo, "D001", of="D001")
    add_unit(repo, "D002", of="D009")
    add_unit(repo, "D003", of="D004")
    add_unit(repo, "D004", of="D003")
    add_unit(repo, "D005", of="D003")
    found = issues(cli)
    assert kinds(found) == ["reference"] * 4
    assert [(issue["unit"], issue["problem"]) for issue in found] == [
        ("D001", "of: D001 cannot belong to itself."),
        ("D002", "of: the record has no unit D009."),
        ("D003", "of: D004 leads back to D003, so these units belong to each other in a circle."),
        ("D004", "of: D003 leads back to D004, so these units belong to each other in a circle."),
    ]
    assert "unit revise auth --unit D002" in found[1]["fix"]


def test_of_may_name_a_unit_whose_file_is_faulty(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", title="")
    add_unit(repo, "D002", of="D001")
    assert kinds(issues(cli)) == ["unit_file"]


@pytest.mark.parametrize(
    ("field", "value", "problem"),
    [
        ("of", "D009", "has no unit D009"),
        ("why", "As [[D009]] says.", "[[D009]] names no unit"),
        ("topic", "flow", "flow"),
    ],
)
def test_the_fields_of_a_unit_file_that_does_not_fit_are_checked_by_the_revise_that_repairs_it(
    repo, auth, cli, field, value, problem
):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", **{"title": "", field: value})
    [issue] = issues(cli)
    assert issue["kind"] == "unit_file"
    assert problem not in issue["problem"]

    sound = {"title": "Mended", "statement": "A statement.", "why": "A reason."}
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=sound | {field: value})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert problem in reply["message"]
    code, reply = cli("unit", "revise", "auth", "--unit", "D001", stdin=sound)
    assert code == 0, reply
    assert issues(cli) == []


def test_a_structure_issue_and_a_faulty_of_are_reported_when_validated_and_not_when_shown(repo, auth, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", of="D002")
    add_unit(repo, "D002")
    _, sound = cli("record", "show", "auth")
    add_unit(repo, "D001", of="D009")
    (repo / "blueprint" / "auth" / "notes.md").write_text("")
    assert [(issue["kind"], issue["file"]) for issue in issues(cli)] == [
        ("reference", "D001.json"),
        ("structure", "notes.md"),
    ]

    code, shown = cli("record", "show", "auth")
    assert (code, shown["status"]) == (0, "ok")
    # The unit is returned with its of as it stands; nothing else in the reply differs from a sound record's.
    assert (shown["units"]["D001"].pop("of"), sound["units"]["D001"].pop("of")) == ("D009", "D002")
    assert shown == sound


def test_a_misplaced_unit_is_an_issue_with_the_problem_and_fix_of_record_show(repo, auth, cli):
    # What a merge of two valid branches leaves: one marked the topic, the other placed a unit there.
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="data")
    add_unit(repo, "D002", of="D001")
    outline_file(repo).write_text(json.dumps({"not_applicable": [NO_DATA]}))
    [issue] = issues(cli)
    assert (issue["file"], issue["unit"], issue["kind"]) == ("D001.json", "D001", "place")
    _, shown = cli("record", "show", "auth")
    assert shown["misplaced"] == {"D001": {"problem": issue["problem"], "fix": issue["fix"]}}
    assert issue["problem"] == "data is marked not applicable"


def test_a_faulty_outline_is_an_issue_and_hides_places_and_coverage(repo, auth, cli, built):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="interface", section="retries")
    outline_file(repo).write_text(json.dumps({"declared_sections": [{"topic": "flow", "section": "x"}]}))
    [issue] = issues(cli)
    assert (issue["file"], issue["kind"]) == ("outline.json", "outline")
    assert "description" in issue["problem"]
    assert "outline revise auth" in issue["fix"]
    assert "places and the coverage were not checked" in issue["fix"]


def test_every_fault_of_a_record_is_in_one_reply_in_a_fixed_order(repo, auth, cli, built):
    add_unit(repo, "D001", topic="flow")
    add_unit(repo, "D002", title="")
    add_unit(repo, "C001", of="C005")
    (repo / "blueprint" / "auth" / "r001.json").write_text("{}")
    found = issues(cli)
    assert kinds(found) == [
        "counter",
        "counter",
        "place",
        *["coverage"] * 5,
        "unit_file",
        "file_name",
        "reference",
    ]
    assert set(found[0]) == {"file", "kind", "problem", "fix"}
    assert list(found[2]) == ["file", "unit", "kind", "problem", "fix"]


def test_without_a_name_every_record_is_checked_and_only_the_broken_are_summarised(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    reply = validated(cli)
    assert (reply["valid"], reply["checked"], reply["invalid"]) == (True, 2, {})

    folder = repo / "blueprint" / "blueprint" / "auth"
    for unit, fields in (("D001", {"title": ""}), ("D002", {"of": "D007"})):
        written = {"id": f"{unit}.01", "title": f"unit {unit}", "statement": "A statement.", "why": "A reason."}
        (folder / f"{unit}.json").write_text(json.dumps(written | fields))
    reply = validated(cli)
    assert reply["valid"] is False
    assert reply["checked"] == 2
    # D001 is faulty, so only D002 is missing its links file.
    kinds = {"counter": 1, "unit_file": 1, "reference": 1, "links": 1}
    assert reply["invalid"] == {"auth": {"issues": 4, "kinds": kinds}}
    assert "record validate <short_name>" in reply["detail"]
    assert "issues" not in reply


def test_a_repository_with_no_records_is_valid(repo, cli):
    reply = validated(cli)
    assert (reply["valid"], reply["checked"]) == (True, 0)


def test_a_record_folder_whose_name_is_no_short_name_is_invalid_in_the_summary(repo, auth, cli):
    record_file(repo).parent.rename(repo / "blueprint" / "Auth_2")
    reply = validated(cli)
    assert reply["invalid"] == {"Auth_2": {"issues": 1, "kinds": {"record_file": 1}}}
    code, refused = cli("record", "validate", "Auth_2")
    assert (code, refused["error"]) == (1, "invalid_input")
    assert "short name" in refused["hint"]


def test_a_record_from_a_newer_blueprint_fails_the_call(repo, auth, cli):
    edit_record(repo, schema_version=2)
    for argv in (["auth"], []):
        code, reply = cli("record", "validate", *argv)
        assert (code, reply["error"]) == (1, "environment")
        assert "update" in reply["hint"]


def test_a_record_that_is_not_there_is_not_found(repo, auth, cli):
    code, reply = cli("record", "validate", "billing")
    assert (code, reply["error"]) == (1, "not_found")
    assert "auth" in reply["hint"]


@pytest.mark.parametrize("argv", [["auth", "billing"], [""], ["../auth"], ["auth", "--unit", "D001"]])
def test_an_extra_or_malformed_argument_is_refused(repo, auth, cli, argv):
    code, reply = cli("record", "validate", *argv)
    assert (code, reply["error"]) == (1, "invalid_input")


def test_validating_writes_nothing_and_a_repeat_answers_the_same(repo, auth, cli):
    add_unit(repo, "D001")
    folder = repo / "blueprint" / "auth"
    before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    assert validated(cli, "auth") == validated(cli, "auth")
    assert {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()} == before


def test_a_broken_record_is_validated_with_the_status_ok_since_its_faults_are_the_answer(repo, auth, cli):
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    unit_file(repo, "D001").write_text("{")
    outline_file(repo).write_text("{")
    code, reply = cli("record", "validate", "auth")
    assert (code, reply["status"], reply["valid"]) == (0, "ok", False)
    assert "hint" not in reply
    code, reply = cli("record", "validate")
    assert (code, reply["status"], reply["valid"]) == (0, "ok", False)
    # The same record is partial when it is shown: there the faulty files are left out of the answer.
    code, reply = cli("record", "show", "auth")
    assert (code, reply["status"]) == (0, "partial")


def links_issues(cli) -> list[tuple[str | None, str]]:
    return [(issue.get("unit"), issue["problem"]) for issue in issues(cli) if issue["kind"] == "links"]


def test_a_decision_or_constraint_without_its_links_file_is_an_issue(repo, auth, cli):
    for unit in ("D001", "C001", "R001"):
        add_unit(repo, unit)
    edit_record(repo, next_number={"D": 2, "C": 2, "R": 2})
    links_file(repo, "C001").unlink()
    [issue] = [issue for issue in issues(cli) if issue["kind"] == "links"]
    assert (issue["file"], issue["unit"]) == (".links/C001.links.json", "C001")
    assert "has no links file" in issue["problem"]
    assert "unit create auth --kind C" in issue["fix"]


@pytest.mark.parametrize(
    ("unit", "why"),
    [("D002", "the record has no unit D002"), ("R001", "R001 is a rejected approach")],
)
def test_a_links_file_without_its_unit_is_an_issue(repo, auth, cli, unit, why):
    add_unit(repo, "R001")
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 2})
    links_file(repo, unit).parent.mkdir(exist_ok=True)
    links_file(repo, unit).write_text(json.dumps({"state": "planned"}))
    [(found, problem)] = links_issues(cli)
    assert found == unit
    assert why in problem


ANCHOR = {"file": "a.py", "start": 1, "end": 1, "fingerprint": "0" * 16}


def test_a_unit_of_a_system_has_a_links_file_only_once_it_is_linked(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("unit", "create", "blueprint", "--kind", "D", stdin={"title": "t", "statement": "s.", "why": "w."})
    folder = repo / "blueprint" / "blueprint"

    def links_problems() -> list[str]:
        return [issue["problem"] for issue in validated(cli, "blueprint")["issues"] if issue["kind"] == "links"]

    assert links_problems() == []
    (folder / ".links").mkdir()
    (folder / ".links" / "D001.links.json").write_text(json.dumps(PLANNED_LINKS))
    [problem] = links_problems()
    assert "a system's unit has one only once it is linked" in problem
    linked = {"state": "implemented", "wording": "0" * 16, "anchors": [ANCHOR], "proofs": [], "references": {}}
    (folder / ".links" / "D001.links.json").write_text(json.dumps(linked))
    assert links_problems() == []
    (folder / ".links" / "D001.links.json").write_text("{}")
    [problem] = links_problems()
    assert "state: Field required" in problem


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("{", "Invalid JSON"),
        (json.dumps({"state": "stale"}), "state"),
        (
            json.dumps({"state": "planned", "wording": "0" * 16, "anchors": [], "proofs": [], "references": {}}),
            "a planned unit",
        ),
    ],
)
def test_a_links_file_that_does_not_fit_its_model_is_an_issue(repo, auth, cli, text, problem):
    add_unit(repo, "D001")
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    links_file(repo, "D001").write_text(text)
    [(found, problems)] = links_issues(cli)
    assert found == "D001"
    assert problem in problems


def test_a_file_in_the_links_folder_that_is_not_a_links_file_is_an_issue_and_a_dot_file_is_not(repo, auth, cli):
    add_unit(repo, "D001")
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 1})
    folder = links_file(repo, "D001").parent
    (folder / "notes.txt").write_text("")
    (folder / ".D002.links.json.123.tmp").write_text("")
    [issue] = [issue for issue in issues(cli) if issue["kind"] == "links"]
    assert (issue["file"], "unit" in issue) == (".links/notes.txt", False)


@pytest.mark.parametrize("unit", ["D001", "R001"])
def test_a_faulty_unit_leaves_its_links_file_unchecked_until_it_is_repaired(repo, auth, cli, unit):
    add_unit(repo, unit)
    edit_record(repo, next_number={"D": 2, "C": 1, "R": 2})
    links_file(repo, unit).parent.mkdir(exist_ok=True)
    links_file(repo, unit).write_text("{")
    sound = unit_file(repo, unit).read_text()
    unit_file(repo, unit).write_text("{")
    assert [(issue["unit"], issue["kind"]) for issue in issues(cli)] == [(unit, "unit_file")]
    unit_file(repo, unit).write_text(sound)
    assert [found for found, _ in links_issues(cli)] == [unit]


def test_a_faulty_record_file_leaves_the_links_files_unchecked(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("unit", "create", "blueprint", "--kind", "D", stdin={"title": "t", "statement": "s.", "why": "w."})
    path = repo / "blueprint" / "blueprint" / "record.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"extra": 1}))
    found = validated(cli, "blueprint")["issues"]
    assert [issue["kind"] for issue in found] == ["record_file"]
    assert "the links files" in found[0]["fix"]


def test_a_link_that_names_no_unit_is_a_reference_issue(repo, auth, cli):
    add_unit(repo, "D001")
    add_unit(repo, "D002", why="As [[D001]] and [[D009]] say; see [[nobody:D001]].")
    issues = validated(cli, "auth")["issues"]
    linked = [issue for issue in issues if issue["kind"] == "reference"]
    assert linked == [
        {
            "file": "D002.json",
            "unit": "D002",
            "kind": "reference",
            "problem": "Its links: why: [[D009]] names no unit: the record has no unit D009; why: [[nobody:D001]] "
            "names no unit: there is no record named 'nobody'.",
            "fix": "Send all its fields, with each link named corrected or removed, to "
            f"`blueprint {REVISE.replace('D001', 'D002')}`. A link is [[D003]] for a unit of this record, "
            "[[auth:D003]] for a unit of another.",
        }
    ]


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"why": "As [[D002]] says."}, "why: [[D002]] is the unit itself, which cannot cite itself"),
        ({"title": "As [[D001]]"}, "title: a title holds no link"),
        ({"statement": "See [[D001.01]]."}, "statement: [[D001.01]] names no unit; a link is"),
        ({"statement": "See [[auth:D001]]."}, "statement: [[auth:D001]] names this record; write [[D001]]"),
    ],
)
def test_every_fault_the_write_refuses_is_a_reference_issue(repo, auth, cli, fields, problem):
    add_unit(repo, "D001")
    add_unit(repo, "D002", **fields)
    issues = [issue for issue in validated(cli, "auth")["issues"] if issue["kind"] == "reference"]
    assert len(issues) == 1
    assert problem in issues[0]["problem"]
