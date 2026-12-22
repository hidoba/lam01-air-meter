# Air Meter v1 for LIFAair LAM01

A replacement 800 × 480 dashboard for the LAM01 air monitor. It shows PM2.5, CO₂ and HCHO together, with PM1 and PM10 when the optional STM32 extension supplies them. The firmware retains the factory Melis display, touch and device drivers and uses the existing sensor messages.

[HOWTO](#howto) · [Web dashboard](web/README.md) · [Home Assistant](web/README.md#home-assistant) · [Screenshots](#screenshots) · [Hardware photographs](docs/hardware/README.md) · [Firmware map](RE.md) · [Updates](uart/README.md#subsequent-dashboard-releases)

## HOWTO

**Want readings on a phone or computer?** The [web dashboard](web/README.md) reads PM1, PM2.5, PM10, CO₂ and HCHO over the LAN using the original radio. It works with a wired computer and needs no firmware changes on the supported device.

**Already running Air Meter?** Jump to [Wi-Fi setup](#connect-the-original-radio-without-a-phone) or [updating an installed UART dashboard](uart/README.md#subsequent-dashboard-releases). For a factory meter, start below.

| Goal | What you need | What changes |
| --- | --- | --- |
| Preview the dashboard | Linux PC | Local demo images only |
| Install the dashboard once | NanoDAP for backup, XTW-5F and an off-board flash adapter | Display flash only. The STM32 firmware stays unchanged. |
| Update later without desoldering | Same tools, plus STM32F071 programming software for the NanoDAP | Install the display receiver and STM32 bridge once. Later updates use three NanoDAP wires. |

The built-in radio handles Wi-Fi and time. Firmware updates over Wi-Fi require a [separate ESP32-S3 programmer](UPDATES.md#esp32-s3-service-programmer) and an electrically isolated flash chip.

### 1. Prepare a Linux PC

Run these commands in Bash on Debian or Ubuntu. Run later commands from the repository root. In a new terminal, reactivate the environment with `source .private/setup/bin/activate`.

```bash
sudo apt install git build-essential python3-venv fonts-lato
git clone https://github.com/hidoba/lam01-air-meter.git
cd lam01-air-meter
umask 077
python3 -m venv .private/setup
source .private/setup/bin/activate
python3 -m pip install 'Pillow>=9.1'
```

**Optional preview.** This runs the renderer tests and creates `dashboard/build/pixel-demo.bmp` with simulated readings. You can stop here without a meter or firmware backups.

```bash
mkdir -p dashboard/build
python3 dashboard/font.py
python3 dashboard/artwork.py
cc -O2 -Idashboard/build dashboard/ui.c dashboard/test_ui.c -o dashboard/build/test_ui
dashboard/build/test_ui dashboard/build/artwork-public.dat preview
```

For a physical installation, also install the cross-compiler, emulator, USB tools and Wi-Fi helper dependencies.

```bash
sudo apt install gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi \
  openocd tcl libusb-1.0-0 usbutils iw
python3 -m pip install unicorn==2.1.4 pyusb capstone
```

### 2. Check compatibility and back up both chips

**Check the STM32 before removing the flash chip.** This project patches specific factory binaries at fixed offsets. The [backup procedure](UPDATES.md#factory-backups) checks the STM32 first so you can stop early if your meter differs. Even units with the same model number can have different settings or history. Keep two independent reads of each chip and a separate recovery copy. Factory images are private and excluded from Git.

| Chip | Files required under `lam01-backup/` | Size per file |
| --- | --- | --- |
| STM32F071CBT6 | `stm32f071-a.bin`, `stm32f071-b.bin` | 128 KiB |
| GD25Q64C | `gd25q64c-a.bin`, `gd25q64c-b.bin` | 8 MiB |

### 3. Build and check the dashboard offline

```bash
python3 re/extract.py && bash dashboard/build_v1.sh
```

The extractor checks both backup pairs and their expected hashes. The build reopens the packaged files, runs the ARM emulator and verifies the output hashes. **Stop on any error.** For custom power screens, see [Build](#build) before proceeding.

### 4. Choose one installation

- **Display only.** Follow the [off-board XTW-5F instructions](UPDATES.md#off-board-xtw-5f-installation) with **`--uart` omitted** throughout. The target is `dashboard/build/AIR-METER-gd25q64c.bin`. Leave the STM32 unchanged. The factory logo still appears briefly.
- **Future wired updates.** Follow the [one-time UART installation](uart/README.md#one-time-installation) now, before soldering the chip back. This path replaces the early logo too. Archive the generated key and `base.bin` and program the NOR with **`--uart`**. `TEST-stm32f071.bin` is a different sensor extension and cannot act as the bridge.

### 5. Verify the first boot and connect Wi-Fi

Once the NOR passes both readbacks, unplug the programmer. With the meter unpowered, refit the chip in its original orientation and reconnect the display and sensors. Restore normal power. If you chose wired updates, [install the bridge](uart/README.md#install-the-bridge) before testing an update. Start the meter. Check for the countdown, three charts and a battery gauge. Give the sensors time to warm up. Tap a plot to inspect a reading and **Back to live** to resume.

If the header already says **Connected**, check the clock. Otherwise follow [Wi-Fi setup without a phone](#connect-the-original-radio-without-a-phone) on a trusted 2.4 GHz network. The radio remembers the network across restarts. If the time is off by several hours, see the [radio clock notes](RE.md#stock-radio-provisioning-verified-on-the-bench).

## Dashboard

![Pixel Console dashboard with synthetic readings](dashboard/assets/dashboard-pixel.png)

- Swipe a plot to look back through up to 24 hours of readings held in RAM. Tap a plot to inspect that instant across all three sensors. Tap **Back to live** in the header to resume following new readings.
- **Auto** starts with a 15-minute chart. After 15 minutes of history it shows 1 hour, after 1 hour it shows 6 hours, and after 6 hours it shows 24 hours. The top-right button shows the current range. Inspecting history pauses automatic changes until you return to live.
- Tap that button to pin 1 minute, 15 minutes, 1 hour, 6 hours or 24 hours for the rest of the session. Choose **Auto** to resume automatic sizing and return to live readings.
- Pixel Console uses a dark palette, stepped panel edges, bitmap numbers and the pixel-art sky behind the readings. The header shows connection status, the current time and a five-segment battery gauge. Tap the Wi-Fi icon for details and setup. A dash inside the battery means the reading is unavailable.
- Only the meter’s graph lines and their dots use trailing averages. PM2.5 uses about 20 seconds, CO₂ 10 seconds and HCHO 5 seconds. Missing readings break that sensor’s line and restart its average. A clock jump such as daylight saving time starts a fresh chart on the meter so earlier points cannot be relabeled. The digits, history readout, PM2.5 scale and spike markers use the original readings. The separate live web dashboard, CSV and Home Assistant data stay unchanged.
- Each plot has a solid baseline at 0 µg/m³, 400 ppm or 0.00 mg/m³. PM2.5 uses the 99th percentile of visible readings with about 17% headroom. A triangle at the top marks a peak above the scale. [Example of a reading of 15 and a brief spike to 24](dashboard/assets/pm-spike.png).
- The grid follows the clock across all three charts. The 24-hour view labels 00:00, 04:00, 08:00, 12:00, 16:00 and 20:00. A dotted line marks midnight. The shorter ranges use hour, ten-minute, five-minute and fifteen-second intervals. The factory STM32 and UART bridge report hours and minutes, so sub-minute timing is approximate.
- Dashed lines mark 5 and 15 µg/m³ for PM2.5 and 0.05 and 0.10 mg/m³ for HCHO when in view. CO₂ is green through 800 ppm, amber through 1,499 ppm and red from 1,500 ppm. The colors describe the current reading. [UK HSE guidance](https://www.hse.gov.uk/ventilation/using-co2-monitors.htm) associates sustained readings above 1,500 ppm in occupied rooms with poor ventilation.
- The [automatic backlight](RE.md#automatic-backlight) smooths eight sensor samples, checks for missed brightness changes and uses the brightest factory setting in strong light. Missing status replies show dashes and turn the dot beside the clock red.
- Current readings drive the motion in the right-hand panels. More PM2.5 adds brighter flecks and higher CO₂ tightens the mesh. The visual effects use the selected readings when inspecting history. If the sky artwork cannot load, the renderer draws a simple planet and mountain ridges.
- Both power screens read their artwork from a dedicated MINFS resource. The default uses the supplied glitchcore pixel art. The local personal build uses the two optional images in `.private/`.

## Screenshots

These 800 × 480 frames use the public artwork and simulated readings. Select an image to enlarge it.

| Startup | Countdown | Shutdown |
| --- | --- | --- |
| ![Pixel sky at startup](dashboard/assets/public-startup.png) | ![Countdown over the startup artwork](dashboard/assets/public-countdown.png) | ![Public shutdown screen](dashboard/assets/public-shutdown.png) |

| Automatic PM2.5 scale | Wi-Fi status | Wi-Fi setup |
| --- | --- | --- |
| ![PM2.5 readings between 8 and 10](dashboard/assets/pm-scale.png) | ![Wi-Fi connection status and meter clock](dashboard/assets/wifi-status.png) | ![Wi-Fi setup instructions](dashboard/assets/wifi-setup.png) |

### Air quality effects

The same renderer shows PM2.5 at 5, 15 and 50 µg/m³ and CO₂ at 500, 1,000 and 2,000 ppm from left to right.

![Three densities of airborne particles and the CO₂ mesh](dashboard/assets/density.png)

The [one-time UART build](uart/README.md) shows the startup artwork from the first shell frame. A five-segment bar and seconds appear over the same image, then the dashboard opens directly. The ordinary dashboard-only build replaces the countdown and keeps the existing early shell logo.

## Hardware

[![Inside the LAM01 with the two pass-through cables marked](docs/hardware/board-cables.webp)](docs/hardware/README.md)

[See the full hardware gallery](docs/hardware/README.md) for close-ups of the processors, flash, connectors, display stack and sensors. The [bench log](LAM01-hardware.md#off-board-installation-and-readback) covers programming and verification.

## Rendering on ARM9

The firmware draws motion on a 3 × 3 pixel grid and blits a 300 × 426 strip on animation ticks. Normal redraws still update the whole dashboard. Forty-sample summaries speed up long history redraws and preserve peaks and gaps. Touch movement is coalesced at the display timer so fast drags do not queue full renders.

The animation timer targets 20 frames per second assuming a 100 Hz Melis tick. The emulator verifies the partial bitmap coordinates and full-frame fallback. The LCD transfer and achievable frame rate still need to be measured on the meter.

## Build

The image builder expects two identical 8 MiB GD25Q64C backups and two identical 128 KiB STM32F071 backups from the supported factory revision, under `lam01-backup/`. It verifies their SHA-256 digests before applying fixed-offset changes. See the [firmware notes](RE.md) for the layout and [hardware notes](LAM01-hardware.md) for sensor details.

On Linux, use Python 3 with Pillow and Unicorn, the Lato fonts under `/usr/share/fonts/truetype/lato`, and the GNU Arm Embedded toolchain on PATH. The toolchain in `.tools/arm/` also works when installed there.

```bash
bash dashboard/build_v1.sh
python3 lam01_update.py plan
```

For custom power screens, save two 800 × 480 PNGs as `.private/startup.png` and `.private/shutdown.png`. Use `bash dashboard/build_v1.sh --personal` in place of the ordinary build command. Choose the artwork before the first installation. Subsequent UART updates must keep it unchanged.

The build produces `dashboard/build/AIR-METER-gd25q64c.bin` for the display and `dashboard/build/TEST-stm32f071.bin` for the optional STM32 extension. The Allwinner build also works with the factory STM32. Compare the files against `dashboard/build/AIR-METER-SHA256SUMS`. Keep your factory dumps and generated images private.

For an optional check of the updater tools without hardware, see [Reproduce offline](RE.md#reproduce-offline).

The [XTW-5F installer](UPDATES.md#off-board-xtw-5f-installation) supports the ordinary dashboard and the one-time UART boot receiver on an isolated GD25Q64C.

## Wired dashboard updates

The experimental [UART updater](uart/README.md) uses the NanoDAP and the existing STM32 to Allwinner serial link. It requires a one-time installation on both chips. The Allwinner image was programmed and verified off-board. The STM32 bridge passed full flash readback on the meter. A subsequent dashboard update completed through the NanoDAP and the existing serial link with no chip removal. The operator confirmed the updated dashboard, connected status and battery gauge.

## Wi-Fi updates and time

### Connect the original radio without a phone

If the meter already shows **Connected**, it remembers its Wi-Fi. Starting setup again can replace the existing settings. The meter shows the connection state reported by its radio. The observed packets omit the active network name and signal strength. The dashboard hides the name and marks signal strength unavailable. Neither display build embeds a network name or password.

**Privacy warning.** Nearby SmartConfig receivers can learn the Wi-Fi password during setup. Only use this in a trusted location. The stock radio can communicate with vendor services.

1. Connect a Linux computer to the intended **2.4 GHz WPA2-Personal** Wi-Fi. Install `iw` and Python 3 with `venv`. The current helper accepts printable ASCII network names without backslashes and passwords of 8 to 32 bytes.
2. Run these commands in the repository folder. The last command checks the current Wi-Fi adapter and asks for the password without echoing it.

   ```bash
   # Skip environment creation if you completed the HOWTO.
   python3 -m venv .private/setup
   source .private/setup/bin/activate
   python3 -m pip install unicorn==2.1.4
   python3 wifi-setup.py
   ```

3. When prompted, tap the meter’s Wi-Fi icon, choose **Set up Wi-Fi** or **Change Wi-Fi**, then **Start listening**. This tells the radio to wait for network details. It does not send the password.
4. When the meter asks for Wi-Fi details, double-check the computer’s network and type `SEND` in the terminal. Stop with Ctrl-C when **Wi-Fi only** or **Connected** appears. The helper stops automatically after 60 seconds. Confirm the meter joined the intended network using the router’s client list.

Use `--interface wlan0` to choose between adapters. The helper downloads the pinned BroadLink SDK archive into memory, or accepts a local copy with `--sdk path/to/BLLetCoreAndroid-2.14.10.aar`. Run `python3 wifi-setup.py --test` for an encoder check with dummy data. The helper uses the same encoder as the [successful bench test](RE.md#stock-radio-provisioning-verified-on-the-bench). The released interactive workflow still needs a full bench test.

### Firmware updates

The Wi-Fi updater runs on a separate ESP32-S3 connected to the isolated GD25Q64C. It can install v1 and later full images, including changes to artwork. The updater can run its own service access point or join a locally configured network. The optional ESP32-S3 clock build can use the same local network settings for SNTP and send time to the STM32 over its verified UART protocol. See the [service setup and update commands](UPDATES.md).

The firmware, display renderer and Wi-Fi client passed offline tests. ARM926 emulation exercised the two power screens, dashboard, representative UART replies and touch controls. The stock Wi-Fi radio reconnected after a restart. The companion converted the received UTC+8 time to local CET on the bench. Button behavior, charge thresholds and long-term stability still need more testing.

## Additional offline and bench tools

- Run `bash dashboard/build_web.sh` with Clang 21 and wasm-ld 21 to create a self-contained [display simulation](dashboard/web.html) at `dashboard/preview.html`. This uses the firmware renderer with fallback artwork and synthetic samples. Use `--captures` only for a private preview with your own decoded recordings. With Playwright and its Chromium installed, run `python3 dashboard/check_web.py`.
- With the matching backups and build dependencies in place, `bash re/verify.sh` runs extraction, indexing, the public build, ARM checks and host tests in a disposable private directory. Your selected firmware and preview stay unchanged.
- [Probe identification](nanodap_info.py) queries the MuseLab probe. The [STM32 backup helper](stm32_read.py) requires `LAM01_DAP_SERIAL`. [Example Linux USB rules](udev) include placeholders for your own serial numbers. See the [backup procedure](UPDATES.md#factory-backups) before connecting hardware.
