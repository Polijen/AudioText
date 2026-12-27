"""Connects this computer to the friend's page: a public page on GitHub that keeps its files through a script at Google."""

import base64
import hashlib
import json
import logging
import re
import secrets
import shutil
import socket
import threading
import time
from pathlib import Path

import httpx

from . import config, tts, voices
from .extract import MESSAGES, UnreadableDocument
from .jobs import Job, jobs
from .pipeline import convert, safe_name

log = logging.getLogger("audiocurs")
PACKAGE = Path(__file__).parent
POLL_SECONDS = 15
HOST = socket.gethostname() or "computer"
PAGE_URL = "https://polijen.github.io/AudioText/"  # docs/index.html, served by GitHub Pages
APP_URL = re.compile(r"https://script\.google\.com/(?:a/macros/[\w.-]+|macros)/s/[\w-]+/exec")


class LinkError(Exception):
    pass


def new_password() -> str:
    """Eight digits: easy to say on the phone, and guessing is stopped after ten tries."""
    return f"{secrets.randbelow(10**8):08d}"


def send_password(relay, friend: dict):
    salt = hashlib.sha256(friend["server_key"].encode()).hexdigest()[:32]
    relay.call("setPassword", salt=salt, hash=hashlib.sha256(f"{salt}:{friend['password']}".encode()).hexdigest())


def change_password() -> dict:
    friend = config.load().get("friend") or {}
    if not friend.get("url"):
        raise LinkError("Connect the friend's page first.")
    friend["password"] = new_password()
    send_password(Relay(friend["url"], friend["server_key"]), friend)
    config.update(friend=friend)
    return friend


def folder_id_from(link: str) -> str | None:
    found = re.search(r"(?:/folders/|[?&]id=)([\w-]{15,})", link) or re.fullmatch(r"\s*([\w-]{15,})\s*", link)
    return found[1] if found else None


def prepare(folder_link: str) -> dict:
    """Remember the Drive folder and create the two secret keys."""
    folder = folder_id_from(folder_link)
    if not folder:
        raise LinkError("That doesn't look like a Google Drive folder link.")
    friend = {
        "friend_key": secrets.token_urlsafe(18), "server_key": secrets.token_urlsafe(32), "password": new_password(),
        **config.load().get("friend", {}),
    }
    friend["folder_id"] = folder
    config.update(friend=friend)
    return friend


def friend_url(friend: dict) -> str | None:
    """The private link. The page itself is public; what follows the # says which script to use and holds the friend's key."""
    script = re.search(r"/s/([\w-]+)/exec", friend.get("url") or "")
    return f"{PAGE_URL}#{script[1]}.{friend['friend_key']}" if script else None


def build_page() -> str:
    """The page for docs/index.html. It holds no keys, because everyone can read it."""
    page = (PACKAGE / "friend" / "page.html").read_text(encoding="utf-8")
    for marker, file in (("/*{{COMMON_CSS}}*/", "common.css"), ("/*{{COMMON_JS}}*/", "common.js")):
        page = page.replace(marker, (PACKAGE / "web" / file).read_text(encoding="utf-8"))
    page = page.replace("/*{{VOICES}}*/[]", json.dumps(voices.catalogue(), ensure_ascii=False))
    code = page.split("<script>")[1].split("</script>")[0]
    policy = "; ".join((
        "default-src 'none'", f"script-src 'sha256-{base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()}'",
        "style-src 'unsafe-inline' https://fonts.googleapis.com", "font-src https://fonts.gstatic.com", "media-src blob:",
        "connect-src https://script.google.com https://script.googleusercontent.com", "base-uri 'none'", "form-action 'none'"))
    return page.replace("{{POLICY}}", policy)


def build_script(friend: dict) -> str:
    """The code to paste into Google Apps Script."""
    script = (PACKAGE / "friend" / "Code.template.gs").read_text(encoding="utf-8")
    settings = {"folderId": friend["folder_id"], "friendKey": friend["friend_key"], "serverKey": friend["server_key"],
                "page": friend_url(friend)}
    return script.replace("/*{{CONFIG}}*/{}", json.dumps(settings))


class Relay:
    def __init__(self, url: str, key: str):
        self.url, self.key = url, key
        self.client = httpx.Client(follow_redirects=True, timeout=httpx.Timeout(300, connect=20))

    def call(self, action: str, **data):
        try:
            response = self.client.post(self.url, json={"key": self.key, "action": action, "data": {"host": HOST, **data}})
            reply = response.json()
        except httpx.HTTPError as exc:
            raise LinkError("Can't reach Google. Is this computer online?") from exc
        except ValueError as exc:
            raise LinkError(
                "Google answered with a page instead of data. Check that the deployment runs as you and that "
                "'Who has access' is set to 'Anyone'."
            ) from exc
        if not reply.get("ok"):
            raise LinkError(f"The friend page refused the request: {reply.get('error')}")
        return reply.get("data")

    def patiently(self, action: str, **data):
        """For uploads: a short connection problem shouldn't throw away finished audio."""
        for pause in (3, 10, 30, None):
            try:
                return self.call(action, **data)
            except LinkError:
                if pause is None:
                    raise
                time.sleep(pause)


def connect(url: str) -> dict:
    found = APP_URL.search(url.strip())
    if not found:
        raise LinkError("The link should look like https://script.google.com/macros/s/…/exec")
    friend = config.load().get("friend") or {}
    if "server_key" not in friend:
        raise LinkError("Start with the Drive folder link first.")
    relay = Relay(found[0], friend["server_key"])
    relay.call("poll")
    send_password(relay, friend)
    friend["url"] = found[0]
    config.update(friend=friend)
    sync.wake()
    return friend


class FriendSync(threading.Thread):
    """Collects waiting files, converts them and sends the MP3s back, one document at a time."""

    def __init__(self):
        super().__init__(daemon=True, name="friend-sync")
        self.state, self.message, self.voices = "off", "", None
        self._wake = threading.Event()
        self._samples_sent_to = None
        self._attempts = {}

    def wake(self):
        self._wake.set()

    def run(self):
        while True:
            pause = POLL_SECONDS
            friend = config.load().get("friend") or {}
            if friend.get("url"):
                try:
                    self.step(Relay(friend["url"], friend["server_key"]))
                    self.state, self.message = "connected", ""
                except LinkError as exc:
                    self.state, self.message, pause = "problem", str(exc), 45
                except Exception:
                    log.exception("Friend sync failed")
                    self.state, self.message, pause = "problem", "Something went wrong; details are in the terminal window.", 45
            else:
                self.state, self.message = "off", ""
            self._wake.wait(pause)
            self._wake.clear()

    def step(self, relay: Relay):
        need_samples = self._samples_sent_to != relay.url
        found = relay.call("poll", wantSamples=need_samples)
        self.state, self.message, self.voices = "connected", "", found["voices"]
        if need_samples:
            for sample in sorted((PACKAGE / "samples").glob("*.mp3")):
                if sample.name not in found["samples"]:
                    relay.patiently("putSample", name=sample.name, base64=base64.b64encode(sample.read_bytes()).decode())
            self._samples_sent_to = relay.url
        for waiting in found["waiting"]:
            self.process(relay, waiting)

    def process(self, relay: Relay, item: dict):
        if not relay.call("claim", id=item["id"]):
            return  # another computer took it
        job = jobs.add(Job(name=item["name"], source="friend", status="working"))
        folder = config.DATA / "incoming" / job.id
        last_report = 0.0

        def progress(fraction, text):
            nonlocal last_report
            job.fraction, job.detail = fraction, text
            if time.time() - last_report > 20:
                last_report = time.time()
                try:
                    relay.call("progress", id=item["id"], percent=round(fraction * 100))
                except LinkError:
                    pass  # only a progress report

        def part_ready(file, title, minutes):
            relay.patiently("addAudio", id=item["id"], folder=safe_name(Path(item["name"]).stem), name=file.name,
                            title=title, minutes=minutes, base64=base64.b64encode(file.read_bytes()).decode())

        try:
            folder.mkdir(parents=True, exist_ok=True)
            suffix = Path(item["name"]).suffix.lower()
            source = folder / ("document" + (suffix if re.fullmatch(r"\.[a-z]{2,5}", suffix) else ""))
            source.write_bytes(base64.b64decode(relay.patiently("download", id=item["id"])))
            result = convert(source, config.OUTPUT / "friend", voices.clean_choice(self.voices), name=item["name"],
                             offline_only=item["priv"], use_model=config.load().get("scan_model", True),
                             on_progress=progress, on_part=part_ready)
            relay.patiently("finish", id=item["id"], fellBack=result["fell_back"])
            job.finish(result, config.OUTPUT / "friend")
        except UnreadableDocument as exc:
            job.fail(MESSAGES[str(exc)]["en"])
            relay.patiently("fail", id=item["id"], message=MESSAGES[str(exc)]["ro"])
        except Exception as exc:
            attempts = self._attempts[item["id"]] = self._attempts.get(item["id"], 0) + 1
            job.fail(f"{exc} (attempt {attempts} of 3)")
            if attempts >= 3:
                relay.patiently("fail", id=item["id"], message="Conversia a eșuat de mai multe ori. Spune-i persoanei cu calculatorul.")
            if not isinstance(exc, LinkError):
                log.exception("Converting %s failed", item["name"])
            else:
                raise
        finally:
            shutil.rmtree(folder, ignore_errors=True)


sync = FriendSync()
