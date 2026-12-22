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
    page = browser.new_page()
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
    page.mouse.move(x, y)
    page.mouse.up()
    assert page.evaluate('!shown.length && cursor===null && end===null')
    browser.close()
    print('Empty chart and round-trip drag passed')
