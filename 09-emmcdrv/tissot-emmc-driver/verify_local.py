#!/usr/bin/env python3
"""Independent verification of a keyfix49 image (re-parses from scratch)."""
import sys, struct, zlib, lzma, uuid, hashlib
sys.path.insert(0,'/work'); from fvlib import *
path=sys.argv[1]; pe_path=sys.argv[2]
ok=True
def chk(c,msg):
    global ok; print(('PASS ' if c else 'FAIL ')+msg); ok&=bool(c)
raw=open(path,'rb').read()
chk(raw[:8]==b'ANDROID!','android header magic')
page=struct.unpack_from('<I',raw,36)[0]; ks=struct.unpack_from('<I',raw,8)[0]; rs=struct.unpack_from('<I',raw,16)[0]
chk(len(raw)%page==0,'image size page aligned')
z=zlib.decompressobj(31); payload=z.decompress(raw[page:page+ks])+z.flush()
chk(len(payload)==0x2000090,'payload length 0x2000090'); chk(len(z.unused_data)==269968,'trailer length unchanged (DTB etc.)')
chk(struct.unpack_from('<I',raw,8)[0]<=len(raw),'kernel size field sane')
# ramdisk preserved identical to keyfix48 base
base=open('C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix48-diag.img','rb').read()
bks=struct.unpack_from('<I',base,8)[0]; bro=page+((bks+page-1)//page)*page; nro=page+((ks+page-1)//page)*page
chk(base[bro:bro+rs]==raw[nro:nro+rs],'ramdisk identical to base')
chk(raw[:8]==base[:8] and raw[12:36]==base[12:36] and raw[36:page]==base[36:page],'android header (except kernel size) identical')
fd=bytearray(payload[0x90:0x90+0x2000000]); cb,cl=find_fv(fd)
def fv_checks(d,b,l,name):
    hl=struct.unpack_from('<H',d,b+0x30)[0]; t=sum(struct.unpack_from('<H',d,b+i)[0] for i in range(0,hl,2))
    chk((t&0xFFFF)==0,f'{name}: FV header checksum'); 
    ents=list(iter_ffs(d,b,l)); last=ents[-1]; end=(last[0]+last[3]+7)&~7
    for p,g,t,s in ents:
        hc=(sum(d[p:p+24])-d[p+23]-d[p+17])&255
        if hc!=0: chk(False,f'{name}: FFS {g} header checksum'); 
    chk(True,f'{name}: all {len(ents)} FFS header checksums ok')
    return ents,end
ents,end=fv_checks(fd,cb,cl,'compact')
chk(all(b==0xFF for b in fd[end:cb+cl]),f'compact: free space after last file (0x{end-cb:x}..) is all 0xFF')
for o,g,t,s in ents:
    if g==FV_IMAGE_GUID:
        body=o+24; sec=struct.unpack_from('<I',fd,body)[0]&0xFFFFFF; lz=body+24; us=struct.unpack_from('<Q',fd,lz+5)[0]
        fv=bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(bytes(fd[lz:lz+sec-0x18]),max_length=us))
        chk(len(fv)==us,'LZMA decodes to declared size')
mb,ml=find_fv(fv); chk(ml==len(fv),f'FvMain FvLength == buffer (0x{ml:x})')
ments,mend=fv_checks(fv,mb,ml,'FvMain')
chk(mend==ml,'FvMain: last file ends exactly at FvLength')
guids={g:(o,t,s) for o,g,t,s in ments}
for g,n in {'9f2c1b6d-4a85-4e31-9d77-0c1f2a3b4e55':'TissotSdccDxe','71fd84cd-353b-464d-b7a4-6ea7b96995cb':'NonDiscoverablePciDeviceDxe','8e325979-3fe1-4927-aae2-8f5c4bd2af0d':'SdMmcPciHcDxe','2145f72f-e6f1-4440-a828-59dc9aab5f89':'EmmcDxe','4b0364cf-1c5b-47aa-9073-d7b5039ce49b':'static diag cfg'}.items():
    chk(g not in guids,f'old {n} removed')
for g,n in {'6b38f7b4-ad98-40e9-9093-aca2b5a253c4':'DiskIoDxe','1fa1f39e-feff-4aae-bd7b-38a070a3b609':'PartitionDxe','961578fe-b6b7-44c3-af35-6bc705cd2b1f':'Fat','8f6b2d41-0c7e-4a35-9d18-5f2a6b1c0e77':'TissotKeyDxe','6d77b2bb-69eb-42ab-becf-4f40c89568c3':'SimpleInitMain','4c6e0267-c77d-410d-8100-1495911a989d':'MetronomeDxe','dcfd1e6d-788d-4ffc-8e1b-ca2f75651a92':'SimpleFbDxe'}.items():
    chk(g in guids,f'{n} still present')
# unchanged-bytes check against base for everything before the cut
braw,bpay,bfd,bfv=load('C:/Users/Administrator/Downloads/boot-tissot-debug-keyfix48-diag.img')
cut=0x1b72e08
chk(bytes(fv[0x48:cut])==bytes(bfv[0x48:cut]),'FvMain bytes before the cut identical to base (all other drivers untouched)')
# new driver
d=guids['b7a41e2c-5d93-4c18-9f06-3a8e2d7c1b50']; o,t,s=d
chk(t==0x07,'TissotEmmcDxe FFS type = DXE_DRIVER')
secs=list(sections(fv,o,s)); chk([x[0] for x in secs]==[0x13,0x10,0x15],'sections = DEPEX, PE32, UI')
dep=bytes(fv[secs[0][1]:secs[0][1]+secs[0][2]]); chk(dep==b'\x02'+uuid.UUID('26baccb2-6f42-11d4-bce7-0080c73c8881').bytes_le+b'\x08','depex = Metronome Arch Protocol')
pe=bytes(fv[secs[1][1]:secs[1][1]+secs[1][2]]); src=bytearray(open(pe_path,'rb').read()); po=struct.unpack_from('<I',src,0x3c)[0]; struct.pack_into('<H',src,po+24+70,0)
chk(pe==bytes(src),'embedded PE == built PE (DllCharacteristics=0)')
# PE sanity as a DXE loader would see it
po=struct.unpack_from('<I',pe,0x3c)[0]; mach=struct.unpack_from('<H',pe,po+4)[0]; ns=struct.unpack_from('<H',pe,po+6)[0]
o2=po+24; sa,fa=struct.unpack_from('<II',pe,o2+32); soi=struct.unpack_from('<I',pe,o2+56)[0]; sub=struct.unpack_from('<H',pe,o2+68)[0]; ep=struct.unpack_from('<I',pe,o2+16)[0]
chk(mach==0xAA64 and sub==11,'PE machine AA64, subsystem EFI_BOOT_SERVICE_DRIVER'); chk(sa>=fa and sa==4096,f'section/file alignment {sa:#x}/{fa:#x}')
chk(ep<soi,'entry point inside image'); chk(struct.unpack_from('<I',pe,o2+112+5*8+4)[0]>0,'has base relocations')
nm=''.join(chr(c) for c in fv[secs[2][1]:secs[2][1]+secs[2][2]:2] if c); print('     UI name:',nm)
nsh=[g for g in ('a1b2c3d4-1111-2222-3333-444455556666',) if g in guids]; chk(bool(nsh),'startup.nsh present in FvMain')
print('\nRESULT:','ALL CHECKS PASSED' if ok else 'FAILURES'); sys.exit(0 if ok else 1)
