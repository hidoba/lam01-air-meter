# Installing and updating Air Meter v1

For dashboard-only updates through the STM32, see the [experimental UART updater](uart/README.md). Its receiver and bridge require separate initial installation. Use the procedures below only with the ordinary images they support.

The display image can be programmed with an isolated GD25Q64C on an ESP32-S3 service adapter, or through USB FEL once recovery has been verified on the assembled LAM01. The unit’s original Wi-Fi module handles its existing clock and pairing protocol. The dedicated service adapter provides the flash-writing path.

## ESP32-S3 service programmer

The build targets an ESP32-S3-DevKitC-1. Confirm the variant and available pins before connecting it. [Espressif pinout](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html)

### Physical isolation

Use the NOR's package dot for pin 1. Check the adapter with a meter while everything is unpowered. The earlier **1.942 V** in-circuit result and bad IDs give reason to suspect shared power or bus contention. Repeated clip attempts cannot establish which device drove the bus.

For a permanent installation, one option is a compact passive interposer with the NOR fixed in place and two mutually exclusive jumper positions. RUN connects all eight pins to their original pads one-to-one. SERVICE disconnects all eight from the LAM01 and routes the chip only to the programmer below. Keep the RUN path short. Verify continuity and isolation in both positions before applying power. Electrically test the adapter and the normal boot path before enclosing it. No interposer PCB has been fabricated or validated.

Change positions only with **both sides unpowered**, including the LAM01 battery and charger. Never parallel a second SPI master with the original board, even with its screen dark. Never power the LAM01 from the ESP32 or XTW-5. A software jumper cannot isolate a bus.

| Isolated GD25Q64C | ESP32-S3 service side |
| --- | --- |
| 1 CS# | GPIO10 with a 10 kΩ pull-up to the service 3.3 V rail |
| 2 SO / MISO | GPIO13 |
| 3 WP# | 10 kΩ pull-up to service 3.3 V |
| 4 GND | GND |
| 5 SI / MOSI | GPIO11 |
| 6 SCLK | GPIO12 |
| 7 HOLD# | 10 kΩ pull-up to service 3.3 V |
| 8 VCC | Regulated 3.3 V with local 100 nF decoupling to pin 4. Check the adapter for existing parts. |

The pull-ups and bypass capacitor are suggested service hardware. Keep wires short. Use one supply for the isolated flash. The chip is the 2.7–3.6 V variant. Leave the 1.8 V adapter and 5 V disconnected. See the [chip datasheet](https://www.espruino.com/datasheets/GD25Q64C.pdf#page=4).

| ESP32-S3 pin | Function |
| --- | --- |
| GPIO4 | Service enable. Strap to GND before powering up the isolated programmer. Otherwise the service stays off. |
| GPIO5 | Write enable. **Leave open for the first checks.** Strap to GND only for an intentional write. |
| GPIO6 | Active-high programming indicator. Use an LED with a series resistor to ground if desired. Darkness alone does not establish success. |

### Build and provision

Install PlatformIO and use Python 3.13 or later with TLS-PSK support on the computer running the updater. [Python TLS-PSK API](https://docs.python.org/3/library/ssl.html#ssl.SSLContext.set_psk_client_callback)

```bash
# Creates a random service access point and a separate updater key
python3 lam01_wifi.py
# Or join a local network with an ignored JSON file containing ssid and password
python3 lam01_wifi.py --network .private/network.json
pio run -d wifi -e s3
pio run -d wifi -e s3 -t upload --upload-port /dev/serial/by-id/YOUR_ESP32_S3
```

Upload to the service ESP32-S3 while it is disconnected from the NOR. Upload the partition table along with the app, since v1 stages artwork updates in the ESP32's onboard flash. The credentials header, random TLS key, configured network and resulting ESP32 firmware belong in private files. Reprovisioning keeps the existing TLS key.

In access point mode, view the generated credentials locally with `python3 lam01_wifi.py --show-wifi`, join that network, and omit `--wifi-host`. In station mode, read the service IP from the ESP32 USB serial console at 115200 baud and pass it with `--wifi-host`.

### Read and install

Fit the service jumper with power disconnected. Leave the write jumper open for the two read-only checks.

```bash
python3 lam01_update.py probe --wifi --wifi-host SERVICE_IP
python3 lam01_update.py check --wifi --wifi-host SERVICE_IP
python3 lam01_update.py plan --target dashboard/build/AIR-METER-gd25q64c.bin
```

The probe should identify GD25Q64C (C8 40 17) and report read-only mode. Compare both reads with the factory or expected installed image. For installation, power down, fit the write jumper, power up in service mode, and use the exact target digest reported by the plan.

```bash
python3 lam01_update.py apply --wifi --wifi-host SERVICE_IP --confirm TARGET_SHA256
```

For later updates use `--source previous.bin --target next.bin` on both plan and apply. A known-good saved copy of the exact installed image is required. Choose `--target factory` for a restore.

The ESP32 stages the allowed sectors, verifies the full current and planned image digests, and waits for a separate commit. App-only updates stage up to 18 sectors in RAM. Updates that change the artwork or its directory record use the dedicated staging partition. The monitor flash stays untouched until the commit message. After commit, the service finishes even if Wi-Fi disconnects. Check the busy indicator and verify with a fresh `check` if the result is unclear. The monitor has a single NOR image, so loss of power while writing can require a restore from the original backup. Keep the flash in service mode until the readback has passed.

## Optional network clock

The optional `dashboard/clock` build preloads the configured network when the ignored clock credentials header is present. Add a POSIX `tz` setting to the local JSON file for the desired timezone. The default is UTC. Learn the UART wiring and isolation requirements in the [clock notes](RE.md#optional-esp32-clock). The private clock build enables time output with GPIO4 grounded at boot or after USB `ARM`. Keep the time-source TX isolated from the original Wi-Fi module's TX.

## USB FEL and recovery

The [Allwinner BootROM](https://docs.u-boot.org/en/latest/board/allwinner/sunxi.html#booting-via-the-usb-otg-fel-mode) can enter FEL if it finds no valid boot medium. A host should then see USB ID `1f3a:efe8`. The [F1C500 datasheet](https://device.report/m/97497ff21b83f2ef01c8b3125fc974ac1adc6f85fae57f823564e295f9dad966.pdf#page=6) lists USB download support. Actual pad routing, USB detection, the reported ROM identity and reliable entry with the chip installed need bench checks.

### First read-only test while the NOR is absent

1. The pass-through board ends in pads. With all power and the battery disconnected, trace the pads back to the main connector beside the Allwinner. In the supplied close-up the order from the red stripe appears to be **unreadable, GND, NC, DM, DP, GND**. Identify ground and both data lines by continuity. The other ribbon marked `VCC GND RST SCK DAT` serves the STM32.
2. On a confirmed USB data breakout use DM → D−, DP → D+ and GND → GND, with a short data pair. Leave host VBUS (+5 V), NC and the unidentified contact individually insulated. Neither the ribbon stripe nor the unknown contact establishes VBUS. Disconnect all programmers and probe power. Use the monitor's own normal supply to start it. The LCD may stay dark.
3. Check USB enumeration and ask only for the ROM version.

```bash
lsusb -d 1f3a:efe8
python3 lam01_update.py probe
```

If absent, stop and investigate the routed pair, power sequencing and possible VBUS sensing. Do not feed +5 V into an unknown pad or short NOR pins to force boot. If the ROM appears, the [FEL transport](lam01_fel.py) expects the suniv family ID `0x1663`, displayed as `F1C100s` by this tool. An unexpected report stops the process. A successful probe with no flash proves only the USB path.

### With a bootable NOR reinstalled

The board configuration and BT1 pin records assign the boot console to **Allwinner UART1, PA2 TX, PA3 RX**. The STM32 also has pins called PA2 and PA3. Its SWD and Wi-Fi lines are unrelated. The physical Allwinner PA3 test point has yet to be identified. PA2 also serves as a backlight PWM pin later in boot.

The BT1 listing at relative offsets `0x851c` and `0xb0f0` sets up UART1 for a nominal 115200 baud, 8N1. The call at `0x8624` enters `0x890c`. It polls once via `0xb2a4`. ASCII **2** (`0x32`) goes through `0x9520` to ROM address `0xffff0020`. No byte or binary `0x02` proceeds to the OS loader. The [ARM926 test](re/test_fel_boot.py) executed both images' actual UART setup and decision code with simulated registers, skipping pinmux, logging and hardware cleanup. It does not establish physical timing.

After tracing PA3, checking its voltage and ensuring no other output drives it, a level-matched TTL transmitter with a shared ground and powered-off isolation can send the trigger. Keep the adapter supply, reset and unrelated signals disconnected. Never drive an unpowered processor. Use a target-referenced buffer with power-off isolation for a boot-time burst. A passive capture of PA2 at startup can first check baud rate. The [trigger](fel_trigger.py) sends just the ASCII digit every 10 ms for about two seconds. Arrange for the burst to overlap startup. The short polling window might require timing adjustment.

```bash
python3 fel_trigger.py /dev/serial/by-id/YOUR_VERIFIED_TTL_ADAPTER
python3 lam01_update.py probe
# Only after the NOR is installed and USB recovery has been confirmed
python3 lam01_update.py check
```

Verify repeatable entry and two matching 8 MiB reads **before** relying on FEL for future writes. Normal dashboard operation does not accept a raw firmware file over USB. The [sunxi-fel commands](https://github.com/linux-sunxi/sunxi-tools/blob/master/sunxi-fel.1) run against one selected USB address. The local Ubuntu `sunxi-tools` binary in `.tools/fel/usr/bin` is hash-pinned. Its [SPI implementation](https://github.com/linux-sunxi/sunxi-tools/blob/master/fel-spiflash.c) supports the 0x1663 family and may print `Unknown (C8h)` for GigaDevice. The updater checks all three identification fields. SPI commands use RAM and hardware registers. Only `apply` requests NOR programming.

## Recovery after a power interruption

These are single-bank writes. Neither transport provides automatic rollback. Loss of power or a USB disconnect during programming can leave a partly erased application or MINFS directory. Keep the original backups. Use an isolated programmer if FEL is inaccessible.

1. Once programming has stopped, run `check` over the working transport. It saves two reads even if the image then fails layout validation. If the final target hash already matches, no further write is needed.
2. Compare the saved reads and investigate the changes. Only for a known interrupted dashboard write, use the exact damaged snapshot as the source. Repair refuses any damage outside the permitted firmware and artwork sectors and can only restore stock. Rerun the same plan with `apply` and the displayed factory hash after reviewing the differences.

```bash
python3 lam01_update.py plan --repair --source PATH_TO_CURRENT_A.bin --target factory
python3 lam01_update.py apply --wifi --repair --source PATH_TO_CURRENT_A.bin --target factory --confirm FACTORY_SHA256
```

## Offline verification

```bash
python3 re/package.py  # legacy app-only fixture for the transport tests
python3 -m unittest -q test_lam01_update test_lam01_wifi
```

The tests use simulated flash and a local TLS socket pair. They cover authentication, short transfers, disconnected clients, staging and commit, readback failures, and the first install with the artwork resource.
