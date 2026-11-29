/* Host-side model of the MSM8953 SDCC1 + eMMC, faithful to the failure modes found on the device. */
#include "hostshim.h"
#include <stdlib.h>
#include <sys/mman.h>
#include "TissotEmmcDxe.c"

/* ---- knobs ---- */
static int K_card_sleep = 1;        /* LK leaves eMMC asleep */
static int K_hc_mode    = 0;        /* LK leaves HC_MODE=0 */
static int K_adma_broken = 0;
static int K_no_8bit = 0, K_no_hs = 0, K_no_4bit = 0, K_dead = 0, K_start_tran = 0;
static int K_pwrirq_gate = 1;       /* commands stall until power irq acked */
static UINT64 gVirtUs;

/* ---- fake memory regions ---- */
static UINT32 hc[0x400/4*4];   /* hc_mem  byte-addressable below */
static UINT8  hcb[0x1000];
static UINT32 core_hc_mode, pwr_stat, pwr_mask, pwr_ctl, vendor_caps0;
static UINT32 gcc_cfg = (2<<8) | 5;  /* src GPLL4, hid=5 -> /3 => 384MHz */
static UINT32 gcc_apps = 0x4FF1, gcc_ahb = 0x2;

/* ---- fake eMMC ---- */
#define DISK_SECTORS (122142720ULL)  /* 58.2 GiB */
enum { ST_SLEEP, ST_IDLE, ST_READY, ST_IDENT, ST_STBY, ST_TRAN };
static int cst; static UINT8 ext[512]; static UINT32 rca;
static int card_width; static int card_hs; static int sw_err;
static UINT8 *diskpat(UINT64 lba, UINT8 *b){ memset(b,0,512); for(int i=0;i<512;i+=8){ UINT64 v=lba*0x9E3779B97F4A7C15ULL+i; memcpy(b+i,&v,8);} 
  if(lba==0){ b[510]=0x55; b[511]=0xAA; } if(lba==1) memcpy(b,"EFI PART",8); return b; }

static UINT32 R(int o){ UINT32 v; memcpy(&v,hcb+o,4); return v; }
static void W(int o,UINT32 v){ memcpy(hcb+o,&v,4); }
static UINT16 R16(int o){ UINT16 v; memcpy(&v,hcb+o,2); return v; }
static void W16(int o,UINT16 v){ memcpy(hcb+o,&v,2); }

static void sd_reset_all(void){ memset(hcb+0x04,0,0x3C); W(0x24,0x01F80000); hcb[0x29]=0; W16(0x2C,0); hcb[0x28]=0; }
static void hc_init_regs(void){ sd_reset_all(); W(0x40,0x342DC8B2); W(0x44,0); W16(0xFE,0x0002); }

static int clk_running(void){ return (R16(0x2C)&5)==5; }
static int pwr_pending(void){ return (pwr_stat & 0xF) != 0 || (pwr_ctl==0 && 0); }
static int pwr_acked = 1;

static void fillresp(UINT32 r0){ W(0x10,r0); }
static void int_set(UINT16 b){ W16(0x30, R16(0x30)|b); }
static void err_set(UINT16 b){ W16(0x32, R16(0x32)|b); W16(0x30, R16(0x30)|0x8000); }

static void do_data_read(UINT32 lba, int nblk, int multi, UINT16 tm){
  int usedma = tm & 1; UINT8 blk[512];
  int good = (card_width==0 && !(R(0x28)&0x22)) || (card_width==4 && (R(0x28)&0x02)) || (card_width==8 && (R(0x28)&0x20));
  if(usedma && K_adma_broken){ err_set(0x200); return; }
  if(usedma){
    UINT32 da=R(0x58); UINT64 cnt=0; int total=nblk*512, done=0;
    for(int k=0;k<64 && done<total;k++){
      UINT16 attr,len; UINT32 ad; UINT8 *d=(UINT8*)(UINTN)(da+8*k); memcpy(&attr,d,2); memcpy(&len,d+2,2); memcpy(&ad,d+4,4);
      if(!(attr&1)){ err_set(0x200); return; }
      int l=len?len:65536;
      for(int o=0;o<l;o+=512){ UINT8 *dst=(UINT8*)(UINTN)(ad+o); diskpat(lba+(done+o)/512,blk); if(!good) memset(blk,0,512); memcpy(dst,blk,512);} 
      done+=l; cnt+=l; if(attr&2) break;
    }
    if(done!=total){ err_set(0x200); return; }
    int_set(2);
  } else {
    /* PIO: serve block by block through buffer port: preload FIFO */
    extern UINT8 g_fifo[]; extern int g_fifo_len, g_fifo_pos, g_fifo_blk, g_fifo_total; 
    g_fifo_total=nblk; g_fifo_blk=0; g_fifo_pos=0; g_fifo_len=0; 
    int_set(0x20);
    extern UINT32 g_pio_lba; g_pio_lba=lba;
    int dum; (void)dum; (void)multi;
    return;
  }
}
UINT8 g_fifo[512]; int g_fifo_len, g_fifo_pos, g_fifo_blk, g_fifo_total; UINT32 g_pio_lba; static int g_good_pio;

static void do_cmd(UINT16 cmdreg){
  int idx=cmdreg>>8; UINT32 arg=R(0x08); UINT16 tm=R16(0x0C); int hasdata=(cmdreg>>5)&1;
  if(K_dead) return;
  if(!K_hc_mode && !(core_hc_mode&1)) return;                   /* engine dead: nothing happens */
  if(!clk_running()) return;
  if(K_pwrirq_gate && !pwr_acked) return;                       /* held until power irq acked */
  /* card state */
  if(cst==ST_SLEEP){ if(idx==0){ cst=ST_IDLE; int_set(1); return; } return; }   /* sleep: only CMD0 listens (CMD5 awake not used) */
  switch(idx){
    case 0: cst=ST_IDLE; card_width=0; card_hs=0; int_set(1); return;
    case 1: if(cst!=ST_IDLE && cst!=ST_READY){ err_set(1); return; } cst=ST_READY; fillresp(0xC0FF8080); int_set(1); return;
    case 2: cst=ST_IDENT; W(0x10,0x11111111);W(0x14,0x22222222);W(0x18,0x33333333);W(0x1C,0x00444444); int_set(1); return;
    case 3: rca=arg>>16; cst=ST_STBY; fillresp(0x00000500); int_set(1); return;
    case 7: if((arg>>16)==rca){ cst=ST_TRAN; fillresp(0x00000700);} int_set(1); return;
    case 13: fillresp(((cst==ST_TRAN?4:3)<<9) | 0x100 | (sw_err?0x80:0)); sw_err=0; int_set(1); return;
    case 6: { int ix=(arg>>16)&0xFF, v=(arg>>8)&0xFF; 
      if(ix==183){ if((v==2&&K_no_8bit)||(v==1&&K_no_4bit)){ sw_err=1; fillresp((4<<9)|0x100); int_set(1); int_set(2); return;} card_width= v==2?8: v==1?4:0; }
      if(ix==185){ if(K_no_hs){ sw_err=1; fillresp((4<<9)|0x100); int_set(1); int_set(2); return;} card_hs=v; }
      if(ix==179) ext[179]=v;
      fillresp((4<<9)|0x100); int_set(1); int_set(2); return; }
    case 8: { if(!hasdata){ err_set(1); return; } memset(ext,ext[179],0); 
      ext[192]=8; ext[196]=0x57; UINT32 sc=(UINT32)DISK_SECTORS; memcpy(ext+212,&sc,4);
      int good=(card_width==0 && !(R(0x28)&0x22)) || (card_width==4 && (R(0x28)&0x02)) || (card_width==8 && (R(0x28)&0x20));
      if(!good) memset(ext+212,0,4);
      fillresp((4<<9)|0x100); int_set(1);
      if(tm&1){ if(K_adma_broken){ err_set(0x200); return;} UINT32 da=R(0x58); UINT32 ad; memcpy(&ad,(void*)(UINTN)(da+4),4); memcpy((void*)(UINTN)ad,ext,512); int_set(2);} 
      else { memcpy(g_fifo,ext,512); g_fifo_total=1; g_fifo_blk=0; g_fifo_pos=0; g_fifo_len=512; g_good_pio=1; int_set(0x20); }
      return; }
    case 17: case 18: { int n=R16(0x06); fillresp((4<<9)|0x100); int_set(1); 
      int good=(card_width==0 && !(R(0x28)&0x22)) || (card_width==4 && (R(0x28)&0x02)) || (card_width==8 && (R(0x28)&0x20));
      if(tm&1) do_data_read(arg,n,idx==18,tm);
      else { UINT8 b[512]; diskpat(arg,b); if(!good) memset(b,0,512); memcpy(g_fifo,b,512); g_fifo_total=n; g_fifo_blk=0; g_fifo_pos=0; g_fifo_len=512; g_pio_lba=arg; g_good_pio=good; int_set(0x20);} 
      return; }
    default: err_set(1); return;
  }
}

UINT32 Rd32(UINT64 a){
  if(a==CORE_MCI_VERSION) return 0x60000000|0x34;
  if(a==CORE_HC_MODE) return core_hc_mode;
  if(a==CORE_PWRCTL_STAT) return pwr_stat; if(a==CORE_PWRCTL_MASK) return pwr_mask; if(a==CORE_PWRCTL_CTL) return pwr_ctl;
  if(a==HC_VENDOR_SPEC) return 0xA1C; if(a==HC_VENDOR_CAPS0) return vendor_caps0;
  if(a==GCC_SDCC1_CFG_RCGR) return gcc_cfg; if(a==GCC_SDCC1_APPS_CBCR) return gcc_apps; if(a==GCC_SDCC1_AHB_CBCR) return gcc_ahb;
  if(a==GCC_SDCC1_M||a==GCC_SDCC1_N) return 0;
  if(a>=HC_BASE && a<HC_BASE+0x400){ int o=a-HC_BASE;
    if(!(core_hc_mode&1) && o==0x24) return R(0x24);
    if(o==R_BUF){ UINT32 v; memcpy(&v,g_fifo+g_fifo_pos,4); g_fifo_pos+=4; 
      if(g_fifo_pos>=512){ g_fifo_blk++; g_fifo_pos=0; if(g_fifo_blk<g_fifo_total){ UINT8 b[512]; diskpat(g_pio_lba+g_fifo_blk,b); if(!g_good_pio) memset(b,0,512); memcpy(g_fifo,b,512); int_set(0x20);} else int_set(2);} return v; }
    return R(o); }
  printf("SIM: unmapped read %llx\n",(unsigned long long)a); abort(); }
UINT16 Rd16(UINT64 a){ if(a>=HC_BASE&&a<HC_BASE+0x400){ return R16(a-HC_BASE);} printf("SIM: bad rd16 %llx\n",(unsigned long long)a); abort(); }
UINT8 Rd8(UINT64 a){ if(a>=HC_BASE&&a<HC_BASE+0x400){ return hcb[a-HC_BASE]; } printf("SIM: bad rd8\n"); abort(); }
void Wr32(UINT64 a,UINT32 v){
  if(a==CORE_HC_MODE){ core_hc_mode=v; return; }
  if(a==CORE_PWRCTL_CLR){ pwr_stat&=~v; return; }
  if(a==CORE_PWRCTL_MASK){ pwr_mask=v; return; }
  if(a==CORE_PWRCTL_CTL){ if(v&5) pwr_acked=1; pwr_ctl=v; return; }
  if(a==HC_VENDOR_SPEC) return; if(a==HC_VENDOR_CAPS0){ vendor_caps0=v; return; }
  if(a==GCC_SDCC1_AHB_CBCR){ gcc_ahb=v&~0x80000000u; return; } if(a==GCC_SDCC1_APPS_CBCR){ gcc_apps=v&~0x80000000u; return; }
  if(a>=HC_BASE && a<HC_BASE+0x400){ int o=a-HC_BASE;
    if(o==0x30){ UINT32 cur; memcpy(&cur,hcb+0x30,4); cur&=~v; if(!(cur&0xFFFF0000u)) cur&=~0x8000u; memcpy(hcb+0x30,&cur,4); return; }
    W(o,v); return; }
  printf("SIM: unmapped write %llx\n",(unsigned long long)a); abort(); }
void Wr16(UINT64 a,UINT16 v){
  if(a>=HC_BASE&&a<HC_BASE+0x400){ int o=a-HC_BASE;
    if(o==0x30){ UINT16 c=R16(0x30); c&=~v; W16(0x30,c); return; }
    if(o==0x32){ UINT16 c=R16(0x32); c&=~v; W16(0x32,c); if(!c) W16(0x30,R16(0x30)&~0x8000); return; }
    if(o==0x2C){ UINT16 nv=v&~2; if(v&1) nv|=2; W16(0x2C,nv); return; }
    if(o==0x0E){ W16(o,v); do_cmd(v); return; }
    W16(o,v); return; }
  printf("SIM: bad wr16 %llx\n",(unsigned long long)a); abort(); }
void Wr8(UINT64 a,UINT8 v){
  if(a>=HC_BASE&&a<HC_BASE+0x400){ int o=a-HC_BASE;
    if(o==0x2F){ if(v&1){ if(!(core_hc_mode&1)) {/*ignored*/} else { sd_reset_all(); } } if(v&6){ W(0x24,0x01F80000); } hcb[o]=0; return; }
    if(o==0x29){ if((hcb[o]^v)&1){ pwr_stat |= (v&1)?2:1; pwr_acked=0; } hcb[o]=v; return; }
    hcb[o]=v; return; }
  printf("SIM: bad wr8\n"); abort(); }
void Stall(UINTN us){ gVirtUs+=us; if(gVirtUs>600000000ULL){ printf("SIM: virtual time runaway\n"); abort(); } }
void *PlatAllocDma(UINTN pages){ void *p=mmap(NULL,pages*4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_32BIT,-1,0); return p==MAP_FAILED?NULL:p; }

static void reset_world(void){
  memset(hcb,0,sizeof hcb); hc_init_regs(); core_hc_mode=K_hc_mode; pwr_stat=pwr_mask=pwr_ctl=0; pwr_acked=1; vendor_caps0=0;
  cst=K_card_sleep?ST_SLEEP:(K_start_tran?ST_TRAN:ST_IDLE); sw_err=0; rca=0; card_width=0; card_hs=0; memset(ext,0,512); gVirtUs=0;
  W(0x24,0x01F80000); hcb[0x28]=0x30; hcb[0x29]=0x0B; W16(0x2C,0x1807); W16(0x3E,3);   /* what LK left behind (from real log) */
  memset(&E,0,sizeof E); gLogN=0; g_good_pio=0;
}
static int verify_reads(void){
  UINT8 buf[512*300]; UINT8 ref[512]; int bad=0;
  UINT64 tests[]={0,1,2,100,122142000ULL};
  for(int t=0;t<5;t++){ UINT32 n=(t==3)?257:3; if(EmmcRead(tests[t],n,buf)){ printf("   read(%llu,%u) FAILED\n",(unsigned long long)tests[t],n); return 1; }
    for(UINT32 i=0;i<n;i++){ diskpat(tests[t]+i,ref); if(memcmp(ref,buf+i*512,512)){ bad++; break; } } }
  return bad;
}
static void run(const char *name){
  reset_world(); EFI_STATUS s=EmmcBringUp(); int bad=-1;
  if(!s){ bad=verify_reads(); if(!bad){ SelfTestAdmaVsPio(); GptSummary(); } }
  printf("=== %-44s -> %s %-14s pio=%d %5dkHz data=%-8s boot-delay=%.2fs\n",name, s?"FAIL":"OK  ",E.Profile?E.Profile:"-",E.Pio,E.CurHz/1000, bad==0?"verified":(bad<0?"n/a":"CORRUPT"), gVirtUs/1e6);
  if(getenv("V")) for(UINTN i=0;i<gLogN;i++) printf("      | %s\n",gLog[i]);
}
int main(void){
  gBounce=PlatAllocDma(BOUNCE_BYTES/4096+1); gAdma=PlatAllocDma(1);
  K_hc_mode=0;K_card_sleep=1;K_pwrirq_gate=1;
  run("A  real LK state: HC_MODE off + card asleep");
  K_card_sleep=0; K_start_tran=1; K_hc_mode=1; run("B  HC_MODE on, card in transfer state"); K_start_tran=0; K_hc_mode=0; K_card_sleep=1;
  K_pwrirq_gate=0; run("C  no power-irq gating on this silicon"); K_pwrirq_gate=1;
  K_adma_broken=1; run("D  ADMA2 broken -> PIO fallback"); K_adma_broken=0;
  K_no_hs=1; run("E  HS timing refused -> 8bit 25MHz"); K_no_hs=0;
  K_no_8bit=1; run("F  8-bit unusable -> 4bit"); 
  K_no_4bit=1; run("G  8/4-bit unusable -> 1bit"); K_no_8bit=K_no_4bit=0;
  K_adma_broken=1; K_no_8bit=1; run("H  ADMA broken AND 8-bit unusable"); K_adma_broken=0; K_no_8bit=0;
  K_dead=1; run("I  controller never answers (must not hang)"); K_dead=0;
  return 0; }
