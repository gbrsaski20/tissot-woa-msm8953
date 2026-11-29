#!/usr/bin/env python3
"""Dispatch common GNU/llvm tool names to Zig for AArch64 firmware builds."""
import os
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ZIG = os.path.join(ROOT, "tools", "win", "zig", "ziglang", "zig.exe")

raw = sys.argv[1:]
KNOWN = ("clang", "gcc", "cc", "clang++", "g++", "c++", "llvm-ar", "llvm-objcopy")
if raw and raw[0].lower() in KNOWN:
    name = raw.pop(0).lower()
else:
    name = os.path.splitext(os.path.basename(sys.argv[0]))[0].lower()
args = raw

if name in ("clang", "gcc", "cc"):
    mode = "cc"
elif name in ("clang++", "g++", "c++"):
    mode = "c++"
elif name in ("llvm-ar", "llvm-objcopy"):
    mode = name[len("llvm-"):]
else:
    sys.stderr.write("zig-tool: unknown tool name %s\n" % name)
    sys.exit(2)

def expand_response_files(values):
    """Expand EDK2 @response files before Zig parses flags.

    Zig does not understand EDK2's response-file layout, and expanding here
    also lets the target/CPU rewrites below see the real flags.
    """
    expanded = []
    for value in values:
        if value.startswith("@"):
            try:
                with open(value[1:], "r", encoding="utf-8", errors="replace") as handle:
                    expanded.extend(shlex.split(handle.read(), posix=False))
            except OSError:
                expanded.append(value)
        else:
            expanded.append(value)
    return expanded


if mode in ("cc", "c++", "ar"):
    args = expand_response_files(args)


def read_list_file(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        return [line.strip() for line in handle if line.strip()]


def to_lld_args(values):
    """Translate EDK2's clang link line to a zig ld.lld line."""
    out = []
    i = 0
    while i < len(values):
        arg = values[i]
        if arg == "-o" and i + 1 < len(values):
            out += ["-o", values[i + 1]]
            i += 2
        elif arg in ("-target", "--target"):
            i += 2
        elif arg.startswith(("-target=", "--target=")):
            i += 1
        elif arg.startswith("-Wl,"):
            parts = arg[4:].split(",")
            j = 0
            while j < len(parts):
                part = parts[j]
                if part in (
                    "--start-group",
                    "--end-group",
                    "--gc-sections",
                    "--emit-relocs",
                    "--fix-cortex-a53-843419",
                    "--no-warn-mismatch",
                    "-O1",
                    "-O2",
                    "-O3",
                ):
                    out.append(part)
                elif part.startswith(("--defsym=", "--script=", "--entry=", "--undefined=")):
                    out.append(part)
                elif part in ("-e", "-Map", "--defsym", "--script", "--entry", "--undefined") and j + 1 < len(parts):
                    out += [part, parts[j + 1]]
                    j += 1
                elif part.startswith("-plugin-opt="):
                    pass
                elif part.startswith("@"):
                    out.extend(read_list_file(part[1:]))
                elif part.endswith((".obj", ".o", ".a", ".lib")):
                    out.append(part)
                j += 1
            i += 1
        elif arg == "-z" and i + 1 < len(values):
            out += ["-z", values[i + 1]]
            i += 2
        elif arg == "-u" and i + 1 < len(values):
            out.append("--undefined=" + values[i + 1])
            i += 2
        elif arg.startswith("-u") and arg != "-u":
            out.append("--undefined=" + arg[2:])
            i += 1
        elif arg.startswith("-L"):
            out.append(arg)
            i += 1
        elif arg.startswith("-l"):
            if arg != "-llto-aarch64":
                out.append(arg)
            i += 1
        elif arg.startswith("@"):
            out.extend(read_list_file(arg[1:]))
            i += 1
        elif arg.endswith((".obj", ".o", ".a", ".lib")):
            out.append(arg)
            i += 1
        else:
            # Compile-only flags (-f*, -m*, -W*, -D*, -I*, -include, -flto).
            i += 1
    return out


link_mode = (
    mode in ("cc", "c++")
    and "-c" not in args
    and "-E" not in args
    and "-S" not in args
    and "-o" in args
)

# A full EDK2 firmware build launches dozens of Zig processes in parallel, and
# on this host one of them occasionally wedges: no CPU use, no child processes,
# never exits. Make then waits forever and the whole build stalls with no error.
# Every single-file compile finishes in seconds and a link takes well under a
# minute, so anything past ZIG_TIMEOUT is a hang: kill the tree and retry.
ZIG_TIMEOUT = int(os.environ.get("ZIG_TOOL_TIMEOUT", "300"))
ZIG_RETRIES = int(os.environ.get("ZIG_TOOL_RETRIES", "3"))


def run_zig(zig_args):
    for attempt in range(1, ZIG_RETRIES + 1):
        proc = subprocess.Popen([ZIG] + zig_args)
        try:
            return proc.wait(timeout=ZIG_TIMEOUT)
        except subprocess.TimeoutExpired:
            sys.stderr.write(
                "zig-tool: %s wedged after %ds (attempt %d/%d), killing pid %d\n"
                % (zig_args[0], ZIG_TIMEOUT, attempt, ZIG_RETRIES, proc.pid)
            )
            sys.stderr.flush()
            subprocess.call(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc.wait()
    sys.stderr.write("zig-tool: giving up on %s\n" % (zig_args[0],))
    return 1


if link_mode:
    sys.exit(run_zig(["ld.lld"] + to_lld_args(args)))

# EDK2's CLANG38 config already passes -target aarch64-linux-gnu; add it when
# omitted so even --version probes report the firmware target.
if mode in ("cc", "c++") and not any(
    arg == "-target" or arg.startswith(("-target=", "--target=")) for arg in args
):
    args = ["-target", "aarch64-linux-gnu"] + args


def zig_cpu_name(value):
    """Zig 0.17 spells AArch64 CPU names cortex_a53, EDK2 uses cortex-a53."""
    return value.replace("cortex-", "cortex_")


if mode in ("cc", "c++"):
    for i, arg in enumerate(args):
        if arg.startswith(("-mcpu=", "-mtune=")):
            key, value = arg.split("=", 1)
            value = zig_cpu_name(value)
            if key == "-mcpu" and "+el3" not in value:
                value += "+el3"
            args[i] = key + "=" + value
        elif arg in ("-mcpu", "-mtune") and i + 1 < len(args):
            value = zig_cpu_name(args[i + 1])
            if arg == "-mcpu" and "+el3" not in value:
                value += "+el3"
            args[i + 1] = value

    # Assembly files (ArmSmcLib) get no -mcpu from EDK2, and Zig's default
    # subtarget rejects SMC. Pin the SoC CPU and enable EL3.
    if not any(arg == "-mcpu" or arg.startswith("-mcpu=") for arg in args):
        args += ["-mcpu=cortex_a53+el3"]

    # Zig's aarch64-linux-gnu target refuses -fno-pic/-fno-pie, which EDK2
    # requires for firmware. A freestanding AArch64 target is the correct
    # bare-metal target and still emits ELF for GenFw.
    rewritten = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-target", "--target") and i + 1 < len(args):
            rewritten += [arg, "aarch64-freestanding"]
            i += 2
        elif arg.startswith(("-target=", "--target=")):
            rewritten.append(arg.split("=", 1)[0] + "=aarch64-freestanding")
            i += 1
        else:
            rewritten.append(arg)
            i += 1
    args = rewritten

    # Zig refuses -fstack-protector on freestanding targets (it wants libc).
    # EDK2 enables it globally; override it for this bare-metal build.
    args.append("-fno-stack-protector")

sys.exit(run_zig([mode] + args))
