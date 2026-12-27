"""The whole friend flow against the real Apps Script code, running in an emulator. Needs Node.js."""

import base64
import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest

from audiocurs import config, friend_link

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
TEXT = "Dreptul Uniunii este o ordine juridică și se aplică în state.".encode()


@pytest.fixture
def google(home, tmp_path):
    friend = friend_link.prepare("https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUv")
    script = tmp_path / "Code.gs"
    script.write_text(friend_link.build_script(friend), encoding="utf-8")
    process = subprocess.Popen(["node", str(Path(__file__).parent / "google_emulator.js"), str(script)], stdout=subprocess.PIPE, text=True)
    base = f"http://127.0.0.1:{int(process.stdout.readline())}"
    friend["url"] = base + "/exec"
    config.update(friend=friend)
    google = httpx.Client(base_url=base, follow_redirects=True)
    google.keys = friend
    google.session = ""
    friend_link.send_password(friend_link.Relay(friend["url"], friend["server_key"]), friend)
    google.session = call(google, "login", password=friend["password"])
    yield google
    process.kill()


def call(google, action, **data):
    request = {"friendKey": google.keys["friend_key"], "session": google.session, "action": action, "data": data}
    reply = google.post("/exec", content=json.dumps(request)).json()
    if not reply["ok"]:
        raise RuntimeError(reply["error"])
    return reply.get("data")


friend = call


def upload(google, name, content=TEXT, priv=False):
    return friend(google, "upload", name=name, priv=priv, base64=base64.b64encode(content).decode())


def sync_once(google):
    sync = friend_link.FriendSync()
    sync.step(friend_link.Relay(google.keys["url"], google.keys["server_key"]))
    return sync


def test_send_convert_listen(google, engines):
    assert friend(google, "state")["computerOn"] is False
    friend(google, "saveVoices", online="andrew", offline="m5", prefer_online=True)
    upload(google, "Curs 1.txt")
    sync_once(google)
    state = friend(google, "state")
    [job] = state["jobs"]
    assert state["computerOn"] and job["status"] == "done" and engines.online_calls[0][0] == "andrew"
    audio = base64.b64decode(friend(google, "audio", job=job["id"], n=0))
    assert audio[:3] == b"ID3"
    tree = google.get("/tree").json()
    assert "3. Originale/Curs 1.txt" in tree and "2. Audio/Curs 1/01 - Curs 1.mp3" in tree
    assert sum(name.startswith("Mostre de voce/") for name in tree) == 13
    assert base64.b64decode(friend(google, "sample", voice="f1"))


def test_private_document_stays_offline(google, engines):
    friend(google, "saveVoices", online="alina", offline="f4", prefer_online=True)
    upload(google, "secret.txt", priv=True)
    sync_once(google)
    assert not engines.online_calls and engines.offline_calls[0][0] == "f4"


def test_file_dropped_into_drive_is_found(google, engines):
    google.post("/drop", params={"name": "Direct.txt"}, content=TEXT)
    sync_once(google)
    assert friend(google, "state")["jobs"][0]["status"] == "done"


def test_unreadable_document_is_explained_in_romanian(google, engines):
    upload(google, "stricat.pdf", b"not a pdf")
    sync_once(google)
    [job] = friend(google, "state")["jobs"]
    assert job["status"] == "error" and "deteriorat" in job["error"]


def test_interrupted_conversion_starts_again_without_duplicates(google, engines, monkeypatch):
    upload(google, "Curs.txt")
    real = friend_link.Relay.call

    def lose_connection(self, action, **data):
        if action == "finish":
            raise friend_link.LinkError("connection lost")
        return real(self, action, **data)

    monkeypatch.setattr(friend_link.Relay, "call", lose_connection)
    monkeypatch.setattr(friend_link.time, "sleep", lambda _: None)
    with pytest.raises(friend_link.LinkError):
        sync_once(google)
    monkeypatch.setattr(friend_link.Relay, "call", real)
    sync_once(google)
    [job] = friend(google, "state")["jobs"]
    assert job["status"] == "done" and len(job["audio"]) == 1


def test_second_computer_cannot_take_a_claimed_file(google, monkeypatch):
    job = upload(google, "Curs.txt")
    relay = friend_link.Relay(google.keys["url"], google.keys["server_key"])
    assert relay.call("claim", id=job) is True
    monkeypatch.setattr(friend_link, "HOST", "other-computer")
    assert relay.call("poll")["waiting"] == [] and relay.call("claim", id=job) is False


def test_keys_are_checked(google):
    assert "Link incorect" in google.get("/exec", params={"k": "wrong"}).text
    with pytest.raises(friend_link.LinkError, match="wrong key"):
        friend_link.Relay(google.keys["url"], google.keys["friend_key"]).call("poll")
    for key in ("wrong", None, google.keys["server_key"]):
        request = {"friendKey": key, "session": google.session, "action": "state"}
        assert google.post("/exec", content=json.dumps(request)).json()["error"] == "Link incorect"
    with pytest.raises(RuntimeError, match="Unknown action"):
        friend(google, "poll")
    with pytest.raises(RuntimeError):
        friend(google, "audio", job="../x", n=0)


@pytest.mark.parametrize("session", ["", "made-up", None, {"a": 1}])
def test_nothing_works_without_the_password(google, session):
    google.session = session
    for action in ("state", "saveVoices", "upload", "audio", "sample", "remove"):
        with pytest.raises(RuntimeError, match="LOGIN_REQUIRED"):
            call(google, action, name="a.txt", base64="", voice="f1", job="x", id="x", n=0, online="alina", offline="f1")


def test_guessing_the_password_is_stopped(google):
    for _ in range(10):
        with pytest.raises(RuntimeError, match="Parolă greșită"):
            call(google, "login", password="nope")
    with pytest.raises(RuntimeError, match="Prea multe"):
        call(google, "login", password=google.keys["password"])


def test_new_password_logs_everyone_out(google):
    old = google.keys["password"]
    new = friend_link.change_password()["password"]
    assert new != old
    with pytest.raises(RuntimeError, match="LOGIN_REQUIRED"):
        call(google, "state")
    google.session = call(google, "login", password=f"{new[:4]} {new[4:]}")
    assert call(google, "state")["jobs"] == []


def test_too_many_waiting_files_are_refused(google):
    for n in range(30):
        upload(google, f"{n}.txt")
    with pytest.raises(RuntimeError, match="prea multe"):
        upload(google, "31.txt")


def test_removing_a_course_clears_the_page_and_drive_but_nothing_else(google, engines):
    first, second = upload(google, "Curs 1.txt"), upload(google, "Curs 2.txt")
    with pytest.raises(RuntimeError, match="încă în lucru"):
        friend(google, "remove", id=first)
    sync_once(google)
    friend(google, "remove", id=first)
    friend(google, "remove", id=first)  # pressed on two devices
    [left] = friend(google, "state")["jobs"]
    assert left["id"] == second and friend(google, "audio", job=second, n=0)
    with pytest.raises(RuntimeError):
        friend(google, "audio", job=first, n=0)
    tree = google.get("/tree").json()
    assert not [name for name in tree if "Curs 1" in name] and "3. Originale/Curs 2.txt" in tree
    sync_once(google)
    assert len(friend(google, "state")["jobs"]) == 1


def test_failed_document_can_be_removed_even_when_its_file_is_gone(google, engines):
    job = upload(google, "stricat.pdf", b"not a pdf")
    sync_once(google)
    friend(google, "remove", id=job)
    assert friend(google, "state")["jobs"] == []
    friend(google, "remove", id="../password")
    google.session = call(google, "login", password=google.keys["password"])
