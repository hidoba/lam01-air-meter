#!/usr/bin/env bash
# Build candidates from the owner's verified, local factory images.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
source re/env.sh
bash dashboard/build_arm.sh "$@"
case "${1:-}" in
    --personal)
        python3 dashboard/artwork.py --personal
        asset=artwork-personal.dat
        ;;
    "")
        python3 dashboard/artwork.py
        asset=artwork-public.dat
        ;;
    *)
        printf '%s\n' 'Usage: bash dashboard/build_v1.sh [--personal]' >&2
        exit 2
        ;;
esac
python3 re/package.py --artwork "dashboard/build/$asset"
python3 re/check_arm.py --assets "dashboard/build/$asset"
(cd dashboard/build && sha256sum --check AIR-METER-SHA256SUMS)
