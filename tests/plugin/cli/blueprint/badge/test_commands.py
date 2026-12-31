import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from blueprint.badge.drawing import Colour, Part, badge
from tests.plugin.cli.blueprint.links.support import LINK, edit, git, linked_repo
from tests.plugin.cli.blueprint.support import AUTH, UNIT, edit_record, links_file, refused_as_damaged, write_links

PIN = '[blueprint]\nversion = "0.1.0"\n\n'
WORKFLOW = ".github/workflows/blueprint-badges.yml"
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


def test_a_coverage_table_with_nothing_in_it_is_refused_too(linked, cli):
    (linked / ".workbench.toml").write_text(f"{PIN}[blueprint.coverage]\n")
    code, reply = cli("badge", "show")
    assert (code, reply["error"]) == (1, "environment")


def test_the_spec_badge_is_blue_when_all_is_covered_and_when_a_unit_is_stale(linked, cli):
    (linked / ".workbench.toml").write_text(f'{PIN}[blueprint.coverage]\ncode = ["src"]\n')
    whole = LINK | {"anchors": [{"file": "src/login.py", "start": 1, "end": 9, "name": "login"}]}
    assert cli("unit", "link", "auth", "--unit", "D001", stdin=whole)[0] == 0
    assert drawn(show(cli)["spec"])[1][-1] == ("100% code", BLUE)
    edit(linked, "src/login.py", "return check(user)", "return user")
    reply = show(cli)
    assert reply["units"]["stale"] == 1
    assert drawn(reply["spec"])[1][-1][1] == BLUE


def test_showing_the_badges_writes_nothing(linked, cli):
    (linked / ".workbench.toml").write_text(f'{PIN}[blueprint.coverage]\ncode = ["src"]\n')
    before = git(linked, "status", "--short", "--untracked-files=all")
    show(cli)
    assert git(linked, "status", "--short", "--untracked-files=all") == before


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


def test_a_badge_has_the_look_of_those_of_shields_io():
    # Its height, round corners and shading, and white text in its font with a shadow.
    picture = badge("units", [Part("1 stale", Colour.RED)])
    for look in (
        'height="20" role="img"',
        'rx="3"',
        'height="20" fill="url(#s)"',
        '<g fill="#fff"',
        'font-family="Verdana,Geneva,DejaVu Sans,sans-serif"',
        'fill="#010101" fill-opacity=".3" aria-hidden="true">1 stale<',
    ):
        assert look in picture


def test_a_badge_is_cut_to_its_round_corners_and_shaded_and_its_texts_are_centred_and_scaled_down():
    root = ET.fromstring(badge("units", [Part("1 stale", Colour.RED)]))
    boxes, texts = root.findall(f"{SVG}g")
    assert boxes.attrib["clip-path"] == "url(#r)"
    assert len(root.findall(f"{SVG}linearGradient/{SVG}stop")) == 2
    look = {"text-anchor": "middle", "font-size": "110", "transform": "scale(.1)"}
    assert look.items() <= texts.attrib.items()
    # Each colour fills the badge's height, no text stands above or below it, and what it is cut to is the whole badge.
    assert {box.attrib["height"] for box in boxes} == {"20"}
    assert all(100 < int(text.attrib["y"]) < 200 for text in texts)
    [cut] = root.findall(f"{SVG}clipPath/{SVG}rect")
    assert (cut.attrib["width"], cut.attrib["height"]) == (root.attrib["width"], "20")


def test_a_badge_needs_nothing_outside_its_file(linked, cli):
    svg = show(cli)["units"]["svg"]
    assert svg.count("//") == 1  # the name of the format, which no viewer fetches
    assert svg.count("url(") == svg.count("url(#")
    assert not [element.tag for element in ET.fromstring(svg).iter() if "href" in " ".join(element.attrib)]


def test_the_units_of_every_record_are_counted_each_one(linked, cli):
    edit_record(linked, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    for number, title in (("D001", "Pay by card"), ("D002", "Pay by bank"), ("D003", "Pay later")):
        cli("unit", "create", "billing", "--kind", "D", stdin=UNIT | {"title": title})
        if number != "D003":
            assert cli("unit", "link", "billing", "--unit", number, stdin=LINK)[0] == 0
    assert counts(show(cli)["units"]) == {"planned": 1, "implemented": 3, "verified": 0, "stale": 0}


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


@pytest.fixture
def hosted(linked, cli) -> Path:
    # On GitHub as acme/billing, whose default branch is trunk, and pinned.
    git(linked, "remote", "add", "origin", "git@github.com:acme/billing.git")
    git(linked, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    git(linked, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    cli("repo", "setup")
    return linked


def setup(cli) -> dict:
    code, reply = cli("badge", "setup")
    assert code == 0, reply
    return {field: value for field, value in reply.items() if field not in {"status", "next"}}


UNITS_LINE = "[![Units](https://github.com/acme/billing/raw/badges/units.svg)](blueprint)"
SPEC_LINE = "[![Spec coverage](https://github.com/acme/billing/raw/badges/spec.svg)](blueprint)"


def test_setup_writes_the_workflow_for_the_default_branch_and_gives_the_readme_lines(hosted, cli):
    path = hosted / WORKFLOW
    assert setup(cli) == {"file": str(path), "written": True, "own": False, "readme": [UNITS_LINE]}
    text = path.read_text()
    assert text.startswith("# Blueprint wrote this file")
    assert "branches: ['trunk']" in text
    assert "@branch@" not in text
    assert git(hosted, "status", "--short", "--untracked-files=all").splitlines() == [
        f"?? {WORKFLOW}",
        "?? .workbench.toml",
    ]


@pytest.mark.parametrize("ref", ["refs/heads/origin/trunk", "refs/tags/origin/trunk"])
def test_a_branch_or_tag_named_like_the_default_branch_of_origin_does_not_change_its_name(hosted, cli, ref):
    git(hosted, "update-ref", ref, "HEAD")
    setup(cli)
    assert "branches: ['trunk']" in (hosted / WORKFLOW).read_text()


def test_the_spec_line_is_given_once_the_repository_names_its_code(hosted, cli):
    with (hosted / ".workbench.toml").open("a") as settings:
        settings.write('\n[blueprint.coverage]\ncode = ["src"]\n')
    assert setup(cli)["readme"] == [UNITS_LINE, SPEC_LINE]


def test_setup_does_not_read_what_the_coverage_table_holds(hosted, cli):
    with (hosted / ".workbench.toml").open("a") as settings:
        settings.write("\n[blueprint.coverage]\ncode = []\n")
    assert setup(cli)["readme"] == [UNITS_LINE, SPEC_LINE]


def test_a_repeated_setup_writes_nothing_and_a_changed_workflow_is_put_back(hosted, cli):
    setup(cli)
    path = hosted / WORKFLOW
    text = path.read_text()
    assert setup(cli)["written"] is False
    path.write_text(text + "# more\n")
    assert setup(cli)["written"] is True
    assert path.read_text() == text


def test_a_repeated_setup_leaves_the_file_untouched(hosted, cli):
    setup(cli)
    path = hosted / WORKFLOW
    before = path.stat().st_mtime_ns
    setup(cli)
    assert path.stat().st_mtime_ns == before


def test_a_workflow_with_the_mark_is_not_told_as_the_repositorys_own(hosted, cli):
    setup(cli)
    assert setup(cli)["own"] is False


def test_a_workflow_without_the_mark_is_the_repositorys_own_and_kept(hosted, cli):
    path = hosted / WORKFLOW
    path.parent.mkdir(parents=True)
    path.write_bytes(b"name: \xe9\n")
    reply = setup(cli)
    assert (reply["written"], reply["own"], reply["readme"]) == (False, True, [UNITS_LINE])
    assert path.read_bytes() == b"name: \xe9\n"


def test_a_workflow_that_names_the_mark_further_down_is_kept_too(hosted, cli):
    setup(cli)
    path = hosted / WORKFLOW
    text = f"# Our own copy\n{path.read_text()}"
    path.write_text(text)
    reply = setup(cli)
    assert (reply["written"], reply["own"]) == (False, True)
    assert path.read_text() == text


@pytest.mark.parametrize(
    "url",
    ["https://github.com/acme/billing", "https://github.com/acme/billing.git", "ssh://git@github.com/acme/billing"],
)
def test_any_address_of_a_repository_on_github_is_read(hosted, cli, url):
    git(hosted, "remote", "set-url", "origin", url)
    assert setup(cli)["readme"] == [UNITS_LINE]


def test_a_name_with_dots_dashes_and_slashes_is_read_whole(hosted, cli):
    git(hosted, "remote", "set-url", "origin", "github.com:acme-co/bill-i.ng/")
    git(hosted, "update-ref", "refs/remotes/origin/release/1.0-x", "HEAD")
    git(hosted, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release/1.0-x")
    assert setup(cli)["readme"] == [UNITS_LINE.replace("acme/billing", "acme-co/bill-i.ng")]
    assert "branches: ['release/1.0-x']" in (hosted / WORKFLOW).read_text()


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/github.com/acme/billing",
        "git@gitlab.com:mirrors/github.com/acme/billing.git",
        "/home/me/ghq/github.com/acme/billing",
    ],
)
def test_an_address_with_github_com_in_its_path_alone_is_refused(hosted, cli, url):
    git(hosted, "remote", "set-url", "origin", url)
    code, reply = cli("badge", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert not (hosted / WORKFLOW).exists()


@pytest.mark.parametrize(
    ("change", "hint"),
    [
        (["remote", "remove", "origin"], "Push the repository to GitHub first"),
        (["remote", "set-url", "origin", "https://gitlab.com/acme/billing"], "Push the repository to GitHub first"),
        (["remote", "set-url", "origin", "https://notgithub.com/acme/billing"], "Push the repository to GitHub first"),
        (["remote", "set-url", "origin", "git@work:acme/billing.git"], "give origin its github.com address"),
        (["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/a;$(id)"], "letters, digits"),
        (["symbolic-ref", "--delete", "refs/remotes/origin/HEAD"], "git remote set-head origin --auto"),
    ],
)
def test_a_repository_whose_place_on_github_is_not_known_is_refused(hosted, cli, change, hint):
    git(hosted, *change)
    code, reply = cli("badge", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert hint in reply["hint"]
    assert not (hosted / WORKFLOW).exists()


def test_a_repository_that_pins_no_release_is_refused(hosted, cli):
    (hosted / ".workbench.toml").unlink()
    code, reply = cli("badge", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "blueprint repo setup" in reply["hint"]
    assert not (hosted / WORKFLOW).exists()


def test_a_repository_that_pins_only_another_tool_is_refused(hosted, cli):
    (hosted / ".workbench.toml").write_text('[caliper]\nversion = "1.0.0"\n')
    code, reply = cli("badge", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert not (hosted / WORKFLOW).exists()


def test_a_password_in_the_address_of_origin_is_not_repeated(hosted, cli):
    git(hosted, "remote", "set-url", "origin", "https://ann:s3cret@gitlab.com/acme/billing")
    assert "s3cret" not in json.dumps(cli("badge", "setup")[1])


def test_setup_refuses_an_extra_argument(hosted, cli):
    code, reply = cli("badge", "setup", "now")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert not (hosted / WORKFLOW).exists()
