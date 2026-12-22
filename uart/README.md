# Updating the LAM01 dashboard over UART

**Experimental.** The computer uses a NanoDAP over SWD to pass frames to the STM32. Its existing USART3 link goes to UART2 on the Allwinner. A receiver in the second boot stage (BT1) writes the GD25Q64C before the operating system starts. This keeps the receiver available if the dashboard itself cannot load.

## One-time installation

Both endpoints need new firmware for the NanoDAP route. The factory STM32 and earlier dashboard builds cannot install this upgrade over UART. The normal display-only flash tools intentionally reject BT1 changes. The commands below generate images and audit them offline. They do **not** install either endpoint.

Start with the [HOWTO](../README.md#howto) through step 3. Run the following from the repository root after building the ordinary dashboard with your chosen artwork. For a factory meter, use the original NOR backup as the audit source. If an ordinary dashboard is already installed, substitute its exact archived display image.

The default bridge keeps the radio’s time. Only if the radio reports UTC+8 and the meter needs Central European time, replace the first command with `WT1_CET=1 bash uart/build.sh`. Record that choice for future builds. [Clock behavior](../RE.md#stock-radio-provisioning-verified-on-the-bench)

```bash
bash uart/build.sh
(cd dashboard/build/uart && sha256sum --check SHA256SUMS)
python3 lam01_uart.py audit --source lam01-backup/gd25q64c-a.bin
source re/env.sh
python3 re/test_boot_logo.py
python3 re/test_uart.py
python3 re/test_mailbox.py
```

The builder stages the complete set and moves an existing build into `dashboard/build/uart-previous-*/uart/` before publishing. If interrupted between renames, the previous directory remains there. Check its manifest before use. Keep a separate **private** archive of the following files outside the build tree.

| File | Purpose |
| --- | --- |
| `dashboard/build/uart/UART-gd25q64c.bin` | One-time NOR image with the selected dashboard, artwork, BT1 receiver and embedded key |
| `dashboard/build/uart/UART-stm32f071.bin` | One-time STM32 image with a bridge added to the verified factory firmware. It omits the optional PM1 and PM10 extension |
| `dashboard/build/uart/base.bin` | Ordinary dashboard build corresponding to this installation. Use as the first update source |
| `dashboard/build/uart/SHA256SUMS` | Expected hashes of these three files |
| `dashboard/build/uart/service.bin` and `service.sym` | Receiver objects required next to the archived NOR and base for an offline `--uart --candidate` audit |
| `dashboard/build/uart/bridge.bin` and `bridge.sym` | Keep the exact installed bridge objects for SWD version checks. Preserve the whole UART build directory including the ELF files. |
| `.private/lam01-uart.key` | Generated 32-byte authentication key, mode 0600. Keep it across builds. A replacement key will not match the receiver |

The audit compares files on disk. Check the changed blocks and save a separate recovery copy of the complete `dashboard/build/uart/` directory and the key. A power loss during the first bootloader installation can prevent boot. The journal only covers later dashboard updates.

### Install the receiver

Follow the [off-board XTW-5F procedure](../UPDATES.md#off-board-xtw-5f-installation) using `--uart` for the audit, check and install. After verification, unplug the programmer and refit the NOR with the meter unpowered. Reconnect the display and sensors. The new dashboard can run with the factory STM32 while you prepare the bridge.

### Install the bridge

The repository builds the bridge image. This one-time programming step requires a separate STM32 flash tool with CMSIS-DAP support. The included `swd.cfg` only exposes a memory access port for backup and subsequent transfers.

1. With power off, connect the [three NanoDAP wires](../LAM01-hardware.md#stm32-debug-connector-and-probe-choice). Power the meter normally. Leave the probe’s power outputs disconnected.
2. Select STM32F071CBT6 over SWD. Read all 128 KiB from `0x08000000` and compare the result with your verified factory backup. Stop if anything differs. The last two pages contain settings and history. Keep a working recovery path before writing.
3. Load `dashboard/build/uart/UART-stm32f071.bin` as a raw binary at `0x08000000`. Select page erase for **only the changed 2 KiB pages** listed by the offline audit. The [bench result](#protocol-and-recovery) gives their offsets and programming order. Avoid mass erase, unlock and option-byte changes. If the tool cannot limit the write to those pages, stop.
4. Save a fresh full 128 KiB readback as `.private/bridge-readback.bin`. Check it with `cmp .private/bridge-readback.bin dashboard/build/uart/UART-stm32f071.bin`. A successful comparison produces no output. Return the meter to normal operation and [check the dashboard](../README.md#5-verify-the-first-boot-and-connect-wi-fi).
5. For a handshake test, [set the probe serial](#subsequent-dashboard-releases), put the meter in powered standby and run `python3 lam01_uart.py probe --swd`. Press the power button once when prompted. Wait for `UART completed: probe`. No new dashboard is required for this test.

## Startup artwork

The one-time NOR build encodes the existing startup frame as the shell's 800 × 480 top-down 32-bit bitmap. It packs it with the original AZ10 codec, stores it at `0x6c0000` beyond the journal, and redirects the MINFS logo entry. The stock logo bytes remain unreferenced. The application adds its countdown to the same artwork. The timer, UART startup and transition to the parent window keep their factory cadence. There is no second splash.

The [decoder test](../re/test_boot_logo.py) re-extracts the packaged NOR and executes the original ARM decompressor. The [window test](../re/check_arm.py) checks the countdown, completion message, cleanup and first dashboard paint. Actual device timing still needs verification.

## Subsequent dashboard releases

Use the same artwork and logo encoder as the original installation. The client reconstructs the MINFS used-space field in the shared application header sector. Changing the logo itself requires a new initial installation. Build the new ordinary dashboard, leaving the installed receiver and bridge unchanged. Keep the matching bridge build in `dashboard/build/uart` for identification. The Linux client uses OpenOCD 0.12 with one matching CMSIS-DAP HID probe. Set `LAM01_DAP_SERIAL` to its serial number unless already configured locally.

For the NanoDAP route use common ground, TCK/CK to SCK and TMS/IO to DAT. Use normal meter power. Leave probe power outputs and reset disconnected. The computer uses SWD, so the NanoDAP's U_TX and U_RX remain disconnected. The DM and DP pads are unrelated to this link.

Find the NanoDAP’s USB `iSerial` with `lsusb -v -d 0d28:0204`. Replace the placeholder with the serial string, leaving out the descriptor index.

```bash
export LAM01_DAP_SERIAL='YOUR_NANODAP_USB_SERIAL'
```

If you cancel with Ctrl-C at the power-button prompt, keep the probe connected while OpenOCD clears the request in standby. A probe disconnect or forced process termination can leave a request armed. In that case the next boot may briefly enter the receiver before its timeout. Do not interrupt a write.

Start each online command with the STM32 running in powered standby and the screen off. Press the meter power button **once**, only when prompted. The display can remain dark for about two minutes while data is transferred. Leave the power, button and probe alone until the command finishes. Look for `Receiver answered` and hexadecimal acknowledgment numbers. The receiver checks the package at `6000`. Wait for the final `UART completed` message. The receiver runs at boot and continues to the dashboard afterward. Once the dashboard is back, use one normal long press to return to standby before the next online command. Run the commands below **one at a time**.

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

The client checks the bridge code and hook sites before writing the SRAM mailbox at `0x20002000`. The STM32 keeps the normal watchdog, button and sensor tasks running. It suppresses ordinary USART3 output during the service session. The host stages the first packet in idle SRAM and verifies its contents before arming the bridge. It publishes the packet length after the receiver answers. The mailbox accepts a single pending frame and returns the last four-byte acknowledgment.

The 73,824-byte package contains a 64-byte header, 18 complete sectors and a 32-byte keyed [BLAKE2s tag](https://www.rfc-editor.org/rfc/rfc7693.html). The header authenticates the expected installed sectors and the write permission. The receiver accepts 289 numbered frames, each with a 256-byte data area and CRC-16/CCITT-FALSE. It verifies the tag, source, application bounds and unchanged neighboring bytes before accepting a separate commit command. Authentication provides integrity. It provides no encryption or physical protection against access to the NOR.

The only application bytes permitted to change are `[0x1331a8, 0x143adc)` and the four-byte compressed length at `0x24794`. The receiver stages a second copy in the initially empty range `[0x6a0000, 0x6b4000)`. It uses [GD25Q64C sector erase and page program](https://www.mouser.com/datasheet/2/870/gd25q64c_v3_2_20210513-1668107.pdf#page=31), with readback. The journal has separate sectors for its commit marker and metadata. After committing it re-reads and authenticates the journal, writes application sectors first, updates the length sector last and clears the marker. Scratch data remains, so the physical chip hash differs from the ordinary build hash. A restart can finish an interrupted publication. Corrupt committed data diverts to the factory recovery routine. A valid but malfunctioning dashboard requires another update to roll back.

The offline tests execute compiled ARM926 and Cortex-M0 code with simulated peripherals and fake the SWD memory port. They cover normal dispatch, malformed frames, interrupted programming, recovery and a reverse update. They cannot establish real UART timing, electrical behavior, physical flash protection, DMA operation or USB recovery access.

### Receiver compatibility

Fresh BT1 builds enter factory recovery if the flash status or identity check fails before journal recovery. A zero-filled factory marker sector or a fully erased sector counts as idle. The signed journal is stored before erasing the marker. With a torn marker, BT1 only clears it if the staged package authenticates and the entire active region matches its source or target. Otherwise BT1 enters factory recovery. Earlier receivers could proceed to mount after that failure. A dashboard-only update leaves BT1 unchanged. For an already installed UART receiver, upgrading BT1 or recovering stock requires an external off-board programmer with independent image verification. The supplied installer accepts a factory or ordinary dashboard source only. Its reverse operation can recognize an exact seed, but later UART transfers leave scratch data even after rollback. Never substitute a seed for an actual readback or bypass the source check. Keep the original receiver, key and source image archived together.
