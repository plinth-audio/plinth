#!/bin/bash
# Copy from a Mac (or Linux computer) to the stand and set it up.
#
#   ./deploy.sh                         full setup (first time, after system changes)
#   ./deploy.sh --quick                 only update and restart the app (development)
#   ./deploy.sh pi@livingroom.local --quick --rotate 270
#
# Builds the web interface, copies this folder to ~/plinth-src/ on the Pi (rsync) and runs setup.sh there.
# setup.sh asks for the Pi's password at the first sudo.
set -euo pipefail
cd "$(dirname "$0")"

HOST=pi@plinth.local
if [ $# -gt 0 ] && [[ "$1" != --* ]]; then HOST=$1; shift; fi

echo "==> Building the web interface"
(cd web && pnpm generate >/dev/null)

echo "==> Copying to $HOST:~/plinth-src/"
rsync -az --delete \
  --exclude .venv --exclude __pycache__ --exclude .DS_Store \
  --exclude web/node_modules --exclude web/.nuxt --exclude web/dist --exclude web/.output/server \
  --exclude release/dist \
  ./ "$HOST:plinth-src/"

echo "==> setup.sh on the Pi"
ssh -t "$HOST" "bash ~/plinth-src/setup.sh $*"
