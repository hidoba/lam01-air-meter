"""Inject offline build failures and verify that neither installer sees a partial set."""
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch
import package
import lam01_uart as L
import xtw5_lam01 as installer


def check_release(root):
    for name in ('hook.bin','enrich.bin','ble_tx.bin','ble_rx.bin','clock_rx.bin',
                 'txhook.bin','scene.bin','melis.sym'):
        shutil.copyfile(package.D/name, root/name)
    artwork=(package.D/'artwork-public.dat').read_bytes()
    with patch.object(package,'D',root), patch.object(package.subprocess,'run',
            side_effect=subprocess.CalledProcessError(1,'emulator')) as emulate:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                package.make(artwork)
        except subprocess.CalledProcessError:
            emulate.assert_called_once()
        else:
            raise AssertionError('failed emulator accepted')
    assert not (root/'AIR-METER-SHA256SUMS').exists()
    try:
        installer.images(candidate=root/L.V1.name)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError('installer accepted untested candidate')


def check_uart(root):
    out=root/'uart'
    shutil.copytree(L.OUT,out)
    expected={f.name:f.read_bytes() for f in out.iterdir() if f.is_file()}
    write=Path.write_bytes
    def fail(path,data):
        if path.name==L.MCU.name:
            raise OSError('simulated full disk')
        return write(path,data)
    with patch.object(L,'OUT',out), patch.object(Path,'write_bytes',fail):
        try:
            L.build(L.V1.read_bytes(),False)
        except OSError as exc:
            assert str(exc)=='simulated full disk'
        else:
            raise AssertionError('partial UART build published')
    assert expected=={f.name:f.read_bytes() for f in out.iterdir() if f.is_file()}
    stage=root/'new'
    stage.mkdir()
    L.publish(stage,out)
    previous,=root.glob('uart-previous-*/uart')
    assert expected=={f.name:f.read_bytes() for f in previous.iterdir() if f.is_file()}


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check_release(Path(tmp))
        check_uart(Path(tmp))
    print('Rejected emulator failure and retained previous UART archive on staging failure and success')
