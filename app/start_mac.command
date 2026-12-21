#!/bin/zsh
# Starts the display app on the Mac in Terminal.app (double-click in Finder).
# macOS gives Terminal.app microphone access (apps without that permission only get silence).
cd "$(dirname "$0")"
../.venv/bin/python -m plinth "$@"
