# Updating the LAM01 dashboard over UART

**Experimental.** The computer uses a NanoDAP over SWD to pass frames to the STM32. Its existing USART3 link goes to UART2 on the Allwinner. A receiver in the second boot stage (BT1) writes the GD25Q64C before the operating system starts. This keeps the receiver available if the dashboard itself cannot load.

## One-time installation

Both endpoints need new firmware for the NanoDAP route. The factory STM32 and earlier dashboard builds cannot install this upgrade over UART. The normal display-only flash tools intentionally reject BT1 changes. The commands below generate images and audit them offline. They do **not** install either endpoint.

Use the [normal build prerequisites](../README.md#build) and verified backups for this exact revision. Run from the repository root.

```bash
bash dashboard/build_v1.sh
bash uart/build.sh
(cd dashboard/build/uart && sha256sum --check SHA256SUMS)
python3 lam01_uart.py audit --source /path/to/previous/AIR-METER-gd25q64c.bin
source re/env.sh
python3 re/test_boot_logo.py
python3 re/test_uart.py
python3 re/test_mailbox.py
```

Archive the following files **privately** before building another release.

| File | Purpose |
| --- | --- |
| `dashboard/build/uart/UART-gd25q64c.bin` | One-time NOR image with the selected dashboard, artwork, BT1 receiver and embedded key |
| `dashboard/build/uart/UART-stm32f071.bin` | One-time STM32 image with a bridge added to the verified factory firmware. It omits the optional PM1 and PM10 extension |
| `dashboard/build/uart/base.bin` | Ordinary dashboard build corresponding to this installation. Use as the first update source |
| `dashboard/build/uart/SHA256SUMS` | Expected hashes of these three files |
| `.private/lam01-uart.key` | Generated 32-byte authentication key, mode 0600. Keep it across builds. A replacement key will not match the receiver |

The audit compares archived files only. Before installing, verify an independent recovery route, save two matching live reads of each chip and check for changed settings. The receiver needs initial access via confirmed USB FEL or an isolated NOR programmer. The bridge needs separate SWD programming. Preserve live settings and verify both devices by readback. A power failure during the **initial BT1 installation** can prevent boot and require off-board recovery. The journal only covers subsequent dashboard updates.

The [XTW-5F procedure](../UPDATES.md#off-board-xtw-5f-installation) covers the isolated NOR only. The STM32 bridge needs a separate installation. See the [off-board verification log](../LAM01-hardware.md#off-board-installation-and-readback).

## Startup artwork

The one-time NOR build encodes the existing startup frame as the shell's 800 × 480 top-down 32-bit bitmap. It packs it with the original AZ10 codec, stores it at `0x6c0000` beyond the journal, and redirects the MINFS logo entry. The stock logo bytes remain unreferenced. The application adds its countdown to the same artwork. The timer, UART startup and transition to the parent window keep their factory cadence. There is no second splash.

The [decoder test](../re/test_boot_logo.py) re-extracts the packaged NOR and executes the original ARM decompressor. The [window test](../re/check_arm.py) checks the countdown, completion message, cleanup and first dashboard paint. Actual device timing still needs verification.

## Subsequent dashboard releases

Use the same artwork and logo encoder as the original installation. The client reconstructs the MINFS used-space field in the shared application header sector. Changing the logo itself requires a new initial installation. Build the new ordinary dashboard, leaving the installed receiver and bridge unchanged. Keep the matching bridge build in `dashboard/build/uart` for identification. The Linux client uses OpenOCD 0.12 with one matching CMSIS-DAP HID probe. Set `LAM01_DAP_SERIAL` to its serial number unless already configured locally.

For the NanoDAP route use common ground, TCK/CK to SCK and TMS/IO to DAT. Use normal meter power. Leave probe power outputs and reset disconnected. The computer uses SWD, so the NanoDAP's U_TX and U_RX remain disconnected. The DM and DP pads are unrelated to this link.

Start each online command with the STM32 running in powered standby and the screen off. Press the meter power button **once**, only when prompted. The display can remain dark for about two minutes while data is transferred. Leave the power, button and probe alone until the command finishes. Look for `Receiver answered` and hexadecimal acknowledgment numbers. The receiver checks the package at `6000`. Wait for the final `UART completed` message. The receiver runs at boot and continues to the dashboard afterward. Allow the device to return to standby between commands.

```bash
old=/path/to/archived/base.bin
new=dashboard/build/AIR-METER-gd25q64c.bin
python3 lam01_uart.py plan --source "$old" --target "$new"
python3 lam01_uart.py probe --swd
python3 lam01_uart.py check --swd --source "$old" --target "$new"
# Only after checking the version and the complete SHA-256 printed by plan
python3 lam01_uart.py apply --swd --source "$old" --target "$new" --confirm FULL_TARGET_SHA256
```

- `plan` is offline. `probe` tests the handshake. `check` sends the full package with write permission disabled. Neither command authorizes a new NOR write. Any previously committed journal is recovered automatically at boot.
- `apply` requires a changed dashboard and a matching full target digest. It updates **dashboard code only**. Artwork, BT1, STM32 firmware and Wi-Fi firmware are outside the protocol. At 9,600 baud 8N1, allow at least 80 seconds plus programming and host overhead. Keep power stable through the next boot.
- After successful readback and boot, archive the ordinary target as the next source. Keep all earlier versions. A missing final acknowledgment leaves the outcome uncertain. After a normal restart, use `check` with the candidate as both source and target to identify whether its dashboard sectors are installed. Never assume a timeout means the chip was unchanged.
- `--port /dev/ttyUSB0` is an alternative for a **separately isolated** logic-level serial test fixture on Allwinner UART2. Verify voltage levels and disconnect the competing STM32 transmitter first. The ordinary assembled meter should use `--swd`. The built-in Wi-Fi module has no update transport here.

## Bench result

The first check-only run stopped during transfer after another button press. The old dashboard booted unchanged. Repeating the check with the button left alone completed all 289 frames and returned `6001`. A separate install completed with `6002`, which the boot receiver emits after flash readback and journal cleanup. The meter booted into the updated dashboard with Wi-Fi status and a battery gauge. The STM32 returned to normal operation. This test used the original sensor wiring and a NanoDAP on SWD. It did not exercise a physical power failure during commit.

## Protocol and recovery

The [board information](../RE.md#interfaces) assigns PE7 and PE8 to UART2. The receiver uses the factory BT1 clock assumption of 102 MHz and divisor 664. It listens briefly for `AMU1`, then restores the previous clock gates and pin configuration. The original UART1 console and USB recovery decision are separate. Check actual baud, boot overlap, SWD standby access and display power on hardware before attempting an update.

A bench installation used the STM32F071CBT6 with 2 KiB flash pages. Two fresh 128 KiB reads matched the factory backup. Only the four changed pages at offsets `0x7000`, `0x6000`, `0x1800` and `0x0800` were programmed, in that order. The complete readback matched the bridge build. This installation used `WT1_CET=1 bash uart/build.sh` for a radio sending UTC+8 time to a meter in Central Europe. The client must use the exact installed build options.

The client checks the bridge code and hook sites before writing the SRAM mailbox at `0x20002000`. The STM32 keeps the normal watchdog, button and sensor tasks running. It suppresses ordinary USART3 output during the service session. The mailbox accepts a single pending frame and returns the last four-byte acknowledgment.

The 73,824-byte package contains a 64-byte header, 18 complete sectors and a 32-byte keyed [BLAKE2s tag](https://www.rfc-editor.org/rfc/rfc7693.html). The header authenticates the expected installed sectors and the write permission. The receiver accepts 289 numbered frames, each with a 256-byte data area and CRC-16/CCITT-FALSE. It verifies the tag, source, application bounds and unchanged neighboring bytes before accepting a separate commit command. Authentication provides integrity. It provides no encryption or physical protection against access to the NOR.

The only application bytes permitted to change are `[0x1331a8, 0x143adc)` and the four-byte compressed length at `0x24794`. The receiver stages a second copy in the initially empty range `[0x6a0000, 0x6b4000)`. It uses [GD25Q64C sector erase and page program](https://www.mouser.com/datasheet/2/870/gd25q64c_v3_2_20210513-1668107.pdf#page=31), with readback. The journal has separate sectors for its commit marker and metadata. After committing it re-reads and authenticates the journal, writes application sectors first, updates the length sector last and clears the marker. Scratch data remains, so the physical chip hash differs from the ordinary build hash. A restart can finish an interrupted publication. Corrupt committed data diverts to the factory recovery routine. A valid but malfunctioning dashboard requires another update to roll back.

The offline tests execute compiled ARM926 and Cortex-M0 code with simulated peripherals and fake the SWD memory port. They cover normal dispatch, malformed frames, interrupted programming, recovery and a reverse update. They cannot establish real UART timing, electrical behavior, physical flash protection, DMA operation or USB recovery access.
