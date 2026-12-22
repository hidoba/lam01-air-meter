"""Bundle the same firmware renderer as an offline, no-network comparison tool."""
from pathlib import Path
import tempfile
import argparse,base64,json,math
from collections import deque
root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--captures',action='store_true',help='Embed private re/local/capture.json in the ignored preview')
src=json.loads((root/'re/local/capture.json').read_text()) if parser.parse_args().captures else []
sessions={}
for name in ['running','recovery','boot']:
    rows=[row for row in src if row[0]=='hcho-stock-'+name+'.sr']
    if not rows:continue
    series=[]
    window=deque(maxlen=8)
    q=[65535]*5
    times=[-10]*5
    for i in range(math.floor(rows[-1][1])+1):
        while rows and rows[0][1]<i+1:
            _,t,what,v,*args=rows.pop(0)
            if what=='PM':
                window.append(args[0])
                q[0],q[3],q[4]=sum(window)//len(window),v,args[1]
                times[0]=times[3]=times[4]=i
            else:
                j=1 if what=='CO2' else 2
                q[j]=v
                times[j]=i
        series.append([v if i-times[j]<2 else 65535 for j,v in enumerate(q)])
    sessions[name]=series
tpl=(root/'dashboard/web.html').read_text()
preview=root/'dashboard/preview.html'
html=tpl.replace('WASM_BYTES',base64.b64encode((root/'dashboard/build/ui.wasm').read_bytes()).decode()).replace('CAPTURES',json.dumps(sessions))
# Create a fresh private inode even when the previous preview was public.
with tempfile.TemporaryDirectory(dir=preview.parent) as tmp:
    candidate=Path(tmp)/preview.name
    with candidate.open('x',encoding='utf-8') as output:
        candidate.chmod(0o600)
        output.write(html)
    candidate.replace(preview)
