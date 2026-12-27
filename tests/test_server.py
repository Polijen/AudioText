import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(home, engines, monkeypatch):
    from audiocurs import friend_link, server

    monkeypatch.setattr(friend_link.sync, "start", lambda: None)
    with TestClient(server.app, base_url="http://127.0.0.1:8765") as client:
        yield client


def wait_for(client, job_id):
    for _ in range(100):
        job = next(j for j in client.get("/api/state").json()["jobs"] if j["id"] == job_id)
        if job["status"] not in ("waiting", "working"):
            return job
        time.sleep(0.05)
    raise AssertionError("the job never finished")


def test_convert_and_listen(client):
    client.post("/api/choice", json={"online": "emma", "offline": "m1", "prefer_online": True})
    text = "Dreptul Uniunii este o ordine juridică și se aplică în state.".encode()
    [job_id] = client.post("/api/convert", files={"files": ("Curs ăî.txt", text)}).json()
    job = wait_for(client, job_id)
    assert job["status"] == "done" and len(job["audio"]) == 1
    audio = client.get(f"/api/jobs/{job_id}/audio/0")
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"
    assert client.get(f"/api/jobs/{job_id}/audio/1").status_code == 404


def test_bad_file_gets_a_clear_message(client):
    [job_id] = client.post("/api/convert", files={"files": ("vechi.ppt", b"x")}).json()
    assert "old Office format" in wait_for(client, job_id)["error"]


def test_choice_always_has_both_voices(client):
    saved = client.post("/api/choice", json={"online": "f1", "offline": "alina", "prefer_online": False}).json()
    assert (saved["online"], saved["offline"], saved["prefer_online"]) == ("alina", "f1", False)


def test_every_voice_has_a_sample(client):
    for voice in client.get("/api/state").json()["voices"]:
        assert client.get(f"/api/samples/{voice['id']}").status_code == 200


def test_other_websites_are_blocked(client):
    assert client.post("/api/choice", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 403


def test_friend_setup_checks_links(client):
    assert client.post("/api/friend/prepare", json={"link": "https://example.com"}).status_code == 400
    link = "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUv?usp=sharing"
    script = client.post("/api/friend/prepare", json={"link": link}).json()["script"]
    assert "1AbCdEfGhIjKlMnOpQrStUv" in script and "{{" not in script
    assert script == client.get("/api/friend/script").json()["script"]
    assert client.post("/api/friend/connect", json={"link": "https://example.com/exec"}).status_code == 400
