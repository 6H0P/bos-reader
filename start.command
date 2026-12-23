#!/bin/zsh
# Double-click to start. Close the window to stop.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
if curl -s -o /dev/null http://localhost:8765/; then
  open "http://localhost:8765"  # already running
  exit 0
fi
(sleep 2 && open "http://localhost:8765") &
exec uv run --no-dev python -m app.main
