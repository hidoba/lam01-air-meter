"""Reproducible, offline unpack of this LAM01's two MINFS volumes and FEX."""
if not __debug__:
    raise RuntimeError("Firmware verification requires assertions. Disable Python -O and PYTHONOPTIMIZE.")
import hashlib, json, lzma, os, re, struct
from pathlib import Path
from struct import unpack_from as u
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'re'/'local'
def verified(name,digest):
    p=ROOT/'lam01-backup'
    a=(p/(name+'-a.bin')).read_bytes()
    if a!=(p/(name+'-b.bin')).read_bytes() or hashlib.sha256(a).hexdigest()!=digest:
        raise ValueError('Image differs from the verified pair')
    return a
def fex(b):
    def namepos(i):
        n,count,offset=u('<32sII',b,i)
        return n.split(b'\0')[0].decode('gbk','replace'),count,offset
    for i in range(u('<I',b)[0]):
        name,num,off=namepos(16+i*40)
        yield '['+name+']'
        for j in range(num):
            k,x,t=namepos(off*4+j*40)
            ln=t&65535
            v=b[x*4:(x+ln)*4]
            values=u('<%di'%ln,v)
            val=' '.join(map(str,values))
            if t>>16==2:val=v.split(b'\0')[0].decode('gbk','replace')
            if t>>16==4 and len(values)==6:
                val='P'+chr(values[0]+64)+str(values[1])+'  '+' '.join(map(str,values[2:]))
            yield f'{k}={val}'
def decompress(b,length):
    if b[:5]!=bytes.fromhex('5d00800000') or length>0x800000:raise ValueError((b[:8],length))
    data=lzma.LZMADecompressor(format=lzma.FORMAT_RAW,filters=[dict(id=lzma.FILTER_LZMA1,dict_size=32768,lc=3,lp=0,pb=2)]).decompress(b[5:],max_length=length)
    if len(data)!=length:raise ValueError('truncated LZMA')
    return data
def parse(blob,base,folder,index):
    off,size,count,table,used,span=u('<6I',blob,base+8)
    assert blob[base:base+6]==b'MINFS\x00' and base+span<=len(blob)
    nodes=set()
    def descend(i,n,where):
        limit=i+n
        while i<limit:
            o,sz,raw,ln,flags,nlen,meta=u('<III4H',blob,base+i)
            assert i not in nodes and 20+nlen+meta<=ln and i+ln<=limit and o+sz<=span
            nodes.add(i)
            name=blob[base+i+20:base+i+20+nlen].decode('ascii')
            assert re.fullmatch('[a-zA-Z0-9_ .-]+',name) and name not in ('.','..')
            path=where/name
            entry=dict(path=str(path.relative_to(OUT)),entry=base+i,offset=base+o,stored=sz,size=raw,flags=flags)
            index.append(entry)
            if flags&1:
                path.mkdir(exist_ok=True,parents=True)
                descend(o,sz,path)
            else:
                data=blob[base+o:base+o+sz]
                if meta:
                    assert meta%32==0
                    entry['sections']=[]
                    for k in range(meta//32):
                        h=base+i+ln-meta+k*32
                        p,s,us,ms,va,kind,perm,attr=u('<8I',blob,h)
                        assert p+s<=sz
                        part=data[p:p+s]
                        if attr&2 and s:part=decompress(part,us)
                        assert len(part)==us
                        info=dict(header=h,offset=base+o+p,stored=s,size=us,memory=ms,address=va,kind=kind,perm=perm,attr=attr)
                        if part:
                            info['file']=f'{path.name}.{k}'
                            path.with_name(info['file']).write_bytes(part)
                        entry['sections'].append(info)
                else:
                    if flags&4:data=decompress(data,raw)
                    assert len(data)==raw
                    path.write_bytes(data)
                    if data.startswith(b'MINFS'):parse(blob,base+o,path.parent/'ramdisk',index)
            i+=ln
    folder.mkdir(exist_ok=True,parents=True)
    descend(off,size,folder)
    assert len(nodes)==count and sum(u('<H',blob,base+i+12)[0]for i in nodes)==table
    print(folder.name,count,'entries',hex(used),'used')
if __name__=='__main__':
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    b=verified('gd25q64c','51b261688f317d71ceeb80621cfab8dc68c5476a7cda6cd817098c79b3ec3631')
    s=verified('stm32f071','5a456f5d59338604e7fa0430900054d1219e81e4b69a503b6ec5b4afcf959380')
    (OUT/'board.fex').write_text('\n'.join(fex(b[0x607c:]))+'\n')
    idx=[]
    parse(b,0x24400,OUT/'root',idx)
    (OUT/'layout.json').write_text(json.dumps(idx,indent=2))
