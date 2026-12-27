"""Settings kept in the project's data folder, so moving the project folder moves the settings too."""

import json
import os
import threading
from pathlib import Path

HOME = Path(os.environ.get("AUDIOCURS_HOME") or Path(__file__).resolve().parent.parent)
DATA = HOME / "data"
OUTPUT = HOME / "output"
SETTINGS = DATA / "settings.json"
_lock = threading.RLock()


def load() -> dict:
    with _lock:
        try:
            return json.loads(SETTINGS.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}


def update(**changes) -> dict:
    with _lock:
        DATA.mkdir(parents=True, exist_ok=True)
        settings = {**load(), **changes}
        temporary = SETTINGS.with_suffix(".tmp")
        temporary.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(SETTINGS)
        return settings
