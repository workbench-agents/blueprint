from blueprint.outline.model import Outline
from blueprint.outline.store import read_outline
from blueprint.topics.model import TypeName
from blueprint.shared.stored import Faulty
from tests.plugin.cli.blueprint.support import NO_DATA, RETRIES, outline_file


def test_no_outline_file_is_an_empty_outline(repo):
    folder = outline_file(repo).parent
    folder.mkdir(parents=True)
    assert read_outline(folder, [TypeName.CODE]) == Outline()


def test_an_outline_file_that_fits_is_read(repo):
    folder = outline_file(repo).parent
    folder.mkdir(parents=True)
    outline = Outline.model_validate({"declared_sections": [RETRIES], "not_applicable": [NO_DATA]})
    outline_file(repo).write_text(outline.model_dump_json())
    assert read_outline(folder, [TypeName.CODE]) == outline


def test_an_outline_file_that_does_not_fit_the_model_is_faulty(repo):
    folder = outline_file(repo).parent
    folder.mkdir(parents=True)
    outline_file(repo).write_text('{"declared_sections": [{"topic": "interface"}]}')
    read = read_outline(folder, [TypeName.CODE])
    assert isinstance(read, Faulty)
    assert "declared_sections.0.section" in read.problems


def test_an_outline_file_that_fits_the_model_but_not_the_types_is_faulty(repo):
    folder = outline_file(repo).parent
    folder.mkdir(parents=True)
    outline_file(repo).write_text('{"declared_sections": [], "not_applicable": [{"topic": "flow", "reason": "No."}]}')
    read = read_outline(folder, [TypeName.CODE])
    assert isinstance(read, Faulty)
    assert "flow is not required" in read.problems
