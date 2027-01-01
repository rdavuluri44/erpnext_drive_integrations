"""The passkey page in real browsers, against the real authentik that test_native.py (FOR_BROWSER) left standing (P198).

    python test_page.py <file with the FOR_THE_PAGE line> <folder for pictures>

Chromium signs in with a passkey of its own test authenticator. Shutting the browser's window, which no program can do, is stood in for by an
answer "NotAllowedError", the one a browser gives then. The QR itself is the browser's and is not seen here. Written with AI assistance (Claude).
"""
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

HERE = 'http://localhost:9000'
START = HERE + '/application/o/authorize/?' + urlencode({'client_id': 'page-erp', 'response_type': 'code', 'scope': 'openid', 'redirect_uri': 'https://x.example.com/back', 'state': 's'})
START_OF_A_READER = START + '&way=email'
KEY = json.loads(next(line for line in Path(sys.argv[1]).read_text(encoding='utf-8').splitlines() if line.startswith('FOR_THE_PAGE '))[13:])
PICTURES = Path(sys.argv[2])
STUB = '''(() => {
  window.asked = []; window.shut = %d; window.real = 0;         // `real`: this many answers of the key first
  const all = navigator.credentials || (Object.defineProperty(navigator, 'credentials', {value: {}, configurable: true}), navigator.credentials);
  const was = all.get ? all.get.bind(all) : null;
  all.get = (o) => {
    window.asked.push({hints: o.publicKey.hints, allow: o.publicKey.allowCredentials.length, verify: o.publicKey.userVerification, mediation: o.mediation || null, timeout: o.publicKey.timeout});
    if (window.real-- <= 0 && window.shut-- > 0) return new Promise((yes, no) => setTimeout(() => no(new DOMException('shut', 'NotAllowedError')), 300));
    return was(o);
  };
})();'''
failed = []


def check(condition, name):
    print('ok' if condition else 'FAILED', name, flush=True)
    if not condition:
        failed.append(name)


def fresh(browser, shut, locale='en-US'):
    page = browser.new_context(locale=locale, viewport={'width': 1280, 'height': 800}).new_page()
    page.add_init_script(STUB % shut)
    page.back = []                      # the application is not there: what counts is that the browser is sent to it
    page.on('request', lambda request: page.back.append(request.url) if request.url.startswith('https://x.example.com/') else None)
    return page


def came_back(page, seconds=60):
    for _ in range(seconds * 5):
        if page.back:
            return page.back[0]
        page.wait_for_timeout(200)
    return ''


def key_for(page, key):
    cdp = page.context.new_cdp_session(page)
    cdp.send('WebAuthn.enable')
    made = cdp.send('WebAuthn.addVirtualAuthenticator', {'options': {'protocol': 'ctap2', 'transport': 'internal', 'hasResidentKey': True, 'hasUserVerification': True,
                                                                     'isUserVerified': True, 'automaticPresenceSimulation': True}})
    cdp.send('WebAuthn.addCredential', {'authenticatorId': made['authenticatorId'], 'credential': {
        'credentialId': key['id'], 'isResidentCredential': True, 'rpId': 'localhost', 'privateKey': key['key'], 'userHandle': 'dGVzdA==', 'signCount': 1}})


def shows(page, text):
    return page.get_by_text(text, exact=False).locator('visible=true').count() > 0


def drawn(page, tag, pseudo):
    """What the style sheet draws at this place inside the page."""
    return page.evaluate('''([tag, pseudo]) => {
      const find = (root) => { for (const e of root.querySelectorAll('*')) { if (e.matches(tag)) return e; const f = e.shadowRoot && find(e.shadowRoot); if (f) return f; } return null; };
      const e = find(document); return e ? getComputedStyle(e, pseudo).content : null; }''', [tag, pseudo])


def closed(page):
    page.wait_for_function('window.asked.length > 0', timeout=60000)
    page.locator('button.pf-m-primary').wait_for(timeout=20000)


with sync_playwright() as play:
    for kind in ('chromium', 'webkit', 'firefox'):
        browser = getattr(play, kind).launch()
        page = fresh(browser, 99)
        page.goto(START)
        closed(page)
        asked = page.evaluate('window.asked')
        check(len(asked) == 1 and asked[0]['hints'] == ['hybrid'] and asked[0]['allow'] == 0 and asked[0]['verify'] == 'required' and asked[0]['mediation'] is None,
              f'{kind}: the page asks by itself, once, for any passkey, the phone first {asked}')
        page.screenshot(path=PICTURES / f'{kind}-closed.png')
        check(drawn(page, 'ak-empty-state', '::after') == '"Not signed in."' and drawn(page, 'button.pf-m-primary', '::before') == '"Show QR"', f'{kind}: "Not signed in." and "Show QR"')
        check(page.locator('ak-empty-state > span').evaluate('e => getComputedStyle(e).display') == 'none'
              and page.locator('button.pf-m-primary').evaluate('e => getComputedStyle(e).fontSize') == '0px', f'{kind}: authentik\'s own words are not seen')
        check(not shows(page, 'Powered by') and page.locator('ak-locale-select').locator('visible=true').count() == 0, f'{kind}: no "Powered by" and no language choice')
        check(shows(page, 'Use email instead') and shows(page, 'Log in to continue'), f'{kind}: "Use email instead" is there')
        print('  a screen reader gets:', kind, json.dumps(page.locator('ak-flow-executor').aria_snapshot()), flush=True)
        for n in range(2, 6):
            page.locator('button.pf-m-primary').click()
            page.wait_for_function(f'window.asked.length === {n}')
            page.locator('button.pf-m-primary').wait_for()
        check(len(page.evaluate('window.asked')) == 5, f'{kind}: "Show QR" works again and again')
        page.get_by_text('Use email instead').click()
        page.locator('input[name=uidField]').wait_for(timeout=60000)
        page.screenshot(path=PICTURES / f'{kind}-name.png')
        check(not shows(page, 'Use email instead') and not shows(page, 'Powered by') and page.locator('ak-locale-select').locator('visible=true').count() == 0,
              f'{kind}: the page with the name has none of the three lines')
        page.locator('input[name=uidField]').fill('ann@staff.example')
        page.locator('button[type=submit]').click()
        closed(page)
        page.wait_for_timeout(500)
        page.screenshot(path=PICTURES / f'{kind}-name-closed.png')
        check(drawn(page, 'button.pf-m-primary', '::before') == 'none' and shows(page, 'Retry authentication') and shows(page, 'ann@staff.example'),
              f'{kind}: behind the name the passkey step is as before')
        # A browser the business system knows as an outside reader's (P414): their own page, the laptop first, and the same way out.
        page = fresh(browser, 99)
        page.goto(START_OF_A_READER)
        closed(page)
        asked = page.evaluate('window.asked')
        page.wait_for_timeout(500)
        page.screenshot(path=PICTURES / f'{kind}-reader-closed.png')
        check('/outside-reader-signin/' in page.url and len(asked) == 1 and asked[0]['hints'] == ['client-device'] and asked[0]['allow'] == 0 and asked[0]['verify'] == 'required',
              f'{kind}: an outside reader\'s browser asks at once for the laptop\'s own passkey, without a name {asked}')
        check(shows(page, 'Use email instead') and not shows(page, 'Powered by') and page.locator('ak-locale-select').locator('visible=true').count() == 0,
              f'{kind}: "Use email instead" is there too, the other two lines are not')
        page.get_by_text('Use email instead').click()
        page.locator('input[name=uidField]').wait_for(timeout=60000)
        check(True, f'{kind}: and it opens the page with the name')
        if kind == 'chromium':
            reader = fresh(browser, 0)
            key_for(reader, KEY['reader'])
            reader.goto(START_OF_A_READER)
            check('code=' in came_back(reader), 'chromium: with the laptop\'s passkey the outside reader is in without any click')
            staff = fresh(browser, 1)
            key_for(staff, KEY)
            staff.goto(START_OF_A_READER)
            closed(staff)
            staff.get_by_text('Use email instead').click()
            staff.locator('input[name=uidField]').fill('ann@staff.example', timeout=60000)
            staff.locator('button[type=submit]').click()
            closed(staff)                   # the stand-in shuts the window once on every page, so here again
            staff.locator('button.pf-m-primary').click()
            check('code=' in came_back(staff), 'chromium: one of the staff at that browser gets in with "Use email instead"')

            german = fresh(browser, 99, 'de-DE')
            german.goto(START)
            closed(german)
            check(german.evaluate('document.documentElement.lang').startswith('de') and not shows(german, 'authentik'), 'chromium: the language follows the browser, and the line stays away in it')

            page = fresh(browser, 0)
            key_for(page, KEY)
            page.goto(START)
            address = came_back(page)
            check('code=' in address and 'state=s' in address, 'chromium: with a passkey the page signs in without any click')

            page = fresh(browser, 2)
            key_for(page, {**KEY})
            page.goto(START)
            closed(page)
            page.locator('button.pf-m-primary').click()
            page.wait_for_function('window.asked.length === 2')
            page.wait_for_timeout(1000)
            page.locator('button.pf-m-primary').click()
            check('code=' in came_back(page), 'chromium: shut twice, then signed in with "Show QR"')

            unknown = fresh(browser, 99)
            unknown.add_init_script('window.real = 3;')
            key_for(unknown, {**KEY, 'id': 'dW5rbm93bi1rZXktMTIzNA=='})
            unknown.goto(START)
            unknown.wait_for_function('window.asked.length >= 4', timeout=60000)         # authentik asks again by itself after a refused key
            unknown.locator('button.pf-m-primary').wait_for(timeout=20000)
            unknown.wait_for_timeout(2000)
            unknown.screenshot(path=PICTURES / 'chromium-unknown-key.png')
            times = unknown.evaluate('window.asked.length')
            check(times == 4 and drawn(unknown, 'ak-empty-state', '::after') == '"Not signed in."' and not unknown.back,
                  f'chromium: a key nobody has, three times: asked again each time; closed then: "Not signed in.", and it stays quiet ({times})')
        browser.close()
print('PAGE_OK' if not failed else 'PAGE_FAILED', len(failed))
sys.exit(bool(failed))
