import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from blueprint.badge.drawing import Colour, Part, badge
from tests.plugin.cli.blueprint.links.support import edit, linked_repo
from tests.plugin.cli.blueprint.support import links_file, refused_as_damaged, write_links

PIN = '[blueprint]\nversion = "0.1.0"\n\n'
SVG = "{http://www.w3.org/2000/svg}"
GREY, BLUE, GREEN, RED = "#9f9f9f", "#007ec6", "#4c1", "#e05d44"


@pytest.fixture
def linked(repo, cli) -> Path:
    # auth:D001 is implemented, linked to 2 of the 5 lines of src/login.py that count, and auth:D002 is planned.
    return linked_repo(repo, cli)


def write_verified(repo: Path) -> None:
    held = json.loads(links_file(repo, "D001").read_text())
    write_links(repo, "D001", json.dumps(held | {"state": "verified"}))


def show(cli) -> dict:
    code, reply = cli("badge", "show")
    assert code == 0, reply
    return reply


def drawn(badge: dict) -> tuple[str | None, list[tuple[str | None, str]]]:
    # The title, and each text on the badge with the colour behind it.
    root = ET.fromstring(badge["svg"])
    boxes = [box.attrib["fill"] for box in root.iter(f"{SVG}rect") if "x" in box.attrib]
    texts = [text.text for text in root.iter(f"{SVG}text") if "aria-hidden" not in text.attrib]
    return root.findtext(f"{SVG}title"), list(zip(texts, boxes, strict=True))


def counts(badge: dict) -> dict:
    return {field: value for field, value in badge.items() if field != "svg"}


def test_the_units_badge_counts_each_state_on_a_colour_of_its_own(linked, cli):
    units = show(cli)["units"]
    assert counts(units) == {"planned": 1, "implemented": 1, "verified": 0, "stale": 0}
    assert drawn(units) == (
        "units: 1 planned, 1 implemented, 0 verified, 0 stale",
        [
            ("units", "#555"),
            ("1 planned", GREY),
            ("1 implemented", BLUE),
            ("0 verified", GREEN),
            ("0 stale", GREY),
        ],
    )


def test_a_verified_unit_counts_as_verified_alone(linked, cli):
    write_verified(linked)
    assert counts(show(cli)["units"]) == {"planned": 1, "implemented": 0, "verified": 1, "stale": 0}


@pytest.mark.parametrize("verified", [False, True])
def test_a_stale_unit_counts_as_stale_alone_and_in_red(linked, cli, verified):
    if verified:
        write_verified(linked)
    edit(linked, "src/login.py", "return check(user)", "return user")
    units = show(cli)["units"]
    assert counts(units) == {"planned": 1, "implemented": 0, "verified": 0, "stale": 1}
    assert drawn(units)[1][-1] == ("1 stale", RED)


def test_the_spec_badge_is_there_once_the_repository_names_its_code(linked, cli):
    assert show(cli)["spec"] is None
    settings = linked / ".workbench.toml"
    settings.write_text(PIN)
    assert show(cli)["spec"] is None
    settings.write_text(f'{PIN}[blueprint.coverage]\ncode = ["src"]\ntests = ["tests"]\n')
    spec = show(cli)["spec"]
    assert counts(spec) == {"code": 40, "tests": 100}
    assert drawn(spec) == (
        "spec coverage: 40% code, 100% tests",
        [("spec coverage", "#555"), ("40% code, 100% tests", BLUE)],
    )
    settings.write_text(f'{PIN}[blueprint.coverage]\ncode = ["src"]\n')
    assert counts(show(cli)["spec"]) == {"code": 40}


def test_a_coverage_table_that_cannot_be_used_is_refused(linked, cli):
    (linked / ".workbench.toml").write_text(f"{PIN}[blueprint.coverage]\ncode = []\n")
    code, reply = cli("badge", "show")
    assert (code, reply["error"]) == (1, "environment")


def test_the_parts_of_a_badge_lie_side_by_side_and_fill_it(linked, cli):
    root = ET.fromstring(show(cli)["units"]["svg"])
    boxes = [(int(box.attrib["x"]), int(box.attrib["width"])) for box in root.iter(f"{SVG}rect") if "x" in box.attrib]
    assert [left for left, _ in boxes] == [sum(width for _, width in boxes[:number]) for number in range(len(boxes))]
    assert sum(width for _, width in boxes) == int(root.attrib["width"])


def test_each_text_is_in_the_middle_of_its_box_and_no_wider(linked, cli):
    root = ET.fromstring(show(cli)["units"]["svg"])
    boxes = [(int(box.attrib["x"]), int(box.attrib["width"])) for box in root.iter(f"{SVG}rect") if "x" in box.attrib]
    texts = [text.attrib for text in root.iter(f"{SVG}text") if "aria-hidden" not in text.attrib]
    # The texts are drawn at ten times the size and scaled down.
    assert [int(text["x"]) for text in texts] == [10 * left + 5 * width for left, width in boxes]
    assert all(int(text["textLength"]) < 10 * width for text, (_, width) in zip(texts, boxes, strict=True))


def test_a_badge_can_hold_every_number():
    assert "1234567890 stale" in badge("units", [Part("1234567890 stale", Colour.GREY)])


def test_a_badge_needs_nothing_outside_its_file(linked, cli):
    svg = show(cli)["units"]["svg"]
    assert svg.count("//") == 1  # the name of the format, which no viewer fetches
    assert svg.count("url(") == svg.count("url(#")
    assert not [element.tag for element in ET.fromstring(svg).iter() if "href" in " ".join(element.attrib)]


def test_a_unit_of_a_system_counts_once_it_is_linked(repo, cli):
    linked_repo(repo, cli)
    record = json.loads((repo / "blueprint" / "auth" / "record.json").read_text())
    (repo / "blueprint" / "auth" / "record.json").write_text(json.dumps(record | {"types": ["system"]}))
    assert counts(show(cli)["units"]) == {"planned": 0, "implemented": 1, "verified": 0, "stale": 0}


def test_a_repository_with_no_records_has_no_units(repo, cli):
    assert counts(show(cli)["units"]) == {"planned": 0, "implemented": 0, "verified": 0, "stale": 0}


def test_a_damaged_links_file_stops_it(linked, cli):
    write_links(linked, "D001", "{}")
    refused_as_damaged(cli("badge", "show"), "blueprint/auth/.links/D001.links.json")


def test_an_extra_argument_is_refused(linked, cli):
    code, reply = cli("badge", "show", "auth")
    assert (code, reply["error"]) == (1, "invalid_input")
