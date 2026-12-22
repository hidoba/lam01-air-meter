"""Offline gestures on a synthetic, temporarily disconnected web dashboard."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

base = Path(__file__).resolve().parent
sample = dict(now=10000, revision='a', online=False, current=None,
              rows=[[9000, 7, 650, .05, 12, 14], [9660, 12, 650, .05, 12, 14]])

def respond(route):
    path = route.request.url.split('/')[-1]
    if path.startswith('readings?'):
        route.fulfill(json=sample)
    elif path in ('', 'app.js', 'style.css'):
        route.fulfill(path=base/(path or 'index.html'))
    else:
        route.abort()

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH'))
    page = browser.new_page(timezone_id="Europe/Berlin")
    page.route('**/*', respond)
    page.goto('http://localhost/')
    page.wait_for_function('rows.length===2')
    page.click('button[value="300"]')
    chart = page.locator('canvas').first
    chart.click()
    assert page.evaluate('!shown.length && cursor===null && end===null')
    box = chart.bounding_box()
    x, y = box['x'] + box['width']*.2, box['y'] + box['height']*.5
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + .45*box['width'], y, steps=6)
    assert page.evaluate('shown.length===1 && end<now')
    assert page.evaluate("$('#date').textContent.endsWith(time(9660,true)) && stop>9660")
    page.mouse.move(x, y)
    page.mouse.up()
    assert page.evaluate('!shown.length && cursor===null && end===null')
    for day in ('2026-03-29','2026-10-25'):
        labels = page.evaluate("""day=>{
            const noon=Date.parse(day+'T12:00:00')/1000;
            return [...ticks(noon-86400,noon,14400)].map(t=>time(t));
        }""", day)
        assert labels.count('00:00')==1 and all(int(t[:2])%4==0 for t in labels)
    page.evaluate('''async ()=>{
        window.fetch=async()=>{throw Error('offline')};
        await refresh();
    }''')
    assert page.evaluate("$('#status').textContent==='Last sync' && $('#clock').textContent===time(10000,true)")
    assert page.evaluate("$('#caption').textContent.includes('Server offline')")
    page.evaluate("""async ()=>{
        span=86400;now=end=100000;cursor=13601;
        rows=[13601,13606,99999].map(t=>[t,5,700,.05,5,8]);
        draw();
        window.fetch=async()=>({ok:true,json:async()=>({
            now:100005,online:false,revision,rows:[]
        })});
        await refresh();
    }""")
    assert page.evaluate('cursor===13606 && end===100000 && shown.length===2')
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + .25*box['width'], y, steps=4)
    page.mouse.up()
    assert page.evaluate('cursor===13606 && end===100000')
    for width in (360,1200):
        page.set_viewport_size(dict(width=width,height=760))
        assert page.evaluate("""()=>{
            shown=[[stop,150,4800,1.8,12,14]];
            return panels.every(p=>{
                const ctx=p.c.getContext('2d'), ys=[];
                const fill=ctx.fillText;
                ctx.fillText=(label,x,y)=>{if(x===44)ys.push(y)};
                plot(p,shown[0]);
                ctx.fillText=fill;
                return ys.length>=2 && ys.every((y,i)=>!i||ys[i-1]-y>=15);
            });
        }""")
    browser.close()
    print('Empty chart and round-trip drag passed')
