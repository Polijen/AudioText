import pytest
from fpdf import FPDF

from audiocurs.extract import Note, Table, UnreadableDocument, read_document

LOREM = ("Dreptul Uniunii Europene cuprinde actele adoptate de institutiile Uniunii in exercitarea competentelor "
         "atribuite prin tratate, iar regulamentul se aplica direct in fiecare stat membru fara transpunere. ")


class Course(FPDF):
    def header(self):
        self.set_font("Helvetica", size=9)
        self.cell(0, 5, "UNIVERSITATEA DE TEST", new_x="LMARGIN", new_y="NEXT")
        self.cell(0, 5, f"Pagina | {self.page_no()}", new_x="LMARGIN", new_y="NEXT")

    def title_line(self, text):
        self.set_font("Helvetica", "B", 15)
        self.cell(0, 12, text, new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", size=11)


def test_pdf_headers_headings_and_tables(tmp_path):
    pdf = Course()
    bodies = [" ".join(f"{word}{i}" for i in range(80)) + "." for word in ("unu", "doi", "trei")]
    for n, body in enumerate(bodies, 1):
        pdf.add_page()
        pdf.title_line(f"{n}. Capitol")
        pdf.multi_cell(0, 6, body, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)
        pdf.multi_cell(0, 6, "Al doilea paragraf incepe aici.", new_x="LMARGIN", new_y="NEXT")
    with pdf.table() as table:
        for row in (("Act", "Efect"), ("Regulament", "Direct"), ("Directiva", "Transpunere")):
            table.row(row)
    pdf.output(tmp_path / "a.pdf")
    sections = read_document(tmp_path / "a.pdf")
    assert [s.title for s in sections if s.title] == ["1. Capitol", "2. Capitol", "3. Capitol"]
    text = " ".join(b for s in sections for b in s.body if isinstance(b, str))
    assert "UNIVERSITATEA" not in text and "Pagina" not in text
    first = next(s for s in sections if s.title)
    assert len(first.body) == 2 and first.body[0] == bodies[0]
    assert sections[-1].body[-1] == Table([["Act", "Efect"], ["Regulament", "Direct"], ["Directiva", "Transpunere"]])


def test_pdf_two_columns_are_read_one_after_the_other(tmp_path):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)
    for x, word in ((10, "stanga"), (110, "dreapta")):
        pdf.set_xy(x, 20)
        pdf.multi_cell(85, 5, " ".join(f"{word}{i}" for i in range(150)))
    pdf.output(tmp_path / "a.pdf")
    text = " ".join(b for s in read_document(tmp_path / "a.pdf") for b in s.body)
    assert text.index("stanga149") < text.index("dreapta0")


def test_unreadable_files(tmp_path):
    pdf = FPDF()
    pdf.add_page()
    pdf.rect(10, 10, 50, 50, style="F")
    pdf.output(tmp_path / "scan.pdf")
    locked = FPDF()
    locked.add_page()
    locked.set_font("Helvetica")
    locked.cell(text=LOREM)
    locked.set_encryption(owner_password="a", user_password="b")
    locked.output(tmp_path / "locked.pdf")
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / "old.ppt").write_bytes(b"x")
    (tmp_path / "x.exe").write_bytes(b"x")
    expected = {"scan.pdf": "scanned", "locked.pdf": "locked", "bad.pdf": "damaged", "old.ppt": "old_office", "x.exe": "unsupported"}
    for name, code in expected.items():
        with pytest.raises(UnreadableDocument, match=f"^{code}$"):
            read_document(tmp_path / name)


def test_powerpoint(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Introducere"
    slide.placeholders[1].text = "Primul punct\nAl doilea punct"
    slide.notes_slide.notes_text_frame.text = "Explicatie pe larg"
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Tabel"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    for i, value in enumerate(("Act", "Efect", "Directiva", "Indirect")):
        table.cell(i // 2, i % 2).text = value
    hidden = deck.slides.add_slide(deck.slide_layouts[1])
    hidden.shapes.title.text = "Ascuns"
    hidden._element.set("show", "0")
    deck.save(tmp_path / "a.pptx")
    first, second = read_document(tmp_path / "a.pptx")
    assert first.title == "Introducere"
    assert first.body == ["Primul punct", "Al doilea punct", Note("speaker_notes"), "Explicatie pe larg"]
    assert second.body == [Table([["Act", "Efect"], ["Directiva", "Indirect"]])]


def test_word(tmp_path):
    from docx import Document

    document = Document()
    document.add_heading("Capitolul 1", 1)
    document.add_paragraph("Un paragraf cu destul text pentru test.")
    document.save(tmp_path / "a.docx")
    sections = read_document(tmp_path / "a.docx")
    assert (sections[-1].title, sections[-1].body) == ("Capitolul 1", ["Un paragraf cu destul text pentru test."])


@pytest.mark.parametrize("text, encoding", [
    ("Știința și învățarea sunt esențiale.", "utf-8"),
    ("Învăţarea şi ştiinţa sunt esenţiale.", "cp1250"),
    ("Наука и обучение очень важны.", "cp1251"),
    ("Știința și învățarea sunt esențiale.", "utf-16"),
])
def test_text_encodings(tmp_path, text, encoding):
    (tmp_path / "a.txt").write_bytes(text.encode(encoding))
    assert read_document(tmp_path / "a.txt")[-1].body == [text]


def test_a_file_built_to_fill_the_memory_is_refused(tmp_path):
    import zipfile

    with zipfile.ZipFile(tmp_path / "bomb.docx", "w", zipfile.ZIP_DEFLATED) as archive:
        for n in range(6):
            archive.writestr(f"word/{n}.xml", bytes(50 * 1024 * 1024))
    assert (tmp_path / "bomb.docx").stat().st_size < 1024 * 1024
    with pytest.raises(UnreadableDocument, match="^too_big$"):
        read_document(tmp_path / "bomb.docx")
