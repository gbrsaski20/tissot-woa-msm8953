#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t UINT8; typedef uint16_t UINT16; typedef uint32_t UINT32; typedef uint64_t UINT64; typedef uintptr_t UINTN;
typedef uint8_t BOOLEAN; typedef uint64_t EFI_STATUS;
#define TRUE 1
#define FALSE 0
#define EFI_SUCCESS 0ULL
#define EFI_TIMEOUT 18ULL
#define EFI_DEVICE_ERROR 7ULL
#define EFI_OUT_OF_RESOURCES 9ULL
#define EFI_ERROR(s) ((int64_t)(s) < 0 || (s) != 0)
UINT32 Rd32(UINT64 a); UINT16 Rd16(UINT64 a); UINT8 Rd8(UINT64 a);
void Wr32(UINT64 a, UINT32 v); void Wr16(UINT64 a, UINT16 v); void Wr8(UINT64 a, UINT8 v);
void Stall(UINTN us);
#define CacheFlushInv(p,l) ((void)0)
void *PlatAllocDma(UINTN pages);
