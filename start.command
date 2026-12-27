#!/bin/zsh
# Double-click to start AudioCurs on a Mac.
cd "$(dirname "$0")" || exit 1
MISE="$(command -v mise || echo "$HOME/.local/bin/mise")"
if [[ ! -x "$MISE" ]]; then
  echo "mise is missing. Install it with:  curl https://mise.run | sh"
  read -k1 "?Press any key to close."; exit 1
fi
"$MISE" trust -q && "$MISE" install && "$MISE" x -- uv sync -q --no-dev && "$MISE" x -- uv run --no-dev audiocurs && exit 0
read -k1 "?AudioCurs stopped because of a problem. The message is above. Press any key to close."
