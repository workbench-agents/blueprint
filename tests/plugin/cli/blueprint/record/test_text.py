from blueprint.record.state import RecordState

from tests.plugin.cli.blueprint.support import AUTH, NO_DATA, RETRIES, add_unit, edit_record, outline_file


def text(cli, *flags: str) -> str:
    code, reply = cli("record", "show", "auth", "--format", "text", *flags)
    assert code == 0, reply
    return reply["text"]


def made(cli, kind: str, title: str, of: str | None = None) -> None:
    unit = {"title": title, "statement": f"{title}: the statement.", "why": f"{title}: the reason."}
    code, reply = cli("unit", "create", "auth", "--kind", kind, stdin=unit | ({"of": of} if of else {}))
    assert code == 0, reply


MISSING = "Missing: purpose, scope, interface, interface / failure, data"


def test_the_heading_is_the_short_name_the_name_and_the_computed_state(auth, cli, monkeypatch):
    made(cli, "D", "Passwords")
    assert text(cli).splitlines()[0] == "auth: Sign-in (planned)"
    monkeypatch.setattr("blueprint.record.state.computed", lambda counts: RecordState.PARTLY_BUILT)
    assert text(cli).splitlines()[0] == "auth: Sign-in (partly built)"
    # Units asked for by name are shown without the state, which for a system is read from every record beneath it.
    assert text(cli, "--unit", "D001").splitlines()[0] == "auth: Sign-in"


def test_units_are_a_tree_ordered_by_kind_then_number(auth, cli):
    made(cli, "R", "Magic links")
    made(cli, "C", "Hash cost")
    made(cli, "D", "Passwords")
    made(cli, "D", "Sessions")
    made(cli, "C", "Slow hashing", of="D001")
    made(cli, "R", "Plain text", of="D001")
    made(cli, "D", "Argon2", of="C002")
    made(cli, "D", "Ten rounds", of="C002")
    assert text(cli) == (
        "auth: Sign-in (planned)\n"
        "\n"
        f"{MISSING}\n"
        "\n"
        "No topic\n"
        "\n"
        "D001.01 Passwords\n"
        "  Passwords: the statement.\n"
        "  Why: Passwords: the reason.\n"
        "\n"
        "  C002.01 Slow hashing\n"
        "    Slow hashing: the statement.\n"
        "    Why: Slow hashing: the reason.\n"
        "\n"
        "    D003.01 Argon2\n"
        "      Argon2: the statement.\n"
        "      Why: Argon2: the reason.\n"
        "\n"
        "    D004.01 Ten rounds\n"
        "      Ten rounds: the statement.\n"
        "      Why: Ten rounds: the reason.\n"
        "\n"
        "  R002.01 Plain text\n"
        "    Plain text: the statement.\n"
        "    Why: Plain text: the reason.\n"
        "\n"
        "D002.01 Sessions\n"
        "  Sessions: the statement.\n"
        "  Why: Sessions: the reason.\n"
        "\n"
        "C001.01 Hash cost\n"
        "  Hash cost: the statement.\n"
        "  Why: Hash cost: the reason.\n"
        "\n"
        "R001.01 Magic links\n"
        "  Magic links: the statement.\n"
        "  Why: Magic links: the reason."
    )


def test_units_named_with_unit_are_flat_in_the_order_asked_and_carry_their_of(auth, cli):
    made(cli, "D", "Passwords")
    made(cli, "C", "Slow hashing", of="D001")
    assert text(cli, "--unit", "C001", "--unit", "D001") == (
        "auth: Sign-in\n"
        "\n"
        "C001.01 Slow hashing\n"
        "  Slow hashing: the statement.\n"
        "  Why: Slow hashing: the reason.\n"
        "  Of: D001\n"
        "\n"
        "D001.01 Passwords\n"
        "  Passwords: the statement.\n"
        "  Why: Passwords: the reason."
    )


def test_a_unit_whose_of_is_not_there_is_shown_at_the_top_with_its_of(auth, repo, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002", of="D009")
    shown = text(cli)
    assert "\nD002.01 unit D002\n  A statement.\n  Why: A reason.\n  Of: D009" in shown
    assert "\nD001.01 unit D001\n" in shown


def test_units_whose_of_form_a_loop_are_all_shown_at_the_top_with_their_of(auth, repo, cli):
    edit_record(repo, next_number={"D": 4, "C": 2, "R": 1})
    add_unit(repo, "D001", of="D002")
    add_unit(repo, "D002", of="D001")
    add_unit(repo, "D003", of="D003")
    add_unit(repo, "C001", of="D002")
    shown = text(cli)
    for unit, of in (("D001", "D002"), ("D002", "D001"), ("D003", "D003")):
        assert f"\n{unit}.01 unit {unit}\n  A statement.\n  Why: A reason.\n  Of: {of}" in shown
    assert "\n  C001.01 unit C001\n    A statement.\n    Why: A reason." in shown
    assert shown.index("D002.01") < shown.index("C001.01") < shown.index("D003.01")


def test_the_text_names_the_faulty_units_after_the_sound_ones(repo, cli):
    cli("tree", "init", stdin=AUTH)
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001")
    add_unit(repo, "D002", title="x" * 100)
    code, reply = cli("record", "show", "auth", "--format", "text")
    assert code == 0, reply
    assert reply["text"].endswith("\n\nNot shown, their files do not fit the unit model: D002")
    assert "D001.01 unit D001" in reply["text"]
    assert list(reply["faulty"]) == ["D002"]


def test_a_chain_of_units_deeper_than_calls_may_nest_is_shown(repo, cli):
    cli("tree", "init", stdin=AUTH)
    deep = 1200
    edit_record(repo, next_number={"D": deep + 1, "C": 1, "R": 1})
    add_unit(repo, "D001")
    for number in range(2, deep + 1):
        add_unit(repo, f"D{number:03}", of=f"D{number - 1:03}")
    code, reply = cli("record", "show", "auth", "--format", "text")
    assert code == 0, reply
    assert reply["text"].splitlines()[-3] == f"{'  ' * (deep - 1)}D{deep}.01 unit D{deep}"


def placed(cli, kind: str, title: str, **fields: str) -> None:
    unit = {"title": title, "statement": f"{title}: the statement.", "why": f"{title}: the reason."} | fields
    code, reply = cli("unit", "create", "auth", "--kind", kind, stdin=unit)
    assert code == 0, reply


def test_the_gaps_come_first_then_the_units_by_topic_and_section_and_those_with_no_topic_last(auth, cli):
    marks = [NO_DATA, {"topic": "interface", "section": "failure", "reason": "Nothing fails."}]
    cli("outline", "revise", "auth", stdin={"declared_sections": [RETRIES], "not_applicable": marks})
    placed(cli, "R", "Magic links")
    placed(cli, "D", "Retry once", topic="interface", section="retries")
    placed(cli, "D", "Private lists", topic="purpose")
    placed(cli, "C", "Not after a refusal", of="D001")
    placed(cli, "D", "Passwords", topic="interface")
    assert text(cli) == (
        "auth: Sign-in (planned)\n"
        "\n"
        "Missing: scope\n"
        "\n"
        "Not applicable:\n"
        "  interface / failure: Nothing fails.\n"
        "  data: It stores nothing.\n"
        "\n"
        "Topic: purpose\n"
        "\n"
        "D002.01 Private lists\n"
        "  Private lists: the statement.\n"
        "  Why: Private lists: the reason.\n"
        "\n"
        "Topic: interface\n"
        "\n"
        "D003.01 Passwords\n"
        "  Passwords: the statement.\n"
        "  Why: Passwords: the reason.\n"
        "\n"
        "Section: interface / retries\n"
        "\n"
        "D001.01 Retry once\n"
        "  Retry once: the statement.\n"
        "  Why: Retry once: the reason.\n"
        "\n"
        "  C001.01 Not after a refusal\n"
        "    Not after a refusal: the statement.\n"
        "    Why: Not after a refusal: the reason.\n"
        "\n"
        "No topic\n"
        "\n"
        "R001.01 Magic links\n"
        "  Magic links: the statement.\n"
        "  Why: Magic links: the reason."
    )


def test_topics_follow_the_reading_order_whatever_order_the_units_were_made_in(repo, cli):
    cli("tree", "init", stdin=AUTH | {"types": ["system"]})
    placed(cli, "D", "conventions", topic="conventions")
    placed(cli, "D", "responsibilities", topic="components", section="responsibilities")
    placed(cli, "D", "scope", topic="scope")
    placed(cli, "D", "context", topic="scope", section="context")
    headings = [line for line in text(cli).splitlines() if line.startswith(("Topic:", "Section:", "Missing:"))]
    assert headings == [
        "Missing: purpose",
        "Topic: scope",
        "Section: scope / context",
        "Section: components / responsibilities",
        "Topic: conventions",
    ]


def test_misplaced_units_follow_those_with_no_topic_and_a_faulty_outline_is_named_first(auth, repo, cli):
    edit_record(repo, next_number={"D": 3, "C": 1, "R": 1})
    add_unit(repo, "D001", topic="flow")
    add_unit(repo, "D002")
    outline_file(repo).write_text("{")
    lines = text(cli).splitlines()
    assert (
        lines.index("No topic")
        < lines.index("D002.01 unit D002")
        < lines.index("Misplaced: their place is not in the outline")
    )
    assert lines.index("Misplaced: their place is not in the outline") < lines.index("D001.01 unit D001")
    # Before the gaps it explains: right under the heading.
    assert lines[2] == "Not applied: outline.json is faulty, so the outline is the one the types give."
    missing = next(n for n, line in enumerate(lines) if line.startswith("Missing:"))
    assert missing > 2


def test_units_named_with_unit_show_no_outline(auth, cli):
    placed(cli, "D", "Passwords", topic="purpose")
    assert text(cli, "--unit", "D001") == (
        "auth: Sign-in\n\nD001.01 Passwords\n  Passwords: the statement.\n  Why: Passwords: the reason."
    )


def test_a_misplaced_units_children_are_shown_with_it(auth, repo, cli):
    edit_record(repo, next_number={"D": 2, "C": 2, "R": 1})
    add_unit(repo, "D001", topic="flow")
    add_unit(repo, "C001", of="D001")
    lines = text(cli).splitlines()
    start = lines.index("Misplaced: their place is not in the outline")
    assert lines[start + 2 :][:1] == ["D001.01 unit D001"]
    assert "  C001.01 unit C001" in lines[start:]
