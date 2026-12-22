"""Exercise the sensor capture manifest without personal recordings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from replay import CAPTURES, recordings, read_capture
from zipfile import ZipFile

if not __debug__:
    raise RuntimeError("Disable optimized Python before running tests")

with TemporaryDirectory() as temp:
    root = Path(temp)
    for name in CAPTURES:
        assert not recordings(root)
        (root/name).touch()
    (root/'unrelated.sr').touch()
    assert [p.name for p in recordings(root)] == list(CAPTURES)
print("Partial and extra capture selection passed")

with TemporaryDirectory() as temp:
    path=Path(temp)/'hcho-stock-running.sr'
    for channel in ('', 'probe4=D2', 'probe4=D3'):
        with ZipFile(path,'w') as archive:
            archive.writestr('metadata','[device 1]\nunitsize=1\nprobe1=D0\nprobe7=D6\nprobe8=D7\nsamplerate=1 MHz\ncapturefile=logic-1\n'+channel)
            archive.writestr('logic-1-1',b'abc')
        try:
            assert read_capture(path)==(1e6,b'abc')
            assert channel=='probe4=D3'
        except ValueError:
            assert channel!='probe4=D3'
print("Capture channel mappings checked")
