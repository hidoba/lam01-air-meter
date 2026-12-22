"""Bundle synthetic captures at exact second boundaries in an isolated tree."""
from pathlib import Path
import tempfile, json, shutil, sys, subprocess

if not __debug__:
    raise RuntimeError("Disable optimized Python before running tests")

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    dash = root/'dashboard'
    (dash/'build').mkdir(parents=True)
    (root/'re/local').mkdir(parents=True)
    shutil.copy(Path(__file__).resolve().parents[1]/'dashboard/web.py',dash)
    (dash/'web.html').write_text('CAPTURES')
    (dash/'build/ui.wasm').write_bytes(b'')
    rows = [['hcho-stock-boot.sr',0,'CO2',700],['hcho-stock-running.sr',2,'CO2',900]]
    (root/'re/local/capture.json').write_text(json.dumps(rows))
    subprocess.run([sys.executable,dash/'web.py','--captures'],check=True)
    result = json.loads((dash/'preview.html').read_text())
    assert len(result['boot'])==1 and result['boot'][0][1]==700
    assert len(result['running'])==3 and result['running'][2][1]==900
print('Preview includes final second and zero-length session')
