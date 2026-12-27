"""Read PDF, PowerPoint, Word and text files into titled sections of paragraphs."""

import re
import statistics
import unicodedata
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

SUPPORTED = (".pdf", ".pptx", ".docx", ".txt", ".md")
# Documents can come from outside, so refuse ones built to exhaust the computer.
MAX_FILE = 300 * 1024 * 1024
MAX_TEXT_FILE = 20 * 1024 * 1024
MAX_UNPACKED_XML = 250 * 1024 * 1024
MAX_PAGES = 2000


class Cancelled(Exception):
    pass


class UnreadableDocument(Exception):
    """The document can't be converted. The message is a code explained by MESSAGES."""


MESSAGES = {
    "unsupported": {
        "en": "This file type isn't supported. Use PDF, PPTX, DOCX or TXT.",
        "ro": "Acest tip de fișier nu este acceptat. Folosește PDF, PPTX, DOCX sau TXT.",
    },
    "old_office": {
        "en": "This is an old Office format. Open it and save it as .pptx or .docx, then try again.",
        "ro": "Este un format Office vechi. Salvează-l ca .pptx sau .docx și încearcă din nou.",
    },
    "scanned": {
        "en": "This file has only images, and no text in them could be read clearly enough.",
        "ro": "Fișierul conține doar imagini, iar textul din ele nu a putut fi citit destul de clar.",
    },
    "locked": {
        "en": "This PDF is protected with a password. Remove the password and try again.",
        "ro": "Acest PDF este protejat cu parolă. Elimină parola și încearcă din nou.",
    },
    "too_big": {
        "en": "This file is too big to convert. Split it into smaller files.",
        "ro": "Fișierul este prea mare. Împarte-l în fișiere mai mici.",
    },
    "damaged": {
        "en": "This file couldn't be opened. It may be damaged or incomplete.",
        "ro": "Fișierul nu a putut fi deschis. Poate fi deteriorat sau incomplet.",
    },
}


@dataclass
class Table:
    rows: list[list[str]]


@dataclass
class Section:
    title: str = ""
    body: list = field(default_factory=list)  # str paragraphs, Table objects and Note markers


@dataclass(frozen=True)
class Note:
    """Something the listener should be told; worded later, in the document's language."""

    kind: str  # a key of PHRASES in normalize.py
    page: int = 0


def read_document(path: Path, scans=None, on_scan=None) -> list[Section]:
    """scans is a ScanReader for pages without text; on_scan(done, total) reports its progress."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".ppt", ".doc"):
        raise UnreadableDocument("old_office")
    if ext not in SUPPORTED:
        raise UnreadableDocument("unsupported")
    _check_size(path, ext)
    reader = {".pdf": lambda p: _read_pdf(p, scans, on_scan), ".pptx": _read_pptx, ".docx": _read_docx}.get(ext, _read_text)
    try:
        sections = reader(path)
    except (UnreadableDocument, Cancelled):
        raise
    except Exception as exc:
        if "password" in type(exc).__name__.lower() or "password" in repr(exc).lower():
            raise UnreadableDocument("locked") from exc
        raise UnreadableDocument("damaged") from exc
    sections = [s for s in sections if s.title or s.body]
    letters = sum(
        c.isalpha() for s in sections for p in [s.title, *s.body] for c in _plain(p)
    )
    if letters < 20:
        raise UnreadableDocument("scanned" if ext in (".pdf", ".pptx") else "damaged")
    return sections


def _check_size(path: Path, ext: str):
    size = path.stat().st_size
    if size > (MAX_TEXT_FILE if ext in (".txt", ".md") else MAX_FILE):
        raise UnreadableDocument("too_big")
    if ext in (".pptx", ".docx"):
        try:
            with zipfile.ZipFile(path) as archive:
                unpacked = sum(i.file_size for i in archive.infolist() if i.filename.endswith((".xml", ".rels")))
        except zipfile.BadZipFile as exc:
            raise UnreadableDocument("damaged") from exc
        if unpacked > MAX_UNPACKED_XML:
            raise UnreadableDocument("too_big")


def _plain(item) -> str:
    if isinstance(item, Table):
        return " ".join(c for row in item.rows for c in row)
    return item if isinstance(item, str) else ""


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


# ---------------------------------------------------------------- Characters

CHARACTERS = str.maketrans({
    "ş": "ș", "ţ": "ț", "Ş": "Ș", "Ţ": "Ț",  # old cedilla letters used by many Romanian files
    "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl",
    "\u00ad": "", "\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "", "\u2060": "",
    "\u00a0": " ", "\u2007": " ", "\u2009": " ", "\u202f": " ", "\t": " ",
    "„": '"', "“": '"', "”": '"', "«": '"', "»": '"', "‟": '"', "″": '"',
    "’": "'", "‘": "'", "‚": "'", "′": "'", "‑": "-", "‐": "-", "−": "-", "―": "—", "…": "...",
})


def fix_characters(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(CHARACTERS)
    # Some PDFs store "s + detached comma" instead of ș.
    text = re.sub(r"([sStT])\s?[\u0326\u0327]", lambda m: dict(s="ș", S="Ș", t="ț", T="Ț")[m[1]], text)
    return "".join(c if c.isprintable() else " " for c in text)


# ---------------------------------------------------------------- PDF

BULLET = re.compile(r"^\s*(?:[•●○▪■□◦‣∙·➢➤✓❖*\uf000-\uf0ff]|[-–—](?=\s)|\(?(?:\d{1,2}|[a-zA-Z])[.)](?=\s))\s*")
PAGE_NUMBER = re.compile(
    r"^(?:pagina|page|pag\.?|p\.|стр\.?|страница)?\s*[|:\-–]?\s*\d{1,4}\s*(?:(?:/|din|of|из)\s*\d{1,4})?\s*[|\-–]?$",
    re.I,
)
# Romanian words that keep their hyphen when a line breaks right after it (într-un, să-și, l-a ...).
HYPHENATED = set("într dintr printr să nu s m te v i l n le ne ce de mi ți și c ca că va ar am ai a au o dă fă ex non".split())


@dataclass
class Line:
    text: str
    page: int
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    bold: bool
    column: str
    scan: str = ""  # "words" or "text" when the line comes from a scanned page
    heading: bool = False


def _read_pdf(path: Path, scans, on_scan) -> list[Section]:
    import pdfplumber

    pages, outline, scanned = [], set(), []
    with pdfplumber.open(path) as pdf:
        try:
            outline = {_key(_squash(o[1])) for o in pdf.doc.get_outlines()} - {""}
        except Exception:  # many PDFs simply have no outline
            pass
        if len(pdf.pages) > MAX_PAGES:
            raise UnreadableDocument("too_big")
        for number, page in enumerate(pdf.pages):
            pages.append(_page_items(page.dedupe_chars(), number))
            if scans and _is_scan(page, pages[-1][0]):
                scanned.append(number)
            page.close()
    if scanned:
        scans.prepare(scanned)
    for done, number in enumerate(scanned):
        if on_scan:
            on_scan(done, len(scanned))
        pages[number] = (_scanned_items(*scans.read(number), number), pages[number][1])
    if scanned:
        pages[0][0].insert(0, Note("scanned"))
    height = [h for _, h in pages]
    items = _drop_running_headers([p for p, _ in pages], height)
    return _build_sections(items, outline)


def _is_scan(page, items) -> bool:
    """A page that is one big picture, with no text or with the useless text some scanners add."""
    pictures = sum((i["x1"] - i["x0"]) * (i["bottom"] - i["top"]) for i in page.images)
    if pictures < 0.35 * page.width * page.height:
        return False
    text = " ".join(_plain(i) if isinstance(i, Table) else i.text for i in items)
    if sum(c.isalpha() for c in text) < 25:
        return True
    from .scan import real_words

    return pictures > 0.8 * page.width * page.height and real_words(text)[1] < 0.8


HEADING = re.compile(r"^(?:(?:\d{1,2}\.)+(?:\d{1,2})?|[IVX]{1,5}\.|(?:capitolul|chapter|глава)\s+[\dIVX]+\.?)\s+\S", re.I)


def _looks_like_heading(text: str) -> bool:
    return bool(HEADING.match(text)) and len(text) < 110 and text[-1] not in ".,;:"


def _scanned_items(kind: str, content, number: int):
    if kind == "blank":
        return []
    if kind == "unreadable":
        return [Note("page_unreadable", number + 1)]
    if kind == "text":
        return _model_items(content, number)
    width = max(w["x1"] for w in content)
    lines = [_to_line(row, number, column) for row, column in _reading_order(content, width)]
    margin = max(ln.x1 for ln in lines)
    for line in lines:
        line.scan = "words"
        line.heading = _looks_like_heading(line.text) and line.x1 < 0.9 * margin
    return [ln for ln in lines if ln.text] + ([Note("table_lost")] if kind == "table_lost" else [])


def _model_items(text: str, number: int):
    """The AI model writes one paragraph per line and table rows with | or wide gaps between the cells."""
    from .scan import UNCONFIRMED, is_table_row

    items, rows = [], []

    def flush():
        if len(rows) >= 2:
            width = max(map(len, rows))
            items.append(Note("table_ai"))
            items.append(Table([r + [""] * (width - len(r)) for r in rows]))
        else:
            items.extend(paragraph(" ".join(r)) for r in rows)
        rows.clear()

    def paragraph(content, heading=False):
        return Line(content, number, 0, 0, len(items) * 20.0, len(items) * 20.0 + 10, 11, False, "model", "text",
                    heading or _looks_like_heading(content))

    for raw in text.split("\n"):
        if raw == UNCONFIRMED:
            flush()
            items.append(Note("part_unconfirmed", number + 1))
            continue
        line = re.sub(r"\*\*|__|`", "", raw).strip().replace("[...]", "").strip()
        if re.fullmatch(r"[|\s:+-]*", line):
            continue  # blank, or the line under a table header
        cells = [_squash(c) for c in (line.strip("|").split("|") if "|" in line else re.split(r"\s{3,}|\t+", line))]
        if is_table_row(line) and len(cells) >= 2 and not BULLET.match(line):
            rows.append(cells)
            continue
        flush()
        items.append(paragraph(_squash(line.lstrip("# ")), line.startswith("#")))
    flush()
    return [i for i in items if not isinstance(i, Line) or i.text]


def _page_items(page, number: int):
    """All lines and tables on a page, in reading order."""
    tables = []
    unshaded = page.filter(lambda o: not _is_shading(o))
    for found in unshaded.find_tables() or page.find_tables():
        rows = _tidy_table([[_squash(c) for c in row] for row in found.extract()])
        if len(rows) >= 2 and len(rows[0]) >= 2:
            tables.append((found.bbox, Table(rows)))

    def in_table(word):
        x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
        return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b, _ in tables)

    words = [
        w
        for w in page.extract_words(extra_attrs=["size", "fontname"], x_tolerance_ratio=0.15)
        if not in_table(w)
    ]
    lines = [_to_line(r, number, column) for r, column in _reading_order(words, page.width)]
    items = [line for line in lines if line.text]
    for bbox, table in tables:
        at = next((i for i, it in enumerate(items) if isinstance(it, Line) and it.top >= bbox[1]), len(items))
        items.insert(at, table)
    return items, page.height


def _is_shading(obj) -> bool:
    """Filled boxes behind the text look like cell borders but aren't."""
    return (
        obj["object_type"] == "rect" and obj["width"] > 2 and obj["height"] > 2
        and obj.get("fill") and not obj.get("stroke")
    )


def _tidy_table(rows):
    """Undo phantom cells: Word often exports one table cell as several narrow ones."""
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    merged = []
    for row in rows:
        filled = sum(map(bool, row))
        if merged and not row[0] and filled <= max(1, len(row) // 2):
            merged[-1] = [_squash(f"{a} {b}") for a, b in zip(merged[-1], row)]
        else:
            merged.append(row)
    # A column without a header belongs to the header on its left.
    owner, owners = 0, []
    for i, cell in enumerate(merged[0]):
        owner = i if cell or i == 0 else owner
        owners.append(owner)
    keep = sorted(set(owners))
    return [
        [_squash(" ".join(c for c, o in zip(row, owners) if o == k)) for k in keep] for row in merged
    ]


def _rows(words) -> list[list[dict]]:
    rows = []
    for w in sorted(words, key=lambda w: (w["top"] + w["bottom"]) / 2):
        mid = (w["top"] + w["bottom"]) / 2
        if rows and abs(mid - rows[-1][0]) < 0.45 * (w["bottom"] - w["top"]):
            rows[-1][1].append(w)
        else:
            rows.append((mid, [w]))
    return [sorted(r, key=lambda w: w["x0"]) for _, r in rows]


def _reading_order(words, width):
    """Rows from top to bottom, or column by column when the page has two columns."""
    rows = _rows(words)
    best = None
    for x in range(int(width * 0.35), int(width * 0.65), 3):
        crossing = [any(w["x0"] < x + 4 and w["x1"] > x - 4 for w in r) for r in rows]
        both = sum(
            not c and r[0]["x1"] <= x and r[-1]["x0"] >= x for r, c in zip(rows, crossing)
        )
        if both >= 8 and both >= 0.5 * len(rows) and (best is None or sum(crossing) < sum(best[1])):
            best = (x, crossing)
    if not best:
        return [(r, "full") for r in rows]
    x, crossing = best
    ordered, left, right = [], [], []
    for row, crosses in [*zip(rows, crossing), (None, True)]:
        if crosses:
            ordered += [(r, "left") for r in _rows(left)] + [(r, "right") for r in _rows(right)]
            ordered += [(row, "full")] if row else []
            left, right = [], []
        else:
            for w in row:
                (left if w["x1"] <= x else right).append(w)
    return ordered


def _to_line(row, number, column) -> Line:
    size = statistics.median(w["size"] for w in row for _ in w["text"])
    text, previous = "", None
    if row[0]["text"] in ("o", "§", "Ø", "ü", "Ü", "v", "q") and re.search(r"courier|wingding|symbol", row[0]["fontname"], re.I):
        row = [{**row[0], "text": "•"}, *row[1:]]  # bullets drawn with a symbol font
    for w in row:
        if w["size"] < 0.75 * size and w["text"].strip("[](),.*").isdigit():
            continue  # footnote marker
        if previous is not None and w["x0"] - previous > 0.12 * size:
            text += " "
        text += w["text"]
        previous = w["x1"]
    bold = all(re.search(r"bold|black|heavy|semib", w["fontname"], re.I) for w in row)
    return Line(
        _squash(text), number, row[0]["x0"], row[-1]["x1"],
        min(w["top"] for w in row), max(w["bottom"] for w in row), size, bold, column,
    )


def _drop_running_headers(pages, heights):
    """Remove letterheads, footers and page numbers: text repeated at the same spot on most pages."""
    seen, wordings = defaultdict(dict), defaultdict(set)
    lines = [it for items in pages for it in items if isinstance(it, Line) and not it.scan]
    usual = statistics.median(ln.size for ln in lines for _ in ln.text) if lines else 0
    for ln in lines:
        key = re.sub(r"\d+", "#", ln.text)
        seen[key].setdefault(ln.page, ln.top)
        wordings[key].add((ln.text, ln.size > 1.1 * usual))
    repeated = {}
    if len(pages) > 1:
        for text, tops in seen.items():
            if len(wordings[text]) > 1 and any(large for _, large in wordings[text]):
                continue  # "Capitolul 1", "Capitolul 2": titles that differ only in their number
            middle = statistics.median(tops.values())
            near = sum(abs(t - middle) < 8 for t in tops.values())
            if near >= max(2, 0.6 * len(pages)):
                repeated[text] = middle

    letterheads = _scanned_headers(pages)
    kept = []
    for n, items in enumerate(pages):
        for it in items:
            if isinstance(it, Line) and it.scan:
                if id(it) in letterheads:
                    continue
            elif isinstance(it, Line):
                top = repeated.get(re.sub(r"\d+", "#", it.text))
                if top is not None and abs(it.top - top) < 8:
                    continue
                edge = it.top < 0.1 * heights[n] or it.bottom > 0.9 * heights[n]
                if edge and PAGE_NUMBER.match(it.text):
                    continue
            kept.append(it)
    return kept


def _scanned_headers(pages) -> set[int]:
    """Letterheads on scans: nearly the same text near the edge of the neighbouring pages."""
    from .scan import real_words

    edges = {}
    for n, items in enumerate(pages):
        lines = [i for i in items if isinstance(i, Line) and i.scan]
        if lines:
            edges[n] = lines[:9] + lines[9:][-8:]

    def same(a: str, b: str) -> bool:
        return min(len(a), len(b)) > 0.6 * max(len(a), len(b)) and SequenceMatcher(None, a, b).ratio() > 0.78

    drop, header_words = set(), set()
    for n, lines in edges.items():
        neighbours = [edges[m] for m in range(n - 3, n + 4) if m != n and m in edges]
        for position, line in enumerate(lines):
            text = re.sub(r"\d+", "#", line.text.lower())
            matches = sum(any(same(text, re.sub(r"\d+", "#", o.text.lower())) for o in other) for other in neighbours)
            logo = line.scan == "words" and position < 9 and not line.heading and real_words(line.text)[1] == 0 and len(line.text) < 30
            if PAGE_NUMBER.match(line.text) or logo or (matches and matches >= 0.5 * len(neighbours)):
                drop.add(id(line))
                if matches:
                    header_words.update(re.findall(r"\w{2,}", line.text.lower()))
    for lines in edges.values():  # pieces of the same letterhead, cut up differently on this page
        for line in lines:
            words = re.findall(r"\w{2,}", line.text.lower())
            if words and not line.heading and sum(w in header_words for w in words) >= 0.6 * len(words):
                drop.add(id(line))
    return drop


def _key(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).lower()
    return "".join(c for c in text if c.isalnum())


def _build_sections(items, outline) -> list[Section]:
    if not any(isinstance(i, Line) for i in items):
        return [Section(body=[i for i in items])]
    placed = [i for i in items if isinstance(i, Line) and i.scan != "text"]
    lines = placed or [Line("text", 0, 0, 100, 0, 11, 11, False, "model")]  # everything came from the AI model
    body_size = statistics.median(ln.size for ln in lines for _ in range(len(ln.text)))
    margin = {}
    for column in {ln.column for ln in lines}:
        ends = sorted(ln.x1 for ln in lines if ln.column == column)
        margin[column] = ends[int(0.95 * (len(ends) - 1))]
    gaps = [
        b.top - a.bottom for a, b in zip(lines, lines[1:])
        if a.page == b.page and 0 <= b.top - a.bottom < 2 * a.size
    ]
    usual_gap = statistics.median(gaps) if gaps else 2
    use_outline = len(outline & {_key(ln.text) for ln in lines}) >= 2

    def heading_at(i) -> int:
        """How many lines starting at i form a heading (0 when it isn't one)."""
        first = items[i]
        if first.scan:
            return int(first.heading)
        if use_outline:
            joined = ""
            for n, it in enumerate(items[i : i + 3], 1):
                if not isinstance(it, Line):
                    break
                joined += _key(it.text)
                if joined in outline:
                    return n
            return 0
        looks = first.size >= 1.12 * body_size or (first.bold and first.x1 < margin[first.column] - 20)
        if not looks or len(first.text) > 140 or first.text[-1] in ".,;:" or not re.search(r"[^\W\d_]{2}", first.text):
            return 0
        n = 1
        while (
            i + n < len(items) and n < 3 and isinstance(items[i + n], Line)
            and items[i + n].page == first.page
            and abs(items[i + n].size - first.size) < 0.3 and items[i + n].bold == first.bold
            and items[i + n].top - items[i + n - 1].bottom < 0.8 * first.size
            and not BULLET.match(items[i + n].text)
        ):
            n += 1
        return n

    sections, current, previous, i = [Section()], "", None, 0

    def flush():
        nonlocal current
        if current:
            sections[-1].body.append(current)
        current = ""

    while i < len(items):
        it = items[i]
        if isinstance(it, Note):
            flush()
            sections[-1].body.append(it)
            previous, i = None, i + 1
            continue
        if isinstance(it, Table):
            flush()
            last = sections[-1].body[-1] if sections[-1].body else None
            if isinstance(last, Table) and previous is None and len(last.rows[0]) == len(it.rows[0]):
                last.rows += it.rows[1:] if it.rows[0] == last.rows[0] else it.rows  # continues from last page
            else:
                sections[-1].body.append(it)
            previous, i = None, i + 1
            continue
        n = heading_at(i)
        if n:
            flush()
            sections.append(Section(" ".join(x.text for x in items[i : i + n])))
            previous, i = None, i + n
            continue
        if previous is not None and _new_paragraph(previous, it, margin.get(previous.column, 0), usual_gap):
            flush()
        current = _join(current, it.text)
        previous, i = it, i + 1
    flush()
    return sections


def _new_paragraph(a: Line, b: Line, right: float, usual_gap: float) -> bool:
    if BULLET.match(b.text) or abs(a.size - b.size) > 1.2:
        return True
    ended = a.text[-1] in ".!?:;…"
    if b.scan == "text":
        return (ended and a.text[-1] != ":") or not b.text[0].islower()
    if a.page != b.page or b.top < a.top:  # new page or next column
        return ended and not b.text[0].islower()
    if b.top - a.bottom > max(1.8 * usual_gap, usual_gap + 3):
        return True
    # The next word would have fitted on this line, so the author ended the paragraph here.
    next_word = len(b.text.split()[0]) * 0.5 * a.size
    return not b.text[0].islower() and a.x1 + next_word < right - 2.5 * a.size


def _join(current: str, new: str) -> str:
    if not current:
        return new
    if re.search(r"https?://\S*[-/=&?.]$", current):
        return current + new  # a link broken over two lines
    if current.endswith("\u00ad"):
        return current[:-1] + new
    if current.endswith("-") and new[0].islower():
        before = re.split(r"[\s\-(„\"]", current[:-1])[-1].lower()
        return current + new if before in HYPHENATED else current[:-1] + new
    return f"{current} {new}"


# ---------------------------------------------------------------- PowerPoint

def _read_pptx(path: Path) -> list[Section]:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

    skip = {PP_PLACEHOLDER.SLIDE_NUMBER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER}

    def walk(shapes):
        for s in sorted(shapes, key=lambda s: ((s.top or 0) // 150000, s.left or 0)):
            if s.shape_type == MSO_SHAPE_TYPE.GROUP:
                yield from walk(s.shapes)
            elif not (s.is_placeholder and s.placeholder_format.type in skip):
                yield s

    sections = []
    for slide in Presentation(str(path)).slides:
        if slide._element.get("show") == "0":
            continue  # hidden slide
        title = slide.shapes.title
        section = Section(_squash(title.text_frame.text) if title is not None else "")
        pictures = 0
        for shape in walk(slide.shapes):
            if title is not None and shape.shape_id == title.shape_id:
                continue
            if shape.has_text_frame:
                section.body += [t for p in shape.text_frame.paragraphs if (t := _squash(p.text))]
            elif getattr(shape, "has_table", False) and shape.has_table:
                section.body.append(Table([[_squash(c.text) for c in r.cells] for r in shape.table.rows]))
            elif getattr(shape, "has_chart", False) and shape.has_chart:
                section.body.append(Note("chart"))
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                pictures += 1
        if pictures and not section.body:
            section.body.append(Note("image_only"))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = [t for p in slide.notes_slide.notes_text_frame.paragraphs if (t := _squash(p.text))]
            if notes:
                section.body += [Note("speaker_notes"), *notes]
        sections.append(section)
    return sections


# ---------------------------------------------------------------- Word and text

def _read_docx(path: Path) -> list[Section]:
    from docx import Document
    from docx.table import Table as DocxTable

    sections = [Section()]
    for block in Document(str(path)).iter_inner_content():
        if isinstance(block, DocxTable):
            rows = [[_squash(c.text) for c in r.cells] for r in block.rows]
            rows = [r for r in rows if any(r)]
            if len(rows) >= 2 and len(rows[0]) >= 2:
                sections[-1].body.append(Table(rows))
            else:
                sections[-1].body += [c for r in rows for c in dict.fromkeys(r) if c]
            continue
        text = _squash(block.text)
        if not text:
            continue
        if re.match(r"(Heading|Title)", block.style.name if block.style else ""):
            sections.append(Section(text))
        else:
            sections[-1].body.append(text)
    return sections


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Old Windows files. Russian text is mostly non-ASCII letters, Romanian has only a few.
        high = sum(b >= 0xC0 for b in data)
        low = sum(65 <= b <= 90 or 97 <= b <= 122 for b in data)
        return data.decode("cp1251" if high > low else "cp1250", errors="replace")


def _read_text(path: Path) -> list[Section]:
    text = _decode(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[*_`]{2,}", "", text)
    blocks = re.split(r"\n\s*\n", text) if re.search(r"\n\s*\n", text) else text.split("\n")
    sections = [Section()]
    for block in blocks:
        lines = [ln for ln in map(str.strip, block.split("\n")) if ln]
        if not lines:
            continue
        head = lines[0]
        marked = head.startswith("#")
        numbered = re.match(r"^(?:\d+(?:\.\d+)*\.?|capitolul|chapter|глава)\s+\S", head, re.I)
        if marked or (len(head) < 100 and head[-1] not in ".,;:!?" and (numbered or head.isupper()) and len(lines) == 1):
            sections.append(Section(head.lstrip("# ").strip()))
            lines = lines[1:]
        current = ""
        for ln in lines:
            if current and BULLET.match(ln):
                sections[-1].body.append(current)
                current = ""
            current = _join(current, ln)
        if current:
            sections[-1].body.append(current)
    return sections
