"""Check the offline display simulation with Playwright and Chromium."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright

base=Path(__file__).resolve().parent
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
    p=browser.new_page(viewport={'width':1000,'height':820})
    errors=[]
    p.on('pageerror',lambda e: errors.append(str(e)))
    p.goto((base/'preview.html').as_uri())
    def state(i):return p.evaluate(f'ui.state({i})')
    assert state(0)==86401 and state(4)==4
    p.evaluate("""() => {
        window.panel = x => ctx.getImageData(x,50,260,400).data;
        window.basePlot = panel(100);
        window.baseValues = panel(520);
    }""")
    p.wait_for_function('panel(520).some((v,i)=>v!==baseValues[i])',timeout=4000)
    assert p.evaluate('panel(100).every((v,i)=>v===basePlot[i])')
    assert state(0)==86401
    p.evaluate('tap(730,28);tap(730,105)')
    assert state(4)==1
    screen=p.locator('#screen')
    for event in ('pointercancel','lostpointercapture'):
        p.evaluate('input(0,270,210)')
        screen.dispatch_event(event)
        p.evaluate('window.baseValues=panel(520)')
        p.wait_for_function('panel(520).some((v,i)=>v!==baseValues[i])',timeout=4000)
    screen.press('ArrowLeft')
    assert state(3)==1 and state(1)==86401-216*900//431
    p.evaluate('tap(260,210)')
    assert state(2)==state(1)-900+(206*900+430)//431
    screen.press('End')
    assert state(3)==0 and state(1)==86401
    p.evaluate('tap(730,22);tap(739,265)')
    assert state(4)==4
    for seconds,window in [(0,1),(899,1),(900,2),(3599,2),(3600,3),(21599,3),(21600,4),(86400,4)]:
        p.evaluate('t=>fill(t)',seconds)
        assert state(4)==window,(seconds,state(4))
    p.evaluate('tap(40,20)')
    assert state(5)==1
    p.evaluate('tap(200,315)')
    assert state(5)==0
    p.click('#play')
    p.wait_for_function('ui.state(0)>1 && ui.state(0)<86401')
    p.click('#play')
    assert not errors,errors
    print('Browser replay, drag, cursor, range, history, live and Wi-Fi panel passed')
    browser.close()
