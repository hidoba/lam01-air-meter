"""Exercise the sensor capture manifest without personal recordings."""
from pathlib import Path
from tempfile import TemporaryDirectory
from replay import CAPTURES, recordings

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
