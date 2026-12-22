#!/bin/bash
# Add the UART receiver to an existing validated v1 build. Offline only.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
source re/env.sh
out=dashboard/build/uart
mkdir -p "$out"
for name in service bridge; do
    if [[ $name == service ]]; then cpu=(-mcpu=arm926ej-s -marm); else cpu=(-mcpu=cortex-m0 -mthumb); fi
    if [[ $name == bridge && ${WT1_CET:-0} == 1 ]]; then cpu+=(-DWT1_CET); fi
    arm-none-eabi-gcc -Wall -Wextra -Werror -Os "${cpu[@]}" -ffreestanding -fno-builtin -nostdlib \
        -Wl,-T,uart/"$name".ld uart/"$name".c -o "$out/$name.elf"
    arm-none-eabi-objcopy -O binary "$out/$name.elf" "$out/$name.bin"
    arm-none-eabi-nm -n "$out/$name.elf" > "$out/$name.sym"
done
python3 lam01_uart.py build "$@"
