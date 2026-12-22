#!/usr/bin/env bash
# Run from this project's root. Offline only. Do not source into a long-lived shell.
set -euo pipefail
umask 077
# Keep the selected dashboard, artwork, manifests and preview untouched.
python3 re/verify_workspace.py <<'OFFLINE_TESTS'
source re/env.sh
python3 re/extract.py
python3 re/disasm.py
python3 re/index.py
python3 re/test_trace.py
bash dashboard/build_v1.sh
python3 re/package.py
(cd dashboard/build && sha256sum --check TEST-SHA256SUMS)
g++ -std=c++17 -Wall -Wextra -Werror dashboard/clock/test.cpp -o dashboard/build/test-clock
dashboard/build/test-clock >/dev/null
gcc -O1 -Wall -Wextra -Werror -g -fsanitize=address,undefined -fno-omit-frame-pointer \
    -Idashboard/build dashboard/test_ui.c dashboard/ui.c -o dashboard/build/test-ui
# Renderer is statically allocated. ptrace-based containers can't run LeakSanitizer.
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 dashboard/build/test-ui
ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 dashboard/build/test-ui dashboard/build/artwork-public.dat
python3 re/replay.py --optional dashboard/build/TEST-stm32f071.bin
if command -v clang-21 >/dev/null && command -v wasm-ld-21 >/dev/null; then bash dashboard/build_web.sh; fi
OFFLINE_TESTS
