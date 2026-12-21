# Air Meter v1 for LIFAair LAM01

A replacement 800 × 480 dashboard for the LAM01 air monitor. It shows PM2.5, CO₂ and HCHO together, with PM1 and PM10 when the optional STM32 extension supplies them. The firmware retains the factory Melis display, touch and device drivers and uses the existing sensor messages.

[Hardware photographs](docs/hardware/README.md) · [Screenshots](#screenshots) · [Firmware map](RE.md) · [Installation](UPDATES.md)

![Pixel Console dashboard with synthetic readings](dashboard/assets/dashboard-pixel.png)

- Swipe a plot to look back through up to 24 hours of readings held in RAM. Tap a plot to inspect that instant across all three sensors. Tap **Back to live** in the header to resume following new readings.
- Use the range menu to select 1 minute, 15 minutes, 1 hour, 6 hours or 24 hours. The renderer uses the coordinates supplied by the stock touchscreen interface, which supplies a single contact.
- Pixel Console uses a dark palette, stepped panel edges, bitmap numbers and the pixel-art sky behind the readings. The header shows the current time. Tap **Wi-Fi** for radio status and setup.
- Each plot has a solid baseline at 0 µg/m³, 400 ppm or 0.00 mg/m³. PM2.5 scales to the highest visible sample with about 12.5% headroom rounded up. [Example with PM2.5 between 8 and 10](dashboard/assets/pm-scale.png).
- Dashed lines mark 5 and 15 µg/m³ for PM2.5 and 0.05 and 0.10 mg/m³ for HCHO when in view. CO₂ is green through 800 ppm, amber through 1,499 ppm and red from 1,500 ppm. The colors describe the current reading. [UK HSE guidance](https://www.hse.gov.uk/ventilation/using-co2-monitors.htm) associates sustained readings above 1,500 ppm in occupied rooms with poor ventilation.
- The [automatic backlight](RE.md#automatic-backlight) smooths eight sensor samples, checks for missed brightness changes and uses the brightest factory setting in strong light. Missing status replies show dashes and turn the dot beside the clock red.
- Current readings drive the motion in the right-hand panels. Particles, mesh and smoke span the full height of their colored panels. If the sky artwork cannot load, the renderer draws a simple planet and mountain ridges.
- Both power screens read their artwork from a dedicated MINFS resource. The default uses the supplied glitchcore pixel art. The local personal build uses the two optional images in `.private/`.

## Screenshots

These 800 × 480 frames use the public artwork and simulated readings. Select an image to enlarge it.

| Startup | Countdown | Shutdown |
| --- | --- | --- |
| ![Pixel sky at startup](dashboard/assets/public-startup.png) | ![Countdown over the startup artwork](dashboard/assets/public-countdown.png) | ![Public shutdown screen](dashboard/assets/public-shutdown.png) |

| Automatic PM2.5 scale | Wi-Fi status | Wi-Fi setup |
| --- | --- | --- |
| ![PM2.5 readings between 8 and 10](dashboard/assets/pm-scale.png) | ![Wi-Fi connection status and meter clock](dashboard/assets/wifi-status.png) | ![Wi-Fi setup instructions](dashboard/assets/wifi-setup.png) |

The [one-time UART build](uart/README.md) shows the startup artwork from the first shell frame. A five-segment bar and seconds appear over the same image, then the dashboard opens directly. The ordinary dashboard-only build replaces the countdown and keeps the existing early shell logo.

## Hardware

[![Inside the LAM01 with the two pass-through cables marked](docs/hardware/board-cables.webp)](docs/hardware/README.md)

[See the full hardware gallery](docs/hardware/README.md) for close-ups of the processors, flash, connectors, display stack and sensors. The [bench log](LAM01-hardware.md#off-board-installation-and-readback) covers programming and verification.

## Rendering on ARM9

The firmware draws motion on a 3 × 3 pixel grid and blits a 300 × 426 strip on animation ticks. Normal redraws still update the whole dashboard. Sixteen-sample summaries speed up long history redraws and preserve peaks and gaps. Touch movement is coalesced at the display timer so fast drags do not queue full renders.

The animation timer targets 20 frames per second assuming a 100 Hz Melis tick. The emulator verifies the partial bitmap coordinates and full-frame fallback. The LCD transfer and achievable frame rate still need to be measured on the meter.

## Build

The image builder expects two identical 8 MiB GD25Q64C backups and two identical 128 KiB STM32F071 backups from the supported factory revision, under `lam01-backup/`. It verifies their SHA-256 digests before applying fixed-offset changes. See the [firmware notes](RE.md) for the layout and [hardware notes](LAM01-hardware.md) for sensor details.

On Linux, use Python 3 with Pillow and Unicorn, the Lato fonts under `/usr/share/fonts/truetype/lato`, and the GNU Arm Embedded toolchain on PATH. The toolchain in `.tools/arm/` also works when installed there.

```bash
bash dashboard/build_v1.sh
# With two local 800 × 480 files named .private/startup.png and .private/shutdown.png
bash dashboard/build_v1.sh --personal
python3 lam01_update.py plan
```

The build produces `dashboard/build/AIR-METER-gd25q64c.bin` for the display and `dashboard/build/TEST-stm32f071.bin` for the optional STM32 extension. The Allwinner build also works with the factory STM32. Compare the files against `dashboard/build/AIR-METER-SHA256SUMS`. Keep your factory dumps and generated images private.

The [XTW-5F installer](UPDATES.md#off-board-xtw-5f-installation) supports the ordinary dashboard and the one-time UART boot receiver on an isolated GD25Q64C.

## Wired dashboard updates

The experimental [UART updater](uart/README.md) uses the NanoDAP and the existing STM32 to Allwinner serial link. It requires a one-time installation on both chips. The Allwinner image was programmed and verified off-board. The STM32 bridge and end-to-end update path have passed offline tests and still need a live test.

## Wi-Fi updates and time

Open **Wi-Fi → Wi-Fi setup → Start Wi-Fi setup** to request setup mode on the original radio. The dashboard can request setup and show radio status. It cannot supply network credentials to the radio. The [LA500 manual](https://manuals.plus/m/905f77c0b7772cd9513897d87f0834e1e28743cd467077f4dbae1c61674f5013.pdf#page=7) describes the vendor phone workflow. Direct provisioning from a PC remains unverified.

The personal build optionally reads the `ssid` field of `.private/network.json` for the target label. Only the name is embedded. The radio receives no credentials from this button. Default builds omit the label. The dashboard reads the connection state from the STM32. A green icon indicates the radio's connected state, a slash indicates disconnection, amber indicates setup or pending confirmation and gray indicates unknown status. The packets do not identify the active network, signal strength or last successful clock sync.

The Wi-Fi updater runs on a separate ESP32-S3 connected to the isolated GD25Q64C. It can install v1 and later full images, including changes to artwork. The updater can run its own service access point or join a locally configured network. The optional ESP32-S3 clock build can use the same local network settings for SNTP and send time to the STM32 over its verified UART protocol. See the [service setup and update commands](UPDATES.md).

The firmware, display renderer and Wi-Fi client passed offline tests. ARM926 emulation exercised the two power screens, dashboard, representative UART replies and touch controls. An earlier dashboard booted on the meter. The newest build still needs a live check of startup, touch, shutdown, Wi-Fi association and clock sync.
