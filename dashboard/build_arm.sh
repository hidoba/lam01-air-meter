#!/bin/bash
set -eu
source re/env.sh
mkdir -p dashboard/build
python3 dashboard/font.py
cd dashboard
# Avoid code duplication in the fixed-size compressed scene slot.
arm-none-eabi-gcc -Wall -Wextra -Werror -Os -fno-inline -fno-tree-fre -fno-schedule-insns2 -fno-if-conversion -mcpu=arm926ej-s -marm -ffreestanding -fno-builtin -nostdlib -Ibuild -Wl,-T,melis.ld,-Map,build/melis.map ui.c melis.c -lgcc -o build/melis.elf
arm-none-eabi-objcopy -O binary build/melis.elf build/scene.bin
arm-none-eabi-nm -n build/melis.elf >build/melis.sym
arm-none-eabi-gcc -mcpu=cortex-m0 -mthumb -Os -ffreestanding -Wall -Wextra -Werror -nostdlib -T extension.ld extension.S calendar.c -o build/extension.elf
for s in hook enrich ble_tx ble_rx clock_rx txhook;do arm-none-eabi-objcopy -O binary -j ".$s" build/extension.elf "build/$s.bin";done
arm-none-eabi-size build/*.elf
