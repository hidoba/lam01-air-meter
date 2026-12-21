"""Pack the firmware fonts and startup/shutdown artwork as RGB565."""
import argparse
from pathlib import Path
import struct
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'dashboard/build'
W, H = 800, 480


def generic(power_off):
    source = Image.open(ROOT / 'dashboard/assets/glitch-sky.png').convert('RGB')
    zoom = max((W + source.width - 1) // source.width, (H + source.height - 1) // source.height)
    scaled = source.resize((source.width * zoom, source.height * zoom), Image.Resampling.NEAREST)
    x, y = (scaled.width - W) // 2, (scaled.height - H) // 2
    image = scaled.crop((x, y, x + W, y + H))
    if power_off:
        image = Image.blend(image, Image.new('RGB', image.size, '#030c18'), .35)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/usr/share/fonts/truetype/lato/Lato-Heavy.ttf', 48)
    c = '#bbe3ff' if power_off else '#86f5cf'
    if power_off:
        draw.ellipse((243,400,283,441), fill=c)
        draw.ellipse((255,395,287,428), fill=image.getpixel((255,395)))
        draw.polygon([(277,405),(279,410),(285,412),(279,414),(277,419),(275,414),(270,412),(275,410)],fill=c)
    else:
        draw.line([(244,412),(271,412),(278,409),(279,405),(276,401),(271,401)],fill=c,width=3)
        draw.line([(240,421),(280,421),(285,417),(286,413),(282,409)],fill=c,width=3)
        draw.line([(252,430),(269,430),(274,433),(275,437),(272,441),(268,440)],fill=c,width=3)
    draw.text((303, 436), 'air meter', fill='white', font=font, anchor='ls')
    draw.text((303+round(font.getlength('air meter'))+10, 436),'v1', fill=c, font=font, anchor='ls')
    return image


def encode(image):
    packed = bytearray(image.width * image.height * 2)
    source = image.convert('RGB').tobytes()
    for i, (r, g, b) in enumerate(zip(source[0::3],source[1::3],source[2::3])):
        struct.pack_into('<H', packed, 2 * i, ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3))
    return packed


def mural():
    # One sample per 3×3 LCD tile. The same source pixels appear in the splash.
    source = Image.open(ROOT / 'dashboard/assets/glitch-sky.png').convert('RGB')
    return source.crop((91, 19, 191, 161))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--personal', action='store_true', help='use local private startup and shutdown artwork')
    args = parser.parse_args()
    fonts = (BUILD / 'font.dat').read_bytes()
    batch = []
    for mode in ('startup', 'shutdown'):
        image = (Image.open(ROOT / '.private' / (mode+'.png')) if args.personal
                 else generic(mode=='shutdown'))
        if image.size != (W, H):
            raise ValueError(f'Expected an {W} by {H} image')
        batch.append(encode(image))
        if not args.personal:
            image.save(BUILD / f'public-{mode}.png')
    dest = BUILD / ('artwork-personal.dat' if args.personal else 'artwork-public.dat')
    tiles = encode(mural())
    dest.write_bytes(b'LAM01V2\0'+struct.pack('<3I', len(fonts), W*H*2, len(tiles))
                     +fonts+b''.join(batch)+tiles)
    print(dest.relative_to(ROOT), dest.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
