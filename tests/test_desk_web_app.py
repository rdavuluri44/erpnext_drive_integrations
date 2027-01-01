"""P219: the Web app on thin clients, the Desk's side (owner, 10 December 2026).

The thin client's side (the sandboxed web window and its helper on 127.0.0.1:8768) is built separately; these tests
pin the Desk's half of the agreement between the two: the mark, the helper's calls, saving downloads into the
person's own Drive, "Add a file from Drive", the sign-out notice and the settings.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
CODE = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
SCRIPT = re.search(r'<script>\{% raw %\}(.*?)\{% endraw %\}</script>', PAGE, re.S).group(1)
BLOCK = SCRIPT[SCRIPT.index('/* P219 (owner, 10 December 2026): the Web app'):SCRIPT.index('/* P308 (owner, 20 December 2026')]  # P308's LocalSend block follows it
MARK = SCRIPT[SCRIPT.index('const thinClient='):]
MARK = MARK[:MARK.index('\n')]
SETTINGS_DIR = ROOT / 'erpnext_drive_integrations/cloud_integrations/doctype/desk_web_settings'


def load_web_app(singles=None):
    frappe = types.ModuleType('frappe')
    frappe.db = types.SimpleNamespace(get_singles_dict=lambda doctype: dict(singles or {}))
    spec = importlib.util.spec_from_file_location('web_app_p219', ROOT / 'erpnext_drive_integrations/portal/web_app.py')
    module = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {'frappe': frappe}):
        spec.loader.exec_module(module)
    return module, frappe


class Settings(unittest.TestCase):
    """Every setting has a default and a range, is checked on save, and an out-of-range value falls back."""

    def test_defaults_and_ranges(self):
        web_app, _ = load_web_app()
        self.assertEqual({k: v[:3] for k, v in web_app.SETTINGS.items()},
                         {'downloads_check_seconds': (4, 2, 60), 'handover_max_mb': (100, 1, 100)})
        self.assertEqual(web_app.HANDOVER_LIMIT_MB, 100)  # the thin client's own limit per file

    def test_a_save_out_of_range_or_not_a_number_is_refused_with_its_code(self):
        web_app, _ = load_web_app()
        web_app.check({'downloads_check_seconds': 2, 'handover_max_mb': '100'})
        web_app.check({'downloads_check_seconds': None})
        for value, code in ((1, 'web_setting_out_of_range'), (61, 'web_setting_out_of_range'),
                            ('soon', 'web_setting_not_a_number'), (2.5, 'web_setting_not_a_number'),
                            (True, 'web_setting_not_a_number')):
            with self.assertRaises(web_app.SettingError) as caught:
                web_app.check({'downloads_check_seconds': value})
            self.assertEqual(caught.exception.code, code, value)
        with self.assertRaises(web_app.SettingError):
            web_app.check({'handover_max_mb': 101})

    def test_reading_falls_back_key_by_key(self):
        web_app, _ = load_web_app({'downloads_check_seconds': '10', 'handover_max_mb': 500})
        self.assertEqual(web_app.settings(), {'downloads_check_seconds': 10, 'handover_max_mb': 100})
        web_app, _ = load_web_app({})
        self.assertEqual(web_app.settings(), {'downloads_check_seconds': 4, 'handover_max_mb': 100})

    def test_a_site_before_migrate_gets_the_defaults(self):
        web_app, frappe = load_web_app()

        def missing(doctype):
            raise RuntimeError('no such table')
        frappe.db.get_singles_dict = missing
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            self.assertEqual(web_app.settings()['downloads_check_seconds'], 4)

    def test_the_name_on_the_screen_is_on_until_it_is_switched_off(self):
        # nothing stored (a new site, or one whose page is older than the setting) and a value that is not allowed: on, middle
        for stored in ({}, {'handover_max_mb': '50'}, {'name_on_screen': None}, {'name_on_screen': 7}):
            self.assertEqual(load_web_app(stored)[0].name_for_desk('Asha Rao')['strength'], 1, stored)
        for stored in ({'name_on_screen': 0}, {'name_on_screen': '0', 'name_on_screen_strength': 3}):
            self.assertIsNone(load_web_app(stored)[0].name_for_desk('Asha Rao'), stored)
        fields = {f['fieldname']: f.get('default') for f in json.loads((SETTINGS_DIR / 'desk_web_settings.json').read_text(encoding='utf-8'))['fields']}
        self.assertEqual((fields['name_on_screen'], fields['name_on_screen_strength']), ('1', '1'))
        for stored, strength in (({'name_on_screen': 1}, 1), ({'name_on_screen': '1', 'name_on_screen_strength': 3}, 3), ({'name_on_screen': 1, 'name_on_screen_strength': 9}, 1)):
            web_app, _ = load_web_app(stored)
            out = web_app.name_for_desk('A' * 100)
            self.assertEqual((out['name'], out['strength']), ('A' * 60, strength))
            self.assertIsInstance(out['now'], int)
            self.assertIsNone(web_app.name_for_desk(''))
        for bad in ({'name_on_screen_strength': 0}, {'name_on_screen_strength': 4}, {'name_on_screen': 2}):
            with self.assertRaises(web_app.SettingError):
                web_app.check(bad, web_app.NAME_SETTINGS)

    def test_whose_name_stands_on_the_screen(self):
        web_app, frappe = load_web_app()
        asked, employee, record = [], [None], [{'user': 'asha@x', 'signin_name': 'asha'}]

        def get_value(doctype, filters, field):
            asked.append((doctype, filters, field))
            if isinstance(employee[0], Exception):
                raise employee[0]
            return employee[0]
        frappe.db.get_value = get_value
        sso = types.SimpleNamespace(enabled=lambda: True, current_record=lambda: record[0])
        package = types.ModuleType('erpnext_drive_integrations.portal')
        package.sso = sso
        with mock.patch.dict(sys.modules, {'erpnext_drive_integrations.portal': package, 'erpnext_drive_integrations.portal.sso': sso}):
            says = lambda name: web_app.person_on_screen('asha@x', name)
            employee[0] = ' Asha  Rao '
            for own in ('.', 'Ravi Kumar', '', None):
                self.assertEqual(says(own), 'Asha Rao', 'the Employee record, whatever the person calls themselves')
            self.assertEqual(asked[0], ('Employee', {'user_id': 'asha@x', 'status': 'Active'}, 'employee_name'))
            # Owner, 28 December 2026: without a staff record the mail address and nothing else, whatever stands in the account.
            for none in (None, '', RuntimeError('no such table')):
                employee[0] = none
                for own in ('Ravi Kumar', '.', '', None, 'R' * 200):
                    self.assertEqual(says(own), 'asha@x')
            self.assertEqual(web_app.person_on_screen('a' * 90, 'Ravi'), 'a' * 60)
            self.assertEqual([web_app.person_on_screen(u, 'Ravi Kumar', here=False) for u in ('asha@x', 'ravi@x')], ['asha@x', 'ravi@x'])
        self.assertIn('web_app.name_for_desk(web_app.person_on_screen(frappe.session.user, fullname))', CODE)

    def test_a_strength_nobody_chose_becomes_faint_and_a_chosen_one_stays(self):
        path = ROOT / 'erpnext_drive_integrations/portal/patches/name_strength.py'
        changed = lambda field: json.dumps({'changed': [[field, '3', '2']]})
        # as settings_fill._record writes it
        update = lambda more='': json.dumps({'changed': [['name_on_screen_strength', '', '2']], 'updater_reference': {'label': 'by an update' + more}})
        for stored, versions, wanted in (('2', [update()], 1), ('2', [update(' (not the default, because something else applied: Commands)')], 1),
                                         ('2', [update(), changed('name_on_screen_strength')], None), ('2', [], 1), ('2', [changed('handover_max_mb'), None], 1), ('2', [changed('name_on_screen_strength')], None),
                                         ('2', ['not json'], None), ('3', [], None), ('1', [], None), (None, [], None)):
            kept = []
            frappe = types.ModuleType('frappe')
            frappe.db = types.SimpleNamespace(get_singles_dict=lambda _d: {} if stored is None else {'name_on_screen_strength': stored},
                                              set_single_value=lambda *a: kept.append(a))
            frappe.get_all = lambda doctype, **_k: versions
            spec = importlib.util.spec_from_file_location('name_strength', path)
            module = importlib.util.module_from_spec(spec)
            with mock.patch.dict(sys.modules, {'frappe': frappe}):
                spec.loader.exec_module(module)
                module.execute()
            self.assertEqual(kept, [('Desk Web Settings', 'name_on_screen_strength', 1)] if wanted else [], (stored, versions))

    def test_only_people_allowed_the_web_app_get_it(self):
        web_app, frappe = load_web_app()
        with mock.patch.dict(sys.modules, {'frappe': frappe}):
            self.assertIsNone(web_app.for_desk(False))
            self.assertEqual(web_app.for_desk(True)['handover_max_mb'], 100)

    def test_the_screen_is_for_the_admin_logs_changes_and_matches_the_defaults(self):
        web_app, _ = load_web_app()
        screen = json.loads((SETTINGS_DIR / 'desk_web_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(screen['issingle'], 1)
        self.assertEqual(screen['track_changes'], 1)
        self.assertEqual([p['role'] for p in screen['permissions']], ['System Manager'])
        fields = {f['fieldname']: f for f in screen['fields']}
        for key, (default, low, high, _what) in web_app.SETTINGS.items():
            self.assertEqual(fields[key]['fieldtype'], 'Int')
            self.assertEqual(fields[key]['default'], str(default))
            self.assertTrue(fields[key]['description'].startswith(f'{low} to {high}.'), key)

    def test_the_screen_checks_with_the_same_rules(self):
        frappe = types.ModuleType('frappe')
        thrown = []
        frappe.throw = lambda message, title=None: thrown.append(title) or (_ for _ in ()).throw(ValueError(message))
        stored, owner = {}, [False]
        frappe.db = types.SimpleNamespace(get_singles_dict=lambda doctype, cast=True: dict(stored))
        access = types.ModuleType('access')
        access.is_owner = lambda: owner[0]
        model = types.ModuleType('frappe.model')
        document = types.ModuleType('frappe.model.document')

        class Document:
            def get(self, key):
                return getattr(self, key, None)
        document.Document = Document
        web_app, _ = load_web_app()
        package = types.ModuleType('erpnext_drive_integrations.portal')
        package.web_app = web_app
        spec = importlib.util.spec_from_file_location('site_locale_p219', ROOT / 'erpnext_drive_integrations/portal/site_locale.py')
        site_locale = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(site_locale)
        package.site_locale = site_locale
        spec = importlib.util.spec_from_file_location('desk_web_settings_p219', SETTINGS_DIR / 'desk_web_settings.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'frappe': frappe, 'frappe.model': model, 'frappe.model.document': document,
                                           'erpnext_drive_integrations.portal': package,
                                           'erpnext_drive_integrations.portal.web_app': web_app,
                                           'erpnext_drive_integrations.portal.site_locale': site_locale}):
            spec.loader.exec_module(module)
        patch = mock.patch.dict(sys.modules, {'erpnext_drive_integrations.custom_hr.access': access})
        patch.start()
        self.addCleanup(patch.stop)
        doc = module.DeskWebSettings()
        doc.downloads_check_seconds, doc.handover_max_mb = 4, 100
        doc.validate()
        doc.handover_max_mb = 0
        with self.assertRaises(ValueError):
            doc.validate()
        self.assertEqual(thrown, ['web_setting_out_of_range'])
        # the name on the screen: the owner alone, compared with what the database holds
        doc.handover_max_mb = 50
        for held, sent, changes in (({}, (0, 1), True), ({}, (1, 3), True), ({}, (1, 1), False), ({'name_on_screen': '0'}, (1, 1), True),
                                    ({'name_on_screen': '0'}, (0, 1), False), ({'name_on_screen_strength': '3'}, (1, 2), True),
                                    ({'name_on_screen_strength': '3'}, (1, 3), False), ({'name_on_screen_strength': '3'}, (1, None), True)):
            stored.clear()
            stored.update(held)
            doc.name_on_screen, doc.name_on_screen_strength = sent
            owner[0] = True
            doc.validate()
            owner[0], thrown[:] = False, []
            if changes:
                with self.assertRaisesRegex(ValueError, 'Only the owner can change this security setting.'):
                    doc.validate()
            else:
                doc.validate()
            self.assertEqual(thrown, ['owner_only'] * changes, (held, sent))
        screen = json.loads((SETTINGS_DIR / 'desk_web_settings.json').read_text(encoding='utf-8'))
        self.assertEqual(screen['track_changes'], 1, 'every change is kept: who, when, what')


class TheMark(unittest.TestCase):
    """Only a browser the thin client marked calls the helper: on any other PC Chrome would ask the person."""

    def test_the_mark_is_kept_as_agreed_and_survives_sign_out(self):
        self.assertIn("v=q.get('thinclient')", MARK)
        self.assertIn("if(v==='1'){localStorage.setItem('thinclient','1');", MARK)
        # every sign-out sends Clear-Site-Data "storage", which empties localStorage, so a cookie keeps the mark too
        self.assertIn("document.cookie=C+'=1; path=/; max-age=34560000; secure; samesite=lax'", MARK)
        self.assertIn("else if(v==='0'){localStorage.removeItem('thinclient');", MARK)
        self.assertIn("q.delete('thinclient')", MARK)

    def test_the_mark_comes_before_the_deep_link_code_takes_the_address(self):
        self.assertLess(SCRIPT.index('const thinClient='), SCRIPT.index("link=deskLink({path:'/'+location.search"))

    def test_the_mark_survives_the_sign_in(self):
        self.assertIn("get_oauth2_authorize_url('authentik', sso.desk_page())", CODE)

    def test_nothing_calls_the_helper_without_the_mark(self):
        self.assertIn('webGiven=Number.isInteger(W.downloads_check_seconds)', BLOCK)
        self.assertIn('if(wc||(thinClient&&button&&menu&&webGiven)){', BLOCK)
        self.assertIn('if(wc)return wcHost(path,init);', BLOCK)     # the Windows client: never the thin client's address
        # P236's block (Work and Personal, the session log) calls the same helper, also only with the mark.
        self.assertEqual(SCRIPT.count("'http://127.0.0.1:8768'"), 2)
        p236 = SCRIPT[SCRIPT.index('/* P236 (owner, 13 December 2026)'):SCRIPT.index('/* P219 (owner, 10 December 2026)')]
        self.assertLess(p236.index('if(thinClient){'), p236.index("HELP='http://127.0.0.1:8768'"))
        self.assertEqual(re.findall(r"'http://[^']*'", BLOCK), ["'http://127.0.0.1:8768'"])
        self.assertLess(BLOCK.index('(thinClient&&'), BLOCK.index("WEB='http://127.0.0.1:8768'"))

    def test_the_button_is_drawn_only_for_people_allowed_and_starts_hidden(self):
        self.assertRegex(PAGE, r'\{% if web_app %\}<button id="ph-web" type="button"[^>]* hidden>')
        self.assertIn("context.web_app = web_app.for_desk(bool(app_access.visible([{'id': 'web'}])))", CODE)
        self.assertIn('<script id="ph-web-data" type="application/json">{{ (web_app or {}) | tojson }}</script>', PAGE)
        self.assertIn("button.hidden=!state.available", BLOCK)


class TheHelper(unittest.TestCase):
    """The calls are exactly the agreed ones, with the start's token."""

    def test_only_the_agreed_calls(self):
        calls = set(re.findall(r"'(/web/[a-z-]+)", BLOCK))
        self.assertEqual(calls, {'/web/status', '/web/show', '/web/hide', '/web/top', '/web/handover', '/web/downloads',
                                 '/web/delete-unsaved', '/web/end'})
        self.assertIn("'/web/downloads/'+encodeURIComponent(f.id)+'/saved'", BLOCK)
        self.assertIn("helper('/web/handover?name='+encodeURIComponent(name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:d.buffer})", BLOCK)
        self.assertNotIn('/web/desk', BLOCK)

    def test_every_call_carries_the_token_and_no_cookies(self):
        self.assertIn("const t=window.thinclientWebToken;", BLOCK)
        self.assertIn("{'X-Thinclient-Web-Token':t}", BLOCK)
        self.assertEqual(BLOCK.count('fetch(WEB+'), 2)  # helper() and the end of the session
        self.assertIn("credentials:'omit'},init||{},{headers:headers((init||{}).headers)})", BLOCK)
        self.assertIn("keepalive:!!keep,headers:headers()", BLOCK)

    def test_a_site_s_icon_is_only_an_inline_picture_and_names_are_text(self):
        self.assertIn(r"/^data:image\/(png|jpeg|gif|webp|svg\+xml)[;,]/.test(s.icon)", BLOCK)
        self.assertNotIn('innerHTML', BLOCK)
        self.assertIn('t.textContent=s.name.slice(0,80)', BLOCK)


PROBE_STUBS = r"""
const calls=[],listeners={},observers=[],pops=[{hidden:true}],dialogs=[];let dpr=1.25,bottom=45;
const window={get devicePixelRatio(){return dpr;}};
const $=id=>({getBoundingClientRect:()=>({bottom})});
const document={querySelectorAll:()=>[...pops,...dialogs.filter(d=>d.open)],body:{}};
const attrs={};const button={setAttribute:(k,v)=>{attrs[k]=v;},removeAttribute:k=>{delete attrs[k];},
 addEventListener:(type,fn,capture)=>{listeners['button-'+type+(capture?'-capture':'')]=fn;}};
const strip={querySelectorAll:()=>[]};const markStatus=()=>{};const closePops=()=>{pops[0].hidden=true;};
const post=(path,data)=>{calls.push(data===undefined?[path]:[path,data]);return Promise.resolve({ok:true});};
const say=()=>{};const state={open:false};const appShown=[];
class MutationObserver{constructor(fn){observers.push(fn);}observe(){}}
const addEventListener=(type,fn)=>{listeners[type]=fn;};
let current=false,sent=false,openedAt=0,firstLook=true;const helpCover={on:()=>false};const wcWeb=null,thinClient=false,appSwitchModel=()=>({});
"""

PROBE_RUN = r"""
const click=()=>{let stopped=false;listeners['button-click-capture']({stopImmediatePropagation:()=>{stopped=true;}});return stopped;};
const tick=()=>{for(const o of observers)o();};
(async()=>{
const out={};
out.firstClickStopsTheMenu=click();await null;
out.afterWeb=calls.splice(0);out.marked=attrs['aria-current'];
out.secondClickOpensTheMenu=!click();pops[0].hidden=false;tick();out.menuOpen=calls.splice(0);
pops[0].hidden=true;tick();out.menuClosed=calls.splice(0);
dialogs.push({open:true});tick();out.dialog=calls.splice(0);dialogs[0].open=false;tick();out.dialogClosed=calls.splice(0);
tick();out.nothingChanged=calls.splice(0);
dpr=2;listeners.resize();out.resized=calls.splice(0);
appShown[0]('drive');out.otherApp=calls.splice(0);out.unmarked=attrs['aria-current']===undefined;
pops[0].hidden=false;tick();pops[0].hidden=true;tick();out.menuWhileHidden=calls.splice(0);
click();await null;out.webAgain=calls.splice(0);
console.log(JSON.stringify(out));})();
"""


class WebBelowTheDeskBar(unittest.TestCase):
    """P231 (owner, 12 December 2026): the web window opens below the Desk bar like any other app."""

    def part(self):
        return BLOCK[BLOCK.index('const barTop='):BLOCK.index("addEventListener('resize'")]

    def test_the_button_shows_the_window_and_is_marked_as_the_app_in_front(self):
        self.assertIn("button.addEventListener('click',e=>{if(!current){e.stopImmediatePropagation();void openWeb('');}},true);", BLOCK)
        self.assertIn("button.setAttribute('aria-current','page')", BLOCK)
        self.assertIn('#ph-top #ph-web[aria-current=page]{background:var(--ph-hover);box-shadow:inset 0 -2px 0 var(--ph-accent)}', PAGE)
        self.assertNotIn('ph-web-open', PAGE)            # no "Open the web browser": the button itself opens it
        self.assertIn("post('/web/show',Object.assign(site?{site}:{},{top:barTop()}))", BLOCK)

    def test_every_other_app_hides_it(self):
        self.assertIn('const appShown=[];\nfunction show(id,push=true){', SCRIPT)
        self.assertIn("for(const h of appShown)try{h(id);}catch(_){}}", SCRIPT)
        self.assertIn('appShown.push(()=>{if(!current)return;current=false;mark(false);place();});', BLOCK)

    def test_the_bar_height_is_measured_in_screen_pixels(self):
        self.assertIn("const barTop=()=>Math.ceil(Math.max(1,$('ph-top').getBoundingClientRect().bottom)*(window.devicePixelRatio||1));", BLOCK)

    def test_desk_menus_and_dialogs_are_never_under_the_web_window(self):
        self.assertIn("const openNow=()=>[...document.querySelectorAll('.ph-pop,.ph-test-refresh,#ph-switcher,#ph-tabswitch,dialog[open]')].filter(e=>!e.hidden),covered=()=>openNow().length>0;", BLOCK)
        self.assertIn("new MutationObserver(()=>place()).observe(document.body,{subtree:true,attributes:true,attributeFilter:['hidden','open']});", BLOCK)

    def test_the_web_window_ending_by_itself_brings_back_the_app_it_covered(self):
        self.assertIn('if(current&&!state.open&&Date.now()-openedAt>5000){current=false;sent=false;mark(false);show(fromHash().id,false);}', BLOCK)
        self.assertLess(BLOCK.index('let current=false,sent=false,openedAt=0,firstLook=true;'), BLOCK.index('async function look()'))
        # a reload while the web window shows: taken as the app in front, at the first look only
        self.assertIn('else if(first&&!current&&state.open&&s?.shown===true&&!covered()){current=true;sent=true;mark(true);}', BLOCK)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_calls_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(PROBE_STUBS + self.part() + "addEventListener('resize',()=>{if(sent)place(true);});" +
                            PROBE_RUN, encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:600])
        out = json.loads(done.stdout)
        show = lambda top: [['/web/show', {'top': top}]]  # noqa: E731
        self.assertTrue(out['firstClickStopsTheMenu'])
        self.assertEqual(out['afterWeb'], show(57))          # 45 CSS px x 1.25, rounded up
        self.assertEqual(out['marked'], 'page')
        self.assertTrue(out['secondClickOpensTheMenu'])
        self.assertEqual(out['menuOpen'], [['/web/hide']])
        self.assertEqual(out['menuClosed'], show(57))
        self.assertEqual(out['dialog'], [['/web/hide']])
        self.assertEqual(out['dialogClosed'], show(57))
        self.assertEqual(out['nothingChanged'], [])
        self.assertEqual(out['resized'], show(90))
        self.assertEqual(out['otherApp'], [['/web/hide']])
        self.assertTrue(out['unmarked'])
        self.assertEqual(out['menuWhileHidden'], [])          # a Desk menu over another app: no call at all
        self.assertEqual(out['webAgain'], show(90))


class Downloads(unittest.TestCase):
    """Saved at once into the person's own Drive; marked saved only after Drive said so; tried again on failure."""

    def test_saved_by_the_drive_page_with_the_persons_own_sign_in(self):
        self.assertIn("toDrive('save-download',{name,buffer},[buffer],120000)", BLOCK)
        self.assertIn("frame.contentWindow.postMessage(Object.assign({source:'cloud-desk',type,id},data),DRIVE,moved||[])", BLOCK)
        self.assertIn("if(e.origin!==DRIVE||e.data?.source!=='cloud-session'||![...frames.values()].some(f=>f.contentWindow===e.source))return;", BLOCK)

    def test_marked_saved_only_after_drive_said_ok_and_never_sent_twice(self):
        body = BLOCK[BLOCK.index('function save(f)'):]
        self.assertLess(body.index('if(!d.ok)return failed('), body.index("/saved'"))
        self.assertIn('if(!stored.has(f.id)){', body)
        self.assertIn('stored.add(f.id)', body)

    def test_a_failure_stays_unsaved_and_is_tried_again_later(self):
        self.assertIn('later.set(f.id,Date.now()+Math.min(EVERY*2**n,300000))', BLOCK)
        self.assertIn("say('Saved to Drive → Downloads: '", BLOCK)

    def test_slowed_timers_do_not_stop_saving(self):
        # a browser may slow the timers of the Desk while the web window is in front
        self.assertIn("addEventListener('focus',()=>void tick(true))", BLOCK)
        self.assertIn("document.addEventListener('visibilitychange',()=>{if(!document.hidden)void tick(true);})", BLOCK)
        self.assertIn('timer=setTimeout(()=>void tick(),up?EVERY:(started||++misses>12?30000:5000))', BLOCK)
        self.assertIn('if(running)return running;', BLOCK)

    def test_the_interval_is_the_setting_within_its_range(self):
        self.assertIn('EVERY=Math.max(2,Math.min(60,W.downloads_check_seconds||4))*1000', BLOCK)
        self.assertIn('MAX=Math.max(1,Math.min(100,Number(W.handover_max_mb)||100))*MB', BLOCK)


class AddFromDrive(unittest.TestCase):
    def test_the_desk_refuses_a_file_over_the_limit_before_reading_it(self):
        body = BLOCK[BLOCK.index('async function handOver'):]
        self.assertLess(body.index('>MAX)'), body.index("toDrive('web-file'"))
        self.assertIn("{space:it.space,path:it.path,max:MAX}", body)
        self.assertIn(r".replace(/[\/\\\u0000-\u001f]/g,'_').replace(/^\.+/,'')", body)

    def test_drive_answers_with_the_persons_own_sign_in_inside_one_space(self):
        part = DRIVE[DRIVE.index('/* P219:'):]
        part = part[:part.index("addEventListener('message',e=>{if(e.origin!==DESK||e.source!==window.parent")]
        self.assertEqual(part.count('const t=token();if(!t)return done(false,{reason:\'signed-out\'})'), 2)
        self.assertIn("fetch('/graph/v1.0/me/drives',{headers:auth})", part)
        self.assertIn("s.driveType==='personal'||s.driveType==='project'", part)
        self.assertIn("method:'PROPFIND'", part)
        self.assertIn("reason:'too-large'", part)
        self.assertIn('Math.min(Number(d.max)||0,104857600)', part)
        for verb in ("'PUT'", "'DELETE'", "'MOVE'", "'MKCOL'"):
            self.assertNotIn(verb, part)  # reading only
        self.assertIn("if(d.type==='web-files')void webFiles(d);else if(d.type==='web-file')void webFile(d);", DRIVE)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_a_path_cannot_leave_its_space(self):
        part = DRIVE[DRIVE.index('const SPACE_ID='):DRIVE.index('const webDav=')]
        probe = part + (
            "const out=[webPath('a/b'),webPath('/a//b/'),webPath('a/../b'),webPath('..'),webPath('a\\\\b'),"
            "webPath('a\\u0000'),webPath(''),SPACE_ID.test('storage-users-1$abc!def'),SPACE_ID.test('a/b'),"
            "SPACE_ID.test('../x')];console.log(JSON.stringify(out));")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(probe, encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:400])
        self.assertEqual(json.loads(done.stdout), [['a', 'b'], ['a', 'b'], None, None, None, None, [], True, False, False])


class SignOut(unittest.TestCase):
    """Only downloads not saved yet; Save is the default; Delete asks twice; Stay (and Escape) keeps the session."""

    def test_the_notice_comes_before_the_applications_are_asked_and_can_stop_the_sign_out(self):
        self.assertIn("for(const check of signoutChecks)if(!(await check()))return;const dirty=await askUnsaved(),", SCRIPT)
        self.assertIn('signoutChecks.push(async()=>{', BLOCK)
        self.assertIn("if(c==='stay')return false;", BLOCK)

    def test_save_is_preselected_and_delete_needs_a_second_yes(self):
        dialog = re.search(r'<dialog id="ph-web-leave".*?</dialog>', PAGE, re.S).group(0)
        self.assertIn('<button type="button" data-choice="save" class="ph-main" autofocus>Save to my Drive → Downloads</button>', dialog)
        self.assertIn('<button type="button" data-choice="stay">Stay signed in</button>', dialog)
        self.assertIn('<div class="ph-actions" id="ph-web-leave-confirm" hidden>', dialog)
        self.assertIn('data-choice="delete-confirmed"', dialog)
        # the first Delete only shows the question; the helper is told only after "Yes, delete them"
        self.assertIn("if(c==='delete'){askRow.hidden=true;sure.hidden=false;", BLOCK)
        self.assertEqual(BLOCK.count("post('/web/delete-unsaved')"), 1)
        self.assertIn("if(c==='delete-confirmed'){busy(true,'Deleting…');try{await post('/web/delete-unsaved')", BLOCK)
        self.assertIn("leaveBox.addEventListener('cancel',e=>{e.preventDefault();if(choose&&!leaveBox.querySelector('button:disabled'))choose('stay');});", BLOCK)

    def test_only_the_unsaved_ones_are_shown_and_a_failed_save_is_offered_again(self):
        # a last try to save first, bounded, so the notice lists only what is still not saved
        self.assertIn('await Promise.race([Promise.all(state.unsaved.map(f=>save(f))),new Promise(r=>setTimeout(r,15000))]);', BLOCK)
        self.assertIn('listed=state.unsaved;', BLOCK)
        self.assertIn('while(listed.length){', BLOCK)
        self.assertIn('await look();listed=state.unsaved;}return true;', BLOCK)

    def test_the_web_session_ends_when_the_sign_out_goes_ahead(self):
        self.assertIn('const leave=()=>{if(leaving)return;for(const h of signoutEnds)try{h();}catch(_){}leaving=new Set();', SCRIPT)
        self.assertIn('signoutEnds.push(()=>end(false));', BLOCK)
        self.assertIn("addEventListener('pagehide',()=>{if(window.__cloudSigningOut||window.__cloudSessionEnded)end(true);});", BLOCK)


TOKEN_PROBE = r"""
const listeners={},timers=[],looks=[];const window={};
const addEventListener=(t,f)=>{(listeners[t]=listeners[t]||[]).push(f);};
const document={hidden:false,addEventListener(){}};
const setTimeout=(f,ms)=>{timers.push([f,ms]);return timers.length;};const clearTimeout=()=>{};
const look=async()=>{looks.push(window.thinclientWebToken||null);return !!window.thinclientWebToken;};
const sweep=async()=>{};const manifest=new Map();const frameFor=()=>{};const mayLoad=async()=>true;const EVERY=4000;
const settle=async()=>{for(let i=0;i<20;i++)await null;};
"""


class WebButtonAtSignIn(unittest.TestCase):
    """P263 (owner, 15 December 2026): the Web button shows at sign-in, not only after a click on the bar."""

    def part(self):
        start = BLOCK.index('let timer=0,running=null')
        end = BLOCK.index("void tokenReady().then(()=>tick());") + len("void tokenReady().then(()=>tick());")
        return BLOCK[start:end]

    def run_probe(self, scenario):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(TOKEN_PROBE + self.part() + '\n(async()=>{' + scenario + '})();', encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:600])
        return json.loads(done.stdout)

    def test_the_first_look_waits_for_the_token(self):
        self.assertLess(BLOCK.index('const tokenReady='), BLOCK.index('void tokenReady().then(()=>tick());'))
        self.assertNotIn('void tick();', BLOCK)          # no look before the token (the helper refuses it)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_token_s_arrival_looks_at_once_and_only_once(self):
        out = self.run_probe(
            "await settle();const before=looks.slice();"
            "window.thinclientWebToken='t';for(const f of listeners['thinclient-web-token'])f();await settle();"
            "console.log(JSON.stringify({before,looks,next:timers.map(t=>t[1])}));")
        self.assertEqual(out['before'], [])              # nothing asked before the token
        self.assertEqual(out['looks'], ['t'])            # one look, with the token
        self.assertIn(4000, out['next'])                 # then the usual interval

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_without_a_token_it_looks_after_five_seconds_and_again_soon(self):
        out = self.run_probe(
            "await settle();timers.shift()[0]();await settle();"
            "console.log(JSON.stringify({looks,next:timers.map(t=>t[1])}));")
        self.assertEqual(out['looks'], [None])
        self.assertEqual(out['next'], [5000])            # not 30 seconds: until the first answer, every five

    def test_a_button_that_appears_later_gets_the_strip_s_arrows(self):
        self.assertIn("new MutationObserver(edges).observe(strip,{subtree:true,childList:true,attributes:true,"
                      "attributeFilter:['hidden']});edges();}", SCRIPT)


class WholeScript(unittest.TestCase):
    def test_the_block_sits_inside_the_page_function_before_p190(self):
        self.assertLess(SCRIPT.index('/* P219 (owner'), SCRIPT.index('/* P190:'))
        self.assertTrue(SCRIPT.rstrip().endswith('})();'))

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_the_page_script_and_the_drive_script_parse(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in (('desk.js', SCRIPT), ('drive.js', DRIVE)):
                path = Path(folder) / name
                path.write_text(text, encoding='utf-8')
                done = subprocess.run(['node', '--check', str(path)], capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr[:400])



class DownloadHelperOnlyOnThinClients(unittest.TestCase):
    """P190 (owner, 11 December 2026): the Desk calls the thin client's download helper only in a marked browser."""

    def test_the_download_block_runs_only_when_the_browser_is_marked(self):
        start = SCRIPT.index('/* P190: downloads on a thin client.')
        block = SCRIPT[start:]
        self.assertIn("if(thinClient){const HELPER='http://127.0.0.1:8765'", block)
        self.assertLess(SCRIPT.index('const thinClient='), start)
        # No call to the helper outside the guarded block.
        self.assertEqual(SCRIPT.count('127.0.0.1:8765'), 1)

if __name__ == '__main__':
    unittest.main()
