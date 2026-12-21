# Inside the LAM01

[Dashboard and screenshots](../../README.md) · [Hardware notes and pinouts](../../LAM01-hardware.md) · [Firmware map](../../RE.md)

These photographs show the unit used for this project. Select a photo to inspect the markings at full size.

## Main board

![Main board with the two pass-through cables circled in red](board-cables.webp)

Both circled cables run to the pass-through board. The wide white flex at the right carries the sensor connections. The three-pin connector along the bottom supplies power.

| Display processor and memory | Sensor controller |
| --- | --- |
| [![Allwinner F1C500 next to Samsung DDR and SPI NOR](allwinner-memory.webp)](allwinner-memory.webp) | [![STM32F071CBT6 and surrounding circuitry](stm32.webp)](stm32.webp) |
| The F1C500 runs the dashboard. The large Samsung chip is RAM. The small eight-pin chip above the processor holds the firmware. | The STM32F071 manages the sensors, clock, radio links and power sequencing. |

## Service connectors

| Allwinner USB and flash | STM32 SWD |
| --- | --- |
| [![GD25Q64C above the USB connector and its printed signal names](usb-flash.webp)](usb-flash.webp) | [![Five signal names next to the STM32 connector](swd-header.webp)](swd-header.webp) |
| The readable labels are `GND`, `NC`, `DM`, `DP`, `GND`. The top legend is obscured. USB recovery remains unverified. | The silkscreen reads `VCC`, `GND`, `RST`, `SCK`, `DAT`. SWD communication worked through SCK and DAT with a shared ground. |

## Sensor assembly

![Sensor assembly with particle sensor above the battery and a small fan to the right](sensor-assembly.webp)

The metal enclosure at the top contains the particle sensor. The CO₂ board sits along the bottom edge. The round formaldehyde sensor is above the fan.

## Display stack

<img src="display-stack.webp" width="460" alt="Side view of the display, flex cables, stacked boards and antenna lead">

The short display flex and antenna lead limit how far the assembly can open.

## Bench equipment

The separate ATmega8L programmer below was considered during identification. It is an AVR ISP device. The STM32 work used a NanoDAP and the SPI flash work used an XTW-5F.

| AVR programmer | ISP header |
| --- | --- |
| [![ATmega8L and USB connector on a separate blue programmer](isp-front.webp)](isp-front.webp) | [![Reverse of the programmer with MOSI, RST, SCK and MISO labels](isp-back.webp)](isp-back.webp) |
