"""The fast reader for one scanned page (Tesseract, included in PyMuPDF).

It runs as its own short program: now and then Tesseract needs minutes for a noisy page, and a separate program can be stopped.
Usage: python -m audiocurs.ocr_worker FILE PAGE words LANGUAGE SCALE   prints JSON
       python -m audiocurs.ocr_worker FILE PAGE picture                prints a JPEG
"""

import json
import sys
from pathlib import Path

import numpy as np
import pymupdf

OCR_DATA = Path(__file__).parent / "ocr_data"


def picture(page, longest_side: float):
    zoom = longest_side / max(page.rect.width, page.rect.height)
    return page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)


def scanned_size(page) -> float:
    """Longest side of the page in the scan's own pixels. Enlarging a noisy scan can slow Tesseract down a hundredfold."""
    density = [i["width"] / (i["bbox"][2] - i["bbox"][0]) for i in page.get_image_info() if i["bbox"][2] - i["bbox"][0] > 0.3 * page.rect.width]
    return min(2340, max(1200, max(density, default=2.5) * max(page.rect.width, page.rect.height)))


def grey_picture(page) -> np.ndarray:
    grey = pymupdf.Pixmap(pymupdf.csGRAY, picture(page, 1170))
    return np.frombuffer(grey.samples, np.uint8).reshape(grey.h, grey.stride)[:, : grey.w].astype(int)


def is_blank(grey: np.ndarray) -> bool:
    return bool((np.abs(grey[:-6] - grey[6:]) > 35).mean() < 0.0008)


def ruled_lines(grey: np.ndarray) -> int:
    """Count long horizontal lines. Text pages have one or two, tables have many."""
    line = np.zeros(grey.shape, bool)
    line[4:-4] = (grey[:-8] - grey[4:-4] > 28) & (grey[8:] - grey[4:-4] > 28)
    line[1:-1] |= line[:-2] | line[2:]  # a slightly crooked scan
    length = grey.shape[1] // 9
    total = np.cumsum(np.pad(line.astype(int), ((0, 0), (1, 0))), axis=1)
    rows = np.flatnonzero(((total[:, length:] - total[:, :-length]) == length).any(axis=1))
    return 0 if rows.size == 0 else 1 + int((np.diff(rows) > 6).sum())


def read_words(page, language: str, scale: float) -> list[dict]:
    """Words with their positions, in the same form pdfplumber gives them."""
    image = picture(page, scanned_size(page) * scale)
    image.set_dpi(200, 200)
    with pymupdf.open("pdf", image.pdfocr_tobytes(language=language, tessdata=str(OCR_DATA))) as document:
        found = document[0].get_text("words")
        back = page.rect.width / document[0].rect.width
    if not found:
        return []
    size = float(np.median([w[3] - w[1] for w in found])) * back * 0.8
    return [
        {"x0": w[0] * back, "x1": w[2] * back, "top": w[1] * back, "bottom": w[3] * back, "text": w[4], "size": size, "fontname": "scan"}
        for w in found
    ]


def main():
    file, number, task, *rest = sys.argv[1:]
    page = pymupdf.open(file)[int(number)]
    if task == "picture":
        sys.stdout.buffer.write(picture(page, 1800).tobytes("jpeg", jpg_quality=88))
        return
    grey = grey_picture(page)
    blank = is_blank(grey)
    words = [] if blank else read_words(page, rest[0], float(rest[1]))
    print(json.dumps({"blank": blank, "table": ruled_lines(grey) >= 4, "words": words}))


if __name__ == "__main__":
    main()
