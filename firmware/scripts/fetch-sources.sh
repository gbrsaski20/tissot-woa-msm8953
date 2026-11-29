#!/usr/bin/env bash
# Clone and pin the upstream EDK2 tree, then install the scaffold configs.
# Does not initialise submodules (they are large) and does not touch the device.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TREE="$ROOT/work/edk2-msm"
UPSTREAM="https://github.com/edk2-porting/edk2-msm.git"

mkdir -p "$ROOT/work" "$ROOT/evidence"

if [ -d "$TREE/.git" ]; then
    printf 'Upstream tree already present: %s\n' "$TREE"
else
    printf 'Cloning %s (shallow, no submodules)...\n' "$UPSTREAM"
    git clone --depth 1 "$UPSTREAM" "$TREE"
fi

SHA="$(git -C "$TREE" rev-parse HEAD)"
SUBJECT="$(git -C "$TREE" log -1 --format=%s)"
{
    printf 'upstream   : %s\n' "$UPSTREAM"
    printf 'commit     : %s\n' "$SHA"
    printf 'subject    : %s\n' "$SUBJECT"
    printf 'pinned     : %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$ROOT/evidence/upstream-pin.txt"
printf 'Pinned upstream: %s\n' "$SHA"

cp "$ROOT/configs/devices/tissot.conf" "$TREE/configs/devices/tissot.conf"
if [ -f "$TREE/configs/msm8953.conf" ]; then
    printf 'Existing configs/msm8953.conf kept; not overwritten.\n'
else
    cp "$ROOT/configs/msm8953.conf.example" "$TREE/configs/msm8953.conf"
    printf 'Installed configs/msm8953.conf TEMPLATE — fill it from measured iomem.\n'
fi

printf '\nNext steps:\n'
printf '  1. git -C "%s" submodule update --init --depth 1\n' "$TREE"
printf '  2. capture /proc/iomem and stock boot.img (see README)\n'
printf '  3. edit %s/configs/msm8953.conf\n' "$TREE"
printf '  4. edit %s/configs/devices/tissot.conf\n' "$TREE"
printf '  5. ./scripts/build.sh\n'
