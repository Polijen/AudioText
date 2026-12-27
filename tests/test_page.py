"""The friend's page and link. These need neither Node.js nor internet."""

from pathlib import Path

from audiocurs import friend_link

FRIEND = {"friend_key": "friend-key-123", "server_key": "server-key-456", "password": "12345678", "folder_id": "folder-789",
          "url": "https://script.google.com/macros/s/AKfy-script_1/exec"}


def test_published_page_is_up_to_date():
    published = Path(__file__).parent.parent / "docs" / "index.html"
    assert published.read_text(encoding="utf-8") == friend_link.build_page(), "Run: mise run page"


def test_page_has_no_unfilled_places():
    assert "{{" not in friend_link.build_page()


def test_link_carries_the_script_and_the_friends_key_after_the_hash():
    link = friend_link.friend_url(FRIEND)
    assert link == friend_link.PAGE_URL + "#AKfy-script_1.friend-key-123"
    assert friend_link.friend_url({"friend_key": "x"}) is None


def test_old_links_lead_to_the_new_page():
    script = friend_link.build_script(FRIEND)
    assert friend_link.friend_url(FRIEND) in script and FRIEND["password"] not in script
