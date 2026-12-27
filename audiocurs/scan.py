"""Read scanned pages: a fast reader first, and a local AI model only for pages it can't read well.

The AI model is far better on bad photos, but slow, and a language model can invent believable text. So it is used only
when needed, its answer is compared with what the fast reader saw, and the listener is told that the document is a scan.
"""

import atexit
import base64
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import httpx

from .extract import fix_characters

log = logging.getLogger("audiocurs")
GOOD = 0.90  # share of real words on a well-read page; measured: good pages 0.91-0.93, bad ones 0.83-0.87
ACCEPTABLE = 0.80  # below this, saying nothing is better than reading nonsense aloud


def real_words(text: str) -> tuple[int, float]:
    """How many longer words there are, and which share of them exists in Romanian, English or Russian."""
    from wordfreq import zipf_frequency

    words = [w.lower() for w in re.findall(r"[^\W\d_]{4,}", text)]
    known = sum(any(zipf_frequency(w, lang) > 0 for lang in ("ro", "en", "ru")) for w in words)
    return len(words), known / len(words) if words else 0.0


# ---------------------------------------------------------------- Fast reader

FAST_LIMIT = 60  # seconds for one page; normal pages take about 7


def _worker(path: Path, number: int, *task: str) -> bytes:
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    command = [sys.executable, "-W", "ignore", "-m", "audiocurs.ocr_worker", str(path), str(number), *task]
    return subprocess.run(command, capture_output=True, timeout=FAST_LIMIT, check=True, **flags).stdout


def fast_read(path: Path, number: int, language: str = "ron") -> dict:
    """{"blank": bool, "table": bool, "words": [...]}. A page that takes too long is tried once more, smaller."""
    for scale in ("1", "0.7"):
        try:
            return json.loads(_worker(path, number, "words", language, scale))
        except subprocess.TimeoutExpired:
            log.warning("Page %d: the fast reader took too long", number + 1)
        except (subprocess.CalledProcessError, ValueError) as exc:
            log.warning("Page %d: the fast reader failed: %s", number + 1, getattr(exc, "stderr", b"")[-300:])
    return {"blank": False, "table": False, "words": []}


def _joined(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words)


# ---------------------------------------------------------------- AI model (Ollama)

OLLAMA = "http://127.0.0.1:11434"
# (model, memory it needs in GB, download size). The largest one that fits is used.
MODELS = [("qwen3-vl:8b-instruct", 7.5, "6.1 GB"), ("qwen3-vl:4b-instruct", 5.0, "3.3 GB")]
PROMPT = (
    "Transcribe all the text in this scanned page exactly as printed, in reading order. The text is in Romanian, English or Russian: "
    "keep every diacritic (ă â î ș ț). Do not translate, correct, summarise or add anything. Write each table row on one line with "
    "| between the cells. If a word is unreadable write [...]. If the page has no text, write [...]. Output only the text."
)


class ModelProblem(Exception):
    pass


@lru_cache(maxsize=1)
def graphics_memory_gb() -> float:
    """Memory an AI model can use: shared memory on a Mac, the graphics card's own memory on Windows."""
    try:
        if sys.platform == "darwin":
            total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, check=True).stdout)
            return total / 2**30 * 0.7
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        cards = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, check=True, **flags
        ).stdout.split()
        return max(int(c) for c in cards) / 1024
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0


def best_model():
    return next((m for m in MODELS if m[1] <= graphics_memory_gb()), None)


def _ollama_program() -> str | None:
    usual = [
        "/Applications/Ollama.app/Contents/Resources/ollama", "/opt/homebrew/bin/ollama", "/usr/local/bin/ollama",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"),
    ]
    return shutil.which("ollama") or next((p for p in usual if os.path.isfile(p)), None)


class AiModel:
    def __init__(self):
        self._server = None
        self._lock = threading.Lock()
        self.download_percent: int | None = None
        self.problem = ""

    def status(self) -> dict:
        best = best_model()
        state = "ready"
        if best is None:
            state = "too_small"
        elif _ollama_program() is None:
            state = "no_ollama"
        elif self.download_percent is not None:
            state = "downloading"
        elif not self._downloaded(best[0]):
            state = "not_downloaded"
        return {"state": state, "model": best and best[0], "size": best and best[2], "percent": self.download_percent, "problem": self.problem}

    @staticmethod
    def _downloaded(model: str) -> bool:
        root = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
        return (root / "manifests" / "registry.ollama.ai" / "library" / Path(*model.split(":"))).is_file()

    def _start_server(self):
        """Use the Ollama that is running, or start it and stop it again with this app."""
        def answers():
            try:
                return httpx.get(f"{OLLAMA}/api/version", timeout=3).is_success
            except httpx.HTTPError:
                return False

        with self._lock:
            if answers():
                return
            program = _ollama_program()
            if program is None:
                raise ModelProblem("Ollama is not installed")
            flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
            self._server = subprocess.Popen([program, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
            atexit.register(self._server.terminate)
            for _ in range(40):
                time.sleep(0.5)
                if answers():
                    return
            raise ModelProblem("Ollama didn't start")

    def download(self):
        if self.status()["state"] != "not_downloaded":
            return
        self.download_percent, self.problem = 0, ""
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        try:
            self._start_server()
            with httpx.stream("POST", f"{OLLAMA}/api/pull", json={"model": best_model()[0]}, timeout=httpx.Timeout(300)) as reply:
                for line in reply.iter_lines():
                    news = json.loads(line)
                    if "error" in news:
                        raise ModelProblem(news["error"])
                    if news.get("total", 0) > 50_000_000:
                        self.download_percent = int(100 * news.get("completed", 0) / news["total"])
        except (httpx.HTTPError, ValueError, ModelProblem) as exc:
            log.warning("Downloading the AI model failed: %s", exc)
            self.problem = "The download stopped. Check the internet connection and try again."
        finally:
            self.download_percent = None

    def read(self, picture: bytes, tick=None) -> str:
        """tick() is called while text arrives, so progress is shown and cancelling works."""
        self._start_server()
        request = {
            "model": best_model()[0], "stream": True, "keep_alive": "3m",
            "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(picture).decode()]}],
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 4096},
        }
        text, reason = "", None
        try:
            with httpx.stream("POST", f"{OLLAMA}/api/chat", json=request, timeout=httpx.Timeout(300)) as reply:
                for line in reply.iter_lines():
                    news = json.loads(line)
                    if "error" in news:
                        raise ModelProblem(str(news["error"]))
                    text += news.get("message", {}).get("content", "")
                    reason = news.get("done_reason", reason)
                    if tick:
                        tick()
                    if len(text) > 1500 and _repeats(text[-1500:]):
                        raise ModelProblem("the model got stuck repeating itself")
        except (httpx.HTTPError, ValueError) as exc:
            raise ModelProblem(type(exc).__name__) from exc
        if reason != "stop":
            raise ModelProblem("the page was cut off")
        return text.strip()


def _repeats(text: str) -> bool:
    data = text.encode()
    return len(data) > 8 * len(zlib.compress(data))


model = AiModel()


# ---------------------------------------------------------------- Checking the AI model

UNCONFIRMED = "\x00unconfirmed"  # stands in for a passage that was left out


def is_table_row(line: str) -> bool:
    return "|" in line or bool(re.search(r"\S(?:\s{3,}|\t)\S", line))


def _long_words(text: str, letters: int) -> list[str]:
    return re.findall(rf"[^\W\d_]{{{letters},}}", fix_characters(text).lower())


def _leave_out_unconfirmed(text: str, seen: list[dict]) -> str:
    """Drop passages the fast reader saw no trace of. Real ones are at least 43% confirmed, others typically 14%."""
    known = set(_long_words(_joined(seen), 4))
    kept, doubtful = [], []

    def settle():
        if sum(len(_long_words(line, 4)) for line in doubtful) >= 8:
            if not all(line.isupper() for line in doubtful):  # a faint letterhead isn't worth mentioning
                kept.append(UNCONFIRMED)
        else:
            kept.extend(doubtful)
        doubtful.clear()

    for line in filter(str.strip, text.split("\n")):
        words = _long_words(line, 4)
        if words and not is_table_row(line) and sum(w in known for w in words) < 0.35 * len(words):
            doubtful.append(line)
        else:
            settle()
            kept.append(line)
    settle()
    return "\n".join(kept)


# ---------------------------------------------------------------- One document

class ScanReader:
    """Reads the scanned pages of one PDF and remembers how each was read."""

    def __init__(self, path: Path, use_model: bool, tick=None):
        self.path, self.tick = path, tick
        self.use_model = use_model and model.status()["state"] == "ready"
        self.fast, self.by_model, self.unreadable = [], [], []
        self._language = "ron"
        self._pages = {}
        self._pool = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def summary(self) -> dict | None:
        if not (self.fast or self.by_model or self.unreadable):
            return None
        return {"fast": len(self.fast), "model": len(self.by_model), "unreadable": self.unreadable}

    def prepare(self, numbers: list[int]):
        """Start the fast reader on all scanned pages, a few at a time."""
        self._pool = ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2)))
        self._pages = {n: self._pool.submit(self._read_fast, n) for n in numbers}

    def _read_fast(self, number: int) -> dict:
        language = self._language
        page = fast_read(self.path, number, language)
        page["count"], page["share"] = real_words(_joined(page["words"]))
        if page["count"] and page["share"] < 0.6:  # perhaps the other alphabet
            other = "rus" if language == "ron" else "ron"
            retry = fast_read(self.path, number, other)
            count, share = real_words(_joined(retry["words"]))
            if share > max(page["share"], 0.6):
                self._language = other
                page = {**retry, "count": count, "share": share}
        return page

    def _wait_for(self, number: int) -> dict:
        while True:
            try:
                return self._pages[number].result(timeout=1)
            except TimeoutError:
                if self.tick:
                    self.tick()

    def read(self, number: int):
        """Returns ("words", [...]), ("text", "..."), ("table_lost", [...]), ("blank", None) or ("unreadable", None)."""
        page = self._wait_for(number)
        if page["blank"]:
            return "blank", None
        words, difficult = page["words"], page["share"] < GOOD or page["count"] < 5
        if self.use_model and (page["table"] or difficult):
            try:
                text = model.read(_worker(self.path, number, "picture"), self.tick)
                if self._believable(text, words):
                    self.by_model.append(number + 1)
                    return "text", _leave_out_unconfirmed(text, words)
                log.warning("Page %d: the AI model's text didn't match the page, so it isn't used", number + 1)
            except (ModelProblem, subprocess.SubprocessError) as exc:
                log.warning("Page %d: the AI model failed: %s", number + 1, exc)
        if page["count"] >= 3 and page["share"] >= ACCEPTABLE:
            self.fast.append(number + 1)
            return "table_lost" if page["table"] else "words", words
        self.unreadable.append(number + 1)
        return "unreadable", None

    @staticmethod
    def _believable(text: str, seen: list[dict]) -> bool:
        """Only accept text that the fast reader confirms, because on an unreadable page the model invents some.

        Measured on course pages: 94-98% of the words the fast reader is sure of appear in a correct answer, and at most
        24% in a text about the same subject from another page.
        """
        from wordfreq import zipf_frequency

        answer = set(_long_words(text, 5))
        certain = {w for w in _long_words(_joined(seen), 5) if any(zipf_frequency(w, lang) > 1 for lang in ("ro", "en", "ru"))}
        return len(certain) >= 4 and len(certain & answer) >= 0.75 * len(certain) and len(certain) >= 0.4 * len(answer)
