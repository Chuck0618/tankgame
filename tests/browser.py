"""Real-browser controls, strategy tree, replay, and mobile verification."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = os.environ.get('ARENA_URL', 'http://127.0.0.1:8000')

out = Path('/tmp/tank-arena-shots')
out.mkdir(exist_ok=True)
errors, failed, bad = [], [], []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
    page = browser.new_page(viewport={'width': 1440, 'height': 1100})
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('requestfailed', lambda r: failed.append(r.url))
    page.on('response', lambda r: bad.append(f'{r.status} {r.url}') if r.status >= 400 else None)
    page.goto(BASE, wait_until='networkidle')
    page.wait_for_function('window.__ARENA_READY__ === true')
    probe = lambda: page.evaluate('window.__arenaProbe()')
    assert probe()['status'] == 'preparing' and probe()['tankCount'] == 4
    assert probe()['connectedClients'] == 4
    assert page.locator('.connection-item.online').count() == 4
    assert '4 / 4' in page.locator('#connectionSummary').inner_text()
    assert page.locator('.player-tab.online').count() == 4
    page.wait_for_function('window.__arenaProbe().selectedPlayer')
    assert page.locator('.strategy-node').count() == 6

    # Select Claude, disable firing, and leave only the hold-position node.
    page.get_by_role('button', name='Claude', exact=True).click()
    page.locator('#strategyFire').uncheck()
    for box in page.locator('.strategy-node input').all():
        box.uncheck()
    page.locator('.strategy-node[data-id="stay"] input').check()
    page.locator('#saveStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.fire===false && window.__arenaProbe().strategy.nodes.join(',')==='stay'")
    page.locator('#resetStrategyBtn').click()
    page.wait_for_function('window.__arenaProbe().strategy.fire===true')

    # Reorder GPT's tree, save, and restore defaults.
    page.get_by_role('button', name='GPT', exact=True).click()
    page.locator('#resetStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.nodes.join(',')==='dodge,random,chase'")
    page.locator('.strategy-node[data-id="dodge"] .node-buttons button').nth(1).click()
    page.locator('#saveStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.nodes.join(',')==='random,dodge,chase'")
    page.locator('#resetStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.nodes.join(',')==='dodge,random,chase'")
    # Code mode becomes the client's main strategy and keeps GPT stationary.
    page.select_option('#strategyMode', 'code')
    page.locator('#strategyCode').fill('def decide(state):\n    return {"move":"STAY","fire":False,"target_id":None}\n')
    page.locator('#saveStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.mode==='code'")
    page.wait_for_timeout(250)  # Allow the client's STRATEGY_CONFIG message to arrive.
    # Finite, unlimited, and restored ammo settings all apply through the API.
    page.locator('#ammoLimit').fill('2')
    page.locator('#saveSettingsBtn').click()
    page.wait_for_function("window.__arenaProbe().settings.ammo_limit===2")
    page.locator('#ammoInfinite').check()
    page.locator('#saveSettingsBtn').click()
    page.wait_for_function("window.__arenaProbe().settings.ammo_infinite===true")
    page.locator('#ammoInfinite').uncheck()
    page.locator('#ammoLimit').fill('30')
    page.locator('#saveSettingsBtn').click()
    page.wait_for_function("window.__arenaProbe().settings.ammo_limit===30")
    page.screenshot(path=str(out / 'waiting.png'), full_page=True)

    before_start = probe()['positions']
    page.locator('#overlayStartBtn').click()
    page.wait_for_function("window.__arenaProbe().status==='running'")
    page.wait_for_function('window.__arenaProbe().frame>12')
    assert probe()['positions']['GPT'] == before_start['GPT']
    page.locator('#resetStrategyBtn').click()
    page.wait_for_function("window.__arenaProbe().strategy.mode==='tree'")
    page.screenshot(path=str(out / 'gameplay.png'), full_page=True)
    page.locator('#pauseBtn').click()
    page.wait_for_function("window.__arenaProbe().status==='paused'")
    paused_frame = probe()['frame']
    page.wait_for_timeout(250)
    assert probe()['frame'] == paused_frame
    page.locator('#pauseBtn').click()
    page.wait_for_function("window.__arenaProbe().status==='running'")
    before_restart = probe()['positions']
    page.locator('#restartBtn').click()
    page.wait_for_timeout(250)
    assert probe()['status'] == 'running'
    after_restart = probe()['positions']
    assert any(abs(before_restart[name][0] - after_restart[name][0]) > 1 or
               abs(before_restart[name][1] - after_restart[name][1]) > 1 for name in before_restart)
    page.locator('#muteBtn').click()
    assert probe()['muted'] is True
    page.locator('#muteBtn').click()
    assert probe()['muted'] is False
    page.wait_for_function("window.__arenaProbe().status==='ended'", timeout=120000)
    page.screenshot(path=str(out / 'ended.png'), full_page=True)
    page.locator('#replayBtn').click()
    page.wait_for_function("window.__arenaProbe().mode==='replay'")
    page.locator('#replayPlayBtn').click()
    assert probe()['replayPlaying'] is False
    maximum = page.locator('#replaySeek').get_attribute('max')
    page.locator('#replaySeek').evaluate("el=>{el.value=String(Math.floor(Number(el.max)/2));el.dispatchEvent(new Event('input'))}")
    assert probe()['replayIndex'] == int(maximum) // 2
    page.locator('#exitReplayBtn').click()
    assert probe()['mode'] == 'live' and probe()['status'] == 'ended'

    mobile = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
    mobile.on('console', lambda m: errors.append('mobile: ' + m.text) if m.type == 'error' else None)
    mobile.on('pageerror', lambda e: errors.append('mobile: ' + str(e)))
    mobile.on('requestfailed', lambda r: failed.append('mobile: ' + r.url))
    mobile.on('response', lambda r: bad.append(f'mobile: {r.status} {r.url}') if r.status >= 400 else None)
    mobile.goto(BASE, wait_until='networkidle')
    mobile.wait_for_function('window.__ARENA_READY__===true')
    widths = mobile.evaluate('({v:innerWidth,d:document.documentElement.scrollWidth,b:document.body.scrollWidth})')
    assert widths['d'] <= 390 and widths['b'] <= 390, widths
    box = mobile.locator('#overlayStartBtn').bounding_box()
    assert box['height'] < 70 and box['width'] < 260
    mobile.screenshot(path=str(out / 'mobile.png'), full_page=True)
    spectator = browser.new_page(viewport={'width': 1200, 'height': 850})
    spectator.on('console', lambda m: errors.append('spectator: ' + m.text) if m.type == 'error' else None)
    spectator.on('pageerror', lambda e: errors.append('spectator: ' + str(e)))
    spectator.on('requestfailed', lambda r: failed.append('spectator: ' + r.url))
    spectator.on('response', lambda r: bad.append(f'spectator: {r.status} {r.url}') if r.status >= 400 else None)
    spectator.goto(BASE + '/spectator', wait_until='networkidle')
    spectator.wait_for_function('window.__ARENA_READY__===true')
    assert spectator.locator('.strategy-panel').count() == 0
    assert spectator.locator('.control-deck').count() == 0
    assert spectator.locator('button').count() == 0
    assert spectator.locator('.standing').count() == 4
    spectator.screenshot(path=str(out / 'spectator.png'), full_page=True)
    print('final probe:', probe())
    print('mobile widths:', widths)
    print('console errors:', errors)
    print('failed requests:', failed)
    print('HTTP errors:', bad)
    assert not errors and not failed and not bad
    browser.close()
print('All browser, strategy, replay, and mobile checks passed')
