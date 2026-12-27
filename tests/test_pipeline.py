import pytest
from mutagen.id3 import ID3

from audiocurs import tts
from audiocurs.extract import Section
from audiocurs.pipeline import TARGET, convert, plan_parts, safe_name
from audiocurs.voices import clean_choice

LONG = "# Unu\n\n" + "Dreptul Uniunii este o ordine juridică și se aplică în state. " * 150 + "\n\n# Doi\n\n" + "Textul este scurt și clar. " * 400


@pytest.fixture
def course(tmp_path):
    path = tmp_path / "Curs 1.txt"
    path.write_text(LONG, encoding="utf-8")
    return path


def test_online_voice_is_used_and_files_are_tagged(course, tmp_path, engines):
    result = convert(course, tmp_path / "out", clean_choice({"online": "emil", "offline": "m4"}))
    assert [f["engine"] for f in result["files"]] == ["online", "online"] and not result["fell_back"]
    assert {v for v, _ in engines.online_calls} == {"emil"} and not engines.offline_calls
    tags = ID3(tmp_path / "out" / "Curs 1" / "01 - Unu.mp3")
    assert (str(tags["TALB"]), str(tags["TRCK"])) == ("Curs 1", "1/2")


def test_falls_back_to_offline_and_stays_there(course, tmp_path, engines):
    engines.fail_online_from = 1
    result = convert(course, tmp_path / "out", clean_choice({"online": "alina", "offline": "f5"}))
    assert [f["engine"] for f in result["files"]] == ["online", "offline"] and result["fell_back"]
    assert engines.offline_calls[0][0] == "f5"


@pytest.mark.parametrize("choice, private", [({"prefer_online": False}, False), ({}, True)])
def test_nothing_goes_online_when_not_wanted(course, tmp_path, engines, choice, private):
    convert(course, tmp_path / "out", clean_choice(choice), offline_only=private)
    assert not engines.online_calls and engines.offline_calls


def test_cancel(course, tmp_path, engines):
    with pytest.raises(tts.Cancelled):
        convert(course, tmp_path / "out", clean_choice({"prefer_online": False}), cancelled=lambda: True)
    assert not list((tmp_path / "out").iterdir())


def test_same_name_twice_keeps_both(course, tmp_path, engines):
    names = [convert(course, tmp_path / "out", clean_choice({}))["folder"] for _ in range(2)]
    assert names == ["Curs 1", "Curs 1 (2)"]


@pytest.mark.parametrize("split", ["auto", "chapters", "one"])
def test_no_text_is_lost_when_splitting(split):
    sections = [Section(f"Titlu {i}", [f"paragraf {i} {j} " + "x" * (i * 97 % 900) for j in range(12)]) for i in range(40)]
    parts = plan_parts(sections, split, False, "ro")
    said = [t for p in parts for t, _ in p.paragraphs]
    assert said == [t for s in sections for t in [s.title, *s.body]]
    assert all(p.size <= 1.7 * TARGET[split] for p in parts)


def test_file_names_work_on_windows():
    assert safe_name('Curs: "drept" / 1?') == "Curs drept 1"
    assert safe_name("CON") == "CON_"
    assert safe_name("...") == "Document"
    assert len(safe_name("cuvânt " * 40)) <= 70
