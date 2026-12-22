"""Offline privacy checks for preview replacement and clock provisioning."""
import getpass
import os
from pathlib import Path
import runpy
import shutil
import stat
import tempfile
from unittest.mock import patch, Mock
import warnings

root=Path(__file__).resolve().parents[1]
def no_terminal(prompt):
    warnings.warn('terminal echo',getpass.GetPassWarning)
    raise AssertionError('continued after warning')

port=Mock()
with patch.dict('sys.modules',serial=port), patch('builtins.input',return_value='demo'), \
        patch('getpass.getpass',no_terminal):
    try:
        runpy.run_path(str(root/'dashboard/clock/connect.py'))
    except SystemExit as exc:
        assert 'hide' in str(exc)
    else:
        raise AssertionError('unsafe terminal accepted')
    port.Serial.assert_not_called()

with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)/'dashboard'
    (d/'build').mkdir(parents=True)
    (d/'build/ui.wasm').write_bytes(b'test')
    (d/'web.html').write_text('CAPTURES')
    shutil.copyfile(root/'dashboard/web.py',d/'web.py')
    records=Path(tmp)/'re/local'
    records.mkdir(parents=True)
    (records/'capture.json').write_text('[["hcho-stock-running.sr",0,"CO2",700]]')
    old=os.umask(0o022)
    try:
        out=d/'preview.html'
        for replace in (False,True):
            if replace:
                out.chmod(0o644)
            with patch('sys.argv',['web.py','--captures']):
                runpy.run_path(str(d/'web.py'))
            assert stat.S_IMODE(out.stat().st_mode)==0o600 and '700' in out.read_text()
    finally:
        os.umask(old)
print('Clock echo refusal and private preview publication passed')
