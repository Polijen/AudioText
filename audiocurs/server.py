"""The local web app. It listens only on this computer."""

import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import config, friend_link, scan, tts, voices
from .extract import MESSAGES, UnreadableDocument
from .jobs import Job, jobs
from .pipeline import convert, safe_name

log = logging.getLogger("audiocurs")
WEB = Path(__file__).parent / "web"
SAMPLES = Path(__file__).parent / "samples"
waiting: queue.Queue = queue.Queue()


def my_choice() -> dict:
    return voices.clean_choice(config.load().get("me"))


def work():
    """Converts my own files, separately from the friend's, so neither waits for the other."""
    while True:
        job, source, offline_only = waiting.get()
        try:
            if job.cancel_requested:
                raise tts.Cancelled
            job.status = "working"

            def progress(fraction, text, job=job):
                job.fraction, job.detail = fraction, text

            result = convert(source, config.OUTPUT, my_choice(), name=job.name, offline_only=offline_only,
                             use_model=config.load().get("scan_model", True), on_progress=progress, cancelled=lambda job=job: job.cancel_requested)
            job.finish(result, config.OUTPUT)
        except tts.Cancelled:
            job.status = "cancelled"
        except UnreadableDocument as exc:
            job.fail(MESSAGES[str(exc)]["en"])
        except Exception as exc:
            log.exception("Converting %s failed", job.name)
            job.fail(f"Something went wrong: {exc}")
        finally:
            shutil.rmtree(source.parent, ignore_errors=True)


def preload():
    try:
        tts.offline.load()
    except Exception:
        log.exception("The offline voices couldn't be loaded")


@asynccontextmanager
async def lifespan(_):
    shutil.rmtree(config.DATA / "incoming", ignore_errors=True)
    jobs.load_finished(config.OUTPUT)
    for task in (work, preload):
        threading.Thread(target=task, daemon=True).start()
    friend_link.sync.start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
LOCAL = {"127.0.0.1", "localhost"}


@app.middleware("http")
async def only_this_computer(request: Request, call_next):
    """Stop other websites open in the browser from talking to this app."""
    origin = request.headers.get("origin")
    host = request.headers.get("host", "").rsplit(":", 1)[0]
    if host not in LOCAL or (origin and urlsplit(origin).netloc != request.headers.get("host")):
        return JSONResponse({"detail": "Not allowed"}, status_code=403)
    return await call_next(request)


@app.get("/", response_class=HTMLResponse)
def home():
    page = (WEB / "index.html").read_text(encoding="utf-8")
    for marker, file in (("/*{{COMMON_CSS}}*/", "common.css"), ("/*{{COMMON_JS}}*/", "common.js")):
        page = page.replace(marker, (WEB / file).read_text(encoding="utf-8"))
    return page


@app.get("/api/state")
def state():
    friend = config.load().get("friend") or {}
    return {
        "voices": voices.catalogue(),
        "choice": my_choice(),
        "chosen": "me" in config.load(),
        "offline_engine": tts.offline.status,
        "scan": {**scan.model.status(), "on": config.load().get("scan_model", True)},
        "jobs": [j.public() for j in jobs.newest()],
        "friend": {
            "state": friend_link.sync.state, "message": friend_link.sync.message, "voices": friend_link.sync.voices,
            "prepared": "folder_id" in friend,
            "link": friend_link.friend_url(friend),
            "password": friend.get("password") if friend.get("url") else None,
        },
    }


class Choice(BaseModel):
    online: str
    offline: str
    prefer_online: bool
    split: str = "auto"


@app.post("/api/choice")
def save_choice(choice: Choice):
    config.update(me=voices.clean_choice(choice.model_dump()))
    return my_choice()


@app.post("/api/convert")
def add_files(files: list[UploadFile] = File(...), offline_only: bool = Form(False)):
    added = []
    for upload in files:
        name = Path((upload.filename or "Document").replace("\\", "/")).name
        job = Job(name=name, source="me")
        folder = config.DATA / "incoming" / job.id
        folder.mkdir(parents=True)
        source = folder / (safe_name(Path(name).stem) + Path(name).suffix.lower())
        with source.open("wb") as target:
            shutil.copyfileobj(upload.file, target)
        jobs.add(job)
        waiting.put((job, source, offline_only))
        added.append(job.id)
    return added


def _job(job_id: str) -> Job:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Not found")
    return job


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: str):
    _job(job_id).cancel_requested = True


@app.post("/api/jobs/{job_id}/open")
def open_folder(job_id: str):
    folder = _job(job_id).folder
    if folder is None or not folder.is_dir():
        raise HTTPException(404, "The folder no longer exists")
    if sys.platform == "win32":
        os.startfile(folder)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])


@app.get("/api/jobs/{job_id}/audio/{number}")
def audio(job_id: str, number: int):
    job = _job(job_id)
    if not job.result or not 0 <= number < len(job.result["files"]):
        raise HTTPException(404, "Not found")
    file = job.folder / job.result["files"][number]["file"]
    if not file.is_file():
        raise HTTPException(404, "The file no longer exists")
    return FileResponse(file, media_type="audio/mpeg", filename=file.name, content_disposition_type="inline")


@app.get("/api/samples/{voice_id}")
def sample(voice_id: str):
    if voice_id not in voices.BY_ID:
        raise HTTPException(404, "Not found")
    return FileResponse(SAMPLES / f"{voice_id}.mp3", media_type="audio/mpeg")


class Switch(BaseModel):
    on: bool


@app.post("/api/scan")
def scan_switch(body: Switch):
    config.update(scan_model=body.on)


@app.post("/api/scan/download")
def scan_download():
    scan.model.download()


class Link(BaseModel):
    link: str


@app.post("/api/friend/prepare")
def friend_prepare(body: Link):
    try:
        return {"script": friend_link.build_script(friend_link.prepare(body.link))}
    except friend_link.LinkError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/friend/script")
def friend_script():
    friend = config.load().get("friend") or {}
    if "folder_id" not in friend:
        raise HTTPException(400, "Start with the Drive folder link first.")
    return {"script": friend_link.build_script(friend)}


@app.post("/api/friend/password")
def friend_password():
    try:
        friend_link.change_password()
    except friend_link.LinkError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.post("/api/friend/connect")
def friend_connect(body: Link):
    try:
        friend_link.connect(body.link)
    except friend_link.LinkError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}
