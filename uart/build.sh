#!/bin/bash
# Add the UART receiver to an existing validated v1 build. Offline only.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
source re/env.sh
python3 lam01_uart.py build --compile "$@"
