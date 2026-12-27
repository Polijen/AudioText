"""Rebuild the short voice samples. Needed only after changing the voice list."""

from pathlib import Path

from audiocurs import tts
from audiocurs.voices import VOICES

TEXT = ("Bună! Așa sună vocea mea. Dreptul Uniunii Europene cuprinde actele adoptate de instituțiile Uniunii, "
        "iar regulamentul se aplică direct în fiecare stat membru.")

for voice in VOICES:
    target = Path(__file__).parent.parent / "audiocurs" / "samples" / f"{voice.id}.mp3"
    speak = (lambda p, v: tts.speak_online(p, v, "ro")) if voice.online else tts.offline.speak
    target.write_bytes(speak([(TEXT, "ro")], voice))
    print(target.name, target.stat().st_size)
