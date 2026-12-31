"""Run only: does the second file's editor start on ONLYOFFICE's own image, without our page and plugin? Two files opened one after the other from Drive's list,
twelve times, with the order in which the editor's scripts ran and how many came from the browser's cache. After a failed opening: only its tab is closed
and the file opened again. In four good rounds: what a reload does to what was typed a moment before."""
import json
import sys
import time

sys.argv = [sys.argv[0]]
sys.path.insert(0, 'integrations/onlyoffice')
import versions_trial as v
from playwright.sync_api import sync_playwright

STARTED = "()=>{const m=window.SSE&&SSE.getController('LeftMenu');return !document.getElementById('loading-mask')&&!!(m&&m.api)}"
# the scripts in the order in which they ran; the browser's own record holds 250 lines otherwise
WATCH = """if(/\\/spreadsheeteditor\\//.test(location.href)){performance.setResourceTimingBufferSize(3000);window.__ran=[];
document.addEventListener('load',e=>{if(e.target&&e.target.tagName==='SCRIPT'&&e.target.src)window.__ran.push(e.target.src.replace(/^.*\\/web-apps\\//,'').replace(/\\?.*$/,''))},true)}"""
TOLD = """()=>{const e=performance.getEntriesByType('resource').filter(r=>/\\.js(\\?|$)/.test(r.name)&&/web-apps/.test(r.name));
return {ran:window.__ran||[],scripts:e.length,cached:e.filter(r=>!r.transferSize&&r.decodedBodySize).length,
seconds:e.length?+((Math.max(...e.map(r=>r.responseEnd))-Math.min(...e.map(r=>r.startTime)))/1000).toFixed(2):0,
each:e.length?+(e.reduce((s,r)=>s+r.responseEnd-r.startTime,0)/e.length).toFixed(1):0}}"""
LOOK = ('component/BaseView', 'component/Window', 'view/ExtendedColorDialog', 'component/TextareaField', 'component/HSBColorPicker', 'component/MaskedField',
        'util/utils', 'component/DimensionPicker', 'component/ComboBoxFonts', 'controller/Desktop')


def editors(p):
    return [f for f in p.page.frames if '/spreadsheeteditor/' in f.url]


def started(p, others, seconds=45):
    """The new editor's frame and whether it started."""
    frame, end = None, time.time() + seconds
    while time.time() < end:
        p.rest(.5)
        new = [f for f in editors(p) if f not in others]
        if new:
            frame = new[0]
            try:
                if frame.evaluate(STARTED):
                    return frame, True
            except Exception:
                pass
    return frame, False


def click(p, name):
    where = f'[data-test-resource-name="{name}"]'
    p.until(lambda: p.seen(where + ' >> nth=0'), name + ' is not in the list').locator(where).first.click()


def to_drive(p):
    p.page.click('.ph-ftab-name >> nth=0')


def project(p):
    p.page.goto(v.DESK + '/place_holder#drive')
    p.until(p.drive, 'no Drive').get_by_text('Project one', exact=True).first.click(timeout=60000)


def only_its_tab(p, name):
    """Only the tab of the file that did not start is closed, and the file opened again from the list."""
    try:
        others = editors(p)
        p.page.click(f'[aria-label="Close {name}"]')
        p.rest(2)
        left = editors(p)
        to_drive(p)
        click(p, name)
        print('  its tab closed:', len(left) < len(others), '; opened again:', started(p, left)[1], flush=True)
    except Exception as e:
        print('  its tab closed: could not', str(e)[:300], flush=True)


def reload(p, frame, name, entered):
    """What was typed into the first file a moment before the page is loaded again; `entered`: with Enter, else the cell is still open."""
    word, asked = f'typed{int(time.time())}', []
    try:
        p.page.on('dialog', lambda d: (asked.append(d.type), d.accept()))
        p.page.click(f'.ph-ftab-name:has-text("{name}")')
        p.rest(1)
        p.editor = frame
        p.js("()=>{Asc.editor.asc_findCell('B7');Asc.editor.asc_enableKeyEvents(true)}")
        p.page.keyboard.type(word)
        if entered:
            p.page.keyboard.press('Enter')
        unsaved = p.unsaved()
        p.page.reload()
        p.rest(5)
        came_back = [t[0] for t in p.tabs()]
        project(p)
        click(p, name)
        again, ok = started(p, [], 60)
        if not ok:
            return print('  reload while typing: the file did not start afterwards, nothing learnt', flush=True)
        p.editor = again
        p.rest(8)
        print(f'  reload right after typing ({"with Enter" if entered else "cell still open"}): the browser asked {asked}, unsaved at that moment {unsaved}, tabs after it {came_back}, '
              f'in the file afterwards: {p.cell("B7") == word}', flush=True)
    except Exception as e:
        print('  reload while typing: could not', str(e)[:300], flush=True)


v.OUT.mkdir(exist_ok=True)
v.SITE = v.Site()
v.SITE.people()
bad, good, told = 0, 0, []
with sync_playwright() as play:
    browser = play.chromium.launch(channel='chrome', ignore_default_args=['--disable-popup-blocking'])
    print('browser', browser.version, flush=True)
    for i in range(12):
        name = {n: f'two-{99 - i}-{n}.xlsx' for n in 'ab'}
        for n in 'ab':
            v.SITE.put(name[n], v.t.book())
        p = v.Person(browser)
        p.context.add_init_script(WATCH)
        stacks, said, frames = [], [], {}
        p.page.on('pageerror', lambda e: stacks.append(str(e.stack)[:400]))
        project(p)
        for n in 'ab':
            others = editors(p)
            if n == 'b':
                to_drive(p)
            click(p, name[n])
            frames[n], ok = started(p, others)
            said.append(ok)
            p.rest(3)
            try:
                record = frames[n].evaluate(TOLD)
            except Exception as e:
                record = {'ran': [], 'error': str(e)[:200]}
            places = {x.split('/')[-1]: next((k for k, r in enumerate(record['ran']) if r.endswith(x + '.js')), None) for x in LOOK}
            told.append({'round': i, 'file': n, 'started': ok, 'errors': list(stacks), **record})
            print(f'round {i} {n} started {ok}; scripts {record.get("scripts")}, from the cache {record.get("cached")}, {record.get("seconds")} s in all, {record.get("each")} ms each; place in the order {places}', flush=True)
        if said != [True, True]:
            bad += 1
            print('  where:', stacks[:2], flush=True)
            p.page.screenshot(path=str(v.OUT / f'broken-{i}.png'))
            if said[0]:
                only_its_tab(p, name['b'])
        elif good < 4:
            good += 1
            reload(p, frames['a'], name['a'], good % 2 == 1)
        (v.OUT / 'order.json').write_text(json.dumps(told, indent=1), encoding='utf-8')
        p.context.close()
print('RESULT', bad, 'of 12 rounds had a file that did not start')
