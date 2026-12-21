"""Place the dashboard resource in the verified factory MINFS layout."""
import struct

BASE = 0x24400
ART_START = 0x500000
ART_LIMIT = 0x690000
ART_ENTRY = 0x27718
NAME = b'airmeter.dat'
FILE = 'res/boot_ui/airmeter.dat'
# The existing directory and one trailing file record fit in the table tail.
OLD_SOUND = 0x27718
NEW_SOUND = 0x27738
TABLE_END = 0x27758


def install_artwork(image, asset):
    if not (asset and len(asset) <= ART_LIMIT - ART_START and asset[:8] in (b'LAM01V1\0',b'LAM01V2\0')):
        raise ValueError('Invalid dashboard artwork')
    if any(image[ART_START:ART_LIMIT]) or any(image[NEW_SOUND:TABLE_END]):
        raise ValueError('Unexpected data in dashboard resource space')
    if struct.unpack_from('<4I', image, BASE+0x10) != (99, 0x3138, 0x4cc094, 0x7bbc00):
        raise ValueError('Unexpected MINFS table')
    if struct.unpack_from('<2I', image, 0x276c4) != (0x32fc, 0x1c):
        raise ValueError('Unexpected boot artwork directory')
    if struct.unpack_from('<2I', image, 0x276e0) != (OLD_SOUND-BASE, 0x20):
        raise ValueError('Unexpected sounds directory')
    image[NEW_SOUND:TABLE_END] = image[OLD_SOUND:NEW_SOUND]
    struct.pack_into('<3I',image,BASE+0x10,100,0x3158,0x4cc094+0x20+len(asset))
    struct.pack_into('<I',image,0x276c8,0x3c)
    struct.pack_into('<I',image,0x276e0,NEW_SOUND-BASE)
    struct.pack_into('<III4H12s', image, ART_ENTRY, ART_START-BASE, len(asset), len(asset),
                     0x20, 0, len(NAME), 0, NAME)
    image[ART_START:ART_START+len(asset)] = asset
