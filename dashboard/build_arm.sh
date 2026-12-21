#!/bin/bash
set -eu
source re/env.sh
mkdir -p dashboard/build
python3 dashboard/font.py
flags=()
if [[ ${1:-} == --personal && -f .private/network.json ]]; then
    umask 077
    python3 - <<'PY'
import json, pathlib, string
ssid = json.loads(pathlib.Path('.private/network.json').read_text())['ssid']
alphabet = string.ascii_letters + string.digits + ' -+:.%/()'
if not isinstance(ssid, str) or not 1 <= len(ssid) <= 32 or set(ssid) - set(alphabet):
    raise SystemExit('Target SSID cannot be rendered exactly with the dashboard font')
pathlib.Path('dashboard/build/private-target.h').write_text('#define WIFI_TARGET "' + ssid + '"\n')
PY
    flags=(-include build/private-target.h)
fi
cd dashboard
arm-none-eabi-gcc "${flags[@]}" -Wall -Wextra -Werror -Os -mcpu=arm926ej-s -marm -ffreestanding -fno-builtin -nostdlib -Ibuild -Wl,-T,melis.ld,-Map,build/melis.map ui.c melis.c -lgcc -o build/melis.elf
arm-none-eabi-objcopy -O binary build/melis.elf build/scene.bin
arm-none-eabi-nm -n build/melis.elf >build/melis.sym
arm-none-eabi-gcc -mcpu=cortex-m0 -mthumb -nostdlib -T extension.ld extension.S -o build/extension.elf
for s in hook enrich ble_tx ble_rx clock_rx txhook;do arm-none-eabi-objcopy -O binary -j ".$s" build/extension.elf "build/$s.bin";done
arm-none-eabi-size build/*.elf
