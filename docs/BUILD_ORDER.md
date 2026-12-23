# Build order

The software here is already written, so "in transit" time is for learning it, connecting your accounts, and tuning it to taste.

## While parts ship

**Day 1: see it run**
1. Follow "Try it now" in the README. `--sim --demo` needs no accounts.
2. Press the right arrow through all ten modes, or add `--phone` and do it from your phone. Press D to see roughly what a diffuser does.

**Day 2: your own music**
1. Follow "Set up Spotify" in the README, then run `--sim` without `--demo`.
2. Play something. Try pausing, skipping, and a song with a long title, which scrolls.

**Day 3: break it**
1. Turn Wi-Fi off mid-song. The song should hand over to an ambient mode, then come back.
2. Put `raise RuntimeError("test")` in one mode's `render()`. That mode should be skipped and the rest keep going.

**After that: make it yours**
- Tune dwell times, order and per-mode settings.
- Write an eleventh mode with the README guide.
- If the Pi arrives first, flash the SD card, run the installer, and leave `--headless --demo` running for an hour. The `frame_stats` log line shows how much time each frame really takes.

## Has to wait for hardware

- Ghosting and flicker settings
- Brightness and night brightness. The simulator only hints at these
- Dark colors. Very dim shades that show on a monitor can vanish on LEDs
- The diffuser gap, and where it stands

## The day the parts show up

**Unpack**
- [ ] The panel, and nothing bent on the back of it
- [ ] The screwdriver and the microSD reader
- [ ] A ribbon and a power cable in the panel box
- [ ] A power cable has two white plugs and ends in flat metal forks. If not, stop and ask before cutting anything
- [ ] The brick's label says 5V, not 12V
- [ ] The Pi's supply is USB-C, 5.1V

**Before any panel is connected**
- [ ] SD card flashed with Raspberry Pi OS Lite 64-bit, SSH and Wi-Fi set
- [ ] `./scripts/send_to_pi.sh YOU@ledboard.local` finished, with only the Pi plugged in
- [ ] `check_setup.py` on the Pi says "All good"
- [ ] HAT's green LED lights with only the brick connected

**Wiring, everything unplugged**
- [ ] Input socket found on the panel and marked with a sticker or pen
- [ ] Red on + and VCC, black on - and GND
- [ ] Every power wire passes a tug, and no metal from red touches black
- [ ] HAT seated on all 40 pins, checked from both ends
- [ ] Ribbon from the HAT to the panel's IN

**Power**
- [ ] USB-C first, then the brick
- [ ] Five seconds of watching and smelling
- [ ] `setup_panels.py` ends with "The panel is good"
- [ ] `--demo` runs for ten minutes and nothing is hot

**Finish**
- [ ] Real music shows its title and artist
- [ ] `sudo systemctl enable --now lyric-matrix`
- [ ] Reboot, and it starts by itself
- [ ] Scan the code the board shows when it starts. The page opens on your phone and changes the screen
- [ ] Diffuser on, and the display standing where you want it
- [ ] A week later, if you still want less flicker: `./scripts/install_pi.sh --isolate-cpu`
