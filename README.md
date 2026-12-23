# lyric-matrix

An LED matrix that shows time-synced lyrics (or just the title and artist) while Spotify plays, and drifts through ten animated scenes when it doesn't.

![Lyrics and all ten ambient modes, as drawn by the simulator](docs/preview.png)

- [docs/HARDWARE.md](docs/HARDWARE.md): what to buy and why, wiring step by step, troubleshooting
- [docs/BUILD_ORDER.md](docs/BUILD_ORDER.md): what to do while parts ship, and a checklist for the day they arrive

## Try it now

No hardware or accounts needed. Check `python3 --version` first: it must be 3.11 or newer, and the one that comes with a Mac is often older. If so, install a current one from [python.org](https://www.python.org/downloads/).

```
git clone https://github.com/anshsarda/lyric-matrix
cd lyric-matrix
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m lyric_matrix --sim --demo
```

A window opens with an ambient mode. After eight seconds a made-up song starts and lyrics take over.

| Key | Does |
|---|---|
| Right arrow | Next screen, even while a song plays |
| L | Back to lyrics |
| C | Show the phone code, with `--phone` |
| P | Play or pause the demo song |
| D | Toggle a diffuser look |
| + and - | Brightness |
| S | Save a screenshot |
| Q | Quit |

Useful flags: `--mode koi_pond` stays on one mode, `--size 64x64` tries another panel shape, `--headless --seconds 60` runs with no window, and `--set spotify.show=title` tries any setting without saving it.

## Control it from your phone

When the board starts, it shows a code for 30 seconds. Point your phone's camera at it and tap the link. If it does not pick up the code, step back a little. Or type **ledboard.local/** into the phone's browser. The phone must be on the same Wi-Fi as the board. Then add the page to your home screen, and you will not need either again.

To see the code again, use the button at the bottom of the page, or restart the board.

- **Next screen** and the list of screens work while music plays. A screen you pick from the list stays until you say otherwise.
- **Back to lyrics** (or **Follow the music**) returns to normal: lyrics during songs, scenes the rest of the time. If you used Next screen, this also happens by itself after ten minutes without music.
- Brightness, night dimming, lyrics or title only, lyrics timing, how long each screen stays, and which screens take turns.
- Turn the screen off, restart the Pi, or shut it down safely before you unplug it.

To try it before you have the hardware, run this and scan the code in the window, or type **ledsim.local/** (on a Mac). If your computer asks whether Python may accept connections, allow it.

```
python -m lyric_matrix --sim --demo --phone
```

Without `--phone`, only your own computer can open the page, at the address http://127.0.0.1:8080.

Settings you change on the phone are kept in `data/phone.json` and win over `config.yaml`. Delete that file on the Pi and restart to go back. There is no password, so anyone on your Wi-Fi can use the page. It cannot show or change your Spotify keys, your login or the panel wiring settings. `remote.enabled: false` turns it off.

First-time setup and the Spotify login every six months still need your computer.

## Parts

The config defaults are set for exactly these. Reasoning and alternatives are in [docs/HARDWARE.md](docs/HARDWARE.md).

| Part | Price, December 2026 |
|---|---|
| 2x Adafruit 2278 panel, 64x32, 4 mm pitch | $79.90 |
| Adafruit RGB Matrix HAT + RTC (2345) | $24.95 |
| 5V 10A supply for the panels (Adafruit 658) | $29.95 |
| Raspberry Pi 4 1GB kit with its USB-C supply and heatsinks | $57.65 |
| SanDisk Ultra 32GB microSD | $13.95 |
| USB microSD reader | $2.95 |
| **Total** | **$209.35** |
| Optional: 2x black diffusion acrylic (Adafruit 4749) | $11.90 |

No soldering. The only tool is a small screwdriver, for two terminals on the HAT.

## Wiring

```
5V 10A brick --> HAT barrel jack           USB-C 5.1V --> Pi 4 (always, even with the brick on)
                 HAT + --> red wire of BOTH panels (VCC)
                 HAT - --> black wire of BOTH panels (GND)
                 HAT HUB75 --ribbon--> Panel 1 IN,  Panel 1 OUT --ribbon--> Panel 2 IN
```

Unplug **both** supplies before touching anything. The HAT can feed the Pi from the panel supply, so pulling USB-C alone does not turn it off. Follow the [step by step](docs/HARDWARE.md#part-2-putting-it-together) the first time.

## Set up Spotify

1. You need **Spotify Premium**. Since February 2026, Spotify requires it for personal API apps.
2. At [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) create an app. Choose Web API, and set the redirect URI to exactly `http://127.0.0.1:8888/callback`. Spotify no longer accepts `localhost`.
3. `python scripts/spotify_auth.py` asks for the Client ID and Client secret from your app's page, then opens a browser for you to approve. It saves the keys in `config.yaml` and the login in `data/`, which git ignores.
4. In `config.yaml`, set `latitude` and `longitude` under `weather` to your own. The default is San Francisco.
5. `python scripts/check_setup.py` checks the login, then `python -m lyric_matrix --sim` and play something.

**You will have to log in again about every six months.** [Spotify ends every login](https://developer.spotify.com/blog/2026-06-18-refresh-token-expiration) six months after you approve it, however often it is used. The log warns you from about five and a half months. If it lapses, the top-right pixel blinks red and the ambient modes carry on. Rerun step 3, then `./scripts/send_to_pi.sh YOU@ledboard.local --push-login`.

## Set up the Pi

**1. Write the SD card.** In [Raspberry Pi Imager](https://www.raspberrypi.com/software/) (version 2 or newer) pick Raspberry Pi 4, then Raspberry Pi OS **Lite (64-bit)**, listed under "Raspberry Pi OS (other)". On the Customisation screens set the hostname to `ledboard`, a username, your time zone and Wi-Fi, and turn on SSH. The Wi-Fi must be the kind that only asks for a password. Networks with a login page, or a username, will not work this way. A phone hotspot does.

**2. Install, with one command from your computer.** Put the card in the Pi and plug in only its USB-C power. No panels yet. Give it five minutes for its first start. The Pi's password is the one you chose in Imager, and nothing shows while you type it.

```
./scripts/send_to_pi.sh YOU@ledboard.local
```

It copies the project (with your `config.yaml` and Spotify login), installs everything and restarts the Pi.

**3. Check it.** On the Pi (`ssh YOU@ledboard.local`, then `cd lyric-matrix`):

```
.venv/bin/python scripts/check_setup.py
```

Every line says `ok`, or says `FIX` and how.

**4. Connect the panels** by following [the wiring steps](docs/HARDWARE.md#part-2-putting-it-together), then:

```
sudo .venv/bin/python scripts/setup_panels.py
```

It shows patterns, asks what you see, and works out the color order, timing and rotation for your panels. If something is wired wrong it says what to check.

**5. Start it**, now and at every boot:

```
sudo systemctl enable --now lyric-matrix
```

To send code changes later, run step 2 again. It leaves the Pi's `config.yaml` alone, because step 4 saved your panel settings there. `--push-login` sends a new Spotify login. `--push-config` replaces the Pi's `config.yaml` with your computer's, and then step 4 needs doing again.

```
journalctl -u lyric-matrix -f                    # watch the log
sudo systemctl restart lyric-matrix              # after editing config.yaml on the Pi
```

The service starts as root because the panel library needs hardware timers, then switches to the owner of `config.yaml`.

## Settings

The day to day ones are on [the phone page](#control-it-from-your-phone). Everything is in `config.yaml`, and [config.example.yaml](config.example.yaml) explains each line. Anything you leave out uses the default. The ones you are likely to touch:

| Setting | When |
|---|---|
| `spotify.show` | `lyrics`, or `title` for only the song title (lavender) and artist (deep blue) |
| `lyrics.offset_ms` | Lyrics late: positive. Early: negative. Bluetooth speakers usually need about -200 |
| `display.brightness`, `display.night` | Comfort, and dimming on a schedule |
| `display.max_amps` | Caps power draw. Raise it only with wiring that can take it |
| `rotation.dwell_seconds`, `rotation.order` | Pace and order. Add `dwell_seconds` under a mode to change just that one |
| `modes.<name>.enabled` | Turn a mode off |
| `weather.latitude`, `weather.longitude` | Your location |
| `hardware.gpio_slowdown` | Garbage or sparkles: raise it by one. Clean but flickery: lower it |
| `hardware.pwm_lsb_nanoseconds` | Ghosting: raise it |
| `hardware.pwm_bits` | Visible flicker: lower it |

The [troubleshooting table](docs/HARDWARE.md#9-when-something-is-wrong) covers the rest.

## Write your own mode

Make a file in `lyric_matrix/modes/`. That is the whole installation. Save this as `plasma.py`:

```python
"""Slow rolling plasma."""
import numpy as np

from ..color import gradient, lookup
from .base import Mode


class Plasma(Mode):
    name = "plasma"                   # used in config.yaml and with --mode
    defaults = {"speed": 1.0}         # override under modes.plasma

    def setup(self):
        self.time = 0.0
        self.palette = gradient([(0.0, (10, 0, 60)), (0.5, (230, 30, 120)), (1.0, (255, 200, 90))])

    def update(self, dt):
        self.time += dt * self.settings["speed"]

    def render(self, canvas):
        waves = np.sin(self.X * 0.15 + self.time) + np.sin((self.X + self.Y) * 0.1 - self.time * 0.7)
        canvas.put(lookup(self.palette, waves * 0.25 + 0.5))
```

Run it with `python -m lyric_matrix --sim --mode plasma`. It joins the end of the rotation until you place it in `rotation.order`.

What you have to work with:

- `self.width`, `self.height`, and `self.X`, `self.Y`: arrays holding every pixel's coordinates
- `self.settings`, `self.dwell`, `self.rng`, `self.main_font`, `self.small_font`
- `self.services.artwork.last()`, `.weather.current()`, `.playback.snapshot()`: live data that never blocks
- `canvas.put(image)`, `canvas.text(font, text, x, y, color)`, `canvas.paste(image, x, y)`
- `draw.py` for soft-edged shapes, `noise.py` for Perlin textures

Rules that keep it smooth on a Pi:

1. No loops over pixels. Work on whole numpy arrays.
2. Do slow work in `setup()`. It runs in the background while the last mode is still showing.
3. Never touch the network or disk in `update()` or `render()`. If you need new data, copy how `services/weather.py` does it and have `can_run()` return False until it arrives.
4. Move things by `dt`, not by frame.
5. Reset everything in `setup()`, because the same object is reused each time around.

A crash is logged, and that mode sits out for a minute, then longer each time. To check a mode's look and cost without a window: `python scripts/preview_modes.py --mode plasma`.

## How it works

```
Spotify poller ----> PlaybackState --+
LRCLIB + disk cache -> LyricsService -+--> modes --> ModeManager --> power limit --> panels
Album art ----------> ArtworkService -+    (read     (transitions,                   or simulator
Open-Meteo ---------> WeatherService -+     only)     crash handling)
   background threads                      render thread, 60fps
```

- **Sync.** Spotify is polled once a second. Each reported position is pinned to the local clock, shifted by half the round trip, and counted forward between polls. Drift over 250 ms, a seek, a pause or a new track jumps to the new position. Smaller drift is eased out so lines never hop.
- **Failures.** 401 refreshes the token and retries. 429 waits as long as `Retry-After` says. Lost network backs off, and after 12 seconds without a good poll the lyrics give way to ambient modes. A frozen render loop is restarted by systemd.
- **Lyrics source.** Anything with a `fetch(track)` method can replace LRCLIB. Add it to `PROVIDERS` in `services/lyrics.py`.

```
lyric_matrix/
  app.py            wiring and the render loop
  remote.py         the phone page (remote.html) and its power buttons
  phone_code.py     the code to scan (drawn by qr.py)
  phone_settings.py what the phone page may change, and where it is saved
  manager.py        which mode is on screen, transitions, crash handling
  modes/            one file per mode
  services/         spotify, lyrics, artwork, weather, demo
  display/          panels, simulator
  canvas.py fonts.py draw.py color.py noise.py transitions.py brightness.py config.py logs.py
scripts/            send_to_pi, install_pi, check_setup, setup_panels, panel_test, spotify_auth, preview_modes
systemd/            the boot service
tests/              pytest
```

Run the tests with `python -m pytest`. GitHub runs them too, against the same panel library the Pi installs.

## Committing from your computer

`config.yaml` and `data/` are gitignored, so your secrets stay out. To make sure commits here use your personal account and not a work one:

```
./scripts/check_git_identity.sh YOUR_GITHUB_NAME you@personal.com "Your Name"          # just look
./scripts/check_git_identity.sh YOUR_GITHUB_NAME you@personal.com "Your Name" --fix    # set it for this repo only
```

It never changes your global git config.

## Known limits

- This has not run on real panels yet. The settings are checked against the real library, but the first power-on is the real test.
- The bitmap fonts cover Latin, Greek and Cyrillic. Songs in Japanese, Korean, Chinese and similar scripts show the title card instead.
- Lyrics timing is only as good as what someone uploaded to LRCLIB.
- Podcasts are treated as nothing playing.
