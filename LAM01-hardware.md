# LIFAair LAM01 hardware notes

**Firmware follow-up** — [Standalone dashboard and preview](README.md) · [Processor map, sensor conversions, UART formats and clock](RE.md). The bench observations below retain the raw readings. Use the firmware report for the conversions applied before display.

The LAM01 bundled with the original LA500 measures particles with a **Plantower PMS1003**, formaldehyde with a **Plantower DS-HCHO**, and carbon dioxide with a **NiCeRa NDIR module** on a PCB marked `CO2-8K`. An additional sensor measures ambient light for the touchscreen. The LA500 purifier measures temperature and humidity and sends those readings to the paired LAM01. [2016 Sina teardown](https://zhongce.sina.com.cn/report/view/296/) · [LIFAair LA500 manual](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=5)

These notes cover the 2016 Chinese LA500 bundle and the unit in the supplied photos. The Chinese accessories catalog explicitly lists an HCHO-equipped LAM01 for the LA500 and LA350A. LIFAair’s international LAM01 page lists particles and CO₂. Check the actual board and installed modules when working with another unit. [LIFAair China accessories catalog](https://www.lifa-air.cn/zh-cn/accessories) · [International LAM01 product page](https://lifa-air.com/products/lam-01)

[Browse the hardware photographs](docs/hardware/README.md)

## Sensors

| Measurement | Part and location | Interface and evidence |
| --- | --- | --- |
| Particulate matter | Plantower `PMS1003`, inside the LAM01. Part number is visible on the module sticker. The metal-shielded assembly has its own sampling fan. | Laser scattering, 0.3 µm minimum distinguishable particle size. The module supplies PM1.0, PM2.5 and PM10 mass concentrations and particle counts. Plantower specifies a 5 V supply and 3.3 V UART. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Plantower specification](https://www.plantower.com/static/upload/file/20220627/1656291972843778.pdf) |
| Formaldehyde (HCHO) | Plantower `DS-HCHO`, identified by the teardown author. The round electrochemical cell sits on a blue PCB over a carrier marked `HCHO-01 V1.1`. The carrier has two headers. | The DS-HCHO series manual describes a nominal 3.3 V module and a digital UART request/reply protocol. Measure the carrier’s supply and trace its headers before wiring to it. The stock manual documents cross-sensitivity to alcohol and perfume. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [DS-HCHO series manual](https://www.manuallib.com/download/10699078563FC8803ADF964029E6735C.pdf) · [LA500 manual](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=5) |
| Carbon dioxide (CO₂) | NiCeRa (Nippon Ceramic) NDIR module inside the LAM01. The narrow green PCB has a metal optical tube, `CO2-8K` silkscreen, and two- and three-pin connectors. It is also visible at the bottom of the supplied sensor assembly photo. | The [D3 captures](#stock-co₂-pwm-captures) confirm a PWM signal consistent with a 4,000 ppm scale. The exact module variant, rail voltages and stock conversion still need verification. A supplier lists a `CO2-4K-3M` module with the same `CO2-8K` PCB marking. NiCeRa’s 4K variant datasheet documents a 5 V supply and a three-pin open-collector PWM output. The teardown also references a 4K variant. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Supplier’s 4K variant listing](https://www.arsend.com/product/modular/396.html) · [NiCeRa datasheet](https://www.nicera.co.jp/wordpress/wp-content/uploads/2019/06/NDIR_CO2-4K-3M-Pe.pdf#page=2) |
| Ambient light | Near the power button on the face of the LAM01. The stock firmware uses it to adjust screen backlight brightness. | The Allwinner key driver probes an APDS-9930/9931-compatible device on TWI0 at address `0x39`. The fitted variant still needs confirmation. [Backlight control](RE.md#automatic-backlight) [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [LA500 manual](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=2) |
| Temperature and relative humidity | Shinyei `RHI-112A` inside the LA500 purifier, near the filter area. The LAM01 displays the purifier’s readings after pairing. | The 3.15–5.5 V Shinyei module has an analog humidity voltage output and a 10 kΩ thermistor at 25 °C. Both signals are local to the purifier. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Shinyei product page](https://www.shinyei.com.hk/eng/products/erectronics/rhi112a.html) · [Shinyei specification](https://gvzcomp.it/component/djcatalog2/?fid=453&format=raw&task=download) · [LAM01 product page](https://lifa-air.com/products/lam-01) |

The LA500 manual’s specification table also mentions a **semiconductor VOC sensor**. The measurement-screen section shows HCHO as the gas readout alongside CO₂. The VOC part and its location remain unidentified. The modern Plantower `DS-HCHO-20` has its own TVOC output and a 5 V supply specification. [LA500 manual, specifications](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=8) · [Plantower DS-HCHO-20](https://www.plantower.com/en/products_34/79.html)

### Sensor protocol references

- **PMS1003.** Plantower’s factory-default active stream is 9,600 baud, 8N1. Frames are 32 bytes and start `42 4D 00 1C`. Each frame contains separate CF=1 and atmospheric mass concentrations in µg/m³, plus particle counts per 0.1 L. The [STM32 receiver](RE.md#particles) selects CF=1 and applies a correction before averaging. Plantower specifies at least 30 seconds to stabilize after waking the module from sleep. These are module-level defaults. [Plantower PMS1003 specification, sections 5–7 and 13–14](https://www.plantower.com/static/upload/file/20220627/1656291972843778.pdf)
- **DS-HCHO.** The published read-only concentration query is `42 4D 01 00 00 00 90`. Its example reply is 10 bytes and includes a gas ID, units, a scale code, a 16-bit value and a two-byte additive checksum. On this unit the [HCHO captures](#stock-hcho-captures) confirm D7 requests and D6 replies at 9,600 baud, 8N1, about every 0.819 s. [DS-HCHO series manual, protocol and example](https://www.manuallib.com/download/10699078563FC8803ADF964029E6735C.pdf#page=3)
- **CO₂.** The supplied photo shows the stock harness plugged into the larger three-pin header. NiCeRa’s `CO2-4K-3M-P` drawing depicts that header from the component side with the tube above the headers and the smaller two-pin test header to its left. In that view, the larger header reads left to right as **pin 3 PWM OUT, pin 2 GND, pin 1 V+**. The documented 4K variant uses 5 V ±0.5 V and a PWM period of about 1 second. Use this as a reference and verify ground by continuity with power disconnected. With the stock harness powered, measure the supply voltage and confirm the remaining pin’s waveform and level before connecting an analyzer. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [NiCeRa electrical specifications](https://www.nicera.co.jp/wordpress/wp-content/uploads/2019/06/NDIR_CO2-4K-3M-Pe.pdf#page=2) · [NiCeRa connector drawing](https://www.nicera.co.jp/wordpress/wp-content/uploads/2019/06/NDIR_CO2-4K-3M-Pe.pdf#page=4)

## Main board, storage and radios

| Part | Identification and relevance |
| --- | --- |
| Allwinner `F1C500` | ARM9 application processor, confirmed in both sets of photos. The extracted application and LCD configuration confirm that this is the UI processor. The datasheet lists serial NOR and NAND, SD/TF and USB download support. The external SPI NOR contains two Allwinner boot images. The boot straps remain unverified. UART2 connects its software to the STM32 sensor controller. [Processor and memory](docs/hardware/allwinner-memory.webp) · [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Allwinner F1C500 datasheet](https://device.report/m/97497ff21b83f2ef01c8b3125fc974ac1adc6f85fae57f823564e295f9dad966.pdf#page=6) |
| GigaDevice `GD25Q64CSIG` | The [flash close-up](docs/hardware/usb-flash.webp) shows the GigaDevice logo and `25Q64CSIG` on the eight-pin device next to the F1C500. It is 64 Mbit (8 MiB) SPI NOR, rated for 2.7–3.6 V. The [off-board backup](#verified-off-board-backup) confirms that this NOR contains the Allwinner boot images. [GigaDevice product page](https://www.gigadevice.com/product/flash/spi-nor-flash/gd25q64c) · [Exact package and part number](https://datasheet.lcsc.com/lcsc/1912111437_GigaDevice-Semicon-Beijing-GD25Q64CSIGR_C395510.pdf#page=63) |
| Samsung `K4H511638J-LCCC` | Confirmed in both sets of photos. This part is 512 Mbit (64 MiB) DDR SDRAM, organized as 32M × 16 in a 66-pin TSOP. Sina’s photo calls it flash. The Samsung catalog identifies it as volatile working memory. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Samsung component catalog](https://static6.arrow.com/aropdfconversion/3adf37855c418b23acf74607e0e9b34fbc5bbabe/samsung_psg_2013_2h.pdf#page=8) |
| ST `STM32F071CBT6` | Confirmed by the chip marking in both sets of photos. 48 MHz Cortex-M0 with 128 KiB internal flash, 16 KiB SRAM and SWD support. It handles the sensors, RTC, power sequencing, Wi-Fi module and purifier link. See the [firmware map](RE.md). [STM32 close-up](docs/hardware/stm32.webp) · [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [ST datasheet](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf) |
| BroadLink Wi-Fi module | The teardown label appears to read `WT1SBS`, matching the BroadLink `2ACDZ-WT1` filing. The WT1SBS module manual shows a MediaTek MT7681, 2.4 GHz 802.11b/g/n and a host UART. The exact module fitted to the supplied unit is unverified. [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [FCC filing](https://fccid.io/2ACDZ-WT1) · [BroadLink WT1SBS manual](https://device.report/m/298da96bcc3a67ce4912b4e616f58c7e64d374f2a7d33ed272e3514e8a94e324) |
| CSR `CSR1012` Bluetooth module | Identified by the teardown author. The green module label reads `B0550E`. Qualcomm documents the CSR1012 as a Bluetooth LE 4.1 SoC. LIFAair confirms that the LAM01 uses Bluetooth to communicate with the purifier. The STM32 USART1 routines are described in the [firmware report](RE.md). [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Qualcomm CSR1012](https://www.qualcomm.com/bluetooth/products/csr101x-series/csr1012) · [LAM01 product page](https://lifa-air.com/products/lam-01) |

### Supplied photos and board clues

- The owner traced both narrow, red-striped cables to the pass-through PCB on the opposite side. The wide white flex at the right edge of the annotated photo carries the sensor connections. The bottom three-pin connector is for power. The three-pin power pinout, flex pinout and pass-through PCB endpoints still need mapping. A 3 × 4 pad array on the main board also remains unidentified. [Main board](docs/hardware/board-cables.webp)
- **F1C500-side cable.** The close-up shows `GND`, `NC`, `DM`, `DP`, `GND` top-to-bottom beside the connector. A position at the red-striped end has an obscured legend. `DM` and `DP` suggest USB D− and D+. Confirm continuity to the F1C500 and identify the obscured position before attaching USB. The same close-up gives a clear view of the NOR marking `25Q64CSIG`. [USB and NOR](docs/hardware/usb-flash.webp)
- **STM32-side cable.** The close-up reads `VCC`, `GND`, `RST`, `SCK`, `DAT`. This is consistent with SWD. With the battery and adapter disconnected, check `RST` to `NRST` (LQFP48 pin 7), `SCK` to `PA14/SWCLK` (pin 37), and `DAT` to `PA13/SWDIO` (pin 34). Verify `VCC` against the STM32 supply rail before attaching a debugger. There is also a nearby `TEST` marking with an unidentified function. [SWD header](docs/hardware/swd-header.webp) · [STM32 datasheet, pinout and alternate functions](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf)
- The side view shows the stacked boards, short display flex, board-to-board ribbon and antenna coax. The screen and touch controller part numbers remain unidentified. The teardown also calls out the short display flex as a reassembly constraint. [Display stack](docs/hardware/display-stack.webp) · [Teardown report](https://zhongce.sina.com.cn/report/view/296/)
- The sensor assembly photo shows the PMS1003 enclosure, the round HCHO assembly, the CO₂ board, and a separate chassis fan. The Sina unit has a three-wire SNOWFAN `YY2010H05B`, labeled 5 V and 0.25 A. Its 3.7 V 18650 is labeled 2,600 mAh. The supplied photo’s cell appears to read `ICR18650 2000mAh 3.7V` through the wrapping. The Sina controller’s external input label reads 5 V DC, 2 A. [Sensor assembly](docs/hardware/sensor-assembly.webp) · [Teardown report](https://zhongce.sina.com.cn/report/view/296/) · [Teardown report](https://zhongce.sina.com.cn/report/view/296/)

### STM32 debug connector and probe choice

The [blue ATmega8L board](docs/hardware/isp-front.webp) has a [10-pin ISP header](docs/hardware/isp-back.webp) marked MOSI, MISO, RST and SCK. It looks like a [USBasp AVR programmer](https://www.fischl.de/usbasp/). Use the NanoDAP first. The [MuseLab manual](https://github.com/wuxx/nanoDAP/blob/master/user_manual_en.md) lists SWD and target power outputs. Check the actual probe over USB with [CMSIS-DAP Info](https://arm-software.github.io/CMSIS_5/DAP/html/group__DAP__Info.html) before connecting the target. A [Pico running debugprobe](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html#debug-using-a-pico-series-device) is a fallback.

**SCK and DAT verified by SWD.** For continuity checks, disconnect the battery, external supply and all programmers. Orient the board as in [SWD header](docs/hardware/swd-header.webp), with the pin 1 dot at the upper left of the STM32 and the white connector above it. Trace each wire at the pass-through board. The order below is by signal, with no assumption about the stripe.

| LAM01 label | STM32F071CBT6 LQFP48 lead in this orientation | NanoDAP connection with normal board power |
|---|---|---|
| GND | VSS, pin 35, second down on right | GND |
| SCK | PA14/SWCLK, pin 37, rightmost on top | `TCK/CK` |
| DAT | PA13/SWDIO, pin 34, third down on right | `TMS/IO` |
| RST | NRST, pin 7, seventh down on left | Leave `nRST` open initially |
| VCC | Check for continuity to VDDIO2, pin 36, topmost on right | Leave open |

The owner reported the NanoDAP labels. In SWD mode the JTAG clock pin carries SWCLK and TMS carries bidirectional SWDIO. Leave `TDI`, `TDO`, `U_TX` and `U_RX` disconnected. [Arm CMSIS-DAP pin assignments](https://arm-software.github.io/CMSIS-DAP/latest/group__DAP__Config__PortIO__gr.html)

**Probe identification.** Linux detected `0d28:0204`, `ARM DAPLink CMSIS-DAP`. Interface 2 is `CMSIS-DAP-v1-MuseLab` with 64-byte HID reports. Linux initially restricted the HID node to root. The udev rule matches this probe's USB identity and serial number and grants the active desktop user access to its HID node. The probe check queries only the [CMSIS-DAP capabilities and version](https://arm-software.github.io/CMSIS-DAP/latest/group__DAP__Info.html). It works with all target wires disconnected. USB identification alone cannot verify the target wiring, voltage or readout protection.

To enable access once, run the following from the project directory. Reconnect the probe by USB with the target disconnected, then run `python3 nanodap_info.py` as the regular desktop user.

```bash
sudo install -m 0644 70-nanodap.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

PA13 and PA14 use **VDDIO2**. With power off, identify an accessible test point or capacitor pad continuous with pin 36. With the probe disconnected, power the monitor normally and measure that point relative to GND before using a 3.3 V probe. Leave the probe's 3.3 V and 5 V outputs disconnected. The missing Allwinner boot flash may affect startup, so check the STM32 supply independently of the display. [ST pinout](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf#page=33) · [ST I/O domains](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf#page=41)

**Power choice.** Use the board's normal supply and the [three-wire NanoDAP connection](https://github.com/wuxx/nanoDAP/wiki/FAQ). Even if header VCC is tied to VDDIO2, that alone does not establish a safe power input. [ST §3.5.1](https://www.st.com/resource/en/datasheet/stm32f071cb.pdf#page=14) requires valid VDD when VDDIO2 is supplied. If these supplies are tied together on the PCB, the probe may also feed other loads. The board's current demand and the probe's output current rating are unverified. With all power and cables disconnected, low resistance from header VCC to the empty GD25Q64C pin 8 pad would indicate a shared supply path. An open circuit there would not establish isolation from other loads.

**Preserve the original 128 KiB internal flash.** Check identification and protection first. If readout is protected, stop. Changing read protection from level 1 to 0 mass-erases the main flash. Do not select unlock, unprotect, option-byte writes or erase. [ST RM0091 §3.3.1](https://www.st.com/web/en/resource/technical/document/reference_manual/DM00031936.pdf#page=68)

### Verified STM32 backup

The owner powered the board from NanoDAP 3.3 V through header VCC during this session. GND, SCK to TCK/CK and DAT to TMS/IO were connected. **nRST was disconnected.** Both reads worked without pressing the power button. Supply currents and individual STM32 rail voltages were not measured, and the state of the Allwinner supply remains unknown. Do not connect normal power while the probe's 3.3 V output is attached.

The USB probe reported capabilities `0x13` (SWD and JTAG supported) and version string `0254`. Access was granted for this connection with a temporary ACL on its HID node. OpenOCD 0.12.0 aborted during the initial attempt using `adapter serial`. The reader instead checks for a single matching probe and verifies its serial in Linux sysfs before launching OpenOCD. The SWD configuration uses a memory access port at 100 kHz. No CPU halt, reset, unlock, option-byte write, flash program or erase was requested.

| Observed | Result |
|---|---|
| SWD DPIDR | `0x0BB11477` |
| DBGMCU_IDCODE | `0x20016448`, device `0x448` ([STM32F07x family](https://www.st.com/resource/en/reference_manual/rm0091-stm32f0x1stm32f0x2stm32f0x8-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=923)). The exact variant comes from the chip marking. |
| FLASH_OBR | `0xFFFFFF00`, [RDPRT bits 2:1 = 00, level 0](https://www.st.com/resource/en/reference_manual/dm00031936-stm32f0x1-stm32f0x2-stm32f0x8-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf#page=74), no option error |
| Main flash | [Size register](https://www.st.com/resource/en/reference_manual/rm0091-stm32f0x1stm32f0x2stm32f0x8-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=937) reported 128 KiB. Read `0x08000000–0x0801FFFF` inclusive. |
| Vector table | Initial SP `0x20001068`, reset vector `0x0800652D` (Thumb entry `0x0800652C`). All 34 nonzero handler entries among the first 47 vectors after SP point into flash and have bit 0 set. |

Read A and read B came from separate OpenOCD sessions. Both are 131,072 bytes and matched byte for byte in the reader and with `cmp`. Both files passed SHA-256 verification with digest `5a456f5d59338604e7fa0430900054d1219e81e4b69a503b6ec5b4afcf959380`. These are main flash copies only. They exclude system ROM, option bytes and SRAM. No restore was attempted.

**Keep the last two pages.** The first populated region ends at file offset `0x066EC`. Every byte at `0x066ED–0x1EFFF` is `FF`. Two further regions contain 24 bytes at `0x1F000–0x1F017` and 500 bytes at `0x1F800–0x1F9F3`. The first stores six settings including the two sensor offsets. The second stores [hourly records and metadata](RE.md#settings-and-history). Trimming to the apparent application would lose both.

To recheck the saved files offline from the project directory, run `(cd lam01-backup && sha256sum --check STM32-SHA256SUMS && cmp stm32f071-a.bin stm32f071-b.bin)`. The backups are owner-readable only and on the same drive.

## Stock behavior worth recording

- The touchscreen offers standalone readings, a timed measurement mode, selectable Chinese and US air-quality thresholds, sensor zeroing, and filter-life percentages when paired. In normal paired operation the manual says periodic monitoring continues with the screen off or showing the clock. [LA500 manual, measurements and controls](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=5)
- The reviewer reports a single purifier paired at a time and says the manufacturer described two five-minute monitoring cycles before an automatic fan command. Treat these as observations for the reviewed firmware and measure the actual timing on this unit. [Sina teardown and usage report](https://zhongce.sina.com.cn/report/view/296/)

## First bench session

### nanoDLA 1.3 access on this Ubuntu host

The local udev rule is installed at `/etc/udev/rules.d/70-nanovla.rules`. It grants the active local desktop user access to USB devices matching `04b4:8613` (Cypress FX2) or `1d50:608c` (fx2lafw). Both IDs have appeared on this analyzer. These IDs can also match other devices. The rule survives reboots and USB address changes. After the analyzer reconnected as device 012, sigrok successfully captured with ordinary user permissions. [udev rules](https://www.freedesktop.org/software/systemd/man/latest/udev.html)

### Bench plan

**1. Capture the stock PMS1003 traffic while the controller works.** Back-probe at the PMS1003 module, where the pinout is documented. Keep its stock harness connected. Use the logic analyzer as a passive input with a common ground and signal levels within the analyzer’s rating. On the Plantower module connector, link analyzer ground to pin 2, CH0 to pin 5 (`TXD`), and optionally CH1 to pin 4 (`RXD`) and CH2 to pin 3 (`SET`) if wired. Pin 1 supplies 5 V to the sensor. Verify orientation against the vendor drawing, especially if probing from the wire side. [Plantower connector drawing](https://www.plantower.com/static/upload/file/20220627/1656291972843778.pdf#page=6)

Capture 30–60 seconds at 0.5–1 MS/s and begin just before boot or before starting a timed measurement. Save the raw logic-analyzer session (`.sr` in PulseView) and note the channel mapping, the mode and a few on-screen PM2.5 readings with approximate timestamps. Decode at 9,600 baud, 8N1. A capture from both directions can reveal whether the host asks for readings or the module streams them. [Plantower protocol](https://www.plantower.com/static/upload/file/20220627/1656291972843778.pdf) · [PulseView manual](https://sigrok.org/doc/pulseview/unstable/manual.html)

**2. Back up the NOR with the XTW-5 in read-only mode.** I found manuals but no public LAM01 firmware image in the sources checked. With the adapter and battery disconnected, verify the clip orientation and that the XTW-5 setup supplies 3.3 V at the chip and uses compatible I/O levels. Select `GD25Q64C` and check for a stable JEDEC ID `C8 40 17` if the software displays it. Save two independent full reads of 8,388,608 bytes each and compare them byte for byte. A uniformly `FF` or `00` file is suspect even if both reads match. If the clip supplies other parts of the board and the ID or reads stay unstable after checking contact, finish the stock captures before using an off-board socket. Keep an untouched copy of the validated image. The STM32’s internal flash needs a separate backup if its standard debug interface permits readout. [LIFAair download center](https://lifa-air.com/pages/download-center) · [GigaDevice pinout and electrical limits](https://datasheet.lcsc.com/lcsc/1912111437_GigaDevice-Semicon-Beijing-GD25Q64CSIGR_C395510.pdf#page=5) · [GD25Q64C identification](https://spiflash.readthedocs.io/en/latest/chips/c84017.html)

**3. Confirm the HCHO carrier wiring.** The 0.82 mg/m³ screen reading matches the UART data. Document the physical orientation of the D6 and D7 leads and measure the UART levels before connecting another host. The Pico or ESP32 can then serve as a standalone sensor host using the measured rails and documented interfaces. Reusing the touchscreen and purifier link also requires identifying the display and touch hardware, the F1C500–STM32 interface, and the Bluetooth messages relevant to pairing, sensor telemetry and fan control.

### Stock PMS1003 boot capture

- The nanoDLA recorded 63.150 seconds at 1 MS/s through controller startup and use of the PM2.5 screen. USB transfers timed out before the configured 120-second window ended. The saved PulseView session passed its archive integrity check. pms1003-stock-boot.sr (local reference)
- D0 (`PMS1003 TXD`) yielded 55 complete, checksum-valid 32-byte frames at 9,600 baud, 8N1. The first valid frame starts 18.531 seconds into the capture. The median time between frames was 0.820 seconds. D1 yielded one isolated zero byte and no recognizable host command. The D1 wiring was optional in the hookup instructions, so its trace alone cannot establish whether the host sent commands.
- The stock display showed 16, 17 and 18 µg/m³, all present in the recorded PM2.5 frames. The CF=1 and atmospheric PM2.5 fields matched in all 55 frames. Analysis of the STM32 code later resolved the choice as CF=1.

### Stock CO₂ PWM captures

With common ground, D3 on the CO₂ output and D0 on PMS1003 TXD, both sensors could be read at once. The D3 period was approximately **1.005 seconds**. The rising display values support a **4,000 ppm scale** despite the `CO2-8K` board marking. The analyzer records logic states, so these captures do not establish the voltage or pull-up arrangement.

| Session at 500 kS/s | Complete D3 cycles | D3 high time | Reported CO₂ screen | D0 valid PM frames |
| --- | ---: | --- | --- | ---: |
| Boot, 64.696 s | 15 | 214.526 ms median | 852–854 ppm | 29 |
| Running, 45.000 s | 43 | 218.104 → 228.840 ms | 868 ppm and rising | 55 |

The first D3 activity occurred at 37.859 s in the boot recording. Two short pulses preceded regular PWM at 49.007 s. The exact power-on time was not recorded. USB transfers timed out before the requested 120 seconds. The second session started with the monitor running and finished normally. Both archives passed integrity checks. Treat the two time axes separately.

The following D3 estimates predate the [STM32 PWM analysis](RE.md#carbon-dioxide). They remain useful for comparing the analyzer signal with the MCU input. Measure `H` from a rising edge to the next falling edge and `T` between consecutive rising edges, both in milliseconds. Skip incomplete pulses and periods outside 1,004 ms ±5%. Compare the following conversions against synchronized readings across a wider range before deciding how to reproduce the display. [NiCeRa PWM timing, figure 1](https://www.nicera.co.jp/wordpress/wp-content/uploads/2019/06/NDIR_CO2-4K-3M-Pe.pdf#page=3)

- **Raw duty cycle** gives `4000 × H / T`. Boot median was 853.8 ppm. The running capture rose from 868.1 to 910.8 ppm. This is a useful first approximation to the displayed values.
- **Accounting for the two nominal 2 ms intervals** gives `4000 × (H − 2) / (T − 4)`. Boot median was 849.2 ppm. The running capture rose from 863.5 to 906.5 ppm. The screen reports were not time-aligned to individual pulses, so a few ppm of difference cannot identify the stock formula, smoothing or calibration.

The CSV contains all 58 complete in-range cycles with timestamps relative to each file and both estimates. Regenerate it with the [Python decoder](decode_co2.py) from this directory.

```sh
python3 decode_co2.py co2-stock-boot.sr co2-stock-running.sr > co2-pwm.csv
```

### Stock HCHO captures

**The sensor transmits on D6 and receives on D7 at 9,600 baud, 8N1.** The median interval between measurement requests was 0.819 s. The median time from the first request start bit to the first reply start bit was 7.578 ms.

The owner identified the analyzer as a [Muse Lab nanoDLA 1.3](https://github.com/wuxx/nanoDLA/blob/master/README_en.md) and reported three apparent power connections plus six unmarked positions with meter readings up to 5 V. Positions 1–6 below follow the owner's probe order. Physical orientation and individual voltage levels remain unverified. The DS-HCHO manual describes a seven-pin module and the carrier uses a different layout. Keep the two numbering schemes separate.

| Local position | nanoDLA | Observed behavior |
| --- | --- | --- |
| 1 (A) | D1 | About 1.004 kHz, near 50% duty. Paused for about 4.21 s during the second capture. Function unknown. |
| 2 (B) | D2 | Went high at startup and stayed high. |
| 3 (C) | D4 | Went high about 0.64 s after D2 and stayed high. |
| 4 (D) | D5 | Stayed low. A static level alone cannot establish ground or a pin function. |
| 5 (E) | **D6** | **Sensor TX → LAM01 RX**, 10-byte replies. |
| 6 (F) | **D7** | **LAM01 TX → sensor RX**, 7-byte queries. |
| Reference signals | D0, D3 | PMS1003 TXD and CO₂ PWM respectively. D1 and D2 were reassigned from the PMS1003 for these captures. |

#### Reading a frame

- D7 always sent `42 4D 01 00 00 00 90`. The two-byte big-endian checksum equals the sum of all preceding bytes.
- D6 returned `42 4D 08 14 05 03 00 52 01 05` when the screen showed about 0.82. For this format, `14` means HCHO, `05` means mg/m³, and `03` means divide by 100. The big-endian value `00 52` is 82, giving **0.82 mg/m³**. The first eight bytes sum to `0x0105`. This is the sensor value. The STM32 subtracts three counts and the saved gas offset before sending its reading, giving 0.79 for this raw frame with the backed-up settings. [DS-HCHO gas IDs, units and scale](https://www.manuallib.com/download/10699078563FC8803ADF964029E6735C.pdf#page=4)
- All 172 valid responses reported gas ID `0x14`. No `0x16` VOC replies appeared on this UART. A separate VOC sensor or interface remains unconfirmed.
- For a replacement controller, verify the logic levels and isolate the original host transmitter before driving the sensor RX. Check length, gas ID, units, scale and checksum before displaying a value. Handle missing replies as missing data. At 14.865 s in the recovery file, D7 sent a full query while D6 remained idle until the next exchange.

#### Perfume test

Three independent 55-second, 1 MS/s captures passed archive integrity checks. The [Python decoder](decode_hcho.py) yielded the same UART bytes as sigrok in both directions. Each file has its own time origin.

| Recording | Queries | Valid replies | First → last reported HCHO (mg/m³) |
| --- | ---: | ---: | ---: |
| Boot | 48 | 48 | 0.01 → 0.16 |
| After perfume | 59 | 59 | 1.71 → 0.83 |
| Recovery | 66 | 65 | 0.82 → 0.48 |

The owner observed 1.82 on the display in the roughly 25-second gap between the first two recordings. The highest captured value was 1.71. Polling paused for 7.53 s between requests in the second file. These times describe the sensor response. Perfume and alcohol interfere with the electrochemical cell, so this test cannot establish the actual airborne formaldehyde concentration. [LA500 manual](https://cdn.ventmere.com/lifa-dev/Phone_download/LA500.pdf#page=5)

!HCHO readings during the perfume test with the 1.82 screen observation in the capture gap

The chart uses approximate host start times to align the three recordings. The CSV keeps the original per-file timestamps for each valid reply. Regenerate it with Python 3.

```sh
python3 decode_hcho.py hcho-stock-boot.sr hcho-stock-running.sr hcho-stock-recovery.sr > hcho-readings.csv
```

## XTW-5F flash backup on Ubuntu

### Verified off-board backup

The owner desoldered the GD25Q64CSIG and soldered it to an adapter PCB connected directly to the XTW-5F. All six off-board identification requests returned the expected `C8 40 17` ID. No erase or program command was issued.

**Possible cause of the in-circuit failures.** The owner measured 3.3 V at flash pin 8 during a read. If that supply is shared, the XTW-5F could have partially powered the board through the flash supply, a [known in-circuit programming issue](https://raw.githubusercontent.com/flashrom/flashrom/main/doc/user_docs/in_system.rst). If the Allwinner F1C500 started fetching boot code, it could have driven the SPI clock and chip select at the same time as the programmer. There was no SPI trace to confirm this. Moving to a soldered adapter also changed the contacts and removed the board's electrical load.

The reader reopened the programmer between reads. Read A and read B are each **8,388,608 bytes** and matched byte for byte, both in the reader and in a separate `cmp` check on disk. Both SHA-256 digests are `51b261688f317d71ceeb80621cfab8dc68c5476a7cda6cd817098c79b3ec3631`. The two files and checksum manifest are owner-readable only and are on the same drive.

| Offset in NOR | Header | Declared length | Stored and recomputed checksum |
| --- | --- | ---: | --- |
| `0x000000` | `eGON.BT0` | 14,848 bytes | `0x6EBEEF56` |
| `0x006000` | `eGON.BT1` | 71,168 bytes | `0x8A775477` |

Both images in both files passed the length, branch instruction and additive checksum checks. The checksum covers the declared image length, using little-endian 32-bit words with the checksum word replaced by `0x5F0A6C39` in the calculation. The separate occurrence of `eGON.BT1` at byte offset `0x2724` inside BT0 lacks a valid header. [U-Boot header definitions](https://github.com/u-boot/u-boot/blob/master/include/sunxi_image.h) · [U-Boot eGON image tool](https://github.com/u-boot/u-boot/blob/master/tools/sunxi_egon.c)

To recheck both originals from the project directory, run `(cd lam01-backup && sha256sum --check SHA256SUMS && cmp gd25q64c-a.bin gd25q64c-b.bin)`. These files cover the SPI NOR main array. The STM32 internal flash is separate. No restore or boot test has been performed.

### Programmer setup and earlier tests


**Empty clip voltage test.** The owner measured 1.942 V before the test and 3.27 V between pins 8 and 4 during an unloaded read with the 3.3 V GD25Q64C profile. The programmer completed the 8 MiB read cycle in 63.671 s. The clip was disconnected from the chip and the data was discarded. This checks active VCC with no load. Signal levels, voltage during identification and in-circuit voltage under load remain unverified.

Ubuntu identified the USB programmer as `1a86:1001` and the [local reader](xtw5_read.py) queried it successfully as an ordinary user. It returned `XTW5F-1.1.5.R1`, `XTW5-0.1.0` and `XTW-5`. The udev rule installed under `/etc/udev/rules.d/` matches this programmer's USB IDs, product string and serial number. Ubuntu already had `python3-usb` and `libusb-1.0-0` installed.

The script uses the [XTW Studio protocol documentation](https://github.com/Gm-aaa/xtw5-linux/blob/941569505ab149d0fb694c8e56e3ffc39953ec2f/docs/protocol.md) and its [GD25Q64C profile](https://github.com/Gm-aaa/xtw5-linux/blob/941569505ab149d0fb694c8e56e3ffc39953ec2f/docs/windows-detection.md). It supports only programmer information, chip identification and reading the specific NOR. It has no flash erase or program command. The [offline tests](test_xtw5_read.py) simulate matching reads, mismatches, bad identification, repeated data and existing output paths.

1. With only the programmer on USB, run `python3 xtw5_read.py info` to check communication. This works without a chip.
2. Use the primary 25-series SPI position. Verify 3.3 V operation and clip wiring. Pin 8 is VCC and pin 4 is ground. The GD25Q64C accepts 2.7–3.6 V. Omit the 1.8 V adapter. [GigaDevice pinout](https://datasheet.lcsc.com/lcsc/1912111437_GigaDevice-Semicon-Beijing-GD25Q64CSIGR_C395510.pdf#page=5)
3. Disconnect the programmer from USB before fitting or removing the clip. Disconnect the LAM01 battery, power adapter and analyzer. Verify the flash rail is unpowered. Match clip pin 1 to the chip dot. Reconnect only the XTW-5F to USB. Stop if the rest of the board starts powering up or the voltage droops.
4. Run `python3 xtw5_read.py id`. Both reads must report the SPI family and JEDEC ID `25 C8 40 17`. If unstable, disconnect before checking the clip.
5. For a stable hookup run `python3 xtw5_read.py backup`. This creates a new private `lam01-backup` directory, opens the programmer separately for each read, rechecks the ID, and saves `gd25q64c-a.bin` and `gd25q64c-b.bin`. It compares all 8,388,608 bytes and prints SHA-256 digests. If another attempt is needed, select a new directory with `--out lam01-backup-2`. Keep both originals private. Matching files establish repeatability. Inspect the contents before relying on them for restoration.

### First in-circuit attempt

The XTW-5F answered its own information requests. All four chip ID queries returned only `02 00 00 01 00 00 00 00` (empty acknowledgement), including after selecting the 3.3 V profile. No delayed ID packet arrived on the final attempt. The [documented SPI detection example](https://github.com/Gm-aaa/xtw5-linux/blob/941569505ab149d0fb694c8e56e3ffc39953ec2f/docs/protocol.md) includes `25 C8 40 17` in a six-byte payload. There was no chip ID to compare, so the reader stopped before reading the memory array. No erase or programming commands were issued.

In the board close-up, the chip dot is at the upper left with the 24 MHz crystal to the right. Verify pin 1 orientation, primary SPI socket placement and individual jaw contact with power removed. If detection remains empty, check voltage under load and continuity before attributing the result to the chip.

### In-circuit voltage test

Two more ID attempts returned empty acknowledgements. With the clip on the chip, a separate diagnostic used the 3.3 V profile to request the first 1 MiB for 7.965 seconds. All 1,048,576 bytes received over USB were `FF`. Without a valid chip ID, this cannot establish that the flash is blank. The sample was discarded. No erase or write command was sent.

The owner measured **3.3 V at the chip during the read**. The first subsequent ID request returned `25 FF 16 16 00 FF`, giving `FF 16 16` in the JEDEC field instead of `C8 40 17`. The next four returned empty acknowledgements. No full backup was started. Before moving the clip, unplug USB and keep the battery and adapter disconnected. With all power removed, check continuity from the clip adapter to the actual chip legs, especially pin 2 (SO), pin 1 (CS#), pin 5 (SI) and pin 6 (SCLK). [GD25Q64C pinout](https://www.espruino.com/datasheets/GD25Q64C.pdf#page=5)

After the owner reseated the clip, three consecutive ID queries returned the same payload, `25 FF 16 16 00 FF`. The response is now repeatable, but the ID still differs from the expected `C8 40 17`. These queries only identified the device. No memory read, erase or write was attempted in this retry.

**Interpreting FF 16 16.** None of the 1,241 profiles in the [OpenXTW5 chip list](https://github.com/Scan409/OpenXTW5/blob/13222f3/SUPPORTED_CHIPS.md) matched the full value. The [GD25Q64C identification table](https://www.espruino.com/datasheets/GD25Q64C.pdf#page=15) gives `C8 40 17` for opcode `9F`, `C8 16` for `90`, and `16` for `AB`. The latter supports [continuous device ID output](https://www.espruino.com/datasheets/GD25Q64C.pdf#page=34), so the repeated `16` could be meaningful. The USB reply alone does not identify which SPI command was sent or explain the leading `FF`. Capture CS#, SCLK, SI and SO during identification before treating the returned bytes as a different chip model.

One additional ID query after the owner flagged the sensor connections gave the same payload, `25 FF 16 16 00 FF`. Sensor cable state was not independently verified. No memory read or write was performed on this retry.

## UBOOT connector test with the NOR installed

The owner identified the pass-through connector as **UBOOT**, with DP and DN and no VCC. DN corresponds to the DM label on the main board. The intended test connections were D+, D− and ground only, with the PC's +5 V wire insulated. Pin continuity and the function of the obscured contact still need confirmation.

On 2026-12-21 the dashboard appeared and then the owner saw repeated restarts. Linux port 1-5 reported high-speed attachment attempts at 23:19:47, 23:20:15 and 23:20:42 local time. Each failed at USB address assignment with error −71. No vendor/product ID or FEL session was established. The [Linux USB error documentation](https://docs.kernel.org/driver-api/usb/error-codes.html) lists several possible causes including missing responses. The log alone cannot distinguish a USB driver issue, cabling, power trouble or a reset interrupting enumeration. The host only monitored USB devices and kernel logs. No programming command was issued.

The extracted board configuration enables USB and the stock monitor references a USB mass-storage driver. A USB attach during dashboard startup therefore does not prove that the BootROM entered FEL. First establish stable operation with the PC cable unplugged.

The owner confirmed the meter became stable when the PC USB cable was unplugged. Leave USB disconnected for ordinary operation. Before another test, check the unpowered cable end to end, inspect for shorts and keep the signal pair short and twisted. The separate boot-console trigger is described in the [recovery notes](UPDATES.md#with-a-bootable-nor-reinstalled).

**Shorter cable retest.** After the exposed leads were shortened, the host saw a high-speed attach on port 1-5 at 23:23:51.057. The address requests failed at 23:23:56.032 and 23:23:56.241, ending in error −71 at 23:23:56.449. No device ID was obtained. This reproduces the failure with a shorter connection. It does not establish the cause or test the separate UART1 FEL entry path.

## Off-board installation and readback

The previous Pixel Console build reached the dashboard on the meter. On the next off-board installation, setting the XTW-5F to the 3.3 V GD25Q64C profile before identification yielded the expected `C8 40 17` ID. The earlier unconfigured reads returned `FF 16 16`. Intermittent clip contact may also have contributed.

| Stage | Result |
| --- | --- |
| Before erase | One read differed at `0x1311D5`. Five sector checks and three subsequent 8 MiB reads matched the saved image. |
| Programming | Every byte read FF after erase. All 8,192 writes of 1,024 bytes completed. |
| Verification | One full read matched, then another differed at `0x5EBB43`. Ten repeat reads of that sector and three consecutive full reads matched the new image byte for byte. No second erase was needed. |

This test used a local build with the startup image, countdown, Wi-Fi panel and UART receiver. The STM32 remained on the original firmware. Physical boot and the complete UART update path still need testing. The [public installer](xtw5_lam01.py) adapts the bench workflow for configurable programmer serials and locally built images. Its tests use a simulated programmer.
