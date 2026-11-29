import lzma, struct, uuid, zlib
LZMA_GUID="ee4e5898-3914-4259-9d6e-dc7bd79403cf"; FV_IMAGE_GUID="9e21fd93-9c72-4c15-8c4b-e77f1db2d792"
def find_fv(d,start=0):
    p=d.find(b"_FVH",start); b=p-0x28; return b, struct.unpack_from("<Q",d,b+0x20)[0]
def iter_ffs(d,b,l):
    p=b+struct.unpack_from("<H",d,b+0x30)[0]; e=b+l
    while p+24<=e and p+24<=len(d):
        n=d[p:p+16]; t=d[p+18]; s=struct.unpack_from("<I",d,p+20)[0]&0xFFFFFF
        if s<24 or p+s>e: return
        if not(n==b"\xff"*16 and t==0xFF): yield p,str(uuid.UUID(bytes_le=bytes(n))),t,s
        p=(p+s+7)&~7
def sections(d,off,size):
    p=off+24; e=off+size
    while p+4<=e:
        n=struct.unpack_from("<I",d,p)[0]; s=n&0xFFFFFF; t=n>>24
        if s<4 or p+s>e: return
        yield t,p+4,s-4
        p=(p+s+3)&~3
def load(path):
    raw=open(path,'rb').read(); page=struct.unpack_from("<I",raw,36)[0]; ks=struct.unpack_from("<I",raw,8)[0]
    z=zlib.decompressobj(31); payload=z.decompress(raw[page:page+ks])+z.flush()
    fd=bytearray(payload[0x90:0x90+0x2000000]); cb,cl=find_fv(fd)
    for o,g,t,s in iter_ffs(fd,cb,cl):
        if g==FV_IMAGE_GUID:
            body=o+24; sec=struct.unpack_from("<I",fd,body)[0]&0xFFFFFF; lz=body+24; us=struct.unpack_from("<Q",fd,lz+5)[0]
            fv=bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(bytes(fd[lz:lz+sec-0x18]),max_length=us)); break
    return raw,payload,fd,fv
