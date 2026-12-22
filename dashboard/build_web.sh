#!/bin/bash
set -eu
umask 077
source re/env.sh
mkdir -p dashboard/build
python3 dashboard/font.py
cd dashboard
clang-21 --target=wasm32 -Os -ffreestanding -fno-builtin -nostdlib -Ibuild -fuse-ld="$(command -v wasm-ld-21)" -Wl,--no-entry,--export=start,--export=sample,--export=event,--export=render,--export=animate,--export=state,--export-memory browser.c ui.c -o build/ui.wasm
python3 web.py "$@"
