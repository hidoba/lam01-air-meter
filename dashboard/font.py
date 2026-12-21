"""Generate compact 2-bit coverage glyphs for the embedded renderer."""
from PIL import ImageFont
from pathlib import Path
from math import sin, tau
import struct
out=Path('dashboard/build')
bitmap=bytearray()
glyphs=[]
with (out/'font.h').open('w') as f:
    print('/* Lato font, see FONT-LICENSE.txt. Auto-generated. */',file=f)
    regular=' ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-+:.%/µ³₂()'
    numeric=' 0123456789-.'
    for size,weight,chars in [(16,'Bold',regular),(24,'Bold',regular),(42,'Bold',numeric),
                              (27,'Heavy',regular),(85,'Heavy',numeric)]:
        font=ImageFont.truetype('/usr/share/fonts/truetype/lato/Lato-'+weight+'.ttf',size)
        for j,c in enumerate(chars):
            mask,(x,y)=font.getmask2(c,mode='L',anchor='ls')
            w,h=mask.size
            glyphs.append((len(bitmap),x,y,w,h,round(font.getlength(c))))
            m=[(k*3+127)//255 for k in bytes(mask)]+[0]*3
            bitmap.extend(sum(v<<(i*2)for i,v in enumerate(m[o:o+4]))for o in range(0,len(m)-3,4))
    print('#define FONT_BYTES',len(bitmap),file=f)
    print('#define FONT_GLYPHS',len(glyphs),file=f)
    print('static const signed char sine_lut[]={'+','.join(str(round(127*sin(i*tau/256))) for i in range(256))+'};',file=f)
    fallback=[(off,x,y,w,h,adv) for off,x,y,w,h,adv in glyphs[:74]]
    end=glyphs[74][0]
    print('static const unsigned char fallback_bits[]={',file=f)
    for i in range(0,end,30):print(','.join(map(str,bitmap[i:min(i+30,end)]))+',',file=f)
    print('};\nstatic const struct glyph fallback_glyphs[]={',file=f)
    for r in fallback:print('{'+','.join(map(str,r))+'},',file=f)
    print('};',file=f)
assert len(regular)==74 and len(numeric)==13 and len(bitmap)<65536
raw_glyphs=b''.join(struct.pack('<HbbBBBx',*g) for g in glyphs)
(out/'font.dat').write_bytes(raw_glyphs+bitmap+bytes(len(bitmap)%2))
print('Glyphs:',len(glyphs),'bytes:',len(bitmap))
