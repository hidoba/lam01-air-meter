"""Both OpenOCD discovery paths, with no probe or physical I/O."""
import os
from pathlib import Path
import tempfile
from unittest.mock import patch, Mock

from watch_radio import watch
import stm32_read

if not __debug__:
    raise RuntimeError("Disable optimized Python before running tests")

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root/'idVendor').write_text('0d28')
    (root/'idProduct').write_text('0204')
    (root/'serial').write_text('test')
    output = 'LAM01_CHECK_OK\n' + 'RADIO 0 0 0 0 0 0\n'*5 + 'RADIO_DONE\n'
    for bundled in (False, True):
        if bundled:
            (root/'bin').mkdir()
            (root/'bin/openocd').touch()
        with (patch.dict(os.environ, LAM01_DAP_SERIAL='test'),
              patch.object(stm32_read,'TOOLS',root),
              patch.object(Path,'glob',return_value=[root/'idVendor']),
              patch('subprocess.run',return_value=Mock(returncode=0,stdout=output)) as run):
            watch(1)
            cmd=run.call_args.args[0]
            assert cmd[0]==(root/'bin/openocd' if bundled else 'openocd')
            assert ('-s' in cmd)==bundled
print('System and bundled OpenOCD radio checks passed')
