"""Run only: does the second file's editor start? Two files opened one after the other from Drive's list, twelve times."""
import sys, time
sys.argv = [sys.argv[0]]
sys.path.insert(0, 'integrations/onlyoffice')
import versions_trial as v
from playwright.sync_api import sync_playwright
v.OUT.mkdir(exist_ok=True)
v.SITE = v.Site()
v.SITE.people()
bad = 0
with sync_playwright() as play:
    browser = play.chromium.launch(channel='chrome', ignore_default_args=['--disable-popup-blocking'])
    for i in range(12):
        for n in 'ab':
            v.SITE.put(f'two-{i}-{n}.xlsx', v.t.book())
        p = v.Person(browser)
        p.page.goto(v.DESK + '/place_holder#drive')
        f = p.until(p.drive, 'no Drive')
        f.get_by_text('Project one', exact=True).first.click(timeout=60000)
        said = []
        for n in 'ab':
            others, begun = [x for x in p.page.frames if '/spreadsheeteditor/' in x.url], time.time()
            f = p.drive()
            if n == 'b':
                p.page.click('.ph-ftab-name >> nth=0')
            p.until(lambda: p.seen(f'[data-test-resource-name="two-{i}-{n}.xlsx"] >> nth=0'), 'not in the list').locator(f'[data-test-resource-name="two-{i}-{n}.xlsx"]').first.click()
            ok = False
            while time.time() - begun < 45 and not ok:
                p.rest(.5)
                new = [x for x in p.page.frames if x not in others and '/spreadsheeteditor/' in x.url]
                try:
                    ok = bool(new) and new[0].evaluate("()=>{const m=window.SSE&&SSE.getController('LeftMenu');return !document.getElementById('loading-mask')&&!!(m&&m.api)}")
                except Exception:
                    pass
            said.append(ok)
            p.rest(3)
        errors = [e for e in p.failed if e.startswith('error')]
        bad += said != [True, True]
        print('round', i, said, errors, flush=True)
        p.context.close()
print('RESULT', bad, 'of 12 did not start')
