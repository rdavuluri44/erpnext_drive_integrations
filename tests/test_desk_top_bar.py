"""P111: the Desk's always-visible top bar, and what the applications do inside the Desk (P114, P115).

From the left: the brand icon (full screen), the applications in a strip that scrolls inside its own space, on
the test site the refresh button, then search, notifications and the person's button with About, font size, mode
and Sign out. Search and notifications are universal: the Desk asks the business system itself and every other
application through its own page. These tests pin the page, the protocol both sides speak, and the rules each
application applies inside the Desk, so one side cannot change without the other.
"""
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / 'erpnext_drive_integrations/www/place_holder.html').read_text(encoding='utf-8')
CODE = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
DESK_API = (ROOT / 'erpnext_drive_integrations/portal/desk.py').read_text(encoding='utf-8')
ERP = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
DRIVE = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
DMS = (ROOT / 'integrations/dms/cloud_session/session.js').read_text(encoding='utf-8')
BAR = re.search(r'<header id="ph-top".*?</header>', PAGE, re.S).group(0)
MENU = re.search(r'<div id="ph-user-menu".*?</div><dialog', PAGE, re.S).group(0)
ABOUT = re.search(r'<dialog id="ph-about".*?</dialog>', PAGE, re.S).group(0)
SCRIPT = re.search(r"<script>\{% raw %\}\n\(\(\)=>\{'use strict';(.*?)\}\)\(\);\{% endraw %\}</script>", PAGE, re.S).group(1)
DRIVE_DESK = DRIVE[DRIVE.index('window.__cloudDriveDesk'):]
MAIL = (ROOT / 'integrations/mail/overlay/components/cloud-session-guard.tsx').read_text(encoding='utf-8')
MAIL_DESK = MAIL[MAIL.index('// P116:'):]
DMS_DESK = DMS[DMS.index('window.__cloudDmsDesk'):]


class TheBar(unittest.TestCase):
    def test_order_from_left_to_right(self):
        order = [BAR.index('id="%s"' % name) for name in
                 ('ph-home', 'ph-apps', 'ph-desk-tools', 'ph-refresh-toggle', 'ph-user')]
        self.assertEqual(order, sorted(order))

    def test_it_is_always_visible_and_the_applications_start_below_it(self):
        self.assertIn('#ph-top{position:fixed;inset:0 0 auto 0;height:var(--ph-bar);', PAGE)
        self.assertIn('#ph-frames{display:none;position:fixed;inset:var(--ph-bar) 0 0 0;', PAGE)
        self.assertNotRegex(PAGE, r'\.ph-active #ph-top\{[^}]*display:none')
        for rule in ('.ph-active #ph-frames{display:block}', '.ph-frame{display:block;border:0;width:100%;height:100%}',
                     '.sr-only{position:absolute;', '[hidden]{display:none!important}'):
            self.assertIn(rule, PAGE, rule)

    def test_the_auto_hiding_menu_is_gone(self):
        for old in ('ph-edge', 'ph-sidebar', 'ph-shade', 'ph-menu-open', 'ph-two-cols', 'id="ph-bar"'):
            self.assertNotIn(old, PAGE, old)

    def test_the_applications_scroll_inside_their_own_space(self):
        rule = re.search(r'#ph-apps\{([^}]*)\}', PAGE).group(1)
        self.assertIn('flex:1 1 auto;min-width:0', rule)
        self.assertIn('overflow-x:auto', rule)
        self.assertIn("strip.addEventListener('wheel'", SCRIPT)

    def test_the_brand_icon_is_the_home_button(self):
        # Owner, 29 November 2026: the brand icon minimises every application and shows the Desk's home; there is
        # no full-screen button any more, no bell and no second home icon.
        self.assertIn('<a href="/place_holder" id="ph-home" title="Home" aria-label="Home">'
                      '<img src="{{ entity_logo | e }}" alt=""><b hidden></b></a><div id="ph-status" role="group"', BAR)
        self.assertIn("$('ph-home').addEventListener('click',e=>{if(!plain(e))return;e.preventDefault();const there=", SCRIPT)
        for gone in ('ph-fullscreen', 'requestFullscreen', 'ph-bell', 'ph-notes', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11l8-7 8 7"/>'):
            self.assertNotIn(gone, PAGE, gone)

    def test_the_refresh_button_exists_on_the_test_site_only(self):
        self.assertRegex(BAR, r'\{% if test_refresh_enabled %\}<button id="ph-refresh-toggle"[^>]*>.*?</button>\{% endif %\}')
        self.assertRegex(PAGE, r'\{% if test_refresh_enabled %\}<section id="ph-test-refresh"')

    def test_the_person_button_is_squarish_and_shows_the_initial(self):
        self.assertIn('>{{ user_short[:1] | e }}</button>', BAR)
        rule = re.search(r'#ph-top #ph-user\{([^}]*)\}', PAGE).group(1)
        self.assertIn('width:32px;height:32px;border-radius:7px', rule)
        # owner, 4 December 2026: in the same plain style as the other icons, the initial inside a thin ring
        self.assertIn('background:transparent;color:inherit', rule)
        self.assertIn('#ph-top #ph-user::before{content:"";position:absolute;inset:5px;border:1.6px solid currentColor;border-radius:50%}', PAGE)

    def test_its_menu_has_about_font_size_mode_and_the_ways_out(self):
        self.assertEqual(re.findall(r'<button class="ph-row" id="([a-z-]+)"', MENU), ['ph-help-open', 'ph-about-open', 'ph-shortcuts-open', 'ph-put-away', 'ph-lock', 'ph-signout', 'ph-switch-off'])
        self.assertEqual(re.findall(r'data-font="([0-9.]+)"', MENU), ['0.9', '1', '1.15'])
        self.assertEqual(re.findall(r'data-theme-choice="([a-z]+)"', MENU), ['light', 'dark', 'auto'])
        self.assertLess(MENU.index('data-theme-choice'), MENU.index('id="ph-signout"'))

    def test_font_size_and_mode_are_kept_in_the_browser_and_told_to_every_application(self):
        self.assertIn("localStorage.setItem('cloud-desk-look',JSON.stringify(look))", SCRIPT)
        # The site's locale region rides along (owner, 22 December 2026; tests/test_site_locale.py).
        self.assertIn("tell(f,'look',Object.assign({font:look.font,theme:look.theme,dark:dark(),colour:look.colour},REGION?{region:REGION}:{}))", SCRIPT)
        # an application may start listening a moment after its page has loaded (found on the test site)
        self.assertIn("sendLook(frame);for(const ms of[1500,5000,12000])setTimeout(()=>sendLook(frame),ms);});", SCRIPT)
        self.assertIn("new MutationObserver(hold).observe(document.documentElement,{attributes:true,attributeFilter:['data-bs-theme']})", DMS_DESK)
        for app in (ERP, DRIVE_DESK, DMS_DESK):
            self.assertIn("'look'", app)
            self.assertIn('[0.9,1,1.15].includes(' if app is not ERP else '[0.9, 1, 1.15].includes(', app)


class About(unittest.TestCase):
    def test_the_unformat_mark_is_written_in_the_page_not_read_from_the_assets(self):
        self.assertIn('aria-label="Unformat"', ABOUT)
        self.assertIn('<rect width="64" height="64" rx="14" fill="#1F3A5F"/>', ABOUT)
        self.assertNotIn('/assets/', ABOUT)
        self.assertNotIn('<img', ABOUT)
        self.assertNotIn('entity_logo', ABOUT)

    def test_it_names_our_application_as_the_business_system_installs_it(self):
        self.assertIn("OURS = 'erpnext_drive_integrations'", DESK_API)
        package = (ROOT / 'erpnext_drive_integrations/__init__.py').read_text(encoding='utf-8')
        self.assertIn('__repository__ = "https://github.com/rdavuluri44/erpnext_drive_integrations"', package)
        self.assertIn('from erpnext_drive_integrations import __repository__ as REPOSITORY', DESK_API)
        self.assertIn("context.app_name = 'erpnext_drive_integrations'", CODE)
        self.assertIn("context.app_repository = getattr(ours, '__repository__', '')", CODE)
        self.assertIn('<strong id="ph-about-name">{{ app_name | e }}</strong>', ABOUT)
        self.assertIn('href="{{ app_repository | e }}" target="_blank" rel="noopener noreferrer"', ABOUT)
        self.assertIn('Source on GitHub', ABOUT)

    def test_versions_are_read_when_it_opens_and_written_as_text(self):
        self.assertIn("call('erpnext_drive_integrations.portal.desk.about')", SCRIPT)
        self.assertIn('a.textContent=name;b.textContent=version;', SCRIPT)
        self.assertNotIn('innerHTML', SCRIPT)
        self.assertIn("@frappe.whitelist(methods=['GET'])\ndef about():", DESK_API)
        self.assertIn('frappe.get_installed_apps() if app != OURS', DESK_API)

    def test_the_other_applications_come_from_the_versions_we_pin(self):
        spec = importlib.util.spec_from_file_location('about_components', ROOT / 'tools/about_components.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        packaged = json.loads((ROOT / 'erpnext_drive_integrations/portal/components.json').read_text(encoding='utf-8'))
        self.assertEqual(packaged, tool.components(), 'run tools/about_components.py')
        names = [row['name'] for row in packaged['components']]
        for name in ('ownCloud Infinite Scale', 'ONLYOFFICE Docs', 'Stalwart', 'Paperless-ngx', 'authentik', 'Synapse'):
            self.assertIn(name, names)
        self.assertTrue(all(row['version'] for row in packaged['components']))


class UniversalSearchAndNotifications(unittest.TestCase):
    def test_each_application_keeps_its_own_search_and_the_desk_has_no_box(self):
        # Owner, 30 November 2026: "each app uses specialized search parameters ... put back the apps's one search".
        for gone in ('ph-search', 'ph-results', 'runFind', "tell(f,'find'"):
            self.assertNotIn(gone, PAGE, gone)
        # a page still says when it is ready, and the chosen mode is sent to it then
        self.assertIn("if(e.data?.source==='cloud-session'&&e.data.type==='ready'){const id=idOf(e.source);if(id){sendLook(frames.get(id));if(e.data.signedIn!==false)uncover(id);}return;}", SCRIPT)
        self.assertIn("call('erpnext_drive_integrations.portal.desk.notifications')", SCRIPT)

    def test_answers_are_taken_only_from_our_own_frames(self):
        self.assertIn("if((!trusted.has(e.origin)&&e.origin!==location.origin)||(![...frames.values()].some(f=>f.contentWindow===e.source)&&![...tabFrames].some(f=>f.contentWindow===e.source)))return;", SCRIPT)
        self.assertIn("for(const a of apps)if(a.id==='chat'){try{trusted.add(new URL(a.url).origin);}catch(_){}}", SCRIPT)
        self.assertIn("f.contentWindow.postMessage(Object.assign({source:'cloud-desk',type},extra||{}),o)", SCRIPT)
        self.assertNotIn(",'*')", SCRIPT)

    def test_an_application_loaded_in_the_background_never_takes_the_person_away(self):
        # 28 November 2026, on the test site: searching loaded Mail hidden, Mail asked to sign in, and the Desk
        # left for the sign-in page. Mail's sign-in is honoured only while Mail is the application shown; since 29 December
        # 2026 Mail signs in inside its own frame, so what it asks for here is always a press on its button.
        self.assertIn("if(idOf(e.source)==='mail'&&!frames.get('mail').hidden)signInMail(e.data.url);return;}", SCRIPT)

    def test_a_result_opens_only_a_path_of_that_application(self):
        self.assertIn(r"/^\/(?!\/)[^\s\\]*$/.test(path)", SCRIPT)
        self.assertIn("return u.origin===new URL(app.url,location.href).origin?u.href:'';", SCRIPT)
        for app in (DRIVE_DESK, DMS_DESK):
            self.assertIn(r"d.type==='open'&&typeof d.path==='string'&&/^\/(?!\/)[^\s\\]*$/.test(d.path)", app)

    def test_drive_and_the_dms_answer_search_with_the_persons_own_session(self):
        self.assertIn("reply('search-results',{round,items})", DRIVE_DESK)
        self.assertIn("fetch('/remote.php/dav/spaces/',{method:'REPORT',headers:{...ASKED,Authorization:'Bearer '+t", DRIVE_DESK)
        self.assertIn("reply('search-results',{round,items})", DMS_DESK)
        self.assertIn("fetch('/api/documents/?page_size=8&query='+encodeURIComponent(text),{credentials:'same-origin'", DMS_DESK)
        for app in (DRIVE_DESK, DMS_DESK):
            self.assertIn("if(e.origin!==DESK||e.source!==window.parent||e.data?.source!=='cloud-desk')return;", app)
            self.assertIn("window.parent.postMessage(Object.assign({source:'cloud-session',type},extra),DESK)", app)

    def test_both_answer_the_notification_question(self):
        self.assertIn("/ocs/v2.php/apps/notifications/api/v1/notifications?format=json", DRIVE_DESK)
        self.assertIn("reply('notifications',{items})", DRIVE_DESK)
        self.assertIn("reply('notifications',{items:[]})", DMS_DESK)

    def test_the_business_systems_notifications_are_the_persons_own_unread_ones(self):
        self.assertIn("filters={'for_user': user, 'read': 0}", DESK_API)
        self.assertIn("if user == 'Guest':", DESK_API)
        self.assertIn('strip_html(row.subject', DESK_API)


class DeepLinks(unittest.TestCase):
    def test_an_address_may_name_an_application_and_a_path_inside_it(self):
        self.assertIn("const fromHash=()=>{const h=location.hash.slice(1),i=h.indexOf(':');", SCRIPT)
        # one rule for every address, tested in tests/test_desk_keys.py (P198, 25 December 2026)
        self.assertIn("link=deskLink({path:'/'+location.search+location.hash},apps,location.origin);if(link){first.id=link.id;if(fileLink(link.path))setTimeout(()=>archiveOpen(link.path),0);else if(link.href)pendingOpen={id:link.id,path:link.href};}", SCRIPT)



class OnlyInsideTheDesk(unittest.TestCase):
    """P112: a person's page visit to an application's own address is sent to the Desk; programs are not."""
    HOSTS = {'erp': 'erp.example.net', 'drive': 'drive.example.net', 'office': 'office.example.net',
             'mail': 'mail.example.net', 'dms': 'dms.example.net', 'respond': 'respond.example.net',
             'sso': 'sso.example.net'}

    def routes(self, **extra):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('needs PyYAML, as the ingress renderer does')
        import sys
        sys.path.insert(0, str(ROOT / 'tools'))
        try:
            from prepare_ingress import prepare
        finally:
            sys.path.pop(0)
        return prepare(ROOT, dict({'hosts': self.HOSTS, 'ingress_prefix': 'isolated'}, **extra))['http']

    def test_only_a_browsers_page_visit_is_redirected(self):
        http = self.routes()
        for name in ('drive', 'dms', 'mail', 'erp'):
            router = http['routers']['isolated-desk-only-' + name]
            self.assertIn('Method(`GET`) && Header(`Sec-Fetch-Dest`, `document`)', router['rule'])
            self.assertEqual(router['service'], 'noop@internal')
            self.assertEqual(router['middlewares'][0], 'isolated-desk-only-' + name)

    def test_drives_file_picker_window_is_never_sent_into_the_desk(self):
        # Mail's "Files" button opens Drive in embed mode as a window of its own (found by acts-d1, 30 November 2026)
        rule = self.routes()['routers']['isolated-desk-only-drive']['rule']
        self.assertTrue(rule.endswith(' && !Query(`embed`, `true`))'), rule)
        self.assertNotIn('Query(`embed`', self.routes()['routers']['isolated-desk-only-dms']['rule'])

    def test_the_desk_opens_the_same_place(self):
        http = self.routes()
        drive = http['middlewares']['isolated-desk-only-drive']['redirectRegex']
        self.assertEqual(drive['regex'], r'^https://drive\.example\.net(/.*)?$')
        self.assertEqual(drive['replacement'], 'https://erp.example.net/place_holder#drive:${1}')
        self.assertFalse(drive['permanent'])
        self.assertEqual(http['middlewares']['isolated-desk-only-erp']['redirectRegex']['replacement'],
                         'https://erp.example.net/place_holder#open:${1}')

    def test_what_programs_and_outsiders_use_is_never_listed(self):
        http = self.routes()
        rules = {name: http['routers']['isolated-desk-only-' + name]['rule'] for name in ('drive', 'dms', 'mail', 'erp')}
        for kept in ('/s/', '/files/link', 'oidc-callback', '/dav', '/remote.php', '/ocs', '/graph', '/app/'):
            self.assertNotIn(kept, rules['drive'], kept)
        for kept in ('/api', '/accounts', '/share/', '/admin', '/static'):
            self.assertNotIn(kept, rules['dms'], kept)
        for kept in ('/auth', '/api', '/jmap', '/popout', '/login', '/.well-known'):
            self.assertNotIn(kept, rules['mail'], kept)
        self.assertIn('PathRegexp(`^/(desk|insights)(/|$)`)', rules['erp'])
        self.assertNotIn('/api', rules['erp'])

    def test_a_deployment_may_switch_it_off(self):
        http = self.routes(apps_only_inside_desk=False)
        self.assertFalse([name for name in http['routers'] if 'desk-only' in name])


class InsideTheDesk(unittest.TestCase):
    def test_nothing_of_it_runs_when_an_application_is_not_inside_the_desk(self):
        self.assertIn('if(window.self===window.top||window.__cloudDriveDesk)return;', DRIVE)
        self.assertIn('if(window.self===window.top||window.__cloudDmsDesk)return;', DMS)
        self.assertLess(ERP.index('if (window.self !== window.top) {'), ERP.index("bar.id = 'cloud-desk-bar'"))

    def test_drive_blue_band_is_hidden_but_not_in_the_editors(self):   # P115 (i)
        # P138: flattened and invisible, not undrawn, so Drive's search inside it can still be shown over the pane
        self.assertIn('html.uf-in-desk body:not(.uf-editor) #web-content-header{height:0!important;min-height:0!important;'
                      'max-height:0!important;padding:0!important;margin:0!important;border:0!important;overflow:visible!important;'
                      'visibility:hidden!important;flex:0 0 0!important}', DRIVE_DESK)
        self.assertIn('html.uf-in-desk.uf-search-placed body:not(.uf-editor) #files-global-search{visibility:visible!important}', DRIVE_DESK)
        self.assertNotIn('#web-content-header{display:none', DRIVE_DESK)

    def test_drive_preferences_sit_beneath_deleted_files(self):         # P115 (ii)
        self.assertIn("li.id='uf-nav-preferences'", DRIVE_DESK)
        self.assertIn("""li.querySelector('a[href^="/files/trash"]')""", DRIVE_DESK)
        self.assertIn("go('/account')", DRIVE_DESK)
        self.assertIn('last.after(li)', DRIVE_DESK)

    def test_drive_side_bar_button_sits_left_of_the_view_buttons_and_presses_drives_own(self):   # P115 (iii)
        self.assertIn("b.id='uf-toggle-sidebar'", DRIVE_DESK)
        self.assertIn("document.getElementById('files-toggle-sidebar')?.click()", DRIVE_DESK)
        self.assertIn('views.parentElement.insertBefore(b,views.parentElement.firstChild)', DRIVE_DESK)

    def test_drive_opens_straight_into_spaces(self):                    # P115 (iv)
        self.assertIn("'url': 'https://drive.example.com/files/spaces/projects'", CODE)

    def test_a_spaces_top_level_looks_like_a_folder(self):              # P115 (v)
        self.assertIn('html.uf-in-desk .space-header{position:absolute!important;width:0!important;height:0!important;', DRIVE_DESK)
        self.assertIn("document.querySelector('#files-breadcrumb li:last-child')", DRIVE_DESK)

    def test_the_spaces_three_dots_sit_in_the_path_line_and_open_drives_own_menu_there(self):
        # Owner, 28 November 2026: the dots were misaligned and stayed behind when the left pane changed width,
        # because they were placed by coordinates. They are now an element of the path line itself.
        self.assertIn("b.id='uf-space-menu'", DRIVE_DESK)
        self.assertIn('crumb.append(b)', DRIVE_DESK)
        self.assertIn("own.style.left=Math.round(r.left)+'px';own.style.top=Math.round(r.top)+'px';own.click();", DRIVE_DESK)
        self.assertIn('html.uf-in-desk .space-header #space-context-btn{position:fixed!important;visibility:hidden!important;', DRIVE_DESK)
        self.assertNotIn('--uf-space-left', DRIVE_DESK)

    def test_drives_left_pane_has_no_fold_button_and_a_folded_one_is_opened_once(self):
        self.assertIn('html.uf-in-desk #web-nav-sidebar>button:first-child{display:none!important}', DRIVE_DESK)
        self.assertIn("pane.classList.contains('oc-app-navigation-collapsed')&&!fold.dataset.ufOpened){fold.dataset.ufOpened='1';fold.click();}", DRIVE_DESK)

    def test_drives_preferences_page_keeps_a_left_pane(self):
        # Drive draws its account page without the left pane; a copy stands beside it.
        self.assertIn("box.id='uf-account-nav'", DRIVE_DESK)
        self.assertIn('html.uf-account #web-content-main{padding-left:246px!important}', DRIVE_DESK)
        self.assertIn("else if(!account&&copy){copy.remove();document.documentElement.classList.remove('uf-account');}", DRIVE_DESK)
        self.assertIn("if(/^\\/(?!\\/)/.test(to)&&!to.startsWith('/account'))go(to);", DRIVE_DESK)

    def test_dms_green_band_and_logo_are_hidden_and_upload_is_not_replaced(self):   # P114
        self.assertIn('pngx-app-frame>nav.navbar{display:none!important}', DMS_DESK)
        self.assertIn('pngx-app-frame #sidebarMenu{padding-top:0!important}', DMS_DESK)
        self.assertNotIn('upload', DMS_DESK.split('*/', 1)[1].lower())

    def test_dms_help_that_is_only_a_link_to_the_documentation_is_removed(self):
        self.assertIn('#sidebarMenu a[href*="docs.paperless-ngx.com"]', DMS_DESK)

    def test_dms_keeps_a_way_to_its_left_menu_on_a_phone(self):
        self.assertIn("document.querySelector('pngx-app-frame .navbar-toggler')?.click()", DMS_DESK)
        self.assertIn('@media(max-width:767.98px){#uf-dms-menu{display:grid', DMS_DESK)

    def test_mail_has_one_left_pane_on_wide_screens_only(self):       # P116
        self.assertIn("if (window.self === window.top) return;", MAIL_DESK)
        self.assertIn("css.textContent = '@media(min-width:1024px){' +", MAIL_DESK)
        self.assertIn("'.uf-rail{width:0!important;min-width:0!important;", MAIL_DESK)

    def test_mails_five_entries_sit_in_a_row_beneath_the_account_name(self):   # P116 (ii)
        self.assertIn("""document.querySelector<HTMLElement>('[data-tour="nav-mail"]')""", MAIL_DESK)
        self.assertIn("'.uf-rail-inner .uf-lane-settings{order:4}", MAIL_DESK)
        self.assertIn("'.uf-pane-row{margin-bottom:44px!important}' +", MAIL_DESK)
        self.assertIn("setVar('--uf-lane-top', Math.round(row.getBoundingClientRect().bottom) + 'px');", MAIL_DESK)

    def test_mails_add_an_application_button_is_not_offered(self):   # P116, owner 29 November 2026 (ii)
        self.assertIn(".uf-rail-inner .uf-lane-add{display:none!important}", MAIL_DESK)
        self.assertIn("nav.querySelectorAll('button').forEach(b => mark(b, 'uf-lane-add'));", MAIL_DESK)

    def test_mails_account_menu_opens_below_the_row_of_entries(self):   # P116, owner 29 November 2026 (i)
        self.assertIn("""row?.querySelector<HTMLElement>('[data-testid="account-switcher"]')""", MAIL_DESK)
        self.assertIn("const menuId = switcher?.getAttribute('aria-controls');", MAIL_DESK)
        self.assertIn("if (menu && menu.style.marginTop !== '44px') menu.style.marginTop = '44px';", MAIL_DESK)

    def test_mails_marks_follow_the_window_when_it_is_narrowed_and_widened(self):   # P116, owner 29 November (iii)
        # every run decides the marks again and takes them off elements that no longer qualify
        self.assertIn("MARKS.forEach(name => document.querySelectorAll('.' + name).forEach(el => { if (!want.get(el)?.has(name)) el.classList.remove(name); }));", MAIL_DESK)
        self.assertIn("want.forEach((names, el) => names.forEach(name => { if (!el.classList.contains(name)) el.classList.add(name); }));", MAIL_DESK)
        # below the wide layout no lane marks are kept, and a folded pane is opened again each time it is wide
        self.assertIn("document.querySelectorAll<HTMLElement>('[data-uf-opened]').forEach(b => { delete b.dataset.ufOpened; });", MAIL_DESK)
        # nothing is written when nothing changes, so the page does not observe its own changes forever
        self.assertIn("if (document.documentElement.style.getPropertyValue(name) !== value)", MAIL_DESK)
        self.assertNotIn("classList.toggle('uf-lane-top', !row)", MAIL_DESK)
        # the pane opens after its fold button is clicked without a change the observer sees: its size is watched
        self.assertIn("if (sized !== pane) { sizes.disconnect(); sizes.observe(pane); sized = pane; }", MAIL_DESK)
        self.assertIn("const sizes = new ResizeObserver(later);", MAIL_DESK)

    def test_mails_own_search_box_filter_and_slash_key_are_back(self):   # owner, 30 November 2026
        # "put back the apps's one search": nothing hides Mail's search, and the Desk asks Mail to search nothing
        for gone in ('uf-search-hide', "[data-mobile-mail-search]{visibility:hidden", "window.addEventListener('keydown', slash, true);"):
            self.assertNotIn(gone, MAIL_DESK, gone)
        self.assertNotIn("e.data.type === 'find'", MAIL)

    def test_mail_tells_the_desk_when_it_is_ready(self):   # P53
        self.assertIn("window.parent.postMessage({ source: 'cloud-session', type: 'ready', signedIn: !!useAuthStore.getState().client,", MAIL)
        self.assertIn("signedIn: !!useAuthStore.getState().client, account: whose() }, DESK);", MAIL)
        self.assertIn("return accountForDesk(client, accounts.find(a => a.id === activeAccountId), accounts.length);", MAIL)
        self.assertIn("if (now !== signedIn || who !== account) { signedIn = now; account = who; if (now) ready(); }", MAIL)

    def test_mails_notification_shortcut_and_account_buttons_go_with_the_first_pane(self):   # P116 (i)
        self.assertIn("lower?.querySelectorAll('a,button').forEach(el => { if (el !== settings) mark(el, 'uf-lane-hide'); });", MAIL_DESK)
        self.assertIn("'.uf-rail-inner .uf-lane-hide{display:none!important}' +", MAIL_DESK)

    def test_mails_folder_pane_cannot_be_folded_and_a_folded_one_is_opened(self):   # P116 (iii)
        self.assertIn("'.uf-collapse{display:none!important}' +", MAIL_DESK)
        self.assertIn("if (fold && pane.getBoundingClientRect().width < 160 && !fold.dataset.ufOpened) { fold.dataset.ufOpened = '1'; fold.click(); }", MAIL_DESK)
        self.assertIn("folds.forEach(b => mark(b, 'uf-collapse'));", MAIL_DESK)
        # the webmail redraws its elements and drops our marks: class changes are watched too
        self.assertIn("attributes: true, attributeFilter: ['class']", MAIL_DESK)

    def test_mail_pages_without_a_folder_pane_get_the_row_across_the_top(self):
        self.assertIn("laneTop = !row;", MAIL_DESK)
        self.assertIn("if (document.body.classList.contains('uf-lane-top') !== laneTop) document.body.classList.toggle('uf-lane-top', laneTop);", MAIL_DESK)
        # the page's own panes keep their layout (a column layout pushed the settings page's content below the screen)
        self.assertIn("'body.uf-lane-top .uf-rail-parent{padding-top:44px!important;box-sizing:border-box}' +", MAIL_DESK)
        self.assertNotIn('flex-direction:column', MAIL_DESK)

    def test_mail_follows_the_desks_font_size_and_mode(self):
        self.assertIn("if ([0.9, 1, 1.15].includes(e.data.font)) document.documentElement.style.setProperty('zoom', String(e.data.font));", MAIL)
        self.assertIn("const mode = e.data.theme === 'dark' ? 'dark' : e.data.theme === 'light' ? 'light' : 'system';", MAIL)
        self.assertIn('useThemeStore.getState().setTheme(mode)', MAIL)

    def test_mail_answers_the_desks_search_and_notification_questions(self):
        self.assertIn("client.searchEmails(e.data.text, undefined, undefined, 8)", MAIL)
        self.assertIn("path: '/mail/message/' + encodeURIComponent(String(m.id))", MAIL)
        self.assertIn("window.parent.postMessage({ source: 'cloud-session', type: 'search-results', round, items }, DESK)", MAIL)
        self.assertIn("b.role === 'inbox'", MAIL)
        self.assertIn("if (!framed || e.origin !== DESK || e.source !== window.parent || e.data?.source !== 'cloud-desk') return;", MAIL)

    def test_drive_follows_the_desks_mode_without_reloading_an_open_file(self):
        # an open file is never reloaded: the editor is told the new mode instead (P111, 29 November 2026)
        self.assertIn("if(document.body.classList.contains('uf-editor')){window.__cloudEditorMode?.(", DRIVE_DESK)
        self.assertIn("want=theme==='auto'?null:(theme==='dark'?'Dark Theme':'Light Theme')", DRIVE_DESK)
        self.assertIn("if(sessionStorage.getItem('cloud-desk-mode')===theme)return;", DRIVE_DESK)

    def test_dms_left_pane_has_no_fold_button_and_is_narrower(self):
        self.assertIn('#sidebarMenu .sidebar-slim-toggler{display:none!important}', DMS_DESK)
        self.assertIn('pngx-app-frame #sidebarMenu{width:204px!important}', DMS_DESK)
        self.assertIn("side.classList.contains('slim')&&!fold.dataset.ufOpened){fold.dataset.ufOpened='1';fold.click();}", DMS_DESK)

    def test_dms_manage_and_administration_are_drop_downs_and_attributes_keeps_its_own(self):
        self.assertIn("for(const heading of side.querySelectorAll('h6.sidebar-heading'))", DMS_DESK)
        self.assertIn('#sidebarMenu ul.uf-group-items.uf-closed>li:not(.uf-keep){display:none!important}', DMS_DESK)
        self.assertIn("li.classList.toggle('uf-keep',!!li.querySelector('.attributes-row'));", DMS_DESK)
        self.assertIn("heading.setAttribute('aria-expanded',String(shown))", DMS_DESK)
        # a group holding the page that is open stays open; Dashboard and Documents are not touched
        self.assertIn("const current=!!list.querySelector('li:not(.uf-keep) a.active')", DMS_DESK)

    def test_dms_pane_has_no_version_line(self):
        # owner, 29 November 2026: no link, no update check; owner, 2 December 2026: no version line at all.
        # The Desk's About still lists Paperless-ngx with its version.
        self.assertIn('#sidebarMenu li.uf-version{display:none!important}', DMS_DESK)
        self.assertNotIn('uf-dms-version', DMS_DESK)
        components = json.loads((ROOT / 'erpnext_drive_integrations/portal/components.json').read_text(encoding='utf-8'))
        names = {c.get('name'): c.get('version') for c in (components if isinstance(components, list) else components.get('components', []))}
        self.assertTrue(names.get('Paperless-ngx'))

    def test_dms_attributes_is_a_drop_down_like_manage_and_administration(self):
        # owner, 29 November 2026: an arrow instead of the round button, no icons, the same indent
        self.assertIn('#sidebarMenu .attributes-expand-btn{display:none!important}', DMS_DESK)
        self.assertIn('#sidebarMenu .attributes-row pngx-bs-icon,#sidebarMenu .attributes-submenu pngx-bs-icon{display:none!important}', DMS_DESK)
        self.assertIn('#sidebarMenu .attributes-row{display:flex;align-items:center;justify-content:space-between;margin:0;padding:.45rem 1rem;', DMS_DESK)
        self.assertIn("#sidebarMenu .attributes-row.uf-open::after{transform:rotate(45deg)}", DMS_DESK)
        # the whole row opens and closes the list; the hidden button is pressed, never looped back into
        self.assertIn("const flip=e=>{if(e.target.closest&&e.target.closest('.attributes-expand-btn'))return;", DMS_DESK)
        self.assertIn("row.querySelector('.attributes-expand-btn')?.click();", DMS_DESK)

    def test_drive_and_dms_say_when_they_are_ready_and_run_their_own_search(self):
        # P53: the Desk's drop-down search opens the app's own results page
        self.assertIn("const target='/files/search/list?term='+encodeURIComponent(words)+'&provider=files.sdk';go(target);", DRIVE_DESK)
        # Drive still starting up sent the page back to its first view: the search is made again until it stays
        self.assertIn("for(const ms of[1200,3000,6000])setTimeout(()=>{if(!location.pathname.startsWith('/files/search/'))go(target);},ms);reply('found',{round,ok:true});", DRIVE_DESK)
        self.assertIn("go('/documents?query='+encodeURIComponent(words));reply('found',{round,ok:true});", DMS_DESK)
        for script in (DRIVE_DESK, DMS_DESK):
            self.assertIn("reply('found',{round,ok:false,reason:'signed-out'})", script)
            self.assertIn("reply('ready',{signedIn", script)
            self.assertIn("if(d.type==='find'&&typeof d.text==='string')find(d.text,d.round);", script)

    def test_drives_own_search_sits_in_the_left_pane_and_preferences_never_hides(self):
        # Owner, 30 November 2026: the search box in the left pane, as wide as the pane, wider while in use; and
        # Preferences was invisible (white on white) when it was copied from the open Deleted files row.
        self.assertIn("box.id='uf-pane-search';", DRIVE)
        self.assertIn("'html.uf-in-desk #files-global-search:not(:focus-within) #files-global-search-filter{display:none!important}'", DRIVE)
        self.assertIn("a.classList.remove('active','router-link-active','router-link-exact-active','oc-button-primary','oc-button-primary-raw-inverse');a.classList.add('oc-button-passive','oc-button-passive-raw');", DRIVE)
        self.assertIn("if(mine&&!location.pathname.startsWith('/account')&&mine.classList.contains('oc-button-primary-raw-inverse'))", DRIVE)

    def test_drives_search_is_never_moved_so_it_cannot_be_lost(self):
        # P138, owner, 1 December 2026: moved into the pane, Drive's search left with the pane on Preferences and was
        # never drawn again. It stays where Drive draws it and is only shown over the box at the top of the pane.
        self.assertNotIn('box.append(search)', DRIVE)
        self.assertIn("'html.uf-in-desk #files-global-search{position:fixed!important;left:var(--uf-search-left,10px);"
                      "top:var(--uf-search-top,8px);width:var(--uf-search-width,210px)!important;", DRIVE)
        self.assertIn("'html.uf-in-desk:not(.uf-search-placed) #files-global-search{display:none!important}'", DRIVE)
        self.assertIn("root.classList.toggle('uf-search-placed',!!r);", DRIVE)
        self.assertIn("box.querySelectorAll('#files-global-search').forEach(n=>n.remove());", DRIVE,
                      'no dead copy of the search box in the Preferences pane')

    def test_drives_page_changes_keep_the_router_s_record(self):
        # P138: an empty history record made Drive's next own page change go to "<Drive>undefined".
        self.assertNotIn("history.pushState({},'',path)", DRIVE)
        self.assertIn("history.pushState({back:from,current:path,forward:null,position:step+1,replaced:false,scroll:null},'',path);", DRIVE)

    def test_drive_is_asked_as_a_script_so_the_browser_never_asks_for_a_password(self):
        # P138: with an expired sign-in, Drive answered our requests with a password challenge.
        self.assertIn("const ASKED={'X-Requested-With':'XMLHttpRequest'};", DRIVE)
        # P219 added the Desk's "Add a file from Drive" calls, P275 the Open dialog's recent files, P268 the left
        # pane's recent files; P61 the versions; each Drive call still goes as a script.
        self.assertEqual(DRIVE.count('headers:{...ASKED,Authorization:'), 6)
        self.assertEqual(DRIVE.count("Authorization:'Bearer '+t"), DRIVE.count("...ASKED,Authorization:'Bearer '+t"))
        self.assertNotIn("headers:{Authorization:", DRIVE)
        self.assertIn("if(t&&!(user.expires_at&&user.expires_at*1000<Date.now()+5000))return t;", DRIVE)

    def test_drive_preferences_pane_folds_and_highlights_preferences(self):
        # owner, 29 November 2026: the copy folds where Drive's own pane does; the open entry keeps its look on hover
        self.assertIn('@media(max-width:639.98px){#uf-account-nav{display:none!important}', DRIVE_DESK)
        self.assertIn("mine.classList.add('active','oc-button-primary','oc-button-primary-raw-inverse');", DRIVE_DESK)
        self.assertIn("light.style.transform='translateY('+(row.offsetTop-first.offsetTop)+'px)';", DRIVE_DESK)

    def test_drive_spaces_are_rows_on_a_narrow_screen(self):
        self.assertIn("const narrow=innerWidth<640,buttons=[...document.querySelectorAll('.viewmode-switch-buttons button')]", DRIVE_DESK)
        self.assertIn("const want=narrow?'table':(viewChosen()||'table');if(buttons.length&&(want==='tiles')!==tiles)press(want);}", DRIVE_DESK)

    @unittest.skipUnless(shutil.which('node'), 'needs node')
    def test_drive_spaces_open_in_table_view_until_the_person_chooses_tiles(self):
        # P267 (owner, 15 December 2026): a thin client's clean browser fell back to tiles.
        helper = DRIVE_DESK[DRIVE_DESK.index("const VIEW='uf-drive-view'"):DRIVE_DESK.index('const arrange=()=>{')]
        start = DRIVE_DESK.index("if(location.pathname.startsWith('/files/spaces/projects')){const narrow")
        end = DRIVE_DESK.index('press(want);}', start) + len('press(want);}')
        probe = r"""
let cookie='a=1; cloud_logout_epoch=first',innerWidth=1200,current='tiles',clickListener=null;const store={},pressed=[];
const sessionStorage={getItem:k=>k in store?store[k]:null,setItem:(k,v)=>{store[k]=String(v);}};
const location={pathname:'/files/spaces/projects',search:''};
const button=kind=>({kind,classList:{contains:c=>c==='resource-'+kind},getAttribute:a=>a==='aria-pressed'?String(current===kind):'',
  hasAttribute:a=>a==='aria-pressed',click(){pressed.push(kind);current=kind;},closest(){return this;}});
const buttons=[button('table'),button('tiles')];
const document={get cookie(){return cookie;},querySelectorAll:q=>q.includes('viewmode')?buttons:[],addEventListener:(t,f)=>{clickListener=f;}};
""" + helper + 'const run=()=>{' + DRIVE_DESK[start:end] + r"""};
const out={};
run();out.fresh=pressed.splice(0);run();out.again=pressed.splice(0);
clickListener({isTrusted:false,target:buttons[1]});current='tiles';run();out.oursIsNotAChoice=pressed.splice(0);
clickListener({isTrusted:true,target:buttons[1]});current='tiles';run();out.chosenTiles=pressed.splice(0);
innerWidth=500;run();out.narrow=pressed.splice(0);innerWidth=1200;run();out.wideAgain=pressed.splice(0);
cookie='cloud_logout_epoch=second';run();out.afterSignOut=pressed.splice(0);
console.log(JSON.stringify(out));
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'probe.js'
            path.write_text(probe, encoding='utf-8')
            done = subprocess.run(['node', str(path)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[:600])
        out = json.loads(done.stdout)
        self.assertEqual(out['fresh'], ['table'])            # a clean browser showing tiles: switched to the table
        self.assertEqual(out['again'], [])                   # already the table: nothing pressed
        self.assertEqual(out['oursIsNotAChoice'], ['table']) # a press by a script is not the person's choice
        self.assertEqual(out['chosenTiles'], [])             # the person chose tiles: kept
        self.assertEqual(out['narrow'], ['table'])           # a narrow screen: always the table (P111)
        self.assertEqual(out['wideAgain'], ['tiles'])        # the person's choice comes back
        self.assertEqual(out['afterSignOut'], ['table'])     # a new sign-in starts with the table again

    def test_insights_has_no_collapse_button_inside_the_desk(self):
        self.assertIn("if (location.pathname.startsWith('/insights')) {", ERP)
        self.assertIn("if (el.dataset.cloudDesk || !/^(collapse|expand)$/i.test(text)) continue;", ERP)
        # Insights' control is a clickable block, not a button (seen on the test site, 29 November 2026)
        self.assertIn("document.querySelectorAll('button,[role=\"button\"],div.cursor-pointer,a.cursor-pointer')", ERP)

    def test_the_business_systems_phone_bar_is_not_drawn_inside_the_desk(self):
        self.assertIn("'body.has-mobile-nav frappe-mobile-nav.desk-mobile-nav{display:none!important}body.has-mobile-nav{--desk-mobile-nav-height:0px!important}'", ERP)

    def test_applications_cut_off_on_a_narrow_window_are_reached_with_arrows(self):
        self.assertIn('<button id="ph-strip-next" class="ph-strip-arrow" type="button" title="More applications"', BAR)
        self.assertIn("prev.hidden=!l;next.hidden=!r;", SCRIPT)
        self.assertIn("@media(pointer:coarse){.ph-strip-arrow{display:none!important}}", PAGE)

    def test_the_test_refresh_box_opens_over_an_open_application(self):
        self.assertIn("right:8px;z-index:75!important;", PAGE)
        self.assertIn("container.inert=!!((s&&s.id!=='ph-keys')||menuNow());", SCRIPT)     # the click beside it reaches the Desk, not the page
        # seen on the test site, 29 November 2026: an old rule of the refresh panel's own stylesheet hid it whenever
        # an application was open
        refresh_css = (ROOT / 'erpnext_drive_integrations/public/test-refresh.css').read_text(encoding='utf-8')
        self.assertNotIn('.ph-active .ph-test-refresh', refresh_css)

    def test_my_settings_manage_dock_and_reload_sit_above_edit_sidebar(self):
        header = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')
        self.assertIn("const USER_ROWS=[['settings','My Settings','settings'],['workspace-selector','Manage Dock','monitor'],['reload','Reload','rotate-ccw']];", header)
        self.assertLess(header.index("row.className='uf-user-row'"), header.index("edit.innerHTML=icon('pencil')+'<span>Edit Sidebar</span>'"))
        # each row runs the framework's own action for that entry
        self.assertIn("row.onclick=()=>userOptions(sidebar).find(x=>x.name===name)?.onclick?.();", header)
        # the user button goes only when nothing else is left in its menu
        self.assertIn("document.body.classList.toggle('uf-user-moved',options.length>0&&options.every(o=>moved.has(o.name)));", header)

    def test_the_business_system_hides_its_own_search_notification_and_help_rows(self):
        self.assertIn("'body .body-sidebar .standard-items-band,body .body-sidebar .uf-help,'", ERP)

    def test_every_business_app_has_its_own_search_above_my_settings(self):
        # P138, owner, 1 December 2026: "search in all frappe apps ... above 'my settings'"
        header = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')
        self.assertLess(header.index("find.className='uf-search-row'"), header.index("for(const[name,label,glyph]of USER_ROWS){"))
        self.assertIn("find.onclick=()=>document.querySelector('.body-sidebar .navbar-modal-search-mobile')?.click();", header,
                      "it opens the framework's own search")
        self.assertIn("if(find)find.hidden=!own||!!own.offsetParent;", header, 'never twice, never without a search behind it')


    def test_only_the_chat_frame_may_use_camera_microphone_and_screen_sharing(self):
        # P140, owner, 1 December 2026: calls in chat. The browser still asks the person first.
        self.assertIn("frame.setAttribute('allow','fullscreen; clipboard-read; clipboard-write'"
                      "+(app.calls?'; camera; microphone; display-capture; autoplay':''));", PAGE)
        desk = (ROOT / 'erpnext_drive_integrations/www/place_holder.py').read_text(encoding='utf-8')
        self.assertEqual(desk.count("'calls': True"), 1, 'chat only')
        self.assertIn("apps.append({'id': 'chat', 'name': 'Chat', 'url': chat, 'calls': True,", desk)


class ModuleHeaderRework(unittest.TestCase):
    """P170 rework (owner, 2 December 2026, with screenshots): the Frappe app's five Desk controls move to this top
    bar as icons with their names on hover, Reload first, only while a Frappe app is open and only on a desktop
    (answer (a): phones keep them in the P153 bottom bar); the module dropdown is a flat anchored list of modules
    with no app logo; the test site's refresh button gets its own recycle-style icon."""
    HEADER = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')

    def test_the_tools_sit_left_of_refresh_and_the_person_on_every_site(self):
        self.assertIn('<div id="ph-desk-tools" role="group" aria-label="Desk controls" hidden></div>'
                      '{% if test_refresh_enabled %}<button id="ph-refresh-toggle"', BAR)

    def test_the_tools_are_drawn_only_for_the_open_frappe_app(self):
        self.assertIn("activeTool=manifest.get(id)?id:null;renderTools();", SCRIPT)
        self.assertIn("const tools=activeTool?deskTools.get(activeTool):null;", SCRIPT)
        self.assertIn("if(!tools||!tools.length){box.hidden=true;return;}", SCRIPT)
        # only the application frames' own reports are taken, by the handler that already checks the sender
        self.assertIn("e.data.type==='desk-tools'){const tid=idOf(e.source);", SCRIPT)

    def test_each_icon_has_its_name_on_hover_and_asks_its_frame_to_run_it(self):
        self.assertIn("b.title=String(t.label||t.name);b.setAttribute('aria-label',b.title);", SCRIPT)
        # only the five known controls are drawn, with shapes built by DOM calls (no markup from a frame)
        self.assertIn("if(!t||typeof t.name!=='string'||!TOOL_GLYPHS[t.name])continue;", SCRIPT)
        self.assertIn("tell(f,'run-control',{name:t.name})", SCRIPT)
        for name in (" reload:[", " search:[", " settings:[", " 'workspace-selector':[", " 'edit-sidebar':["):
            self.assertIn(name, SCRIPT, name)

    def test_phones_keep_the_bottom_bar(self):
        self.assertIn("@media(max-width:767.98px){#ph-desk-tools{display:none!important}}", PAGE)
        self.assertIn("@media (min-width:768px){body.uf-in-desk.uf-module-header .uf-fixed-actions{display:none!important}}",
                      self.HEADER)
        # the rows the bottom bar presses are still drawn in the sidebar
        self.assertIn("row.className='uf-user-row'", self.HEADER)
        self.assertIn("find.className='uf-search-row'", self.HEADER)

    def test_the_frame_reports_its_controls_reload_first_and_runs_only_what_its_desk_asks(self):
        h = self.HEADER
        order = [h.index("['%s'," % n) for n in ('reload', 'search', 'settings', 'workspace-selector', 'edit-sidebar')]
        self.assertEqual(order, sorted(order))
        self.assertIn("window.parent.postMessage({source:'cloud-session',type:'desk-tools',tools},location.origin)", h)
        self.assertIn("if(e.source!==window.parent||e.origin!==location.origin||e.data?.source!=='cloud-desk'"
                      "||e.data.type!=='run-control')return;", h)

    def test_the_module_dropdown_is_a_flat_list(self):
        h = self.HEADER
        self.assertIn("menuEl.className='uf-module-menu'", h)
        self.assertIn("for(const g of groups){const li=document.createElement('li');", h)
        self.assertNotIn('items.push(', h)
        self.assertIn("if(ev.key==='Escape')closeMenu();", h)

    def test_the_refresh_button_has_its_own_icon(self):
        self.assertIn('<path d="M3 12a9 9 0 0 1 9-9 9 9 0 0 1 6.7 3"/><path d="M21 3v5h-5"/>'
                      '<path d="M21 12a9 9 0 0 1-9 9 9 9 0 0 1-6.7-3"/><path d="M3 21v-5h5"/>', BAR)
        self.assertNotIn('<path d="M20 12a8 8 0 1 1-2.3-5.6"/>', BAR)


if __name__ == '__main__':
    unittest.main()
