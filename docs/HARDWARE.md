# Hardware guide

What to buy, how to wire it, and what to do when it misbehaves. Written for someone who has never built one of these.

Prices marked "checked" came from store or distributor pages looked at on 21 and 22 December 2026, some of them cached copies. The rest are estimates, marked with ~. Confirm before you order.

## The short answer

Two 64x32 P4 panels side by side (128x32), a Raspberry Pi 4 1GB, the Adafruit RGB Matrix HAT + RTC, and a 5V 10A supply. About $211, plus about $12 for the diffuser. No soldering, and the only tool is a small screwdriver.

## Part 1: what to buy

| Part | Exactly what | Price | Why |
|---|---|---|---|
| Panels | 2x [Adafruit 2278, 64x32, 4mm pitch](https://www.adafruit.com/product/2278) | $39.95 each, checked | Reasons below. Ribbon and power cables are normally in the box. Order both together so the LED batches match |
| Computer | [Raspberry Pi 4 1GB Budget Kit](https://www.pishop.us/product/raspberry-pi-4b-budget-kit-1gb/) | $57.65, checked | Pi, 5.1V 3A USB-C supply, heatsinks and case. This app needs little memory, so don't pay for more. The HAT will not fit inside the closed case |
| Controller board | [Adafruit RGB Matrix HAT + RTC, 2345](https://www.adafruit.com/product/2345) | $24.95, checked | Plugs on and comes soldered, with level shifting, power protection and a riser to clear the heatsinks. The clock chip goes unused |
| Panel power | [Adafruit 658, 5V 10A](https://www.adafruit.com/product/658) | $29.95, checked | Sized below |
| SD card | [SanDisk Ultra 32GB microSD](https://www.pishop.us/product/microsd-card-32-gb-class-10-blank/) | $13.95, checked | Any A1-rated 32GB card from a real store works |
| Card reader | PiShop USB microSD reader | $2.95, checked | Skip it if your computer has a card slot |
| Screwdriver | [Adafruit 3284 pocket screwdriver](https://www.adafruit.com/product/3284) | $1.50, checked | Flat and Phillips ends. The only tool you need |
| Optional: diffuser | 2x [Adafruit 4749, black LED acrylic, 10.2" x 5.1"](https://www.adafruit.com/product/4749) | $5.95 each, checked | Almost exactly the size of one P4 panel |
| Optional: feet | [Adafruit 4631, mini magnet feet](https://www.adafruit.com/product/4631) | $2.50 a pack, get 2 | Turn in by hand, and hold the display to anything steel. Not needed if it leans on a shelf |
| **Total without the optional parts** | | **$210.85** | Before tax and shipping |

### Tools

One small screwdriver, for the two power terminals on the HAT. Everything else pushes together by hand. **No soldering, cutting, drilling or meter.**

**Bonnet or HAT?** The [Adafruit RGB Matrix Bonnet (3211)](https://www.adafruit.com/product/3211) was out of stock in December 2026. It is a smaller version of the same board with the same pins, so every setting and step here works with either.

### Cheaper version, about $120

| Part | Price |
|---|---|
| 1x [Waveshare RGB-Matrix-P3-64x32](https://www.waveshare.com/rgb-matrix-p3-64x32.htm) | $22.99, checked |
| Raspberry Pi 4 1GB | $35 |
| Official USB-C supply | ~$8 |
| RGB Matrix HAT + RTC | $24.95 |
| 5V 4A barrel supply (Adafruit 1466) | ~$15 |
| 32GB SD card | ~$10 |
| Tracing paper or frosted film as the diffuser | ~$3 |

Set `chain: 1` and `max_amps: 3`. You keep every feature. You lose width: only 10 characters fit at once, so nearly every lyric scrolls. If you can find a Pi Zero 2 WH at its $15 to $20 price, it saves about another $15. It has been hard to buy lately.

### Panel: resolution

Capital letters in the 6x10 lyric font are 7 pixels tall, and each character is 6 pixels wide.

| Layout | Lyric characters visible | Neighbor lines | Good for | Give up |
|---|---|---|---|---|
| 64x32, one panel | 10 | Yes, tiny font | Price | Almost every line scrolls |
| 64x64, one panel | 10 per row, up to 5 rows | Yes | The art. Vinyl, Jupiter and koi look best square | Wide text. Lines wrap instead of scrolling. It also needs a soldered jumper and a slower scan |
| **128x32, two panels** | **21** | **Yes** | **Reading lyrics across a room** | Round subjects are 30 pixels across |

**Get 128x32.** Lyrics are the point of the project, and about half as much scrolling is the biggest thing you can buy for readability. If you care more about the ambient modes than the lyrics, get the 64x64 P3 ([Adafruit 4732](https://www.adafruit.com/product/4732), $64.95, checked). The software supports all three, and you can compare them in the simulator today:

```
python -m lyric_matrix --sim --demo --size 64x64
```

### Panel: pitch

Pitch is the distance between LEDs, in millimeters. It sets the physical size. It does not change how much text fits.

| Pitch | One 64x32 | 128x32 | Lyric capitals | Small-font capitals | Cost of a 64x32 |
|---|---|---|---|---|---|
| P3 | 192 x 96 mm | 384 x 96 mm | 21 mm | 15 mm | $23 and up |
| **P4** | **256 x 128 mm** | **512 x 128 mm (20 x 5 in)** | **28 mm** | **20 mm** | **$40** |
| P5 | 320 x 160 mm | 640 x 160 mm | 35 mm | 25 mm | $50 |

A common signage rule of thumb is one inch of letter height for every ten feet of distance, so six feet wants about 15 mm. All three pass for the main line. P4 also leaves comfortable margin on the small line above and below, and it is still the size of a soundbar.

- **P3** looks finer and more expensive, and suits a desk. The small lines sit right at the limit from six feet.
- **P5** is easiest to read and best from across a big room, but it is 25 inches wide and the dots are more obvious.

At six feet you can see individual dots at every one of these pitches. That is what the diffuser is for.

### Controller

| Board | Verdict |
|---|---|
| **Pi 4 (1GB)** | **Buy this.** Fast enough for the render loop with cores to spare. The best-tested current board for this library |
| Pi Zero 2 W | Works, at 30fps rather than 60. 512MB of memory and slow cores leave little headroom. Buy the WH version, which has the header attached |
| Pi 5 | Avoid for this project |

**About the Pi 5.** Its GPIO goes through a new chip (RP1), and for years this library could not drive panels from it at all. That changed: Pi 5 support was merged around April 2026, with two backends chosen by `--led-rp1-pio`. The same README still carries an older line calling the Pi 5 "not officially supported". It is new, less proven, runs hotter, and costs $10 more than a Pi 4 of the same size. If you already own one, try it with `rp1_pio: 0`, then `1`. I would not buy one for this.

### Controller board

| Option | For | Against |
|---|---|---|
| **Adafruit HAT + RTC**, or the smaller Bonnet | Plugs on. Shifts the Pi's 3.3V signals to the 5V panels want. Protects against reversed or 12V supplies | One chain of panels only. May flicker slightly now and then |
| Electrodragon board (~$4) | Three chains, good level shifting, flicker-free without modification (`gpio_mapping: regular`) | Slow shipping, little documentation, no power protection. The listing mentions caveats with the Pi 4 |
| Bare jumper wires | Nearly free | 16 loose wires at high speed, no level shifting. Flicker and hours of chasing one bad contact. Skip it |

If you notice an occasional flicker, `--isolate-cpu` ([below](#10-settings-that-must-match-the-hardware)) is the first fix to try.

### Power

**Work out the current.** Use the panel's spec, not a formula. The usual rating is "all LEDs white at full brightness":

- 64x32 P4: about 4A on the product page. Two panels: 8A
- 64x64 P3: 4A
- 64x32 P3: 2.5A

Pitch barely matters. A 64x64 needs no more than a 64x32 because panels light only two rows at any instant, and a 64x64 still lights two rows of 64. Add panels, add amps. Then leave at least 20% spare: 8A becomes a 5V 10A supply.

Adafruit's HAT page is more cautious: 0.12A per pixel of width, or about 15A for this display. No picture this app draws is full white, and the software cap below assumes the cautious number, so 10A is enough. Keep that cap on.

In practice, lyrics on black should draw a small fraction of that, and the brightest ambient modes a few amps. The software enforces it too: `max_amps: 5` in the config dims any frame estimated to need more. That default is deliberate. Small barrel connectors are commonly rated around 5A, so the plug is the weak point, not the supply.

**Why the panels need their own supply.** A Pi passes 5V from its USB-C port through thin traces and a header meant for small accessories. Eight amps would drop the voltage until the Pi resets, and could overheat the board.

**Backfeeding.** The HAT has a 1A diode from the panel supply to the Pi. If the Pi's own voltage drops lower than the panel supply, the panels' supply starts feeding the Pi through it. Three consequences:

1. Unplugging the Pi's USB-C cable does **not** turn it off while the panel supply is on. Unplug both before touching anything.
2. Do not run a Pi 4 through that diode on purpose. It can want more than 1A, and it will brown out or corrupt the SD card. Always use the USB-C supply.
3. Never run a wire from the panel supply to the Pi's own 5V pins. That skips the diode and ties two supplies together, and they will fight. Boards like Electrodragon's may feed the Pi directly, with no diode, so with those check the board and use one supply or the other.

### Making it look less like dots

| Option | Look | Effort | Notes |
|---|---|---|---|
| **Black diffusion acrylic** | Soft dots, deep black when off | Low | The pick. Flat on the panel it mostly cuts glare. Held 3 to 6 mm off, dots start to blend |
| Laser-cut grid | Each LED becomes a crisp square | High | The best-looking for pixel art and text. Needs laser access and a cut that matches 4.00 mm exactly. Put a thin diffuser on top |
| Frosted film or tracing paper | Milky and glowing | Very low | Costs almost nothing, but black turns gray in a lit room. Scissors are all it needs |

With two 4749 sheets there is a seam where the panels meet. If that bothers you, a plastics shop can cut one piece of black LED acrylic to size for you, about 20.2 x 5.1 inches.

### Optional

- **Frame.** Not needed. See [Stand it up](#8-stand-it-up). A ready-made shadow-box frame at least 1.5 inches deep also works, with its back left open for air.
- **Fan.** Not needed at these brightness levels. A stick-on heatsink set for the Pi (~$5) is plenty, unless you seal the box.
- **Real-time clock.** Skip it. The Pi sets its clock over Wi-Fi, and the only mode that shows the time also needs Wi-Fi for the weather.

### Commonly bought by mistake

- **A 12V supply.** The plug fits. The HAT should block it, but nothing else will.
- **WS2812 or "NeoPixel" matrices.** They look alike in photos and work completely differently. You want the word HUB75.
- **Outdoor panels.** Marked 1/8 or 1/4 scan. Far too bright indoors, and they need extra settings.
- **A 64x64 panel.** It needs a fifth address wire, and on the HAT that means soldering.
- **Two panels from different sellers.** Different chips and visibly different colors.
- **A Pi Zero 2 W without a header.** The plain W needs 40 joints soldered. Get the WH.
- **An ESP32 matrix board.** Good products, but they cannot run this Python code.
- **A Pi 4 with 4GB or 8GB.** Memory prices have shot up, and this app will not use it.

## Part 2: putting it together

Rules for the whole build: **both supplies unplugged whenever you connect or disconnect anything.** Work on wood or cardboard, not metal or carpet. Touch something metal and grounded before handling the Pi.

### 1. Learn the back of the panel

Lay both panels face down on a towel. You are looking for:

- **Two 16-pin data sockets** (two rows of eight), left and right.
- **One 4-pin power connector**, near the middle.
- **An arrow**, and often the words IN, OUT, JIN, JOUT, DIN or DOUT.

**Which socket is the input?** In this order of trust:

1. **The arrow.** Printed arrows show the direction data flows. The input is at the tail and the output is at the tip.
2. **The words**, if they agree with the arrow.
3. **Try it.** A panel fed through its output stays dark or shows noise. It does no harm. Swap the ribbon to the other side.

Labels are sometimes wrong, so if the arrow says one thing and nothing lights up, try the other socket before suspecting anything else. When you find the input, mark it with a sticker or a pen.

Turn both panels so their arrows point the same way. They stay that way.

### 2. Check the supply

1. Read the label on the brick. Output must say **5V** and 10A. If it says 12V, it is the wrong one. Do not use it.
2. Plug the brick into the HAT, with the HAT attached to nothing, then into the wall. The **green light by the jack** should come on, which means the HAT is getting good 5V power.
3. No green light? Stop there and get the brick replaced. Otherwise unplug it.

### 3. Wire panel power

This is the only step that needs the screwdriver. Do it slowly, because it is the one place where a mistake can damage a panel.

1. Take the power cable from one panel's box. In Adafruit's photo it has **two white plugs** and one red and black pair ending in **flat metal forks**. One cable powers both panels, and the other is a spare. **If yours looks different, stop and ask. Do not cut anything.**
2. Push one white plug into each panel. Look at the letters printed beside it: **red must be at VCC and black at GND**.
3. On the HAT, loosen the two screws on the terminal block. **The red fork goes under +, the black fork under -.**
4. If one cable can't reach both panels, use both cables, one per panel, with the two red forks flat together under + and the two black forks under -. Tape over the bare metal of any plug left hanging.
5. Tighten firmly, then tug each wire. None should move. A loose one gets hot.
6. Look closely, with your phone's flashlight. No metal from the red side may touch the black side, not even a stray strand.

### 4. Mount the HAT on the Pi

1. Stick the kit's heatsinks on the Pi's chips. They peel and stick. If the HAT would touch them, push the riser that came with the HAT onto the Pi's pins first. Leave the case off, and rest the Pi on cardboard or plastic, never on metal or on the back of a panel.
2. Hold the HAT over the Pi, so the board covers the Pi rather than hanging off the side. All 40 pins line up with the 40 holes.
3. Look from both ends. Being off by one row is the classic mistake, and it can kill the Pi.
4. Press down evenly until it sits flush.

### 5. Ribbon cables

```
   Seen from BEHIND. Turn the picture around if your arrows point the other way.

   5V 10A brick                                USB-C 5.1V 3A
        |                                            |
   +----v--------------------------------------------v---+
   |  barrel jack        HAT on top of the Pi            |
   |  [ + ][ - ]                          [ HUB75 out ]  |
   +----+----+------------------------------------+------+
        |    |                                    |
        |    |          ribbon 1                  |
        |    |   +--------------------------------+
        |    |   |
        |    |   |     +---------------+  ribbon 2   +---------------+
        |    |   +---> | IN  --->  OUT | ----------> | IN  --->  OUT |  (empty)
        |    |         |    PANEL 1    |             |    PANEL 2    |
        |    |         |   VCC   GND   |             |   VCC   GND   |
        |    |         +----+-----+----+             +----+-----+----+
        |    |              |     |                       |     |
        +----|--------------+-----|-----------------------+     |     red,   5V
             +--------------------+-----------------------------+     black, ground
```

1. Ribbon 1 goes from the HAT's 16-pin socket to panel 1's **IN**.
2. Ribbon 2 goes from panel 1's **OUT** to panel 2's **IN**. That is all chaining is. Panel 2's OUT stays empty.
3. Each plug has a bump that fits a notch in the socket, and one red stripe on the ribbon marking pin 1. Some sockets have no notch. Then the stripe goes to the corner marked with a small triangle or "1".
4. Use the ribbons that came in the boxes. Keep ribbon 1 away from the power wires.
5. With one panel, leave out ribbon 2 and set `chain: 1`.

If the picture comes out upside down, set `pixel_mapper: "Rotate:180"`. If the two halves are swapped, swap which panel comes first in the chain.

### 6. Install the software before connecting panels

Follow steps 1 to 3 of [Set up the Pi](../README.md#set-up-the-pi) in the README with the Pi on its own. Lite matters: a desktop causes flicker. That way, when you do connect panels, the software is already known to work.

### 7. First power-on

1. Everything unplugged. Recheck: red to + and VCC, black to - and GND, HAT square on all 40 pins, ribbon in IN.
2. Plug in the **Pi's USB-C** first. Wait a minute and SSH in.
3. Plug in the **5V 10A brick**. Watch and smell for five seconds.
   - **Normal:** green LED on the HAT. Panels dark, or a few random lines. Nothing warm.
   - **Unplug at once:** a burning smell, a hot spot, a buzzing brick, or a green LED that stays off.
4. Run the guided setup. It asks what you see and fixes the settings to match:

   ```
   sudo .venv/bin/python scripts/setup_panels.py
   ```

5. Then `sudo .venv/bin/python -m lyric_matrix --demo`. Ctrl+C stops it.

**To shut down:** `sudo poweroff`, wait ten seconds, unplug the brick, then unplug USB-C.

### 8. Stand it up

Get it working flat on a table first. Then pick one. None of these needs drilling or a frame.

- **Lean it.** Stand both panels side by side on a shelf, desk or picture ledge, leaning back against the wall. Reusable putty under the edges stops them sliding.
- **Stick it to steel.** Magnet feet turn by hand into the threaded holes in the panel backs, and hold to a fridge, filing cabinet or steel board.
- **Keep the pair lined up** with a strip of strong tape across the join at the back, over plastic only. Do not cover any circuit board or connector.

Leave the Pi beside or behind the panels with air around it, resting on something that is not metal.

**Diffuser.** Hold the acrylic to the plastic border with small pieces of clear or double-sided foam tape at the corners. Foam tape about 3 mm thick also gives the small gap that softens the dots.

### 9. When something is wrong

`setup_panels.py` finds the settings in the table for you where it can. By hand, change one thing at a time. To try a setting without saving it: `sudo .venv/bin/python scripts/panel_test.py --set hardware.gpio_slowdown=5`.

| You see | Likely cause | Try |
|---|---|---|
| Nothing at all | Ribbon in OUT, or no panel power | Check the green LED, then swap sockets |
| Still nothing, wiring certain | Panel with a chip that needs waking up | `panel_type: FM6126A` |
| Sparkles, garbage, shifting pixels | The Pi 4 is too fast for the panel | `gpio_slowdown: 5`, then 6 |
| Random lines at boot, gone once the app runs | Normal. Nothing is driving the panel yet | Nothing |
| Ghosting: faint copies on the row above or below | Rows switch before the last one is fully off | `pwm_lsb_nanoseconds: 200`, up to 300. Or a different `row_address_type` |
| Some rows dim, or whites turn pink away from the power plug | Voltage drop | Tighter terminal screws, plugs pushed fully in, lower brightness |
| Top or bottom half dark | One bent pin, a half-seated ribbon, or the wrong `rows` | Reseat and swap the ribbon. Check `rows: 32` |
| Every other row wrong, or the image squashed or doubled | Wrong scan type | Try `multiplexing: 1`, and up |
| 64x64 repeats its top half | E line not connected | Needs soldering, so avoid 64x64 panels with this board |
| Red and blue swapped | Panel wired in another order | `rgb_sequence: RBG` or `BGR` |
| One color missing | One bad data wire | New ribbon |
| Second panel dark | Ribbon 2, or `chain` still 1 | OUT to IN, `chain: 2` |
| Random flicker | Timing. The Pi is busy | `./scripts/install_pi.sh --isolate-cpu` and reboot, then `limit_refresh_hz: 100` |
| Steady flicker, worse on a phone camera | Refresh rate too low | `gpio_slowdown: 3` if the picture stays clean, then `pwm_bits: 9`, then 8 |
| Pi reboots when the screen gets bright | Power | Use the official USB-C supply. Check for undervoltage with `vcgencmd get_throttled` (0x0 is good) |
| Error mentioning `snd_bcm2835` | Sound driver still loaded | Rerun the installer, reboot |

### 10. Settings that must match the hardware

These live in `config.yaml`. The flag is the name used in the library's docs and demos.

| Config | Flag | Set it to |
|---|---|---|
| `display.rows` | `--led-rows` | Height of **one** panel: 32 |
| `display.cols` | `--led-cols` | Width of **one** panel: 64 |
| `display.chain` | `--led-chain` | Panels in a row: 2 |
| `hardware.gpio_mapping` | `--led-gpio-mapping` | `adafruit-hat`. Not `adafruit-hat-pwm`, which needs a soldered wire |
| `hardware.gpio_slowdown` | `--led-slowdown-gpio` | 4, Adafruit's advice for a Pi 4. Raise it if you see garbage. If the picture is clean, 3 or 2 may refresh faster |
| `hardware.pwm_bits` | `--led-pwm-bits` | 11 has the smoothest color. Each step down refreshes faster. Below 8 you see banding |
| `hardware.pwm_lsb_nanoseconds` | `--led-pwm-lsb-nanoseconds` | 130. Higher fixes ghosting and slows refresh |
| `hardware.limit_refresh_hz` | `--led-limit-refresh` | 0. If brightness wobbles, set it just under your measured refresh rate |

**Onboard sound** uses the same hardware timer as the panels. The library refuses to start if the two conflict. The installer turns sound off by putting `dtparam=audio=off` in `/boot/firmware/config.txt` and blacklisting `snd_bcm2835`. A USB sound card still works.

**isolcpus** tells Linux to keep one of the Pi's four cores free of ordinary work. The library parks its panel-refresh thread there, so nothing can interrupt it. What you gain is fewer random flickers, mostly noticeable on dark scenes and slow fades. It does not make anything faster, and this app has three other cores to use. Get everything else working first, then:

```
./scripts/install_pi.sh --isolate-cpu && sudo reboot
```

It keeps a backup of the original boot file beside it.

## Sources

- [rpi-rgb-led-matrix README](https://github.com/hzeller/rpi-rgb-led-matrix), read at the commit pinned in `scripts/install_pi.sh`: flags, Pi models, Pi 5 backends, GPIO4 to GPIO18, sound, isolcpus
- [Pi 5 backend merge, as described by a project that adopted it](https://github.com/ChuckBuilds/LEDMatrix/pull/334)
- [Adafruit HAT pinouts](https://learn.adafruit.com/adafruit-rgb-matrix-plus-real-time-clock-hat-for-raspberry-pi/pinouts) and the rest of that guide. Its soldering steps are for an older version of the board: pins, protection circuit, the 1A diode, and slowdown 4 for a Pi 4
- [Raspberry Pi price changes, October 2026](https://www.raspberrypi.com/news/price-increases-for-2gb-raspberry-pi-4-and-raspberry-pi-5/)
- Product pages linked in the tables
