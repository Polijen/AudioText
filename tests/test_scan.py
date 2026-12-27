"""Scanned pages. The fast reader is the real one; the AI model is replaced by stand-ins."""

import pymupdf
import pytest

from audiocurs import scan, tts
from audiocurs.extract import Note, Table, UnreadableDocument, read_document
from audiocurs.pipeline import convert
from audiocurs.voices import clean_choice

PAGE = """1. The Court of Justice

The Court interprets European law and makes sure that it is applied in the same way in all
the member states. National courts can ask the Court for a preliminary ruling whenever they
have doubts about the meaning or the validity of European legislation.

Regulations apply directly in every member state, while directives must first be transposed
into national legislation by the competent authorities."""
INVENTED = "3.1. The Treaty of Bucharest\nThe treaty established cooperation between several governments and created another common institution."


def picture_of(draw) -> bytes:
    page = pymupdf.open().new_page(width=595, height=842)
    draw(page)
    return page.get_pixmap(dpi=150).tobytes("jpeg")


def scanned_pdf(path, *drawings):
    document = pymupdf.open()
    for draw in drawings:
        page = document.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=picture_of(draw))
    document.save(path)
    return path


def text_page(page):
    page.insert_text((60, 90), PAGE.split("\n"), fontsize=11, lineheight=1.4)


def blank_page(page):
    pass


def unreadable_page(page):
    for i in range(60):
        page.draw_circle((40 + i * 9, 200 + (i * 37) % 300), 3 + i % 5, color=(0.2, 0.2, 0.2), fill=(0.3, 0.3, 0.3))


def table_page(page):
    text_page(page)
    for i in range(6):
        page.draw_line((60, 400 + i * 30), (500, 400 + i * 30))


@pytest.fixture
def ai(monkeypatch):
    """Set ai.answer to what the model should say; ai.calls counts the pages it was given."""

    class Ai:
        answer, calls = PAGE, 0

    def read(picture, tick=None):
        Ai.calls += 1
        if isinstance(Ai.answer, Exception):
            raise Ai.answer
        return Ai.answer

    monkeypatch.setattr(scan.model, "read", read)
    monkeypatch.setattr(scan.model, "status", lambda: {"state": "ready"})
    return Ai


def test_clear_page_is_read_without_the_model(tmp_path, ai):
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", text_page), use_model=True)
    sections = read_document(reader.path, reader)
    assert ai.calls == 0 and reader.summary() == {"fast": 1, "model": 0, "unreadable": []}
    assert sections[0].body == [Note("scanned")] and sections[1].title == "1. The Court of Justice"
    assert len(sections[1].body) == 2 and sections[1].body[0].endswith("validity of European legislation.")


def test_table_goes_to_the_model(tmp_path, ai):
    ai.answer = PAGE + "\n\nAct | Effect\n---|---\nRegulation | Direct\nDirective | Indirect"
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", table_page), use_model=True)
    sections = read_document(reader.path, reader)
    assert reader.summary()["model"] == 1
    assert sections[-1].body[-2] == Note("table_ai")
    assert sections[-1].body[-1] == Table([["Act", "Effect"], ["Regulation", "Direct"], ["Directive", "Indirect"]])


def test_invented_passage_in_a_correct_page_is_left_out(tmp_path, ai):
    ai.answer = f"{PAGE}\n\n{INVENTED}"
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", table_page), use_model=True)
    body = [b for s in read_document(reader.path, reader) for b in [s.title, *s.body]]
    assert "Bucharest" not in str(body) and "several governments" not in str(body)
    assert body[-1] == Note("part_unconfirmed", 1) and "National courts" in str(body)


@pytest.mark.parametrize("answer", [INVENTED, "", scan.ModelProblem("stuck")])
def test_text_the_page_does_not_confirm_is_never_used(tmp_path, ai, answer):
    ai.answer = answer
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", table_page, unreadable_page), use_model=True)
    body = [b for s in read_document(reader.path, reader) for b in [s.title, *s.body]]
    assert ai.calls == 2 and reader.summary() == {"fast": 1, "model": 0, "unreadable": [2]}
    assert "Bucharest" not in str(body)
    assert Note("table_lost") in body and Note("page_unreadable", 2) in body


def test_model_is_not_used_when_switched_off(tmp_path, ai):
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", table_page), use_model=False)
    read_document(reader.path, reader)
    assert ai.calls == 0


def test_blank_pages_are_skipped_and_empty_scans_refused(tmp_path, ai):
    reader = scan.ScanReader(scanned_pdf(tmp_path / "a.pdf", blank_page, text_page), use_model=True)
    assert len(read_document(reader.path, reader)[1].body) == 2 and ai.calls == 0
    with pytest.raises(UnreadableDocument, match="^scanned$"):
        path = scanned_pdf(tmp_path / "b.pdf", blank_page)
        read_document(path, scan.ScanReader(path, use_model=True))


def test_listener_is_told_and_progress_covers_reading(tmp_path, ai, engines):
    path, progress = scanned_pdf(tmp_path / "a.pdf", text_page, unreadable_page), []
    ai.answer = INVENTED
    result = convert(path, tmp_path / "out", clean_choice({}), use_model=True, on_progress=lambda f, t: progress.append((f, t)))
    said = " ".join(t for _, paragraphs in engines.online_calls for t, _ in paragraphs)
    assert "this document is a scan" in said and "Page 2 could not be read." in said
    assert result["scan"] == {"fast": 1, "model": 0, "unreadable": [2]}
    assert (0.25, "reading scanned page 2 of 2") in progress and [f for f, _ in progress] == sorted(f for f, _ in progress)


@pytest.mark.parametrize("memory, expected", [(16.8, "qwen3-vl:8b-instruct"), (7.96, "qwen3-vl:8b-instruct"), (6, "qwen3-vl:4b-instruct"), (4, None)])
def test_the_largest_model_that_fits_is_chosen(monkeypatch, memory, expected):
    monkeypatch.setattr(scan, "graphics_memory_gb", lambda: memory)
    assert (scan.best_model() or [None])[0] == expected


def test_a_page_that_takes_too_long_does_not_block_the_rest(tmp_path, ai, monkeypatch):
    path, real, tries = scanned_pdf(tmp_path / "a.pdf", text_page, text_page), scan._worker, []

    def slow_first_page(path, number, *task):
        if number == 0:
            tries.append(task)
            raise scan.subprocess.TimeoutExpired("worker", scan.FAST_LIMIT)
        return real(path, number, *task)

    monkeypatch.setattr(scan, "_worker", slow_first_page)
    reader = scan.ScanReader(path, use_model=False)
    sections = read_document(path, reader)
    assert len(tries) == 2 and reader.summary() == {"fast": 1, "model": 0, "unreadable": [1]}
    assert "National courts" in str(sections)


def test_cancelling_while_pages_are_read(tmp_path, ai, engines):
    path = scanned_pdf(tmp_path / "a.pdf", text_page, text_page)
    with pytest.raises(tts.Cancelled):
        convert(path, tmp_path / "out", clean_choice({}), cancelled=lambda: True)
