#ifndef _MSM8953_DEVICE_CONFIGURATION_MAP_H_
#define _MSM8953_DEVICE_CONFIGURATION_MAP_H_

/*
 * Minimal configuration map for the first MSM8953 UEFI boot.
 * Values here are either measured from tissot or deliberately neutral;
 * no SDM845 register addresses are copied.
 */
#define CONFIGURATION_NAME_MAX_LENGTH 64

typedef struct {
  CHAR8                        Name[CONFIGURATION_NAME_MAX_LENGTH];
  UINT64                       Value;
} CONFIGURATION_DESCRIPTOR_EX, *PCONFIGURATION_DESCRIPTOR_EX;

static CONFIGURATION_DESCRIPTOR_EX gDeviceConfigurationDescriptorEx[] = {
    {"AbnormalResetOccurredOffset", 0x24},
    {"BootConfigRegAddr", 0x00786070},
    {"BootConfigRegMask", 0x0000003E},
    {"BootConfigRegOfset", 0x01},
    {"DBIDumpDDRBase", 0x90000000},
    {"DDRThroughput", 3200000000},
    {"DetectRetailUserAttentionHotkey", 0x00},
    {"DetectRetailUserAttentionHotkeyCode", 0x17},
    {"DloadCookieAddr", 0x01FD3000},
    {"DloadCookieValue", 0x10},
    {"EarlyInitCoreCnt", 1},
    {"EnableACPIFallback", 0x0},
    {"EnableDisplayImageFv", 0x0},
    {"EnableDisplayThread", 0},
    {"EnableMultiThreading", 0},
    {"EnableOEMSetupAppInRetail", 0x0},
    {"EnablePXE", 0x0},
    {"EnableShell", 0x1},
    {"EnableVariablePolicyEngine", 7},
    {"MaxCoreCnt", 8},
    {"MaxLogFileSize", 0x800000},
    {"NumActiveCores", 8},
    {"NumCpus", 8},
    {"PSHoldOffset", 0xC000},
    {"PSHoldSHFT", 0x0},
    {"PwrBtnShutdownFlag", 0x0},
    {"SecurityFlag", 0x1C77},
    {"SerialPortBufferSize", 0x8000},
    {"SharedIMEMBaseAddr", 0x146BF000},
    {"ShmBridgememSize", 0xA00000},
    {"TzDiagOffset", 0x720},
    {"TzDiagSize", 0x2000},
    /* Terminator */
    {"Terminator", 0xFFFFFFFF}};

#endif
