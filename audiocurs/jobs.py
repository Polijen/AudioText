"""Everything being converted or already converted on this computer."""

import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Job:
    name: str
    source: str  # "me" or "friend"
    status: str = "waiting"  # waiting, working, done, error or cancelled
    fraction: float = 0
    detail: str = ""
    error: str = ""
    result: dict | None = None
    folder: Path | None = None
    created: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    cancel_requested: bool = False

    def finish(self, result: dict, root: Path):
        self.result, self.folder, self.status, self.fraction = result, root / result["folder"], "done", 1

    def fail(self, message: str):
        self.error, self.status = message, "error"

    def public(self) -> dict:
        return {
            "id": self.id, "name": self.name, "source": self.source, "status": self.status, "error": self.error,
            "percent": round(self.fraction * 100), "detail": self.detail, "created": self.created,
            "fell_back": bool(self.result and self.result["fell_back"]),
            "scan": self.result.get("scan") if self.result else None,
            "audio": self.result["files"] if self.result else [],
        }


class Jobs:
    def __init__(self):
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def add(self, job: Job) -> Job:
        with self._lock:
            self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def newest(self, limit: int = 60) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created, reverse=True)[:limit]

    def load_finished(self, output: Path):
        """List documents converted before the app was restarted."""
        for root, source in ((output, "me"), (output / "friend", "friend")):
            for info in root.glob("*/.audiocurs.json"):
                try:
                    result = json.loads(info.read_text(encoding="utf-8"))
                    job = Job(name=result["name"], source=source, created=result["finished"])
                    job.finish({**result, "folder": info.parent.name}, root)
                    self.add(job)
                except (ValueError, KeyError):
                    continue


jobs = Jobs()
