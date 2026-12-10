"""Real-browser eight-client controls, music, settlement history, replay, and mobile checks."""
import json
import os
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = os.environ.get('ARENA_URL', 'http://127.0.0.1:8000')
OUT = Path('/tmp/tank-arena-shots')
OUT.mkdir(exist_ok=True)


def api(path, body=None):
    options = {}
    if body is not None:
        options = {'data': json.dumps(body).encode(), 'headers': {'Content-Type': 'application/json'}, 'method': 'POST'}
    with urllib.request.urlopen(urllib.request.Request(BASE + path, **options), timeout=6) as response:
        return json.load(response)


def no_overlapping_walls(walls):
    for index, a in enumerate(walls):
        for b in walls[index + 1:]:
            if a['x'] < b['x'] + b['w'] and a['x'] + a['w'] > b['x'] and a['y'] < b['y'] + b['h'] and a['y'] + a['h'] > b['y']:
                return False
    return True


def set_volume(page, element_id, value):
    page.locator('#' + element_id).evaluate("""(el,value)=>{
      el.value=String(value);
      el.dispatchEvent(new Event('input',{bubbles:true}));
    }""", value)


def assert_uniform_canvas(page):
    transform = page.evaluate("""()=>{
      const canvas=document.getElementById('arena');
      const m=canvas.getContext('2d').getTransform();
      return {a:m.a,b:m.b,c:m.c,d:m.d,e:m.e,f:m.f,w:canvas.width,h:canvas.height};
    }""")
    assert transform['a'] > 0 and abs(transform['a'] - transform['d']) < 1e-6, transform
    assert abs(transform['b']) < 1e-6 and abs(transform['c']) < 1e-6, transform
    expected = min(transform['w'] / 960, transform['h'] / 600)
    assert abs(transform['a'] - expected) < 1e-6, transform
    assert abs(transform['e'] - (transform['w'] - 960 * expected) / 2) < 1e-6, transform
    assert abs(transform['f'] - (transform['h'] - 600 * expected) / 2) < 1e-6, transform


def assert_career_rows(page):
    data = page.evaluate("""()=>({
      records: window.__arenaProbe().rankings,
      rows: [...document.querySelectorAll('.standing[data-player]')].map(row=>({
        name: row.dataset.player,
        rate: Number(row.dataset.winRate),
        band: row.style.getPropertyValue('--win-rate'),
      })),
      winColumns: document.querySelectorAll('.win-count').length
    })""")
    assert data['winColumns'] == 0
    for row in data['rows']:
        if row['name'] == 'Central Fortress':
            assert row['rate'] == 0
            continue
        record = next(item for item in data['records'] if item['name'] == row['name'])
        assert abs(row['rate'] - record['win_rate']) < 1e-9, (row, record)
        assert row['band'] == f"{round(record['win_rate'] * 1000) / 10:g}%", (row, record)


def restore_defaults():
    try:
        api('/api/settings', {'reset': True})
        api('/api/roster', {'reset': True})
        for player in ('GPT', 'Claude'):
            api('/api/strategies', {'player': player, 'reset': True})
    except Exception:
        pass


restore_defaults()
errors, failed, bad = [], [], []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
    try:
        page = browser.new_page(viewport={'width': 1440, 'height': 1100})
        page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('requestfailed', lambda request: failed.append(request.url))
        page.on('response', lambda response: bad.append(f'{response.status} {response.url}') if response.status >= 400 else None)
        page.goto(BASE, wait_until='networkidle')
        page.wait_for_function('window.__ARENA_READY__ === true')
        probe = lambda: page.evaluate('window.__arenaProbe()')
        page.wait_for_function("window.__arenaProbe().status==='running'")
        page.wait_for_function('window.__arenaProbe().presetCount===16')
        page.wait_for_function('window.__arenaProbe().diagnostics.fps>0 && window.__arenaProbe().diagnostics.streamTps>0 && window.__arenaProbe().diagnostics.rtt!==null', timeout=15000)
        diagnostics = probe()['diagnostics']
        assert diagnostics['fps'] > 20 and diagnostics['streamTps'] > 5 and diagnostics['rtt'] >= 0
        assert diagnostics['quality'] in {'GOOD', 'WARN', 'POOR'}
        visibility_check = page.evaluate("""async()=>{
          const mod = await import('./diagnostics.js');
          let metrics = {};
          const d = new mod.ArenaDiagnostics(m => Object.assign(metrics, m));
          const now = performance.now();
          d.handleMessage({type:'PONG', client_time:now-9000});
          Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
          d.handleVisibility();
          const background = metrics.quality;
          Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});
          d.handleVisibility();
          d.handleMessage({type:'PONG',client_time:now-9000});
          const staleRtt = metrics.rtt;
          d.handleMessage({type:'PONG',client_time:performance.now()});
          return {background, staleRtt, freshRtt:metrics.rtt, quality:metrics.quality};
        }""")
        assert visibility_check['background'] == 'BACKGROUND'
        assert visibility_check['staleRtt'] is None and visibility_check['freshRtt'] >= 0

        state = probe()
        assert state['tankCount'] == 4 and state['connectedClients'] == 8 and state['activeConnected'] == 4
        assert len(state['roster']) == 8 and state['activePlayers'] == ['GPT', 'Claude', 'Gemini', 'DeepSeek']
        assert no_overlapping_walls(state['walls'])
        assert page.locator('.connection-item').count() == 8
        assert page.locator('.connection-item.online').count() == 8
        assert page.locator('.connection-item.active').count() == 4
        assert '8 / 8' in page.locator('#connectionSummary').inner_text()
        assert page.locator('.player-tab').count() == 8
        assert page.locator('.player-tab.online').count() == 8
        assert page.locator('.player-tab.entered').count() == 4
        assert page.locator('#strategyPreset option').count() == 16
        assert page.locator('.strategy-node').count() == 0
        assert 'Code is the driver' not in page.locator('body').inner_text()
        assert 'PREPARATION PHASE' not in page.locator('body').inner_text()
        page.screenshot(path=str(OUT / 'running.png'), full_page=True)

        # Add two standby clients to the actual match without dropping any carrier.
        page.get_by_label('Include Qwen', exact=True).check()
        page.get_by_label('Include Kimi', exact=True).check()
        assert len(probe()['participantSelection']) == 6
        page.locator('#applyPlayersBtn').click()
        page.wait_for_function('window.__arenaProbe().activePlayers.length===6 && window.__arenaProbe().tankCount===6')
        assert probe()['connectedClients'] == 8

        # Narrow the match to two specific players, then exercise all eight slots.
        for name in ('Claude', 'Gemini', 'DeepSeek', 'Kimi'):
            page.get_by_label(f'Include {name}', exact=True).uncheck()
        page.locator('#applyPlayersBtn').click()
        page.wait_for_function("window.__arenaProbe().activePlayers.join(',')==='GPT,Qwen'")
        page.wait_for_function('window.__arenaProbe().tankCount===2')
        assert next(player for player in probe()['roster'] if player['name'] == 'Qwen')['tank_id'] == 'T2'
        for name in ('Claude', 'Gemini', 'DeepSeek', 'Kimi', 'Grok', 'Copilot'):
            page.get_by_label(f'Include {name}', exact=True).check()
        page.locator('#applyPlayersBtn').click()
        page.wait_for_function('window.__arenaProbe().tankCount===8')
        assert no_overlapping_walls(probe()['walls'])
        assert probe()['connectedClients'] == 8
        page.locator('#resetPlayersBtn').click()
        page.locator('#applyPlayersBtn').click()
        page.wait_for_function('window.__arenaProbe().tankCount===4 && window.__arenaProbe().activePlayers.length===4')
        print('Participant selector verified for two, six, eight, and restored four entrants')

        # Python code remains the real player logic; slot reset restores its own preset.
        page.get_by_role('button', name='Claude', exact=True).click()
        page.select_option('#strategyPreset', 'sentinel')
        page.locator('#loadPresetBtn').click()
        assert 'def decide' in page.locator('#strategyCode').input_value()
        assert page.locator('#strategyEnabled').count() == 0 and page.locator('#strategyFire').count() == 0
        assert page.locator('.strategy-always-on').is_visible()
        page.locator('#saveStrategyBtn').click()
        page.wait_for_function("window.__arenaProbe().strategy.preset==='sentinel' && window.__arenaProbe().strategy.fire===true && window.__arenaProbe().strategy.enabled===true")
        page.locator('#resetStrategyBtn').click()
        page.wait_for_function("window.__arenaProbe().strategy.preset==='dodger' && window.__arenaProbe().strategy.fire===true")
        page.locator('#playerNameInput').fill('ClaudePrime')
        page.locator('#renamePlayerBtn').click()
        page.wait_for_function("window.__arenaProbe().selectedPlayer==='ClaudePrime'")
        page.locator('#playerNameInput').fill('Claude')
        page.locator('#renamePlayerBtn').click()
        page.wait_for_function("window.__arenaProbe().selectedPlayer==='Claude'")

        page.get_by_role('button', name='GPT', exact=True).click()
        page.select_option('#strategyPreset', 'sentinel')
        page.locator('#loadPresetBtn').click()
        page.locator('#strategyCode').fill(page.locator('#strategyCode').input_value() + '\n# custom edit\n')
        page.locator('#saveStrategyBtn').click()
        page.wait_for_function("window.__arenaProbe().strategy.preset==='sentinel' && window.__arenaProbe().strategy.code.includes('custom edit')")

        # Save the editor as a custom preset, verify persistence, then clean it up.
        page.locator('#newPresetName').fill('Browser Custom')
        page.locator('#saveAsPresetBtn').click()
        page.wait_for_function('window.__arenaProbe().presetCount===17')
        custom_id = page.locator('#strategyPreset option').last.get_attribute('value')
        assert Path('presets', custom_id + '.py').is_file()
        page.reload(wait_until='networkidle')
        page.wait_for_function('window.__ARENA_READY__===true && window.__arenaProbe().presetCount===17')
        assert page.locator(f'#strategyPreset option[value="{custom_id}"]').count() == 1
        page.evaluate("""async id=>{const r=await fetch('/api/presets',{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({id})});if(!r.ok)throw new Error('delete failed')}""", custom_id)
        page.reload(wait_until='networkidle')
        page.wait_for_function('window.__ARENA_READY__===true && window.__arenaProbe().presetCount===16')
        assert not Path('presets', custom_id + '.py').exists()
        # Sound defaults on; the first gesture unlocks it when autoplay is blocked.
        assert probe()['muted'] is False
        page.locator('#muteBtn').click()
        page.wait_for_function('window.__arenaProbe().muted===true')
        assert probe()['musicPlaying'] is False
        page.locator('#muteBtn').click()
        page.wait_for_function('window.__arenaProbe().muted===false && window.__arenaProbe().musicPlaying===true')
        page.wait_for_function('window.__arenaProbe().musicStep>=4')
        assert page.locator('#musicTrackBtn').count() == 0
        assert page.locator('#musicTrack option').count() == 10
        assert probe()['musicTrackCount'] == 13
        for track in ['glacier', 'neon-circuit', 'vanguard']:
            page.select_option('#musicTrack', track)
            page.wait_for_function(f"window.__arenaProbe().musicTrack==='{track}' && window.__arenaProbe().musicPlaying===true")
        page.select_option('#musicTrack', 'pulse')
        page.wait_for_function("window.__arenaProbe().musicTrack==='pulse' && window.__arenaProbe().musicPlaying===true")
        set_volume(page, 'musicVolume', 35)
        set_volume(page, 'effectsVolume', 40)
        page.wait_for_function('window.__arenaProbe().musicVolume===0.35 && window.__arenaProbe().effectsVolume===0.4')
        assert page.locator('#musicVolumeValue').inner_text() == '35%'
        assert page.locator('#effectsVolumeValue').inner_text() == '40%'
        print('Ten soundtrack choices advance; independent music/effects volume and mute verified')

        # Exercise finite/unlimited ammo, live parameters, fortress, pause, and random restart.
        page.locator('#ammoLimit').fill('2')
        page.locator('#saveSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.ammo_limit===2')
        page.locator('#ammoInfinite').check()
        page.locator('#saveSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.ammo_infinite===true')
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method == 'POST'):
            page.locator('#resetSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.max_hp===100 && window.__arenaProbe().settings.fortress_hp===10000 && window.__arenaProbe().settings.ammo_infinite===false')
        page.locator('#matchSeconds').fill('12')
        page.locator('#maxHp').fill('120')
        page.locator('#tankSpeed').fill('150')
        page.locator('#bulletSpeed').fill('420')
        page.locator('#bulletCooldown').fill('0.4')
        page.locator('#bulletDamage').fill('20')
        page.locator('#fortressHp').fill('12000')
        page.locator('#fortressEnabled').check()
        page.locator('#saveSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.fortress_enabled===true && window.__arenaProbe().settings.fortress_hp===12000 && window.__arenaProbe().tankCount===5')
        assert probe()['connectedClients'] == 8
        assert page.locator('.connection-item').count() == 8
        alive_view = page.evaluate("""()=>{const p=window.__arenaProbe();return {text:document.getElementById('aliveCount').textContent,living:p.tanks.filter(t=>!t.fortress&&t.alive).length}}""")
        assert alive_view['text'] == f"{alive_view['living']} players alive"
        fortress = next(tank for tank in probe()['tanks'] if tank['id'] == 'FORT')
        assert fortress['max_hp'] == 12000 and 0 <= fortress['hp'] <= 12000, fortress
        assert fortress['ammo'] is None and fortress['ammo_infinite'] is True
        swatch = page.locator('.standing.fortress-row .tank-swatch')
        swatch_color = swatch.evaluate('(el)=>el.style.backgroundColor')
        assert swatch_color == 'rgb(5, 5, 5)', swatch_color
        if probe()['status'] == 'ended':
            page.locator('#restartBtn').click()
        page.wait_for_function("window.__arenaProbe().status==='running'")
        page.locator('#pauseBtn').click()
        page.wait_for_function("window.__arenaProbe().status==='paused'")
        paused_frame = probe()['frame']
        page.wait_for_timeout(220)
        assert probe()['frame'] == paused_frame
        page.locator('#pauseBtn').click()
        page.wait_for_function("window.__arenaProbe().status==='running'")
        before_restart = probe()['positions']
        before_walls = probe()['walls']
        page.locator('#restartBtn').click()
        page.wait_for_function("window.__arenaProbe().status==='running'")
        page.wait_for_timeout(200)
        assert probe()['walls'] != before_walls and no_overlapping_walls(probe()['walls'])
        after_restart = probe()['positions']
        assert any(after_restart[name] != before_restart[name] for name in before_restart)
        page.screenshot(path=str(OUT / 'gameplay.png'), full_page=True)

        # A short match must settle, show career and recent-match history, then restart at ten seconds.
        page.locator('#matchSeconds').fill('4')
        page.locator('#saveSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.match_seconds===4')
        page.locator('#restartBtn').click()
        page.wait_for_function("window.__arenaProbe().status==='ended'", timeout=30000)
        page.wait_for_function('window.__arenaProbe().history.length>=1')
        ended = probe()
        assert ended['result']['standings']
        for standing in ended['result']['standings']:
            assert standing['points'] == {1: 4, 2: 2, 3: 1}.get(standing['placement'], 0)
        assert all('points' in player for player in probe()['rankings'])
        assert 'points' in page.locator('.rankings-panel').inner_text().lower()
        assert 'awards' in page.locator('.rankings-panel').inner_text().lower()
        assert ended['restartIn'] is None or 0 <= ended['restartIn'] <= 10
        page.wait_for_function('window.__arenaProbe().restartIn!==null && window.__arenaProbe().restartIn<=10')
        assert page.locator('#settlementHistory').is_visible()
        assert page.locator('#settlementRecords .settlement-record').count() == 4
        assert page.locator('#matchHistory li').count() >= 1
        assert page.locator('#historyBody tr').count() >= 1
        assert all(player['name'] != 'Central Fortress' for player in probe()['rankings'])
        assert all(player['name'] != 'Central Fortress' for player in probe()['history'][0]['players'])
        assert_career_rows(page)
        if any(not tank['fortress'] and tank['alive'] for tank in ended['tanks']):
            assert page.locator('#winnerShowcase').is_visible()
        page.screenshot(path=str(OUT / 'ended.png'), full_page=True)
        page.wait_for_function(
            f"window.__arenaProbe().status==='running' && window.__arenaProbe().frame<{ended['frame']}", timeout=20000)
        assert probe()['walls'] != ended['walls']
        print('Settlement history and automatic ten-second restart verified in a real browser')

        page.locator('#replayBtn').click()
        page.wait_for_function("window.__arenaProbe().mode==='replay'")
        page.locator('#replayPlayBtn').click()
        assert probe()['replayPlaying'] is False
        maximum = int(page.locator('#replaySeek').get_attribute('max'))
        page.locator('#replaySeek').evaluate("el=>{el.value=String(Math.floor(Number(el.max)/2));el.dispatchEvent(new Event('input'))}")
        assert probe()['replayIndex'] == maximum // 2
        page.locator('#exitReplayBtn').click()
        assert probe()['mode'] == 'live'

        restore_defaults()
        page.locator('#resetSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.fortress_enabled===false && window.__arenaProbe().tankCount===4')

        mobile = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
        mobile.on('console', lambda message: errors.append('mobile: ' + message.text) if message.type == 'error' else None)
        mobile.on('pageerror', lambda error: errors.append('mobile: ' + str(error)))
        mobile.on('requestfailed', lambda request: failed.append('mobile: ' + request.url))
        mobile.on('response', lambda response: bad.append(f'mobile: {response.status} {response.url}') if response.status >= 400 else None)
        mobile.goto(BASE, wait_until='networkidle')
        mobile.wait_for_function('window.__ARENA_READY__===true')
        widths = mobile.evaluate('({v:innerWidth,d:document.documentElement.scrollWidth,b:document.body.scrollWidth})')
        assert widths['d'] <= 390 and widths['b'] <= 390, widths
        assert_uniform_canvas(mobile)
        assert mobile.locator('.connection-item').count() == 8
        assert mobile.locator('.participant-option').count() == 8
        button = mobile.locator('#restartBtn').bounding_box()
        assert button['height'] < 70 and button['width'] < 260
        mobile.screenshot(path=str(OUT / 'mobile.png'), full_page=True)
        mobile.set_viewport_size({'width': 320, 'height': 700})
        mobile.wait_for_timeout(250)
        narrow = mobile.evaluate('({inner:innerWidth,d:document.documentElement.scrollWidth,b:document.body.scrollWidth})')
        assert narrow == {'inner': 320, 'd': 320, 'b': 320}, narrow
        assert_uniform_canvas(mobile)
        mobile.screenshot(path=str(OUT / 'mobile-320.png'), full_page=True)

        spectator = browser.new_page(viewport={'width': 1200, 'height': 850})
        spectator.on('console', lambda message: errors.append('spectator: ' + message.text) if message.type == 'error' else None)
        spectator.on('pageerror', lambda error: errors.append('spectator: ' + str(error)))
        spectator.on('requestfailed', lambda request: failed.append('spectator: ' + request.url))
        spectator.on('response', lambda response: bad.append(f'spectator: {response.status} {response.url}') if response.status >= 400 else None)
        spectator.goto(BASE + '/spectator', wait_until='networkidle')
        spectator.wait_for_function('window.__ARENA_READY__===true')
        spectator.wait_for_function('window.__arenaProbe().diagnostics.fps>0 && window.__arenaProbe().diagnostics.streamTps>0 && window.__arenaProbe().diagnostics.rtt!==null', timeout=15000)
        spectator_diagnostics = spectator.evaluate('window.__arenaProbe().diagnostics')
        assert spectator_diagnostics['fps'] > 20 and spectator_diagnostics['streamTps'] > 5
        assert spectator_diagnostics['rtt'] >= 0 and spectator_diagnostics['quality'] in {'GOOD', 'WARN', 'POOR'}
        assert spectator.locator('.strategy-panel').count() == 0
        assert spectator.locator('.participant-panel').count() == 0
        assert spectator.locator('.control-deck').count() == 0
        assert spectator.locator('button').count() == 1  # Audio-only mute; no match controls.
        assert spectator.locator('#spectatorMusicTrackBtn').count() == 0
        assert spectator.locator('.spectator-audio-controls').is_visible()
        spectator.locator('#arena').click(position={'x': 40, 'y': 40})
        spectator.wait_for_function('window.__arenaProbe().musicPlaying===true')
        assert spectator.locator('#spectatorMusicTrack option').count() == 10
        spectator.select_option('#spectatorMusicTrack', 'mirage')
        spectator.wait_for_function("window.__arenaProbe().musicTrack==='mirage' && window.__arenaProbe().musicPlaying===true")
        assert probe()['musicTrack'] == 'pulse'
        set_volume(spectator, 'spectatorMusicVolume', 25)
        set_volume(spectator, 'spectatorEffectsVolume', 65)
        spectator.wait_for_function('window.__arenaProbe().musicVolume===0.25 && window.__arenaProbe().effectsVolume===0.65')
        spectator.locator('#spectatorMuteBtn').click()
        spectator.wait_for_function('window.__arenaProbe().muted===true')
        assert probe()['musicVolume'] == 0.35 and probe()['effectsVolume'] == 0.4 and probe()['muted'] is False and probe()['musicTrack'] == 'pixel-sprint'
        spectator.locator('#spectatorMuteBtn').click()
        spectator.wait_for_function('window.__arenaProbe().muted===false && window.__arenaProbe().musicPlaying===true')
        assert probe()['musicVolume'] == 0.35 and probe()['effectsVolume'] == 0.4 and probe()['muted'] is False
        assert spectator.locator('.standing').count() >= 4
        assert 'Preparation' not in spectator.locator('body').inner_text()
        # The read-only page must run the same visual-event pipeline as the control room.
        page.wait_for_function("window.__arenaProbe().seenEffects.includes('WALL_HIT')", timeout=60000)
        spectator.wait_for_function("window.__arenaProbe().seenEffects.includes('WALL_HIT')", timeout=60000)
        # Wall-aware AI may prevent all natural damage. Enlarge the hazard band
        # deliberately to verify the shared visual pipeline without relying on bad play.
        page.locator('#wallDamageRange').fill('150')
        page.locator('#saveSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.wall_damage_range===150')
        page.locator('#restartBtn').click()
        page.wait_for_function("window.__arenaProbe().seenEffects.includes('WALL_DAMAGE')", timeout=60000)
        spectator.wait_for_function("window.__arenaProbe().seenEffects.includes('WALL_DAMAGE')", timeout=60000)
        with page.expect_response(lambda r: r.url.endswith('/api/settings') and r.request.method == 'POST'):
            page.locator('#resetSettingsBtn').click()
        page.wait_for_function('window.__arenaProbe().settings.wall_damage_range===2')
        spectator.wait_for_function("window.__arenaProbe().status==='ended' && window.__arenaProbe().settlementVisible", timeout=120000)
        assert_career_rows(spectator)
        spectator_tanks = spectator.evaluate('window.__arenaProbe().tanks')
        entrants = [tank for tank in spectator_tanks if not tank['fortress']]
        assert spectator.locator('#spectatorCareer .settlement-record').count() == len(entrants)
        assert spectator.locator('#spectatorSettlement button').count() == 0
        spectator.wait_for_function('window.__arenaProbe().history.length>=1')
        spectator_records = spectator.evaluate('window.__arenaProbe().rankings')
        assert spectator.locator('#rankingsBody tr').count() == len(spectator_records)
        assert spectator.locator('#historyBody tr').count() == len(spectator.evaluate('window.__arenaProbe().history'))
        assert spectator.locator('.spectator-records').is_visible()
        assert 'Multi-match rankings' in spectator.locator('.spectator-records').inner_text()
        assert 'Recent match history' in spectator.locator('.spectator-records').inner_text()
        if any(tank['alive'] for tank in entrants):
            assert spectator.locator('#spectatorWinnerShowcase').is_visible()
        spectator.screenshot(path=str(OUT / 'spectator.png'), full_page=True)
        assert_uniform_canvas(spectator)
        spectator.set_viewport_size({'width': 390, 'height': 844})
        spectator.wait_for_timeout(250)
        spectator_widths = spectator.evaluate('({d:document.documentElement.scrollWidth,b:document.body.scrollWidth})')
        assert spectator_widths['d'] <= 390 and spectator_widths['b'] <= 390, spectator_widths
        assert_uniform_canvas(spectator)
        spectator.screenshot(path=str(OUT / 'spectator-mobile.png'), full_page=True)

        # Pause to prevent a new settlement racing the clear operation, then confirm.
        if probe()['status'] == 'ended':
            page.locator('#restartBtn').click()
            page.wait_for_function("window.__arenaProbe().status==='running'")
        if probe()['status'] == 'running':
            page.locator('#pauseBtn').click()
            page.wait_for_function("window.__arenaProbe().status==='paused'")
        page.once('dialog', lambda dialog: dialog.accept())
        page.locator('#clearHistoryBtn').click()
        page.wait_for_function('window.__arenaProbe().rankingCount===0 && window.__arenaProbe().history.length===0')
        spectator.wait_for_function('window.__arenaProbe().rankings.length===0 && window.__arenaProbe().history.length===0')
        print('console errors:', errors)
        print('failed requests:', failed)
        print('HTTP errors:', bad)
        assert not errors and not failed and not bad
    finally:
        restore_defaults()
        browser.close()

print('All browser, eight-client, music, history, replay, and mobile checks passed')
