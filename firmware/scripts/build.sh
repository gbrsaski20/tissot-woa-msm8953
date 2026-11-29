#!/usr/bin/env bash
# Guarded wrapper around upstream edk2-msm/build.sh for the tissot device.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TREE="$ROOT/work/edk2-msm"

if [ ! -f "$TREE/build.sh" ]; then
    printf 'Upstream tree not found at %s\n' "$TREE"
    printf 'Run ./scripts/fetch-sources.sh first.\n'
    exit 1
fi

CONF="$TREE/configs/msm8953.conf"
if [ ! -f "$CONF" ]; then
    printf 'Missing %s\n' "$CONF"
    exit 1
fi

# shellcheck disable=SC1090
set +u
source "$CONF"
set -u
FD_BASE_VALUE="${FD_BASE:-}"
FD_SIZE_VALUE="${FD_SIZE:-}"

if [[ "$FD_BASE_VALUE" =~ FILL_FROM|TODO|placeholder ]] ||
   [[ "$FD_SIZE_VALUE" =~ FILL_FROM|TODO|placeholder ]]; then
    printf 'Refusing to build: configs/msm8953.conf still has placeholders.\n'
    printf 'Derive FD_BASE and FD_SIZE from evidence/tissot-iomem.txt.\n'
    exit 1
fi

if ! [[ "$FD_BASE_VALUE" =~ ^0x[0-9a-fA-F]+$ && "$FD_SIZE_VALUE" =~ ^0x[0-9a-fA-F]+$ ]]; then
    printf 'Refusing to build: FD_BASE/FD_SIZE must be hex literals (0x...).\n'
    exit 1
fi

printf 'Building tissot with FD_BASE=%s FD_SIZE=%s\n' "$FD_BASE_VALUE" "$FD_SIZE_VALUE"
printf 'Performing a non-persistent boot test afterwards; no flash command is issued.\n\n'

exec bash "$TREE/build.sh" --device tissot --skip-rootfs-gen "$@"
