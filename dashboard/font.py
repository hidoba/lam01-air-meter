"""Generate compact 2-bit coverage glyphs for the embedded renderer."""
from PIL import ImageFont
from pathlib import Path
from math import sin, tau
import re
import struct
out=Path('dashboard/build')
bitmap=bytearray()
glyphs=[]
with (out/'font.h').open('w') as f:
    print('/* Lato font, see FONT-LICENSE.txt. Auto-generated. */',file=f)
    regular=' ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-+:.%/µ³₂()'
    for size,weight,chars in [(16,'Bold',regular),(24,'Bold',regular),(27,'Heavy',regular)]:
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
    # Keep only a monochrome emergency font inside the compressed application.
    # The normal artwork resource still carries all three antialiased sizes.
    fallback=[]
    mono=bytearray()
    emergency=ImageFont.truetype('/usr/share/fonts/truetype/lato/Lato-Bold.ttf',12)
    # Preserve the font indices shared with the artwork. Omit only unused
    # fallback bitmaps. Labels are literals, plus formatted numbers and units.
    ui=Path(__file__).with_name('ui.c').read_text()
    literals=re.findall(r'"([^"\n]*)"', '\n'.join(
        line for line in ui.splitlines() if not line.startswith('static const char alphabet[')))
    used=set(''.join(literals)+' 0123456789-:.µ³₂s')
    for c in regular:
        if c not in used:
            fallback.append(fallback[0])
            continue
        mask,(x,y)=emergency.getmask2(c,mode='L',anchor='ls')
        w,h=mask.size
        fallback.append((len(mono),x,y,w,h,round(emergency.getlength(c))))
        for start in range(0,w*h,8):
            mono.append(sum((mask[p]>=128)<<(p-start)
                            for p in range(start,min(w*h,start+8))))
    print('static const unsigned char fallback_bits[]={',file=f)
    for i in range(0,len(mono),30):print(','.join(map(str,mono[i:i+30]))+',',file=f)
    print('};\nstatic const struct glyph fallback_glyphs[]={',file=f)
    for r in fallback:print('{'+','.join(map(str,r))+'},',file=f)
    print('};',file=f)
assert len(regular)==74 and len(bitmap)<65536
raw_glyphs=b''.join(struct.pack('<HbbBBBx',*g) for g in glyphs)
(out/'font.dat').write_bytes(raw_glyphs+bitmap+bytes(len(bitmap)%2))
print('Glyphs:',len(glyphs),'bytes:',len(bitmap))
