#!/usr/bin/env bash
# Set up a Raspberry Pi to run the display. Safe to run more than once.
#
#   ./scripts/install_pi.sh                 install everything
#   ./scripts/install_pi.sh --isolate-cpu   also reserve one CPU core for the panel
#
# Run it as your normal user, not with sudo. It asks for sudo where needed.
set -euo pipefail

# The exact library version this project was checked against.
MATRIX_COMMIT=6d137a4abea24dbb543844462862b508938670f7
PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
BOOT=/boot/firmware
[ -d "$BOOT" ] || BOOT=/boot

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user, without sudo." >&2
  exit 1
fi
if ! grep -q "Raspberry Pi" "${PI_MODEL_FILE:-/proc/device-tree/model}" 2>/dev/null; then
  echo "This does not look like a Raspberry Pi. On a computer, see 'Try it now' in the README." >&2
  exit 1
fi

echo "== System packages"
sudo apt-get update
# python3-pil matters: the panel library compiles against the Pillow headers that
# only Debian's package ships. With pip's Pillow, the build fails on Imaging.h.
sudo apt-get install -y git build-essential cmake python3-dev python3-venv python3-pil cython3 \
  python3-numpy python3-yaml python3-requests

echo "== Python environment"
# --system-site-packages makes the environment use those same Debian packages.
[ -x "$PROJECT/.venv/bin/pip" ] || python3 -m venv --system-site-packages "$PROJECT/.venv"
"$PROJECT/.venv/bin/pip" install -r "$PROJECT/requirements.txt"
if ! "$PROJECT/.venv/bin/python" -c "import rgbmatrix" 2>/dev/null; then
  "$PROJECT/.venv/bin/pip" install "git+https://github.com/hzeller/rpi-rgb-led-matrix@$MATRIX_COMMIT"
fi

echo "== Turning off onboard sound, which uses the same timer as the panel"
echo "blacklist snd_bcm2835" | sudo tee /etc/modprobe.d/blacklist-rgb-matrix.conf >/dev/null
sudo sed -i 's/^dtparam=audio=on/dtparam=audio=off/' "$BOOT/config.txt"
grep -q '^dtparam=audio=off' "$BOOT/config.txt" || echo "dtparam=audio=off" | sudo tee -a "$BOOT/config.txt" >/dev/null

if [ "${1:-}" = "--isolate-cpu" ]; then
  echo "== Reserving CPU core 3 for the panel"
  if ! grep -q isolcpus "$BOOT/cmdline.txt"; then
    sudo cp "$BOOT/cmdline.txt" "$BOOT/cmdline.txt.before-isolcpus"
    # cmdline.txt must stay a single line.
    sudo sed -i '1 s/$/ isolcpus=domain,managed_irq,3 nohz_full=3 rcu_nocbs=3 irqaffinity=0,1,2/' "$BOOT/cmdline.txt"
  fi
fi

echo "== Wi-Fi that comes back by itself"
if [ -d /etc/NetworkManager/conf.d ]; then
  # 0 means keep trying forever. By default it gives up for a while after four
  # failures, like when a router restarts. 2 turns off Wi-Fi power saving, which
  # makes the phone page slow to answer.
  printf '[main]\nautoconnect-retries-default=0\n\n[connection]\nwifi.powersave=2\n' \
    | sudo tee /etc/NetworkManager/conf.d/lyric-matrix.conf >/dev/null
fi

echo "== Config and service"
[ -f "$PROJECT/config.yaml" ] || cp "$PROJECT/config.example.yaml" "$PROJECT/config.yaml"
chmod 600 "$PROJECT/config.yaml"
mkdir -p "$PROJECT/data"
sed "s|@PROJECT@|$PROJECT|g" "$PROJECT/systemd/lyric-matrix.service" \
  | sudo tee /etc/systemd/system/lyric-matrix.service >/dev/null
# Lets the phone page restart or shut down the Pi, and nothing else.
echo "$(id -un) ALL=(root) NOPASSWD: /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff" \
  | sudo tee /etc/sudoers.d/lyric-matrix >/dev/null
sudo chmod 440 /etc/sudoers.d/lyric-matrix
sudo visudo -cqf /etc/sudoers.d/lyric-matrix || { sudo rm /etc/sudoers.d/lyric-matrix; echo "Could not set up the phone page's power buttons." >&2; }
sudo systemctl daemon-reload

cat <<EOF

Installed. Next:
  1. sudo reboot                                      (the first time, for the sound change)
  2. .venv/bin/python scripts/check_setup.py
  3. sudo .venv/bin/python scripts/setup_panels.py    (with the panel connected)
  4. sudo systemctl enable --now lyric-matrix
EOF
