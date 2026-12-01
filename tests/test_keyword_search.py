"""P31, first step (owner, 1 December 2026): the keyword search field at the top of every ERPNext and Frappe HR page.

"build a search field so users can search with keywords and get into that directly. these forms and fields are
relevant to the modules and roles of the user logged in". The field lists the modules, forms, reports and pages of
the application on screen that the person may open, from Frappe's own permission-filtered data, and one read-only
server question for each DocType's module. A choice only navigates or opens an unsaved new form. These tests pin
what it reads, what it may do, where it is included, and the server question (with a tiny fake Frappe).
"""
import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'erpnext_drive_integrations/public/keyword-search-20261201.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')
SERVER = ROOT / 'erpnext_drive_integrations/portal/keyword_search.py'


class WhereItRuns(unittest.TestCase):
    def test_it_is_included_on_a_separate_last_line_of_the_hooks(self):
        last = [line for line in HOOKS.strip().splitlines() if line.strip()][-1]
        self.assertEqual(last, "app_include_js = (globals().get('app_include_js') or []) + "
                               "['/assets/erpnext_drive_integrations/keyword-search-20261201.js?v=2']")
        # the module header stays included before it (P153 adds its phone layout to that same line)
        # (its version is the module header's own: P153 raises it)
        self.assertIn("'/assets/erpnext_drive_integrations/module-header-20261115.js?v=", HOOKS)
        self.assertLess(HOOKS.index('module-header-20261115.js'), HOOKS.index('keyword-search-20261201.js'))

    def test_only_erpnext_and_frappe_hr_get_the_field(self):
        self.assertIn("const APPS=['erpnext','hrms','india_compliance'];", JS)
        # owner, 1 December 2026: the GST screens of India Compliance belong to ERPNext's search
        self.assertIn("const SCOPE={erpnext:['erpnext','india_compliance'],india_compliance:['erpnext','india_compliance'],hrms:['hrms']};", JS)
        self.assertIn("const head=pageHead(),app=currentApp(),on=!!head&&APPS.includes(app),docked=on&&phone();", JS)
        # the application on screen is the one whose sidebar Frappe shows
        self.assertIn("frappe.app?.sidebar?.get_sidebar_app?.()?.app_name", JS)

    def test_it_is_named_command(self):
        # owner, 2 December 2026: "name that field as Command"
        self.assertIn("const words=T('Command');", JS)
        self.assertIn("input.placeholder=words+' (/)';", JS)
        self.assertNotIn('Search forms and reports', JS)

    def test_on_a_desktop_it_sits_in_the_left_pane_just_above_reload(self):
        # owner, 2 December 2026: "move it to left pane just above reload"
        self.assertIn("document.querySelector('.body-sidebar .uf-fixed-actions')", JS)
        self.assertIn("const reload=actions.querySelector('.uf-user-row[data-name=\"reload\"]');", JS)
        self.assertIn("if(wrap.nextElementSibling!==reload)reload.before(wrap);", JS)
        # in the folded rail it is an icon that opens the field beside it
        self.assertIn(".body-sidebar-container:not(.expanded) .uf-ks.uf-ks-rail .uf-ks-toggle{display:flex!important}", JS)
        self.assertIn("toggle.addEventListener('click',openField);", JS)

    def test_where_an_application_has_no_fixed_rows_it_stays_in_the_page_head(self):
        self.assertIn("page.querySelector('.page-head .page-head-content')", JS)
        self.assertIn("const slot=head.querySelector('.standard-items-section');", JS)
        self.assertIn('slot.prepend(wrap)', JS)

    def test_at_phone_width_it_is_along_the_bottom_above_the_buttons(self):
        # owner, 2 December 2026: "make it appear at the bottom while in mobile size"
        self.assertIn('const LIMIT=30,PHONE=768;', JS)
        self.assertIn("if(docked){if(wrap.parentNode!==document.body)document.body.append(wrap);}", JS)
        self.assertIn(".uf-ks.uf-ks-dock{position:fixed;left:0;right:0;bottom:env(safe-area-inset-bottom);", JS)
        self.assertIn("body.uf-bottom-bar-on .uf-ks.uf-ks-dock{bottom:calc(60px + env(safe-area-inset-bottom))}", JS)
        # its results open upwards
        self.assertIn("if(docked){const t=wrap.getBoundingClientRect().top;box.style.top='auto';box.style.bottom=Math.round(innerHeight-t+4)+'px';", JS)
        # it follows the window across the phone line
        self.assertIn("matchMedia('(max-width: '+(PHONE-0.02)+'px)').addEventListener('change',", JS)

    def test_it_runs_once_per_page(self):
        self.assertIn("if(window.__ufKeywordSearch)return;window.__ufKeywordSearch=true;", JS)


class WhatItOffers(unittest.TestCase):
    def test_it_reads_frappes_own_permission_filtered_lists(self):
        for name in ('user.can_read', 'user.can_create', 'user.can_search', 'user.can_get_report', 'b.allowed_reports',
                     'b.page_info', 'b.module_sidebars', 'b.module_app', 'b.single_types', 'b.tree_view_doctypes'):
            self.assertIn(name, JS, name)

    def test_a_form_is_offered_only_when_the_person_can_read_it(self):
        self.assertIn("const addDoctype=(dt,module,alias)=>{\n  if(!read.has(dt))return;", JS)
        self.assertIn("if(create.has(dt))add('New:'+dt", JS)
        self.assertIn("if(listed.has(dt)){", JS)

    def test_a_report_is_offered_only_when_frappe_would_run_it(self):
        # Frappe's query report refuses a report whose document type the person may not report on
        self.assertIn("if(!r||(r.ref_doctype&&!reportable.has(r.ref_doctype)))return;", JS)
        self.assertIn("if(!p||p.system_page)return;", JS)

    def test_only_the_modules_of_the_application_on_screen(self):
        self.assertIn("const sidebars=Object.entries(b.module_sidebars||{}).filter(([,s])=>s&&scope.has(hostOf(s.app)));", JS)
        self.assertIn("for(const[m,a]of Object.entries(b.module_app||{}))if(scope.has(hostOf(a)))modules.add(key(m));", JS)
        self.assertIn("if(typeof m==='string'&&inApp(m))addDoctype(dt,m);", JS)
        self.assertIn("if(r&&inApp(r.module))addReport(name,r);", JS)
        self.assertIn("if(p&&inApp(p.module))addPage(name,p);", JS)

    def test_every_keyword_must_match(self):
        self.assertIn("else{const j=d.hay.indexOf(w);if(j<0)return 0;", JS)


class WhatItMayDo(unittest.TestCase):
    def test_a_choice_only_navigates_or_opens_an_unsaved_new_form(self):
        self.assertIn("try{if(d.go)d.go();else frappe.set_route(...d.route);}", JS)
        self.assertIn("go:()=>frappe.new_doc(dt,true)", JS)
        self.assertIn("go:()=>frappe.app.sidebar.open_module(shell)", JS)
        for forbidden in ('.save(', 'savesubmit', '.submit(', 'frappe.call(', 'frappe.xcall(', 'eval(', 'new Function',
                          'set_value(', 'cancel(', 'delete'):
            self.assertNotIn(forbidden, JS, forbidden)

    def test_its_only_request_is_the_read_only_question(self):
        self.assertEqual(JS.count('fetch('), 1)
        self.assertIn("const METHOD='/api/method/erpnext_drive_integrations.portal.keyword_search.doctype_modules';", JS)
        self.assertNotIn("method:'POST'", JS)

    def test_what_the_person_types_and_every_label_are_written_as_text(self):
        self.assertIn("m.textContent=part", JS)
        self.assertIn("meta.textContent=", JS)
        # the only markup written is the field itself and Frappe's icons
        writes = re.findall(r'\.innerHTML=([^;]+);', JS)
        self.assertEqual(writes, ["'<button type=\"button\" class=\"uf-ks-toggle\"></button><label class=\"uf-ks-field\">"
                                  "<input type=\"search\" autocomplete=\"off\" spellcheck=\"false\" role=\"combobox\" "
                                  "aria-autocomplete=\"list\" aria-expanded=\"false\" aria-controls=\"uf-ks-list\"></label>'",
                                  "icon('search')"])

    def test_keys(self):
        for key in ("e.key==='ArrowDown'||e.key==='ArrowUp'", "e.key==='Enter'", "e.key==='Escape'", "e.key==='Tab'"):
            self.assertIn(key, JS, key)
        self.assertIn('if(e.isComposing)return;', JS)

    def test_without_the_server_answer_the_sidebar_forms_remain(self):
        self.assertIn(".catch(()=>{doctypeModules={};})", JS)
        self.assertIn("if(it.link_type==='DocType'&&!it.filters)addDoctype(it.link_to,s.module||shell,alias);", JS)


class FakeFrappe(types.ModuleType):
    class PermissionError(Exception):
        pass

    def __init__(self, user, readable, doctypes):
        super().__init__('frappe')
        self.session = types.SimpleNamespace(user=user)
        self._readable, self._doctypes, self.queries = readable, doctypes, []

    @staticmethod
    def whitelist(**kwargs):
        def mark(fn):
            fn.whitelisted = kwargs
            return fn
        return mark

    def throw(self, message, exc=Exception):
        raise exc(message)

    def get_user(self):
        return types.SimpleNamespace(get_can_read=lambda: list(self._readable))

    def get_all(self, doctype, filters=None, fields=None, limit_page_length=None):
        self.queries.append((doctype, filters, fields, limit_page_length))
        names = set(filters['name'][1])
        return [types.SimpleNamespace(name=n, module=m) for n, m, table in self._doctypes
                if n in names and table == filters['istable']]


def load(frappe):
    spec = importlib.util.spec_from_file_location('keyword_search_under_test', SERVER)
    module = importlib.util.module_from_spec(spec)
    saved = sys.modules.get('frappe')
    sys.modules['frappe'] = frappe
    try:
        spec.loader.exec_module(module)
    finally:
        if saved is None:
            sys.modules.pop('frappe', None)
        else:
            sys.modules['frappe'] = saved
    return module


DOCTYPES = [('Leave Application', 'HR', 0), ('Purchase Order', 'Buying', 0), ('Salary Detail', 'Payroll', 1)]


class TheServerQuestion(unittest.TestCase):
    def test_it_answers_only_for_what_the_person_can_read(self):
        frappe = FakeFrappe('someone@example.com', ['Leave Application', 'Salary Detail'], DOCTYPES)
        self.assertEqual(load(frappe).doctype_modules(), {'Leave Application': 'HR'})
        doctype, filters, fields, limit = frappe.queries[0]
        self.assertEqual((doctype, filters['istable'], fields, limit), ('DocType', 0, ['name', 'module'], 0))

    def test_nothing_readable_means_no_query(self):
        frappe = FakeFrappe('someone@example.com', [], DOCTYPES)
        self.assertEqual(load(frappe).doctype_modules(), {})
        self.assertEqual(frappe.queries, [])

    def test_a_guest_is_refused(self):
        frappe = FakeFrappe('Guest', ['Leave Application'], DOCTYPES)
        with self.assertRaises(FakeFrappe.PermissionError):
            load(frappe).doctype_modules()

    def test_it_is_a_get_and_writes_nothing(self):
        frappe = FakeFrappe('someone@example.com', [], DOCTYPES)
        self.assertEqual(load(frappe).doctype_modules.whitelisted, {'methods': ['GET']})
        text = SERVER.read_text(encoding='utf-8')
        for forbidden in ('insert(', 'save(', 'set_value', 'db.sql', 'delete', 'ignore_permissions'):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertIn('frappe.get_user().get_can_read()', text)



class Shortcut(unittest.TestCase):
    def test_slash_goes_to_the_field_unless_the_person_is_typing(self):
        # owner, 1 December 2026: a key for the field, "yes"
        self.assertIn("if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||e.isComposing||wrap.hidden||!wrap.isConnected)return;", JS)
        self.assertIn("if(t&&(t.isContentEditable||/^(input|textarea|select)$/i.test(t.tagName||'')))return;", JS)
        self.assertIn("input.title=T('Press / to go here')", JS)
        self.assertIn(" e.preventDefault();openField();", JS)

if __name__ == '__main__':
    unittest.main(verbosity=2)
