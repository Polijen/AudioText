import lameenc
import pytest

from audiocurs import tts


def silence(rate: int, kbps: int) -> bytes:
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(kbps)
    encoder.set_in_sample_rate(rate)
    encoder.set_channels(1)
    encoder.silence()
    return bytes(encoder.encode(bytes(rate)) + encoder.flush())


class FakeEngines:
    """Stand-ins that record what they were asked to say."""

    def __init__(self):
        self.online_calls, self.offline_calls, self.fail_online_from = [], [], None

    def online(self, paragraphs, voice, document_lang, on_progress=None, cancelled=None):
        if self.fail_online_from is not None and len(self.online_calls) >= self.fail_online_from:
            raise tts.OnlineUnavailable("no internet")
        self.online_calls.append((voice.id, paragraphs))
        return silence(24000, 48)

    def offline(self, paragraphs, voice, on_progress=None, cancelled=None):
        self.offline_calls.append((voice.id, paragraphs))
        if cancelled and cancelled():
            raise tts.Cancelled
        return silence(44100, 64)


@pytest.fixture
def engines(monkeypatch):
    fake = FakeEngines()
    monkeypatch.setattr(tts, "speak_online", fake.online)
    monkeypatch.setattr(tts.offline, "speak", fake.offline)
    monkeypatch.setattr(tts.offline, "load", lambda: None)
    return fake


@pytest.fixture
def home(tmp_path, monkeypatch):
    from audiocurs import config

    monkeypatch.setattr(config, "DATA", tmp_path / "data")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(config, "SETTINGS", tmp_path / "data" / "settings.json")
    return tmp_path
