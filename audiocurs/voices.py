"""The voices people can choose from."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    gender: str  # "f" or "m"
    group: str  # "ro" (online, Romanian), "multi" (online, multilingual) or "offline"
    engine_name: str

    @property
    def online(self) -> bool:
        return self.group != "offline"


VOICES = [
    Voice("alina", "Alina", "f", "ro", "ro-RO-AlinaNeural"),
    Voice("emil", "Emil", "m", "ro", "ro-RO-EmilNeural"),
    Voice("ava", "Ava", "f", "multi", "en-US-AvaMultilingualNeural"),
    Voice("emma", "Emma", "f", "multi", "en-US-EmmaMultilingualNeural"),
    Voice("andrew", "Andrew", "m", "multi", "en-US-AndrewMultilingualNeural"),
    Voice("brian", "Brian", "m", "multi", "en-US-BrianMultilingualNeural"),
    Voice("william", "William", "m", "multi", "en-AU-WilliamMultilingualNeural"),
    Voice("f1", "F1", "f", "offline", "F1"),
    Voice("f4", "F4", "f", "offline", "F4"),
    Voice("f5", "F5", "f", "offline", "F5"),
    Voice("m1", "M1", "m", "offline", "M1"),
    Voice("m4", "M4", "m", "offline", "M4"),
    Voice("m5", "M5", "m", "offline", "M5"),
]
BY_ID = {v.id: v for v in VOICES}
DEFAULT_ONLINE, DEFAULT_OFFLINE = "alina", "f1"


def catalogue() -> list[dict]:
    return [{k: v for k, v in asdict(voice).items() if k != "engine_name"} for voice in VOICES]


def clean_choice(raw: dict | None) -> dict:
    """Turn stored or received settings into a valid choice: always one online and one offline voice."""
    raw = raw or {}
    online, offline = BY_ID.get(raw.get("online")), BY_ID.get(raw.get("offline"))
    split = raw.get("split")
    return {
        "online": online.id if online and online.online else DEFAULT_ONLINE,
        "offline": offline.id if offline and not offline.online else DEFAULT_OFFLINE,
        "prefer_online": bool(raw.get("prefer_online", True)),
        "split": split if split in ("auto", "chapters", "one") else "auto",
    }
