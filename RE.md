# LAM01 firmware and signal map

[Standalone dashboard](README.md) · [Hardware and raw measurements](LAM01-hardware.md) · Build and test log

## Main finding

The **STM32F071CBT6** owns the three air sensors, the clock, the power button and both radio links. The **Allwinner F1C500** runs the screen and touch application. They exchange short serial messages. This division makes it possible to replace the user interface without rebuilding the LCD driver, reproducing the sensor power sequence or changing the original MCU for the first test.

```text
PMS1003  ── UART TX ──┐
                       ├─ switched USART2 ─┐
DS-HCHO  ── UART ↔ ───┘                   │
NiCeRa   ── PWM ───────────── PA7 ────────┤
                                          │
button, supply inputs, RTC ────────── STM32F071 ── USART3 ↔ UART2 ── F1C500
                                          │                          ├─ 800 × 480 RGB LCD
purifier radio ──────────── USART1 ↔ ─────┤                          ├─ TWI2 touchscreen
Wi-Fi module ────────────── USART4 ↔ ─────┘                          ├─ 64 MiB DDR
                                                                     └─ 8 MiB SPI NOR
```

**Evidence levels.** The PM, gas and PWM recordings are physical measurements. The two flash pairs match independently. Code locations and packets below come from those images. The tests execute selected factory and replacement functions with simulated peripherals. Pin routing between processors, power rails, the touch controller model, actual timer cadence, wireless service availability and complete cold boot are still bench questions. The radio modules' private firmware and sensor firmware are outside the two dumps.

### Navigating the evidence

Offsets below are hexadecimal, with byte indices in the protocol tables given in decimal. Add `0x08000000` to STM32 offsets. Allwinner application offsets are virtual addresses within decompressed `app_root.axf.0`, starting at zero. Other module addresses in the listings are relative to their own sections.

- File and section map and board configuration come from [extract.py](re/extract.py).
- 92 listings cover the STM32, both eGON stages, EPOS, standby code and the first section of all 87 MINFS modules. The vector table, 100 annotated locations and direct call index are searchable. Linear disassembly includes data, literal pools and possible unreachable code. The call index is a starting point for inspection. Indirect calls and jump tables require tracing.
- STM32 listing · main application · Orange GUI · touch driver · display driver · UART driver
- For a compact excerpt run `python3 re/show.py s 2c32-2d42` or `python3 re/show.py a c270-c3ec`. The compact view abbreviates SRAM literals starting with `20000` as `s`, peripheral addresses beginning with `4000` as `u` and GPIO addresses beginning with `4800` as `g`. Check the original bytes for ambiguous operands.

## STM32 startup and power

Reset vector `0x0800652D` enters Thumb code with initial SP `0x20001068`. The startup leads to `6602`, which calls initialization at `16E6`, powers up through `1AC4`, then repeatedly services `57F0` and the button logic at `5B0E`. The main service loop feeds the independent watchdog through `4156`. The RTC task at `4060` reads time and date via `4036` after the startup gate clears.

| Function | What the image shows |
| --- | --- |
| `16BC`, `1ADA`, `619C` | SysTick reload uses the core clock divided by 2,000. The ISR calls the CO₂ sampler every second interrupt, nominally once per millisecond. |
| `5744`, `61DE`, `1DDC` | TIM3 signals the main service loop and advances slower counters every 166 interrupts. In active mode a nominal 48 MHz timer, prescaler 48,000 and period register 5 imply roughly 6 ms per interrupt. |
| `5950`, `5B0E` | The button logic samples PB5 active low, counts the duration and distinguishes short and long presses. |
| `2128`, `5C76` | PB1 and PC13 are debounced. ADC channel 4 on PA4 is classified against raw thresholds 825, 845, 865, 880 and 905. The lowest bin contributes to delayed shutdown. This supports a battery-monitoring interpretation. The voltage conversion is unknown. The ambient light path runs on the Allwinner. |
| `18AC`, `1AC4` | Shutdown and startup paths control GPIO, peripheral configuration and state. A dark screen alone does not establish that the STM32 is off. |
| `1D56`, `1DB8`, `587C` | Startup grace period gated by SRAM `+841`, with a threshold of 12 slow ticks. |
| `1E40`, `1EA8`, `1FD4` | Modes 1 and 2 allow active sampling. On timeout, modes 3 and 4 use duty cycling. The RTC separates 06:00–21:59 and 22:00–05:59. The transition code drives PB0, PB13 and PB12 and reconfigures USART2. Exact rail assignment needs tracing. |

The dashboard asks for active measurement using the same message as a factory screen touch. It sends this on the first valid reading and at roughly 30-second intervals, deferring a missed refresh until a valid reply. The STM32 handler at `05E6` refreshes a 60-count timer outside mode 1. This can increase consumption on battery. The existing battery and watchdog routines remain in the image. Real shutdown, restart, sensor warmup and dimming still require testing.

## Interfaces

Pin numbers are for the LQFP48 package, as seen from above. Firmware GPIO setup and [ST's pin and alternate-function tables](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf#page=33) support these assignments. Peripheral addresses and RTC registers follow [RM0091](https://www.st.com/resource/en/reference_manual/rm0091-stm32f0x1stm32f0x2stm32f0x8-advanced-armbased-32bit-mcus-stmicroelectronics.pdf). Physical pads and electrical levels must be verified before wiring.

| Function | STM32 pins | Serial settings or signal | Evidence in STM32 |
| --- | --- | --- | --- |
| Purifier radio, likely CSR BLE | PB6 TX (42), PB7 RX (43) | USART1 at 2,400 baud | Init `22D0`, IRQ `6206`, parser `3236`, task `372C` |
| PM data | PA15 RX (38) | USART2 at 9,600 baud, receive mode | `23EC`, `629E`, `2C32` |
| Gas module | PA2 TX (12), PA3 RX (13) | USART2 at 9,600 baud, both directions | `2448`, `62A4`, `13BE` |
| CO₂ | PA7 (17) | Sampled GPIO, nominal 1 ms | `27C2` and `619C` |
| Main screen | PB10 TX (21), PB11 RX (22) | USART3 at 9,600 baud, 8N1 | `2524`, `6320`, `0184`, `08F0` |
| Wi-Fi module | PA0 TX (10), PA1 RX (11) | USART4 at 9,600 baud, 8N1 | `260E`, `632A`, `4758`, `529C` |
| Debug | PA13 SWDIO (34), PA14 SWCLK (37), NRST (7) | SWD | The two [actual flash reads](LAM01-hardware.md#verified-stm32-backup) succeeded with reset disconnected. |

**The two red-striped cables go to the pass-through board.** The owner identified the right flex as the sensor connection and the bottom three-pin connector as power. The cable with SCK/DAT is the verified SWD path. DM/DP on the other cable suggests USB. Neither cable has been identified as the interprocessor UART.

### Particles

The PMS1003's `42 4D 00 1C` frame is 32 bytes. The last two bytes are the big-endian sum of preceding bytes. The code at `2CBE` selects **CF=1** words at offsets 4, 6 and 8. This resolves the ambiguity in the original boot recording, where the two PM2.5 fields happened to match. PM1 and PM10 go directly to SRAM `+71A` and `+71E`. Only PM2.5 goes through `2BA2` before being stored at `+71C`.

For nonnegative input `n`, each division below truncates. The [reference implementation](re/protocol.py) was compared with the original routine for every integer from 0 to 1,000.

| Input in µg/m³ | Corrected PM2.5 |
| --- | --- |
| 0–9 | `n` |
| 10–39 | `n × (100 − floor((n − 10) / 2)) / 100` |
| 40–134 | `n × 85 / 100` |
| 135–239 | `n × (70 + floor((n − 30) / 7)) / 100` |
| 240–299 | `n` |
| 300 and up | `n × (100 + floor((n − 300) / 11)) / 100` |

The status uses the integer mean of up to eight corrected readings at `+724`. A separate sample count at `+714` saturates at eight. The replay checked all 313 valid PM frames in the saved sessions against the MCU's selected fields and mean. Simultaneous PM1 and PM10 traces use instantaneous CF=1 values and can respond more quickly than PM2.5.

### Formaldehyde

**One hardware UART serves two sensors.** The receive handler at `624E` dispatches according to `+15C`. Mode 1 listens for PM. A completed PM frame sets `+860`, which causes `14C0` to switch to mode 2, send `42 4D 01 00 00 00 90`, wait for the gas reply and restore PM mode. Timeout logic also restores the PM receiver. This explains the similar 0.819–0.820 s cadences on the analyzer.

The gas parser uses the length and additive checksum, then reads bytes 6–7 big-endian. All 172 valid responses in the recordings carry gas ID `14`, units `05` and scale `03`. There is no independent TVOC measurement in these captures. The dashboard labels the channel **HCHO**.

- Raw integer at `+034` is measured in hundredths of mg/m³.
- `+036 = max(0, raw − 3 − saved_zero)`. The saved zero at `+03E` is zero in this backup. The status reply uses this reading.
- `+038` is the integer mean of up to 30 readings after subtracting three and flooring at zero, before applying the user zero. Both calculations were replayed against all valid replies.

For example, the recording's `00 52` means 0.82 mg/m³ from the module. For that exact frame, this controller would send 0.79 mg/m³ to the screen. The owner's screen observations and individual analyzer frames were not time-aligned.

### Carbon dioxide

The controller measures the **low** interval at PA7. When PA7 goes high after a low interval, `27C2` uses `4 × low_count − 8`, accepts values from 400 through 4,999 ppm, maintains a 30-entry mean, subtracts the stored zero at `+088` and floors the result at 400. The live result is at `+110`. A low count of 220 yields 872 ppm. The tests cover the acceptance boundaries, rolling average and offset floor.

The sensor-side D3 trace had a **high** interval near 215–229 ms in the original CO₂ tests. An inversion between the connector and PA7 would explain this difference. It remains a hypothesis until both ends are recorded together. The browser uses the earlier duty-cycle estimate `4000 × high / period`. The physical dashboard uses the controller's actual reading.

## Settings and history

- At `0x1F000`, six little-endian 32-bit words contain `0, 0, 1, 2, 2, 1`. The save routines at `3A00`, `3A32` and `3A64` connect them to SRAM `+088`, `+03E`, `+0D8`, `+106`, `+0D7`, `+0F1`. The first two are the CO₂ and gas zero offsets. The rest are mode flags. Their exact UI meanings are partially unresolved.
- At `0x1F800`, 500 bytes hold 25 structures of 20 bytes each. The first 24 are a ring of hourly records. Slot 24 contains metadata including the valid count at byte 488 of the block. The structure is `<H6B3H2BI` in Python. Fields include year, month, day, hour, minute, two control bytes, PM, gas, CO₂, validity, a further flag and a 32-bit word.
- `3AE8` appends a record. `40CE` checks minute changes, radio state 5 and minute 59. At 05:59 the path also calls `3B66` to save the block and `3A9C` to reinitialize RAM. `3B76` writes defaults. Decoded records all show the 2015-01-01 default and zero validity in this backup.

The new display keeps independent history in the Allwinner's RAM. It adds no flash logging. Stock MCU routines can still save settings and the existing hourly log during normal operation. Both tail pages are unchanged in the generated image.

## The interprocessor protocol

The Allwinner opens port 2 at 9,600 baud in `C8BC` and starts a worker at `C81C`. The board file assigns UART2 TX to PE7 and RX to PE8. The likely net pairs are PE7 → PB11 and PB10 → PE8. The STM32 dispatches both USART3 and USART4 in the interrupt at `62AA`. USART3 reads at `0184` and emits responses via `08F0`. The Allwinner formats requests at `BE84` and `BAE0`, checks the envelope at `BF64` and unpacks fields at `C270`.

| Hex bytes on the wire | Function |
| --- | --- |
| `55 AA 0A 44 BB` | Existing screen startup request, sent by the retained parent window. |
| `55 AA 01 44 BB` | Request the current status. |
| `55 AA 02 01 0F 44 BB` | Activity request also used by the original touch path at `1F818`. |
| `55 AA 05 01 44 BB` | Begin the original Wi-Fi pairing process. The dashboard requires two taps in the Wi-Fi panel. |
| `55 AA 81 … 44 BB` | 26-byte status. Fixed envelope with no separate checksum in this builder. |
| `55 AA 84/85/87 … 44 BB` | Other compact replies and event notifications. The stock parser dispatches `87` by subtype at `C714`. |

### Display power events and battery

During a stuck shutdown picture, SWD showed daytime duty mode 3, an expired activity timer, an advancing RTC, Wi-Fi state 5, battery level 4 and a clear shutdown flag at SRAM `+DA`. The [emulator regression](re/check_arm.py) executes the STM32 timeout and mode transition (`1E40`, `1EA8`, `1FD4`) and feeds its real event through the stock Allwinner parser and both window callbacks. The previous image stopped polling after this event. The replacement keeps handling input, brightness and sensor requests.

| STM32 notification | Melis message | Dashboard action |
| --- | --- | --- |
| `87 02` | `2130`, key 1 | Acknowledge with `02 01 15` and keep monitoring |
| `87 03` | `2130`, key 0 | Acknowledge with `02 01 14` and keep monitoring |
| `87 01` | `2112` | Show shutdown art and acknowledge with `02 01 13`. Resume after 700 GUI ticks if power remains on |

After installing the updated dashboard, two successive observation windows showed the activity counter at `+E0` fall to 2 then refresh to 52, and fall to 1 then refresh to 57. Mode 2 and radio state 5 were present at each sample. These were spot checks. A short intermediate transition is possible. The counter can approach expiry between requests, so the mode event handler must remain responsive.

The factory long-press path at `5B70` schedules a hardware power cut after five slow ticks. A short press or a duty-cycle transition can generate a display mode notification. The controller retains its own low-battery handling.

The gauge copies the filtered ADC bin at SRAM `+D5` from the status builder at `0BBC`. It fills zero to five segments. Missing or reserved values display a dash. The values do not establish a percentage or remaining runtime. The two high bits in byte 19 are kept separate from the level. Their charging interpretation remains unverified.

### Status reply

The radio nibble and sensor fields below are verified against the two sides of the link. Bytes 3–23 are packed fields. A decoder that simply treats the first words as unsigned 16-bit integers will include unrelated flags.

| Bytes, zero-based | Factory meaning or decode | Standalone MCU changes |
| --- | --- | --- |
| 0–2 | `55 AA 81` | Unchanged |
| 3–4 | CO₂ = `((b[3] & 31) << 8) + b[4]` ppm | Unchanged |
| 5–6 | HCHO = `((b[5] & 63) << 8) + b[6]` hundredths of mg/m³ | Unchanged |
| 7 | Low 7 bits from SRAM `+748` | Bit 7 marks extended data, bit 6 flags no CO₂ samples yet, low 6 bits are seconds |
| 8–9 | Big-endian averaged PM2.5 in µg/m³ | Unchanged |
| 10–12 | Purifier-side values at `+154` and `+156`, associated with the paired radio link | Unchanged, unused by this dashboard |
| 13 | Pair and device flags | Unchanged |
| 14–15 | Purifier value and flags | Big-endian PM1 |
| 16 | High nibble is radio state, low bit depends on a saved setting | Unchanged |
| 17–18 | Packed status nibbles | Big-endian PM10 |
| 19 | Minute in low 6 bits. Upper bits reflect supply inputs | Unchanged |
| 20 | Hour in low 5 bits. Battery level = `b[20] >> 5`, valid 0–5 | Unchanged |
| 21–23 | Bytes from `+159…+15B` | Day, month, year since 2000, each masked with 127. High bits flag missing PM, missing gas and the extension marker respectively |
| 24–25 | `44 BB` | Unchanged |

The dashboard requires both marker bits and masks the repurposed bytes before calling the old parser. The first-sample flags cannot detect a sensor that freezes after sending valid data. A missing status reply creates a gap, turns the dot beside the clock red and displays dashes. Activity and pairing requests now run halfway between status polls. This separates requests that shared the single post-send read flag at UART context offset `1C`. The cause of intermittent gaps on hardware remains unconfirmed. A working interprocessor link can still carry stale sensor values.

The following reply is from **emulation** using captured PM and HCHO frames, a synthetic CO₂ pulse and an example time. It decodes to 872 ppm, 0.80 mg/m³, PM2.5 of 16, PM1 of 15, PM10 of 24 and 21 December 2026 at 18:42:37.

```text
55 aa 81 03 68 40 50 a5 00 10 00 00 00 00 00 0f 00 00 18 2a 12 15 0c 9a 44 bb
```

## Radio and clock

The factory USART1 receiver at `3236` recognizes status prefixes `73 30` through `73 35` and another `73 55` path. Its task updates paired-device state, including two fields passed to the screen. Some transmitted binary packets start with `55`. The manufacturer describes Bluetooth communication with the purifier in the [LAM01 product information](https://lifa-air.com/products/lam-01). No purifier is required by the new dashboard. Temperature and humidity in this LA500 bundle originate in the purifier. The original LAM01 evidence does not establish a local temperature, humidity or separate TVOC feed.

**Factory Wi-Fi path.** The original app pairs via a phone. See the [LA500 pairing instructions](https://manuals.plus/m/905f77c0b7772cd9513897d87f0834e1e28743cd467077f4dbae1c61674f5013.pdf#page=7). The new panel triggers the same MCU request. It does not offer a keyboard for a network password. The precise module fitted, current app availability, enrollment and any dependency on vendor servers remain unverified. Only pair on a network where the module's own communications are acceptable.

USART4 packets begin `A5 A5 5A 5A`. A 16-bit little-endian additive sum, a 16-bit little-endian operation and a 32-bit little-endian payload length follow. The sum is `(0xBEAF + 0x1FE + sum(bytes[6:])) & 65535`. The [Python codec](re/protocol.py) and [ESP32 encoder](dashboard/clock/src/packet.h) independently generate matching time packets.

| Operation, decimal | Direction | Behavior |
| --- | --- | --- |
| 1000 | MCU → radio | Original setup request from ROM offset `663C`. |
| 1001 | Radio → MCU | Radio acknowledgment path at `4CC6`. |
| 1004 | Radio → MCU | Four-byte state. Values 0–3 become internal states 2–5. State 5 triggers the clock request. |
| 1005 | MCU → radio | Time request from ROM offset `5520`. |
| 1006 | Radio → MCU | Eight-byte calendar packet handled at `4CD8`, committed at `53F4`. |

The Allwinner requests setup using opcode 1000 with an empty payload via the STM32. The [Linux setup helper](wifi-setup.py) supplies the credentials over the air. Neither display build embeds an SSID. Only a verified radio report could identify the associated network or signal strength. The observed four-byte status carries no such fields.

The upper nibble of byte 16 in the screen packet combines link and setup status. Values 1 and 5 indicate the local Wi-Fi stage, 2 and 6 indicate the connected stage, 3 indicates setup, 4 indicates joining and 7 indicates a setup timeout. Zero means offline. A missing packet or unrecognized value yields an unknown state. Setup can produce the same value while pending and acknowledged. The UI waits for a transition through setup or joining before returning to the status screen.

On a transition into radio state 5 the STM32 requests time even without a touchscreen setup command. The periodic routine at `4D74` requests another update after 600 slow ticks while connected. The [read-only radio check](re/watch_radio.py) exercises these paths on both MCU images offline by default. After building the UART companion, run `source re/env.sh` and `python3 re/watch_radio.py`. With a supported NanoDAP, OpenOCD on PATH or in the project tools directory and `LAM01_DAP_SERIAL` configured, `python3 re/watch_radio.py --watch 10` samples the running meter for ten seconds. These RAM snapshots can miss intervening radio packets. A stored clock value does not establish a fresh network sync.

Calendar payload order is little-endian year, second, minute, hour, weekday, day and month. Monday is 1. The receiver derives years since 2000 from the low year byte plus 48, truncated to a byte. A test value of 2026-12-21 18:42:37 gives the following 20 bytes.

```text
a5 a5 5a 5a 1a c3 ee 03 08 00 00 00 ea 07 25 2a 12 01 15 0c
```

The test runs the original USART4 parser and radio state machine, then the actual binary-to-BCD RTC setters and readback with simulated ready flags. It checks registers `0x40002800 = 0x00184237` and `0x40002804 = 0x00263221` and the resulting screen reply. This verifies formatting and data flow. Real network sync, battery-backed retention and drift have not been tested.

The factory firmware also contains remote commands, status and history replies. The standalone build consumes USART1 input and returns from its transmit routine, filters the UART4 dispatch to 1001/1004/1006 and allows only the two exact 12-byte ROM requests out through its UART4 wrapper. This removes the identified host paths for purifier control and measurement uploads. The radio remains an independent computer. No claim is made about its own connections, and a vendor service may require packets the standalone host now omits.

### Live UART4 check with the stock STM32

The NanoDAP accessed the running MCU over SWD. PA0 and PA1 both selected AF4, with USART4 enabled for TX and RX at 9,600 baud. The test sent bytes through the MCU's transmit register and left the stock receive interrupt running. It checked the [USART idle flag](https://www.st.com/resource/en/reference_manual/rm0091-stm32f0x1stm32f0x2stm32f0x8-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=762) after clearing it before each transmission. This detects a received burst even if the stock parser discards its contents.

- The [MediaTek version query](https://device.report/m/19e268cbf64772d16761b83e63be9e6f29e293b580a5ec41bf676f332a1fb2af) `AT#Ver` with CRLF and with LF produced no detected reply in five seconds each. This result applies only to the running firmware in its normal disconnected state.
- The stock 1005 request from offset `5520` produced a valid 1006 frame within 250 ms. This confirms bidirectional communication. While disconnected the payload was eight `FF` bytes. **Avoid requesting time offline on stock firmware.** The stock handler accepted this as a calendar and the observed RTC date jumped to 2065-09-15. The PC supplied the correct local time afterward via the normal MCU clock task.
- The UART companion now checks the length and calendar fields at the shared IRQ call site `632A`. The standalone filter checks the same date and time ranges, including leap days and the observed offline sentinel. Run `python3 re/test_radio_clock.py` for the default build or `WT1_CET=1 python3 re/test_radio_clock.py` for the converting bridge after building both images to exercise the actual interrupt path with valid, offline and leap-day frames. The UART companion was installed and the running clock matched local time on the bench. Invalid packets were tested offline.

### Stock radio provisioning verified on the bench

The [WT1SBS manual](https://github.com/wvdv2002/BEOK-BOT313-Wifi-Thermostat/blob/master/pdf/Broadlink-wt1sbs-wifi-module.pdf) describes SmartConfig and UART passthrough. The module identification is based on the teardown. Repeating the normal setup request produced two acknowledgments but no detectable setup AP on this unit.

The working method used the following sequence without a phone, vendor account or firmware write.

1. Connect the PC's Wi-Fi adapter to the target 2.4 GHz WPA2 network. The Ethernet connection alone is insufficient for the wireless setup transmission.
2. Invoke the normal setup action once. The stock STM32 sent opcode 1000 over USART4 and received 1001. Confirm setup state 3 with raw status 0.
3. Use [BroadLink SmartConfig 2](https://docs.ibroadlink.com/public/sdk_demo/sdk_demo_readme_wifi_config/) on that Wi-Fi interface. The local test used the [official demo's library](https://github.com/ibroadlink/APPSDK_Android_Demo/blob/master/app/build.gradle) BLLetCoreAndroid 2.14.10 in an offline emulator, sending the resulting timed UDP packets only over the selected adapter. Credentials travel over the air and other listening devices may receive them. The STM32 carries setup and status messages. No serial command for passing the SSID and password was established.
4. The observed 1004 values were 0 → 1 → 2 → 3. Transmission stopped at 2 after about 17 seconds. At 3 the STM32 requested time and received a valid 1006. A checksummed BroadLink discovery reply identified the air meter on the target Wi-Fi. Discovery from Ethernet yielded no reply. After a user restart the radio returned to state 5 with setup clear and a time reply, without repeating provisioning.

The module reported UTC+8 even after a local discovery packet with the host's timezone. For a WT1 with this behavior and a Central European installation, build the optional companion with `WT1_CET=1 bash uart/build.sh`. It converts each valid network calendar to CET/CEST using the last Sundays of March and October. Leave this option off with a radio that already supplies local time. No credential is compiled into the companion.

### Optional ESP32 clock

The [optional source](dashboard/clock/src/main.cpp) uses [Espressif SNTP](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/system/system_time.html#sntp-time-synchronization) and the existing 1006 message. It waits for the first successful SNTP callback and explicit USB arming, then sends on sync and at hourly intervals while Wi-Fi is connected. It has no measurement input. It defaults to UTC. Define `CLOCK_TZ` as a quoted POSIX time-zone string when building if local civil time is preferred.

**Match the clock to the bridge.** A bridge built with `WT1_CET=1` expects UTC+8 all year and applies Central European seasonal changes itself. Set `"tz": "UTC-8"` in the local network JSON and regenerate the clock header before building. POSIX zone offsets use the opposite sign. For a build without saved credentials set `CLOCK_TZ` to the same string. With the default bridge, send the desired local time directly.

The PlatformIO `s3` environment built successfully for an ESP32-S3 DevKitC-1. Confirm the actual board model and free GPIOs first. The generic `esp32` environment is provided but untested. No ESP32 was uploaded or connected. Network credentials are entered through [connect.py](dashboard/clock/connect.py), kept out of the source and configured with Wi-Fi persistence disabled. Power cycling requires provisioning again unless built with an ignored clock network header.

**Physical isolation is essential.** The prospective connection is the chosen ESP32 TX (default GPIO17) to the STM32 USART4 RX net (PA1), plus a common ground. First confirm the net and voltage. Physically isolate the original radio's TX output. Never join two actively driven TX outputs or connect supply outputs together. Keep the ESP32 disconnected from the monitor until the outgoing waveform has been checked independently. The USB tool sends no time command until `ARM` is confirmed. USB `STOP` disarms the output. Reboot starts disarmed unless explicitly built with `-DCLOCK_ARM_GPIO4=1`, saved network credentials and GPIO4 grounded. A clock-only source can set the RTC even though it sends no radio connection-state message, so the original Wi-Fi badge may remain offline.

## Allwinner boot and display

The compressed application has a fixed 67,892-byte slot. The packer clears the unused 148-entry ID3 genre table at `35A48–366FF` in the replacement app section. It verifies both end markers, leaves addresses intact and compares every extracted file after packaging.

| Absolute NOR offset | Content |
| --- | --- |
| `000000` | `eGON.BT0`, 14,848 bytes, previously verified boot checksum |
| `006000` | `eGON.BT1`, 71,168 bytes. The board script starts at `00607C` |
| `024400` | Root MINFS, 99 entries including directories |
| `024790` | Section descriptor for the first section of the main application |
| `02BDBC` | Compressed `epos.img`, expands to `0x705B0` bytes starting with a branch and `EPOS-IMG` |
| `04F99C` | Nested MINFS in `ramdisk.iso`, 19 entries |
| `1331A8` | Compressed first section of `apps/app_root.axf`, 67,892-byte slot ending just before `143ADC` |

The images identify Melis, ePOS and ePDK. startup.esh invokes update and startx. The desktop entry points to `d:\\apps\\app_root.axf`. The app uses loaded module function tables, including init at `E1700000`, Orange at `E1800000`, desktop at `E1F00000` and slib at `E8700000`. The main application has 231,060 bytes in its first section, 8,976 bytes of initialized data at `38694`, a 93,024-byte zero-fill area and a 52-byte metadata section.

The extractor reads MINFS directory records and the section descriptors inside them. Compressed sections here begin `5D 00 80 00 00` followed by a raw LZMA1 stream with a 32 KiB dictionary. It checks lengths, offsets, names and the two entry counts. The unpacked files and disassembly are local to this unit.

### Board configuration

- The board file assigns SPI0 to PC0 clock, PC1 CS, PC2 MISO and PC3 MOSI. Its DRAM configuration is 16-bit with row width 13, column width 10 and four banks, consistent with the photographed 64 MiB DDR.
- The LCD dimensions are 800 × 480. PD1–PD17 carry the indicated RGB bits, PD18 clock, PD19 data enable, PD20 horizontal sync and PD21 vertical sync. PD0 is listed as LCD reset and PA2 as PWM. The script sets `lcd_basic_valid=0`. Treat the timing values as unverified defaults. The replacement uses the existing display driver.
- The touch configuration gives reset PE9, interrupt PE10, `change_xy=1`, `revert_x=1`, `revert_y=0`. The touch driver references TWI2. The board script maps that bus to PE0 SCL and PE1 SDA. The application consumes transformed coordinates, so it avoids applying those flips a second time.
- The script sets `rtc_exist=0` on the Allwinner. The recovered RTC on the STM32 supplies the display clock.

### Automatic backlight

The original `ramdisk/drv/key.drv` initializes TWI0 at `0470` and probes device `0x39`. Its check at `01C4` accepts IDs `30` and `39` (hex). The driver names APDS-9930 and APDS-9931. The [Broadcom register example](https://docs.broadcom.com/wcs-public/products/data-sheets--technical-specifications/data-sheet/736/749/av02-3190en_ds_apds-9930_2015-11-13.pdf#page=15) matches the bus address and light channels. The exact chip on this board is unconfirmed.

The timer at `2268` feeds the rolling average at `0968` every 30 ticks. The factory default window holds 50 samples. At an assumed 100 Hz this covers about 15 seconds. The mapping at `0A2C` uses cutoffs 50, 100, 150 and 200. Its default profile yields codes 10, 8, 6, 4 and 2 as the input rises. The other profile subtracts two. These codes are driver settings. The input has no verified lux calibration.

The original scene at `1F8E8` calls `ED58` to query MATRIX_KEY request `0x1E`. Subcommand 0 returns the signed difference from the cached level, 1 reads that level, 2 reads the profile and 4 updates the cached level. The dashboard calls subcommand 6 once to set an eight-sample window, roughly 2.4 seconds at the assumed tick rate. Repeating that call would clear the window. It checks the target every 25 ticks, waits for two consecutive matching targets, then moves one step at a time. Both profiles now use the brighter factory endpoint 0 in the brightest bin. The driver controls PWM polarity and timing.

The desktop setter at table offset `+58` can report success when the display skipped the actual write. The dashboard compares the commanded level to the getter at `+5C`. It reconciles differences greater than one immediately and retries a missed final step at most once per 100 ticks to tolerate rounding. These checks are independent of STM32 samples and stop during shutdown.

[ARM tests](re/check_arm.py) run the original key, desktop and display routines with simulated filtered input and PWM registers. They cover unavailable readback at startup and lost final writes at both ends of the range. On hardware, shade the sensor near the power button, restore room light and check the response in brighter surroundings. Actual timing, sensor health and peak luminance remain unverified.

### Application integration

The [native adapter](dashboard/melis.c) keeps startup and the parent window, UART worker, drivers and OS calls. In the decompressed first section, the original parent at `DD30` requests an 800 × 480 visible surface. The two dimension edits at `DD8C` and `DDA0` give the main layer a zero origin and one screen height. The auxiliary number layer is created for parent compatibility but starts hidden through edits at `D638` and `D640`.

The old scene at `1FAE8` branches to compiled ARM926 code placed beginning at `12404`. The constructor at `208B4` still loads the GUI table pointer from `2053C`. A broader emulation test caught that dependency. The packager now preserves the original trailing literal pool and checks static PC-relative loads from outside the replaced region.

The UART worker's call at `C8AC` publishes a complete status using a sequence counter before calling the old parser. Storage at `38AC8` reuses a retired layout table. The GUI snapshots the buffer without allocating in the receive thread. It draws a bottom-up 24-bit BMP through Orange table entry `+240`. The screen structure occupies about 3.11 MB on ARM, plus a small native window wrapper. Contiguous heap availability and actual drawing time are hardware checks.

The callback handles create, destroy, paint, touch and timer messages. Timer 19 at `EB50` runs every five ticks. Twenty callbacks make one 100-tick status interval. On one meter, nine status bursts spanned about 19 seconds, or roughly 2.4 seconds between samples. Extended clock packets replace duplicate seconds and hold the last observation between successful polls up to six seconds apart. A failed reply or longer interruption leaves a gap. Large clock adjustments restart the chart at the corrected time. The stock MCU supplies only minute-resolution timestamps. The browser uses elapsed time.

### Plot scales and time labels

The dashboard uses the [Hanshow weather station’s day layout](https://github.com/hidoba/hanshow-weather-station/blob/main/firmware/esp32/src/render.cpp#L274-L287) as a reference. Each plot uses the clock at the right edge of the visible window. The first tick back from that edge falls at the previous multiple of the tick interval, or at the edge for an exact match. All traces and labels use the same positions. Midnight receives a single contrasting dotted grid line. The header leaves space for Wi-Fi and omits Yesterday when that section is too narrow.

| Range | Tick interval |
| --- | --- |
| 1 min | 15 seconds |
| 15 min | 5 minutes |
| 1 h | 10 minutes |
| 6 h | 1 hour |
| 24 h | 4 hours |

The renderer averages before grouping points into columns. With the bridge or stock MCU it starts at 25 polls per minute and uses the count between successive minute boundaries to estimate the rate. The renderer holds the last observation between polls to fill estimated one-second slots. A trailing time-weighted average starts afresh after a missing reading. Held slots do not contribute additional PM2.5 observations to the percentile or peak markers. Extended packets use one slot per second. Values are stored in the plot summaries in twentieths of a raw unit.

Each horizontal slot represents one second. On stock and bridge firmware, sub-minute spacing is estimated and can drift when the polling rate changes. The first minute is partial and its seconds are unknown. If the estimated minute fills early, incoming polls reclaim slots that held earlier values. Repeated exact timestamps from the extended firmware keep the latest reading.

PM2.5 starts at zero. Two passes over the visible valid samples select the nearest-rank 99th percentile using 256 reusable counters. For 30–99 valid samples the renderer discounts a single peak. Below 30 it uses the maximum. The axis adds one sixth of the selected value rounded up, with at least one unit of headroom. For example, 15 yields 18. An upward triangle marks each column containing an off-scale sample, colored by its actual grade. The ring and numeric readout retain the original value.

The right-side effects track the selected raw reading with their own animation easing. PM2.5 uses a stable sequence of particle seeds, with about 60, 256 and 872 candidate flecks at 5, 15 and 50 µg/m³. Edges and foreground text obscure some. CO₂ uses two intersecting waves with a decreasing wavelength, sampled at the existing 3 × 3 tile resolution. The gain falls behind the digits for contrast.

## Image integrity and verification

[package.py](re/package.py) requires this unit's two matching backup pairs and their recorded SHA-256 values. The NOR test image changes only the compressed-length field at `24794` and the existing compressed section slot. All other bytes outside those intervals are checked. The script re-extracts the candidate and compares all 279 file and section payloads. Only `apps/app_root.axf.0` may differ. The image retains the boot images, device data, drivers, other application sections and partition layout.

The [standalone MCU source](dashboard/extension.S) is linked at fixed addresses by [extension.ld](dashboard/extension.ld). The bounded changes are at `0BE0` (status call), `2396` and `3236` (purifier TX and RX), `4832` and `4D26` (radio dispatch and send), and `6800` (additional code in a blank page). The original reset vector, acquired calibration and final data pages are preserved. The image is for this exact MCU revision and matching dashboard only.

### Reproduce offline

For the renderer preview, verified backups and ARM build, start with the [HOWTO](README.md#howto). The [font license](dashboard/FONT-LICENSE.txt) accompanies the generated glyphs. Follow the [one-time UART build](uart/README.md#one-time-installation) through its offline tests to exercise the receiver, bridge and mailbox. You can stop before programming either chip.

To test the host tools after both builds, use Python 3.13 or later with TLS-PSK support, a C++17 compiler and OpenSSL development headers (`libssl-dev` on Debian or Ubuntu). The first command generates an additional test image without artwork that the simulated updaters expect. Keep `TEST-gd25q64c.bin` for tests only. The ESP32 simulator uses local socket pairs. These tests require no attached programmer.

```bash
python3 re/package.py
python3 -m unittest test_xtw5_read test_xtw5_lam01 test_wifi_setup test_lam01_update test_lam01_wifi
```

The table below also records earlier bench checks that used private captures and local browser tools.

| Test | Result and boundary |
| --- | --- |
| [Acquisition and RTC emulation](re/replay.py) | Both original and standalone MCU code passed the PM correction sweep, 313 PM frames, 172 gas frames, PWM limits and averaging, activity request, original pairing flow, radio status and time request, and simulated RTC register round trip. |
| [ARM9 emulation](re/check_arm.py) | Original parent and layer geometry, application constructor, compiled callback, original request formatting and status parser, touch, missing data, clock gaps, pairing confirmation and teardown passed with both MCU versions. OS, UART transport and GUI services are simulated. The framebuffer is captured before hardware drawing. |
| [Renderer tests](dashboard/test_ui.c) | Address and undefined-behavior checks covered masks, invalid dates, warmup flags, 24-hour wrap, gaps, cursor, drag, ranges and limits. |
| Browser test | The offline Chromium test covers replay, range changes, history, return to live and the Wi-Fi panel. |
| [Clock encoder](dashboard/clock/test.cpp) | Host-compiled C++ output matched Python byte-for-byte. The MCU accepted the result. ESP32-S3 build passed. |
| [Analyzer decoder](re/test_trace.py) | Synthetic 1 MS/s UART samples passed, including adjacent packets and a radio checksum error. No physical interprocessor recording yet. |

### Next analyzer recording

Once hardware is assembled for a test, trace accessible pads with power off, verify voltage levels, and use passive analyzer inputs only. Keep the analyzer ground common with the board. The following is a **new channel assignment** for the [interprocessor decoder](re/trace.py). The archived sensor recordings retain their original assignments.

| nanoDLA | Signal to trace |
| --- | --- |
| D0 | STM32 PB10 TX → F1C500 RX, status and event replies |
| D1 | STM32 PB11 RX ← F1C500 TX, requests |
| D2 | STM32 PA0 TX → Wi-Fi module RX |
| D3 | STM32 PA1 RX ← Wi-Fi module TX |
| D4 | Optional PA7 at the STM32 for PWM polarity comparison |
| D5 | Optional sensor-side CO₂ PWM output |
| D6 | Optional gas module TX |
| D7 | Optional PM module TX |

Record all eight bits at 1 MS/s for about 45 seconds, leaving unused channels disconnected. Save as a sigrok session. Run `python3 re/trace.py capture.sr > link.csv`. The decoder groups 9,600-baud bursts on D0–D3, recognizes known packet lengths and verifies the radio sum. Each packet timestamp uses the sampled start edge of its first byte, including gaps within a burst. Compare the cadence against the screen and check for periodic missing replies. A 45-second recording covers the first periodic activity request. A separate two-minute run checks that monitoring continues across the idle timeout.

**Open work.** Measure render latency, color order, touch gestures, 100-tick cadence, date retention, charge and button behavior, and multi-hour stability on the device. Characterize the light sensor, actual power nets, remaining purifier fields and standalone radio behavior if required. The work recovers the sensor-to-screen path and provides testable firmware. A complete source-level reconstruction of every driver, radio and boot stage remains outside the verified results.
