#!/usr/bin/env bash
# Checks send_to_pi.sh against a pretend Pi: a folder, reached through a fake `ssh`.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
export FAKE_PI="$WORK/pi"
mkdir -p "$FAKE_PI" "$WORK/bin"

cat >"$WORK/bin/ssh" <<'FAKE'
#!/usr/bin/env bash
while [[ "$1" == -* ]]; do case "$1" in -o|-l) shift ;; esac; shift; done
shift
cd "$FAKE_PI"
case "$*" in
  *install_pi.sh*) echo installed >>"$FAKE_PI/log" ;;
  *is-enabled*) [ -f "$FAKE_PI/enabled" ] ;;
  *restart*) echo restarted >>"$FAKE_PI/log" ;;
  *reboot*) echo rebooted >>"$FAKE_PI/log" ;;
  *) bash -c "$*" ;;
esac
FAKE
chmod +x "$WORK/bin/ssh"
export PATH="$WORK/bin:$PATH"

cp -R "$ROOT" "$WORK/mac"
cd "$WORK/mac"
rm -rf .git .venv data
mkdir data
expect() { [ "$(cat "$FAKE_PI/$1")" = "$2" ] || { echo "FAILED: $3. Got: $(cat "$FAKE_PI/$1")"; exit 1; }; }

echo "from: laptop" >config.yaml
echo one >data/spotify_token.json
touch lyric_matrix/modes/old_mode.py
./scripts/send_to_pi.sh me@pi >/dev/null
expect log "$(printf 'installed\nrebooted')" "first install should install, then reboot"
expect lyric-matrix/config.yaml "from: laptop" "first install should bring the config"
expect lyric-matrix/data/spotify_token.json one "first install should bring the login"

echo "tuned: on the pi" >"$FAKE_PI/lyric-matrix/config.yaml"
mkdir -p "$FAKE_PI/lyric-matrix/.venv" "$FAKE_PI/lyric-matrix/data/lyrics"
touch "$FAKE_PI/enabled"
rm lyric_matrix/modes/old_mode.py
echo two >data/spotify_token.json
./scripts/send_to_pi.sh me@pi >/dev/null
expect lyric-matrix/config.yaml "tuned: on the pi" "an update must keep the Pi's config"
expect lyric-matrix/data/spotify_token.json one "an update must keep the Pi's login"
[ "$(tail -1 "$FAKE_PI/log")" = restarted ] || { echo "FAILED: an update should restart, not reboot"; exit 1; }
[ ! -e "$FAKE_PI/lyric-matrix/lyric_matrix/modes/old_mode.py" ] || { echo "FAILED: deleted modes should go"; exit 1; }
[ -d "$FAKE_PI/lyric-matrix/.venv" ] && [ -d "$FAKE_PI/lyric-matrix/data/lyrics" ] || { echo "FAILED: lost Pi files"; exit 1; }

./scripts/send_to_pi.sh me@pi --push-login >/dev/null
expect lyric-matrix/data/spotify_token.json two "--push-login should replace the login"
expect lyric-matrix/config.yaml "tuned: on the pi" "--push-login must keep the Pi's config"

./scripts/send_to_pi.sh me@pi --push-config >/dev/null
expect lyric-matrix/config.yaml "from: laptop" "--push-config should replace the config"
expect lyric-matrix/data/spotify_token.json two "--push-config should not undo the login"
echo "send_to_pi.sh behaves"
