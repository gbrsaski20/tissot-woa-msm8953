@echo off
rem EDK2 RC/HII steps call "llvm-objcopy -I binary -B aarch64
rem --rename-section ...". Zig's objcopy rejects that GNU interface, so use
rem the real LLVM objcopy installed on this machine instead.
"C:\Program Files\LLVM\bin\llvm-objcopy.exe" %*
