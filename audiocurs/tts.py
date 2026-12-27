"""The two speech engines: Microsoft's online voices and the offline Supertonic voices."""

import asyncio
import logging
import threading
import unicodedata

import lameenc
import numpy as np

from .extract import Cancelled
from .voices import BY_ID, Voice

log = logging.getLogger("audiocurs")
ONLINE_CHUNK = 1500  # characters per request
ONLINE_PARALLEL = 4
ONLINE_STALL = 30  # give up on a request when nothing arrives for this many seconds
ONLINE_PAUSES = (2, 6, 15)  # seconds to wait before each retry; the free service drops connections now and then
MP3_KBPS = 64


class OnlineUnavailable(Exception):
    """The online voice service failed, so the offline voice should take over."""


# ---------------------------------------------------------------- Offline

class OfflineEngine:
    """Loads the voice model once (about 400 MB, downloaded the first time) and keeps it in memory."""

    def __init__(self):
        self._tts = None
        self._lock = threading.Lock()
        self.status = "not_loaded"  # not_loaded, loading, ready or failed

    def load(self):
        with self._lock:
            if self._tts is None:
                self.status = "loading"
                try:
                    from supertonic import TTS

                    self._tts = TTS(auto_download=True)
                except Exception:
                    self.status = "failed"
                    raise
                self.status = "ready"
            return self._tts

    def _supported(self, text: str) -> str:
        """Replace characters the model doesn't know; it refuses the whole text otherwise."""
        processor = self.load().model.text_processor
        _, unknown = processor.validate_text(text)
        for char in unknown:
            plain = {"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "œ": "oe"}.get(char)
            if plain is None:
                plain = "".join(c for c in unicodedata.normalize("NFKD", char) if c.isascii() and c.isalnum())
            text = text.replace(char, plain or " ")
        return text

    def speak(self, paragraphs, voice: Voice, on_progress=None, cancelled=None) -> bytes:
        """paragraphs is a list of (text, language)."""
        tts = self.load()
        style = tts.get_voice_style(voice_name=voice.engine_name)
        encoder = lameenc.Encoder()
        encoder.set_bit_rate(MP3_KBPS)
        encoder.set_in_sample_rate(tts.sample_rate)
        encoder.set_channels(1)
        encoder.set_quality(2)
        encoder.silence()
        pause = np.zeros(int(0.45 * tts.sample_rate), dtype=np.int16).tobytes()
        mp3 = bytearray()
        for n, (text, lang) in enumerate(paragraphs, 1):
            if cancelled and cancelled():
                raise Cancelled
            text = self._supported(text)
            if any(c.isalnum() for c in text):
                wave, _ = tts.synthesize(text, voice_style=style, lang=lang)
                samples = (np.clip(wave.reshape(-1), -1, 1) * 32767).astype(np.int16)
                mp3 += encoder.encode(samples.tobytes())
                mp3 += encoder.encode(pause)
            if on_progress:
                on_progress(n / len(paragraphs))
        return bytes(mp3 + encoder.flush())


offline = OfflineEngine()


# ---------------------------------------------------------------- Online

def _online_voice(voice: Voice, lang: str, document_lang: str) -> str:
    """Alina and Emil speak only Romanian; other languages go to a multilingual voice."""
    if voice.group == "ro" and (lang == "ru" or (lang != "ro" and document_lang != "ro")):
        voice = BY_ID["ava" if voice.gender == "f" else "andrew"]
    return voice.engine_name


def _group(paragraphs, voice, document_lang):
    """Join paragraphs into larger requests that use the same voice."""
    requests = []
    for text, lang in paragraphs:
        name = _online_voice(voice, lang, document_lang)
        if requests and requests[-1][0] == name and len(requests[-1][1]) + len(text) < ONLINE_CHUNK:
            requests[-1][1] += "\n\n" + text
        else:
            requests.append([name, text])
    return requests


def speak_online(paragraphs, voice: Voice, document_lang: str, on_progress=None, cancelled=None) -> bytes:
    """Return one MP3. Raises OnlineUnavailable when any piece can't be produced."""
    import edge_tts

    requests = _group(paragraphs, voice, document_lang)
    done = 0

    async def fetch(name: str, text: str, gate: asyncio.Semaphore) -> bytes:
        nonlocal done
        async with gate:
            for attempt in range(len(ONLINE_PAUSES) + 1):
                if cancelled and cancelled():
                    raise Cancelled
                try:
                    audio = bytearray()
                    async with asyncio.timeout(ONLINE_STALL) as stall:
                        async for part in edge_tts.Communicate(text, name).stream():
                            if cancelled and cancelled():
                                raise Cancelled
                            stall.reschedule(asyncio.get_running_loop().time() + ONLINE_STALL)
                            if part["type"] == "audio":
                                audio += part["data"]
                    if not audio:
                        raise RuntimeError("no audio received")
                    done += 1
                    if on_progress:
                        on_progress(done / len(requests))
                    return bytes(audio)
                except Cancelled:
                    raise
                except Exception as exc:
                    log.warning("Online voice, attempt %d failed: %s", attempt + 1, type(exc).__name__)
                    if attempt == len(ONLINE_PAUSES):
                        raise OnlineUnavailable(type(exc).__name__) from exc
                    await asyncio.sleep(ONLINE_PAUSES[attempt])

    async def run():
        gate = asyncio.Semaphore(ONLINE_PARALLEL)
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(fetch(name, text, gate)) for name, text in requests]
        except* Cancelled:
            raise Cancelled from None
        except* OnlineUnavailable as failed:
            raise failed.exceptions[0] from None
        return b"".join(t.result() for t in tasks)

    return asyncio.run(run())
