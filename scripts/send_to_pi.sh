#!/usr/bin/env bash
# Copy this project to the Pi and install everything there. Run it on your computer.
#
#   ./scripts/send_to_pi.sh ansh@ledboard.local                 first install, and every update
#   ./scripts/send_to_pi.sh ansh@ledboard.local --push-config   also replace the Pi's config.yaml and Spotify login
#
# After the first install the Pi's own config.yaml is left alone, because
# setup_panels.py saves your panel settings in it.
set -euo pipefail
cd "$(dirname "$0")/.."

PI="${1:-}"
PUSH_CONFIG="${2:-}"
if [ -z "$PI" ] || { [ -n "$PUSH_CONFIG" ] && [ "$PUSH_CONFIG" != "--push-config" ]; }; then
  sed -n '2,8p' "$0"
  exit 2
fi

# Share one connection, so you type the Pi's password once.
# The path is short because macOS limits how long it can be.
CONTROL="$(mktemp -d /tmp/lm.XXXXXX)/ssh"
SSH="ssh -o ControlMaster=auto -o ControlPath=$CONTROL -o ControlPersist=60"
on_pi() { $SSH -t "$PI" "$@"; }

echo "== Copying to $PI"
# --delete also removes files you deleted here, like an old mode. It skips whatever is excluded.
rsync -az --delete -e "$SSH" --exclude .git --exclude .venv --exclude __pycache__ --exclude .pytest_cache \
  --exclude previews --exclude config.yaml --exclude data ./ "$PI:lyric-matrix/"

KEEP=--ignore-existing
[ "$PUSH_CONFIG" = "--push-config" ] && KEEP=
[ -f config.yaml ] && rsync -az --checksum -e "$SSH" $KEEP config.yaml "$PI:lyric-matrix/"
if [ -f data/spotify_token.json ]; then
  rsync -az --checksum -e "$SSH" $KEEP data/spotify_token.json "$PI:lyric-matrix/data/"
fi

echo "== Installing. The first time takes several minutes"
on_pi 'cd lyric-matrix && ./scripts/install_pi.sh'

if on_pi 'systemctl is-enabled --quiet lyric-matrix'; then
  on_pi 'sudo systemctl restart lyric-matrix && echo "Updated and restarted."'
else
  on_pi 'sudo reboot' || true      # the connection drops, which looks like an error
  cat <<EOF

The Pi is restarting. In about a minute:

  ssh $PI
  cd lyric-matrix
  .venv/bin/python scripts/check_setup.py             # is everything ready?
  sudo .venv/bin/python scripts/setup_panels.py       # with the panels connected
  sudo systemctl enable --now lyric-matrix            # start now, and at every boot
EOF
fi
