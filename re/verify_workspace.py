"""Run verification commands on disposable sources without publishing builds."""
from pathlib import Path
import shutil
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
(root/'.private').mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='lam01-verify-',dir=root/'.private') as tmp:
    workspace=Path(tmp)
    for folder in ('dashboard','re'):
        shutil.copytree(root/folder,workspace/folder,
                        ignore=shutil.ignore_patterns('build','local','.private','.pio',
                                                     'preview.html','__pycache__'))
    for src in [root/'lam01_layout.py',*root.glob('decode_*.py')]:
        shutil.copyfile(src,workspace/src.name)
    for src in [root/'lam01-backup',root/'.tools',*root.glob('*.sr')]:
        if src.exists():
            (workspace/src.name).symlink_to(src)
    subprocess.run(['bash','-eu','-o','pipefail','-s'],cwd=workspace,check=True)
