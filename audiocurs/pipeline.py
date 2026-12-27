"""Document in, folder of MP3 files out."""

import json
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import tts
from .scan import ScanReader
from .extract import fix_characters, read_document
from .normalize import PHRASES, describe, detect_language, speakable
from .voices import BY_ID

CHARS_PER_MINUTE = 850  # measured on the Romanian samples
TARGET = {"auto": 10 * CHARS_PER_MINUTE, "one": 45 * CHARS_PER_MINUTE, "chapters": 20 * CHARS_PER_MINUTE}


@dataclass
class Part:
    title: str
    paragraphs: list = field(default_factory=list)  # (raw text, language)

    @property
    def size(self) -> int:
        return sum(len(t) for t, _ in self.paragraphs)


def plan_parts(sections, split: str, is_slides: bool, default_lang: str) -> list[Part]:
    """Group sections into listening-sized files."""
    pieces = []
    for number, section in enumerate(sections, 1):
        lang = default_lang
        paragraphs = [(section.title, lang)] if section.title else []
        if is_slides and not section.title:
            paragraphs.append((PHRASES[lang]["slide"].format(n=number), lang))
        for item in section.body:
            for text in describe(item, lang):
                paragraphs.append((text, detect_language(text, lang) if len(text) > 80 else lang))
        piece = Part(section.title)
        for paragraph in paragraphs:
            if piece.size and piece.size + len(paragraph[0]) > 1.4 * TARGET[split]:
                pieces.append(piece)
                piece = Part(section.title)
            piece.paragraphs.append(paragraph)
        if piece.paragraphs:
            pieces.append(piece)

    parts = []
    for piece in pieces:
        last = parts[-1] if parts else None
        join = last is not None and (
            split != "chapters" and last.size < 0.7 * TARGET[split] and last.size + piece.size < 1.4 * TARGET[split]
            or not last.title and last.size < CHARS_PER_MINUTE  # a short introduction joins the first chapter
        )
        if join:
            last.title = last.title or piece.title
            last.paragraphs += piece.paragraphs
        else:
            parts.append(piece)
    if len(parts) > 1 and split != "chapters" and parts[-1].size < 0.2 * TARGET[split]:
        parts[-2].paragraphs += parts.pop().paragraphs
    return parts


def safe_name(text: str, limit: int = 70) -> str:
    """A file name that works on Windows, macOS and Android."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", fix_characters(text))
    text = re.sub(r"\s+", " ", text).strip(" .")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].strip(" .,-")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", text):
        text += "_"
    return text or "Document"


def new_folder(root: Path, name: str) -> Path:
    for n in range(1, 1000):
        folder = root / (name if n == 1 else f"{name} ({n})")
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            continue
    raise RuntimeError("too many folders with the same name")


def tag(path: Path, title: str, album: str, number: int, total: int):
    from mutagen.id3 import ID3, TALB, TIT2, TPE1, TRCK

    tags = ID3()
    tags.add(TIT2(encoding=3, text=title))
    tags.add(TALB(encoding=3, text=album))
    tags.add(TPE1(encoding=3, text="AudioCurs"))
    tags.add(TRCK(encoding=3, text=f"{number}/{total}"))
    tags.save(path, v2_version=3)


def convert(path: Path, output_root: Path, choice: dict, *, name: str | None = None, offline_only: bool = False,
            use_model: bool = False, on_progress=None, on_part=None, cancelled=None) -> dict:
    """Convert one document.

    on_progress(fraction, text) reports progress and on_part(file, title, minutes) each finished MP3.
    If the online voice fails, that part and the following ones use the offline voice, so the voice never changes
    in the middle of a file.
    """
    name = Path(name or path.name).stem
    report = on_progress or (lambda *_: None)
    report(0, "reading")
    position = [0, 0]

    def reading_scan(done, total):
        position[:] = done, total
        report(0.5 * done / total, f"reading scanned page {done + 1} of {total}")
        if cancelled and cancelled():
            raise tts.Cancelled

    with ScanReader(path, use_model, lambda: reading_scan(*position)) as scans:
        sections = read_document(path, scans, reading_scan)
    if scans.summary():  # reading took the first half of the work
        everything = report

        def report(fraction, text):
            everything(0.5 + 0.5 * fraction, text)

    sample = " ".join(t for s in sections for t in [s.title, *(b for b in s.body if isinstance(b, str))])
    lang = detect_language(sample[:20000])
    parts = plan_parts(sections, choice["split"], path.suffix.lower() == ".pptx", lang)
    folder = new_folder(output_root, safe_name(name))
    try:
        return _speak_parts(parts, folder, name, lang, choice, offline_only, report, on_part, cancelled, scans.summary())
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)  # no half-finished lessons
        raise


def _speak_parts(parts, folder, name, lang, choice, offline_only, report, on_part, cancelled, scan) -> dict:
    total_size = sum(p.size for p in parts) or 1
    online_voice, offline_voice = BY_ID[choice["online"]], BY_ID[choice["offline"]]
    use_online = choice["prefer_online"] and not offline_only
    files, finished, fell_back = [], 0, False
    for n, part in enumerate(parts, 1):
        intro = [(PHRASES[lang]["part"].format(n=n, total=len(parts)), lang)] if len(parts) > 1 else []
        if n == 1:
            intro.insert(0, (name.replace("_", " ") + ".", lang))

        def spoken(spell_numbers):
            cleaned = [(speakable(t, lg, spell_numbers), lg) for t, lg in intro + part.paragraphs]
            return [(t, lg) for t, lg in cleaned if t]

        def progress(fraction, base=finished, size=part.size, current=n):
            report((base + fraction * size) / total_size, f"part {current}/{len(parts)}")

        progress(0)
        audio = None
        if use_online:
            try:
                audio = tts.speak_online(spoken(False), online_voice, lang, progress, cancelled)
            except tts.OnlineUnavailable:
                use_online, fell_back = False, True
        engine = "online" if audio else "offline"
        audio = audio or tts.offline.speak(spoken(True), offline_voice, progress, cancelled)

        title = part.title or name
        file = folder / f"{n:02d} - {safe_name(title, 60)}.mp3"
        file.write_bytes(audio)
        tag(file, f"{n:02d} - {title}", name, n, len(parts))
        kbps = 48 if engine == "online" else tts.MP3_KBPS
        minutes = round(len(audio) * 8 / kbps / 1000 / 60, 1)
        files.append({"file": file.name, "title": title, "minutes": minutes, "engine": engine})
        finished += part.size
        if on_part:
            on_part(file, title, minutes)

    result = {"name": name, "folder": folder.name, "lang": lang, "files": files, "fell_back": fell_back, "scan": scan, "finished": time.time()}
    (folder / ".audiocurs.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    report(1, "done")
    return result
