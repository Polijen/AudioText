"""Writes the friend's page to docs/index.html, which GitHub Pages shows to everyone. Run it with: mise run page"""

from pathlib import Path

from audiocurs.friend_link import build_page

target = Path(__file__).parent.parent / "docs" / "index.html"
target.parent.mkdir(exist_ok=True)
target.write_text(build_page(), encoding="utf-8", newline="\n")
print(f"Wrote {target}. To publish it: git add -A, git commit, git push")
