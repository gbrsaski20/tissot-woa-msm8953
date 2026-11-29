# tissot-uefi

EDK2/UEFI bring-up for **Xiaomi Mi A1** (`tissot`, Snapdragon 625 / MSM8953, ARM64).

## Read this first — the honest version

This is **not** a "copy a config and build" job. It is a **new SoC port**.

The phones in those TikTok clips work because their SoCs are already in Renegade's
`edk2-msm` tree. Adding a phone on a supported SoC is mostly a device-config plus
ACPI/panel job. MSM8953 is not in that tree at all.

| Device | Codename | SoC | Upstream `edk2-msm` state |
|---|---|---|---|
| Poco F1 | `beryllium` | SDM845 | supported (`beryllium-tianma.conf`, `beryllium-ebbg.conf`) |
| Redmi Note 9 Pro / Galaxy A52 | `joyeuse` / `a52q` | SM7125 | SoC supported (`sm7125.conf`, `a52q.conf`) |
| Galaxy S9+ | `star2qltechn` | SDM845 | supported |
| **Mi A1** | **`tissot`** | **MSM8953** | **not supported — no `msm8953.conf`, no SoC package** |

Evidence for that table is in [`docs/01-EVIDENCE.md`](docs/01-EVIDENCE.md). Community
MSM8953 repos exist but are WIP notes, not a working firmware (same document).

So the sequence is: **SoC layer first** (memory map, UART, boot shim, FD layout),
then the `tissot` device layer, then payloads. Windows is last, not first.

## What is in this repo

    README.md                  this file
    CHECKLIST.md               stage gates, one line each
    configs/
      devices/tissot.conf      provisional device config (fields need verification)
      msm8953.conf.example     SoC config TEMPLATE — values deliberately blank
    docs/
      01-EVIDENCE.md            what was actually checked, with commands
      02-HARDWARE.md            verified addresses vs. unverified guesses
      03-PORTING-PLAN.md        staged plan with exit criteria
      04-SAFETY.md              backup / boot-only / rollback rules
      05-WINDOWS-BUILD.md        portable Windows toolchain, BootShim build
    evidence/
      msm8953.dtsi             mainline MSM8953 SoC DTS (source of truth)
      msm8953-xiaomi-tissot.dts mainline Mi A1 DTS
    scripts/
      preflight.sh             host tool check
      fetch-sources.sh         clone + pin upstream edk2-msm, apply config scaffold
      bootimg-info.py          inspect a stock boot.img header
      build.sh                 guarded wrapper around upstream build.sh
      test-boot.sh             fastboot BOOT only — never flashes
    work/                      upstream tree lands here (gitignored by usage)

## Status right now

- [x] Evidence gathered: upstream support matrix, donor repos, mainline DTS
- [x] Tissot hardware facts extracted from mainline DTS
- [x] Scaffold, configs, scripts, safety rules
- [x] Stock `boot_a.img` / `boot_b.img` dumped and header fields verified
- [x] `/proc/iomem` captured from rooted recovery
- [ ] MSM8953 UARTDM serial library
- [x] `configs/msm8953.conf` filled with a candidate derived from measured RAM (validate at first boot)
- [ ] `boot-tissot.img` builds
- [ ] First `fastboot boot` reaches UART/framebuffer
- [ ] Linux payload boots via EFI
- [ ] Windows ARM64 (phase 7, deliberately not started)

No bootable image exists yet. Anything claiming otherwise is a guess.

## Quick start

```bash
./scripts/preflight.sh
./scripts/fetch-sources.sh          # clones work/edk2-msm, records pinned SHA
python3 scripts/bootimg-info.py /path/to/stock-boot.img
# fill configs/msm8953.conf.example -> work/edk2-msm/configs/msm8953.conf
# using measured /proc/iomem and bootimg output
./scripts/build.sh
./scripts/test-boot.sh              # fastboot boot, non-persistent
```

On the phone, capture evidence before changing anything:

```bash
adb shell cat /proc/iomem > evidence/tissot-iomem.txt
adb shell dmesg > evidence/tissot-dmesg.txt
adb shell getprop | grep -iE 'boot|version|device|board' > evidence/tissot-props.txt
adb pull /dev/block/bootdevice/by-name/boot evidence/boot.img
```

If the device is not rooted, pull `boot.img` from the stock fastboot ROM for the exact
MIUI version installed. Do not mix regions or variants.

## Non-negotiable rules

1. Never invent a Qualcomm register address. Every value needs a source line.
2. Never copy SDM845 / MSM8998 / SDM660 addresses into MSM8953 code.
3. Never use Renegade's GENI serial library for this SoC — MSM8953 uses UARTDM 1.4.
4. Never flash a test image. `fastboot boot` only until a stage passes.
5. Back up `boot`, modem/EFS and `persist` before touching anything.
6. Do not attempt Windows before EDK2 itself boots and is stable.

## Sources

- Renegade EDK2: https://github.com/edk2-porting/edk2-msm
- MSM8953 mainline Linux (hardware source of truth): https://github.com/msm8953-mainline/linux
- MSM8953/vince handoff notes (same SoC, WIP): https://github.com/ArgaLxrd21/xiaomi-vince-edk2
- Another MSM8953 attempt (README only): https://github.com/ARTEM-x92/edk2-msm8953
- Renegade wiki: https://wiki.renegade-project.cn/
