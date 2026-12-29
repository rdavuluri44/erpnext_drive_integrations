"""Private sheet views: one view per person and sheet, never a loop of "Temporary View N", made only when the person
first filters or sorts on the sheet (owner, 22 December 2026), and their filters never reach other people.

The bug (21 Nov 2026, workbook with several people): creating a view fires the
sheet-changed event again before the rename is visible in the view list; the old code
looked the name up, did not find it and created another view, again and again. The
simulation below runs the real code block in headless Chrome against a fake editor whose
rename only becomes visible after 1.5 s, and also runs the old algorithm to prove the
simulation reproduces the loop. Skipped when Chrome is not installed.
"""
from pathlib import Path
import json
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EJS = (ROOT / "integrations/onlyoffice/editor-wopi.ejs").read_text()
CHROME = next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                           "C:/Program Files/Google/Chrome/Application/chrome.exe",
                           shutil.which("google-chrome") or "", shutil.which("chromium") or "") if p and Path(p).exists()), None)

OLD = """var makeOld = function (api, name, w) { var ensure = function () { try {
  var views = api.asc_getNamedSheetViews() || [];
  var mine = views.filter(function (v) { return v.asc_getName() === name; })[0];
  if (mine) { if (!mine.asc_getIsActive()) api.asc_setActiveNamedSheetView(name); return; }
  api.asc_addNamedSheetView(null, true);
  var created = (api.asc_getNamedSheetViews() || []).filter(function (v) { return v.asc_getIsActive(); })[0];
  if (created) created.asc_setName(name);
} catch (e) {} }; return { run: ensure, schedule: function () { setTimeout(ensure, 300); } }; };"""

HARNESS = """<script>
%s
%s
function fakeEditor(existing) {
  var views = [], n = 0, listeners = [];
  var mk = function (name) { var v = { name: name, active: true, visible: name };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { setTimeout(function () { v.visible = x; }, 1500); }; return v; };
  var api = {
    asc_getNamedSheetViews: function () { return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { views.forEach(function (v) { v.active = false; }); views.push(mk('View' + (++n)));
      setTimeout(function () { listeners.forEach(function (f) { f(); }); }, 0); },
    asc_setActiveNamedSheetView: function (name) { views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (e, f) { if (e === 'asc_onActiveSheetChanged') listeners.push(f); },
    asc_applyAutoFilter: function () { var a = views.filter(function (v) { return v.active; })[0]; applied.push(a || 'Default'); }
  };
  var applied = [];
  for (var i = 0; i < (existing || 0); i++) { var o = mk('Private - Person ' + i); o.active = false; views.push(o); }
  return { api: api, views: views, applied: applied };
}
/* A visit (run), then the person's first filter: the old keepers made the view at the visit, ours at the filter. */
function simulate(factory, existing, noFilter) {
  var ed = fakeEditor(existing), k = factory(ed.api, 'Private - Asha', window);
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', k.schedule);
  k.run();
  if (!noFilter) setTimeout(function () { ed.api.asc_applyAutoFilter({}); }, 1000);
  return ed;
}
var a = simulate(makeOld), b = simulate(makePrivateViewKeeper);
var full = simulate(makePrivateViewKeeper, MAX_VIEWS), below = simulate(makePrivateViewKeeper, MAX_VIEWS - 1);
var visit = simulate(makePrivateViewKeeper, 0, true), own = fakeEditor(0);
own.views.push((function () { var v = { visible: 'Private - Asha', active: false };
  v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; }; return v; })());
var ownKeeper = makePrivateViewKeeper(own.api, 'Private - Asha', window); ownKeeper.run();
setTimeout(function () {
  var names = function (ed) { return ed.views.map(function (v) { return v.visible; }); };
  var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
  document.title = JSON.stringify({ old: names(a).length, fixed: names(b), cap: MAX_VIEWS,
    full: names(full).length, below: names(below).filter(function (x) { return x.indexOf('Person') < 0; }),
    fixed_applied: where(b), full_applied: where(full), visit_only: names(visit),
    own_on_visit: own.views.map(function (v) { return v.visible + (v.active ? '*' : ''); }) });
}, 9000);
</script>"""


# The keeper before 23 Nov 2026: one creation attempt and one rename per sheet and visit, then it gave up.
ONCE = """var makeOnce = function (api, name, w) { var attempted = false, renamed = false;
  var run = function () { var mine = api.asc_getNamedSheetViews().filter(function (v) { return v.asc_getName() === name; })[0];
    if (mine || attempted) return; attempted = true; api.asc_addNamedSheetView(null, true);
    var t = 0, timer = w.setInterval(function () { t++;
      var fresh = api.asc_getNamedSheetViews().filter(function (v) { return v.asc_getIsActive() && /^Temporary View \\d+$/.test(v.asc_getName()); })[0];
      if (fresh && !renamed) { fresh.asc_setName(name); renamed = true; } if (t >= 40) w.clearInterval(timer); }, 250); };
  return { run: run, schedule: function () { w.setTimeout(run, 300); } }; };"""

# ONLYOFFICE refuses to create or rename a view while another person has View manager open
# (LockedEditView); the fake editor refuses for the first `createLock` / `renameLock` milliseconds.
LOCKED = """<script>
%s
%s
function lockingEditor(createLock, renameLock) {
  var views = [], n = 0, listeners = [], canCreate = !createLock, canRename = !renameLock;
  setTimeout(function () { canCreate = true; }, createLock); setTimeout(function () { canRename = true; }, renameLock);
  var mk = function (name) { var v = { visible: name, active: true };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { if (canRename) setTimeout(function () { v.visible = x; }, 300); }; return v; };
  var api = {
    asc_getNamedSheetViews: function () { return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { if (!canCreate) return; views.forEach(function (v) { v.active = false; });
      views.push(mk('Temporary View ' + (++n))); setTimeout(function () { listeners.forEach(function (f) { f(); }); }, 0); },
    asc_setActiveNamedSheetView: function (name) { views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (e, f) { if (e === 'asc_onActiveSheetChanged') listeners.push(f); },
    asc_applyAutoFilter: function () { var a = views.filter(function (v) { return v.active; })[0]; applied.push(a ? a : 'Default'); }
  };
  var applied = [];
  return { api: api, views: views, applied: applied };
}
function start(factory, createLock, renameLock) {
  var ed = lockingEditor(createLock, renameLock), k = factory(ed.api, 'Private - Test User', window);
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', k.schedule); k.run(); ed.keeper = k;
  ed.api.asc_applyAutoFilter({});   /* the person's first filter on the sheet */
  return ed;
}
var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
var names = function (ed) { return ed.views.map(function (v) { return v.visible + (v.active ? '*' : ''); }); };
var out = {};
var c1 = start(makePrivateViewKeeper, 6000, 0), c0 = start(makeOnce, 6000, 0);       /* creation refused at first */
var r1 = start(makePrivateViewKeeper, 0, 9000), r0 = start(makeOnce, 0, 9000);       /* rename refused at first */
/* while the rename is refused the person is in their own (still unnamed) view: no notice */
var frame = document.createElement('iframe'); document.body.appendChild(frame);
var rn = makeViewNotice(r1.api, r1.keeper, frame.contentDocument); setInterval(rn.check, 1500);
/* the notice, in the real page: person works in their own view, then picks Default */
var nv = start(makePrivateViewKeeper, 0, 0), notice = makeViewNotice(nv.api, nv.keeper, document);
setInterval(notice.check, 1500);
var bar = function () { var b = document.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.firstChild.textContent : ''; };
setTimeout(function () { out.own_view_bar = bar(); nv.views.forEach(function (v) { v.active = false; }); }, 4000);
setTimeout(function () { out.default_bar = bar(); document.querySelector('#cloud-view-notice button').click(); }, 11000);
setTimeout(function () { out.after_back = names(nv); out.after_back_bar = bar(); }, 13000);
setTimeout(function () { out.r1_early = names(r1); var b = frame.contentDocument.getElementById('cloud-view-notice');
  out.r1_early_bar = b && b.style.display !== 'none' ? b.firstChild.textContent : ''; }, 8000);
/* creation refused for longer than the retries: the filter is never applied, and the notice says so */
var never = start(makePrivateViewKeeper, 1e9, 0), nn = makeViewNotice(never.api, never.keeper, document.createElement('iframe') && (function () {
  var f = document.createElement('iframe'); document.body.appendChild(f); return f.contentDocument; })());
setInterval(nn.check, 1500);
setTimeout(function () {
  out.create_new = names(c1); out.create_old = names(c0); out.rename_new = names(r1); out.rename_old = names(r0);
  out.create_applied = where(c1); out.rename_applied = where(r1);
}, 30000);
setTimeout(function () {
  out.never_views = names(never); out.never_applied = where(never);
  var b = never.keeper && document.querySelectorAll('iframe')[1].contentDocument.getElementById('cloud-view-notice');
  out.never_bar = b && b.style.display !== 'none' ? b.firstChild.textContent : '';
  document.title = JSON.stringify(out);
}, 50000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class RefusedViewChangeTests(unittest.TestCase):
    """When ONLYOFFICE refuses a create or rename (another person in View manager), the keeper tries again
    instead of leaving the person in the shared Default view; a notice shows when they are not in their own view."""

    @classmethod
    def setUpClass(cls):
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "locked.html"
            page.write_text("<!doctype html><title>x</title><body></body>" + LOCKED % (ONCE, block), encoding="utf-8")
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=60000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        cls.result = json.loads(re.search(r"<title>(\{.*?\})</title>", out, re.S).group(1).replace("&quot;", '"'))

    def test_refused_creation_is_retried_and_the_old_keeper_gave_up(self):
        self.assertEqual(self.result["create_old"], [], "the simulation must reproduce the bug: nobody's own view")
        self.assertEqual(self.result["create_new"], ["Private - Test User*"])

    def test_refused_rename_is_retried_on_the_same_view_never_a_second_one(self):
        self.assertEqual(self.result["rename_old"], ["Temporary View 1*"], "old keeper left an unnamed view")
        self.assertEqual(self.result["rename_new"], ["Private - Test User*"])

    def test_no_notice_in_ones_own_view_even_before_it_is_renamed(self):
        self.assertEqual(self.result["r1_early"], ["Temporary View 1*"])
        self.assertEqual(self.result["r1_early_bar"], "")
        self.assertEqual(self.result["own_view_bar"], "")

    def test_notice_in_the_shared_view_and_its_button_returns_to_ones_own(self):
        self.assertEqual(self.result["default_bar"],
                         "You are in the shared Default view: filters you change here change it for everyone.")
        self.assertEqual(self.result["after_back"], ["Private - Test User*"])
        self.assertEqual(self.result["after_back_bar"], "")

    def test_a_new_view_is_recognised_by_being_new_not_by_its_name(self):
        # 28 November 2026: the editor named new views "ViewN"; the keeper only knew "Temporary View N",
        # renamed nothing and made a view at every attempt. The first simulation's editor uses "ViewN".
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        self.assertNotIn("Temporary View \\d", block)
        self.assertIn("before.indexOf(v.asc_getName()) < 0", block)
        self.assertIn("mk('View' + (++n))", HARNESS)
        self.assertIn("mk('Temporary View ' + (++n))", LOCKED)

    def test_a_filter_waits_for_ones_own_view_and_is_applied_there(self):
        # Owner, 22 December 2026: the view is made at the first filter or sort, and the filter goes into it.
        self.assertEqual(self.result["create_applied"], ["Private - Test User"])
        self.assertEqual(self.result["rename_applied"], ["Private - Test User"])

    def test_a_filter_is_never_applied_outside_ones_own_view_and_the_notice_says_so(self):
        self.assertEqual(self.result["never_views"], [])
        self.assertEqual(self.result["never_applied"], [])
        self.assertEqual(self.result["never_bar"], "Your filter did not work just now. Try again.")

    def test_the_page_starts_the_notice(self):
        self.assertIn("var notice = makeViewNotice(api, keeper, doc);", EJS)
        self.assertIn("w.setInterval(notice.check, 1500);", EJS)
        self.assertNotIn("innerHTML", re.search(r"var makeViewNotice = (.*?)return \{ check: check \};", EJS, re.S).group(1))


# Sorting is shared (owner, 22 December 2026): ONLYOFFICE's sort rewrites the cells in every view. The first sort
# since the file was opened asks first, in our own dialog: "Sort" runs it, "Cancel" drops it; no question for filters,
# none for a second sort, and again after the file is opened again (a new page: a new keeper).
SORTS = """<script>
%s
function editor() {
  var views = [], n = 0;
  var mk = function (name) { var v = { visible: name, active: true };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { setTimeout(function () { v.visible = x; }, 300); }; return v; };
  var api = { filters: 0, sorts: [], keys: 0,
    asc_getNamedSheetViews: function () { return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { views.forEach(function (v) { v.active = false; }); views.push(mk('View' + (++n))); },
    asc_setActiveNamedSheetView: function (name) { views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function () {},
    asc_applyAutoFilter: function () { api.filters++; },
    asc_sortColFilter: function (how) { var a = views.filter(function (v) { return v.active; })[0];
      api.sorts.push(how + '@' + (a ? a.visible : 'Default')); }
  };
  return { api: api, views: views, mk: mk };
}
function page() {
  var f = document.createElement('iframe'); document.body.appendChild(f);
  var d = f.contentDocument; d.body.innerHTML = '<textarea id="sheet"></textarea>';
  d.addEventListener('keydown', function () { ed.api.keys++; });   /* the editor's own key listener */
  var ed = editor(), k = makePrivateViewKeeper(ed.api, 'Private - Asha', window, makeSortQuestion(d));
  var n = makeViewNotice(ed.api, k, d); k.run(); setInterval(n.check, 1500);
  var q = function () { return d.getElementById('cloud-sort-question'); };
  ed.question = function () { var b = q(); return b ? b.querySelector('p').textContent : ''; };
  ed.buttons = function () { var b = q(); return b ? [].map.call(b.querySelectorAll('button'), function (x) { return x.textContent; }) : []; };
  ed.focused = function () { return d.activeElement ? d.activeElement.textContent || d.activeElement.id : ''; };
  ed.press = function (label) { [].filter.call(q().querySelectorAll('button'), function (x) { return x.textContent === label; })[0].click(); };
  ed.key = function (key) { var t = d.activeElement || q(); t.dispatchEvent(new KeyboardEvent('keydown', { key: key, bubbles: true })); };
  ed.bar = function () { var b = d.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.firstChild.textContent : ''; };
  ed.role = function () { var b = q(); return b ? b.firstChild.getAttribute('role') + '/' + b.firstChild.getAttribute('aria-modal') : ''; };
  return ed;
}
var out = {};
var a = page();
setTimeout(function () { a.api.asc_applyAutoFilter({}); }, 300);                   /* a filter: no question */
setTimeout(function () { out.after_filter = a.question(); out.filters = a.api.filters; a.api.asc_sortColFilter('asc'); }, 3000);
setTimeout(function () { out.asked = a.question(); out.buttons = a.buttons(); out.role = a.role(); out.focus = a.focused();
  out.sorts_while_asking = a.api.sorts.slice(); a.key('Tab'); out.focus_after_tab = a.focused(); a.key('Tab');
  out.focus_after_two_tabs = a.focused(); out.keys_reaching_sheet = a.api.keys; a.api.asc_sortColFilter('asc');
  out.dialogs_on_second_call = document.querySelectorAll('iframe')[0].contentDocument.querySelectorAll('#cloud-sort-question').length;
  a.press('Cancel'); }, 3500);
setTimeout(function () { out.after_cancel = a.question(); out.sorts_after_cancel = a.api.sorts.slice(); out.bar_after_cancel = a.bar();
  a.api.asc_sortColFilter('desc'); }, 9000);
setTimeout(function () { out.asked_again = a.question(); a.press('Sort'); }, 9500);
setTimeout(function () { out.sorts_after_sort = a.api.sorts.slice(); a.api.asc_sortColFilter('asc'); }, 12000);
setTimeout(function () { out.second_sort_question = a.question(); out.sorts_second = a.api.sorts.slice(); }, 13000);
var e = page();                                                                      /* Esc = Cancel */
setTimeout(function () { e.api.asc_sortColFilter('asc'); }, 300);
setTimeout(function () { e.key('Escape'); }, 800);
setTimeout(function () { out.esc_question = e.question(); out.esc_sorts = e.api.sorts.slice(); out.esc_views = e.views.length; }, 3000);
var g = page();          /* the editor takes the focus back (test site, 22 December 2026): keys still go to the dialog */
setTimeout(function () { g.api.asc_sortColFilter('asc'); }, 300);
setTimeout(function () { document.querySelectorAll('iframe')[2].contentDocument.getElementById('sheet').focus();
  out.stolen_focus = g.focused(); g.key('x'); g.key('Tab'); out.tab_from_sheet = g.focused();
  document.querySelectorAll('iframe')[2].contentDocument.getElementById('sheet').focus(); g.key('Escape'); }, 1500);
setTimeout(function () { out.stolen_question = g.question(); out.stolen_sorts = g.api.sorts.slice(); out.stolen_keys = g.api.keys; }, 3000);
setTimeout(function () { var r = page(); r.api.asc_sortColFilter('asc');               /* the file opened again */
  setTimeout(function () { out.reopened = r.question(); document.title = JSON.stringify(out); }, 500); }, 14000);
</script>"""

SORT_TEXT = ("This file may be used by other people, and sorting can't be kept private: it changes the row order for "
             "everyone. Sort only if this is your own file. Do you still want to sort?")
BLOCK_RE = r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/"


@unittest.skipUnless(CHROME, "Chrome is not installed")
class SortQuestionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        block = re.search(BLOCK_RE, EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "sorts.html"
            page.write_text("<!doctype html><title>x</title><body></body>" + SORTS % block, encoding="utf-8")
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=30000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        cls.result = json.loads(re.search(r"<title>(\{.*?\})</title>", out, re.S).group(1).replace("&quot;", '"')
                                .replace("&#39;", "'"))

    def test_a_filter_asks_nothing(self):
        self.assertEqual(self.result["after_filter"], "")
        self.assertEqual(self.result["filters"], 1)

    def test_the_first_sort_asks_before_anything_runs(self):
        self.assertEqual(self.result["asked"], SORT_TEXT)
        self.assertEqual(self.result["buttons"], ["Cancel", "Sort"])
        self.assertEqual(self.result["role"], "alertdialog/true")
        self.assertEqual(self.result["sorts_while_asking"], [])
        self.assertEqual(self.result["dialogs_on_second_call"], 1, "a second sort while asking opens no second dialog")

    def test_keyboard_cancel_first_tab_stays_in_the_dialog_keys_do_not_reach_the_sheet(self):
        self.assertEqual(self.result["focus"], "Cancel")
        self.assertEqual(self.result["focus_after_tab"], "Sort")
        self.assertEqual(self.result["focus_after_two_tabs"], "Cancel")
        self.assertEqual(self.result["keys_reaching_sheet"], 0)

    def test_cancel_changes_nothing_and_shows_nothing(self):
        self.assertEqual(self.result["after_cancel"], "")
        self.assertEqual(self.result["sorts_after_cancel"], [])
        self.assertEqual(self.result["bar_after_cancel"], "")

    def test_esc_is_cancel_and_no_view_is_made(self):
        self.assertEqual(self.result["esc_question"], "")
        self.assertEqual(self.result["esc_sorts"], [])
        self.assertEqual(self.result["esc_views"], 0)

    def test_sort_runs_in_ones_own_view_and_the_next_sort_does_not_ask(self):
        self.assertEqual(self.result["asked_again"], SORT_TEXT, "after Cancel the next sort asks again")
        self.assertEqual(self.result["sorts_after_sort"], ["desc@Private - Asha"])
        self.assertEqual(self.result["second_sort_question"], "")
        self.assertEqual(self.result["sorts_second"], ["desc@Private - Asha", "asc@Private - Asha"])

    def test_keys_go_to_the_dialog_when_the_editor_took_the_focus_back(self):
        self.assertEqual(self.result["stolen_focus"], "sheet")
        self.assertEqual(self.result["tab_from_sheet"], "Cancel")
        self.assertEqual(self.result["stolen_question"], "", "Esc cancels wherever the focus is")
        self.assertEqual(self.result["stolen_sorts"], [])
        self.assertEqual(self.result["stolen_keys"], 0, "no key reaches the sheet while asking")

    def test_opened_again_it_asks_again(self):
        self.assertEqual(self.result["reopened"], SORT_TEXT)

    def test_the_page_asks_and_no_text_promises_private_sorting(self):
        block = re.search(BLOCK_RE, EJS, re.S).group(1)
        self.assertIn("var keeper = makePrivateViewKeeper(api, name, w, makeSortQuestion(doc), file);", EJS)
        self.assertIn("var SORT_CALLS = ['asc_sortColFilter', 'asc_sortCells', 'asc_setSortProps'];", block)
        self.assertNotIn("innerHTML", re.search(r"var makeSortQuestion = (.*?)var makePrivateViewKeeper", block, re.S).group(1))
        self.assertNotIn("filters and sorting you change", EJS)
        self.assertNotIn("filters and sorting do not change", EJS)
        self.assertIn("""show(active ? 'You are in "' + active.asc_getName() + '", another person’s view: filters you change """
                      """here change it for them.'""", EJS)
        self.assertIn("""'You are in the shared Default view: filters you change here change it for everyone.'""", EJS)
        guide = " ".join((ROOT / "docs/guides/office-editor.md").read_text(encoding="utf-8").split())
        self.assertIn("each person works in their own sheet view, so their filters don't change what others see. "
                      "Sorting changes the row order for everyone. Before a person's first sort in a file, the editor "
                      "asks whether to go ahead.", guide)


# An error inside one of the editor's own calls (owner, 29 December 2026, register OFFICE-15). A filter that waited for the
# person's own view failed inside a timer; the error was caught and dropped, and what the person typed after it was
# never saved. Now it ends as ONLYOFFICE's own errors do: the server's log, no more editing, their window.
STOPS = """<script>
%s
var ERR = -99;
function later() { var e = new TypeError('later broke'); e.stack = 'TypeError: later broke\\n at f (https://office.example.com/page?wopisrc=https%%3A%%2F%%2Fdrive%%2Ffiles%%2Fsecret&x=1:12:34)\\n at g (a.js:1:2)' + Array(3000).join(' x'); return e; }
function remembered() { return { 'cloud-own-view-failed:https://drive.example.com/wopi/files/one:sheet': '1' }; }
function page(o) {
  var views = [], out = { log: [], calls: [], applied: 0 }, reads = 0;
  var mk = function (name, active) { var v = { visible: name, active: active };
    v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { if (o.fails === 'rename') throw new Error('rename'); setTimeout(function () { v.visible = x; }, 300); }; return v; };
  if (o.own) views.push(mk('Private - Asha', o.own === 'active'));
  var fail = function (what) { out.applied++; if (o.fails === what) throw new TypeError(what + ' broke'); };
  var on = {}, said = null, store = o.store || {};
  var api = {
    asc_getNamedSheetViews: function () { if (o.fails === 'read' && ++reads > 3) throw new Error('read'); return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { if (o.fails === 'create') throw new Error('create');
      views.forEach(function (v) { v.active = false; }); views.push(mk('View1', true)); },
    asc_setActiveNamedSheetView: function (name) { if (o.fails === 'switch') throw new Error('switch');
      views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (name, f) { if (name === 'asc_onError') said = f; },
    asc_applyAutoFilter: function () { fail('filter'); },
    asc_sortColFilter: function () { fail('sort'); },
    asc_coAuthoringDisconnect: function () { out.calls.push('read only'); },
    sendEvent: function (name, id, level) { out.calls.push(name + ' ' + id + ' ' + level); if (said) said(id, level); }
  };
  var w = { console: { error: function () {} }, setTimeout: setTimeout.bind(window), clearTimeout: clearTimeout.bind(window),
            setInterval: setInterval.bind(window), clearInterval: clearInterval.bind(window),
            Asc: { c_oAscError: { ID: { EditingError: ERR }, Level: { NoCritical: 0 } } },
            AscCommon: o.nolog ? undefined : { sendClientLog: function (level, text, a) { out.log.push(level + ' ' + text.split('\\n')[0] + (a === api)); out.text = text; } },
            addEventListener: function (type, f) { on[type] = f; }, URL: URL,
            location: { href: 'https://office.example.com/editor/', origin: 'https://office.example.com' },
            sessionStorage: { getItem: function (k) { return store[k] || null; }, setItem: function (k, v) { store[k] = v; }, removeItem: function (k) { delete store[k]; } } };
  out.store = store;
  var f = document.createElement('iframe'); document.body.appendChild(f);
  var k = makePrivateViewKeeper(api, 'Private - Asha', w, o.ask ? function (go) { setTimeout(go, 100); } : null, 'https://drive.example.com/wopi/files/one');
  (o.heard || []).forEach(function (h) { setTimeout(function () { h(on, api, said, out); }, 3000); });
  if (o.quiet) { k.run(); setTimeout(function () { out.last = views.filter(function (v) { return v.active; }).length; }, 9000); return out; }
  if (!o.late) k.run();
  if (o.leave) views.forEach(function (v) { v.active = false; });
  var n = makeViewNotice(api, k, f.contentDocument); setInterval(n.check, 1500);
  try { api[o.ask ? 'asc_sortColFilter' : 'asc_applyAutoFilter']({}); } catch (e) { out.thrown = String(e); }
  var bar = function () { var b = f.contentDocument.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.firstChild.textContent : ''; };
  setTimeout(function () { out.first = out.applied; out.early = bar(); k.back(); try { api.asc_applyAutoFilter({}); } catch (e) { out.thrown = String(e); } }, 12000);
  setTimeout(function () { out.bar = bar(); out.last = out.applied; }, 18000);
  return out;
}
var all = {
  direct: page({ own: 'active', fails: 'filter' }), held: page({ own: 'there', leave: true, fails: 'filter' }), fresh: page({ fails: 'filter' }),
  sort: page({ own: 'active', ask: true, fails: 'sort' }), create: page({ fails: 'create' }), rename: page({ fails: 'rename' }),
  'switch': page({ own: 'there', late: true, fails: 'switch' }), nolog: page({ own: 'active', fails: 'filter', nolog: true }),
  /* an editor's call that failed later, in its own callback, after ONLYOFFICE's handler took itself off */
  callback: page({ own: 'active', quiet: true, heard: [function (on) { on.error({ error: later(), filename: 'https://office.example.com/sdkjs/cell/sdk-all.js' }); }] }),
  /* harmless: a line in the log, and the person goes on; an error in a change after it still ends the editing */
  refused: page({ own: 'active', quiet: true, heard: [function (on, api) {
    for (var i = 0; i < 9; i++) on.unhandledrejection({ reason: new DOMException('Write permission denied.', 'NotAllowedError') });
    on.unhandledrejection({}); api.asc_applyAutoFilter({}); }] }),
  layout: page({ own: 'active', quiet: true, heard: [function (on, api) {
    on.error({ error: later(), filename: 'https://office.example.com/hosting/wopi/cell/edit?wopisrc=x' }); api.asc_applyAutoFilter({}); }] }),
  after: page({ own: 'active', quiet: true, fails: 'filter', heard: [function (on, api) {
    on.unhandledrejection({ reason: new DOMException('no', 'AbortError') }); on.error({ error: later(), filename: '' }); api.asc_applyAutoFilter({}); }] }),
  theirs: page({ own: 'active', quiet: true, heard: [function (on, api, said) { said(ERR, 0); on.error({ error: later(), filename: '' }); }] }),
  foreign: page({ own: 'active', quiet: true, heard: [function (on) {
    on.error({ error: later(), filename: 'https://elsewhere.example.com/x.js' }); on.error({ error: later(), filename: 'chrome-extension://abc/x.js' });
    on.error({ error: null, filename: '', message: 'ResizeObserver loop completed with undelivered notifications.' });
    var e = later(); e.stack = 'at chrome-extension://abc/x.js:1:1'; on.unhandledrejection({ reason: e }); }] }),
  /* the own view that cannot be opened: remembered; next time the person is left in Default, a filter still tries */
  opening: page({ own: 'there', quiet: true, fails: 'switch' }),
  reopened: page({ own: 'there', quiet: true, fails: 'switch', store: remembered() }),
  refiltered: page({ own: 'there', fails: 'switch', store: remembered() }),
  mended: page({ own: 'there', store: remembered() }),
  read: page({ fails: 'read' }), fine: page({ own: 'active' })
};
setTimeout(function () { document.title = JSON.stringify(all); }, 19000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class ErrorsEndTheEditing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        block = re.search(BLOCK_RE, EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "stops.html"
            page.write_text("<!doctype html><title>x</title><body></body>" + STOPS % block, encoding="utf-8")
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=30000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        cls.result = json.loads(re.search(r"<title>(\{.*?\})</title>", out, re.S).group(1).replace("&quot;", '"'))

    def test_wherever_it_fails_the_person_sees_it_and_cannot_type_on(self):
        for name, text in (("direct", "TypeError: filter broke"), ("held", "TypeError: filter broke"), ("fresh", "TypeError: filter broke"),
                           ("sort", "TypeError: sort broke"), ("create", "Error: create"), ("rename", "Error: rename"), ("switch", "Error: switch")):
            with self.subTest(name):
                seen = self.result[name]
                self.assertEqual(seen["log"], ["error changesError: Error: " + text + "true"])      # what tools/editor_safety.py looks for
                self.assertEqual(seen["calls"], ["read only", "asc_onError -99 0"])                  # once each, no second window
                self.assertEqual(seen["last"], seen["first"], "nothing runs in the editor after it")
                self.assertNotIn("thrown", seen)
                self.assertEqual((seen["early"], seen["bar"]), ("", ""), "no second notice beside ONLYOFFICE's window")

    def test_the_editing_ends_even_when_the_log_cannot_be_reached(self):
        self.assertEqual(self.result["nolog"]["calls"], ["read only", "asc_onError -99 0"])

    def test_views_that_cannot_be_read_change_nothing_and_the_notice_says_so(self):
        seen = self.result["read"]
        self.assertEqual((seen["calls"], seen["applied"]), ([], 0))
        self.assertEqual(seen["early"], "Your filter did not work just now. Try again.")

    def test_an_error_in_a_later_callback_ends_it_too(self):
        self.assertEqual(self.result["callback"]["log"], ["error changesError: Error: TypeError: later broketrue"])
        self.assertEqual(self.result["callback"]["calls"], ["read only", "asc_onError -99 0"])

    def test_a_refused_promise_or_an_error_in_the_layout_leaves_the_document_editable(self):
        for name, line, lines in (("refused", "warn cloud-integrations: a refused promise, editing goes on: Error: NotAllowedError: Write permission denied.true", 5),
                                  ("layout", "warn cloud-integrations: an error beside the sheet, editing goes on: Error: TypeError: later broketrue", 1)):
            with self.subTest(name):
                self.assertEqual((self.result[name]["calls"], self.result[name]["applied"]), ([], 1))      # the filter after it was applied
                self.assertEqual(self.result[name]["log"], [line] * lines)
        self.assertNotIn("wopisrc", self.result["layout"]["text"])
        self.assertEqual(self.result["after"]["calls"], ["read only", "asc_onError -99 0"])
        self.assertEqual([x.split(":")[0] for x in self.result["after"]["log"]], ["warn cloud-integrations", "warn cloud-integrations", "error changesError"])

    def test_nothing_happens_twice_or_for_somebody_elses_script(self):
        for name in ("theirs", "foreign"):
            with self.subTest(name):
                self.assertEqual((self.result[name]["log"], self.result[name]["calls"]), ([], []))

    def test_the_log_does_not_name_the_file_and_has_an_end(self):
        text = self.result["callback"]["text"]
        self.assertNotIn("secret", text)
        self.assertNotIn("wopisrc", text)
        self.assertIn("https://office.example.com/page:12:34)", text)
        self.assertIn("a.js:1:2", text)
        self.assertLessEqual(len(text), 4000)

    def test_an_own_view_that_cannot_be_opened_does_not_lock_the_person_out(self):
        self.assertEqual(self.result["opening"]["calls"], ["read only", "asc_onError -99 0"])
        self.assertEqual(list(self.result["opening"]["store"].values()), ["1"])
        again = self.result["reopened"]
        self.assertEqual((again["calls"], again["last"]), ([], 0))                    # in Default, editing goes on
        self.assertEqual(again["log"], ["warn cloud-integrations: the own view failed at the last opening, not opened by itself nowtrue"])
        self.assertEqual(self.result["refiltered"]["calls"], ["read only", "asc_onError -99 0"])      # only the automatic switch is left out
        self.assertEqual((self.result["mended"]["calls"], self.result["mended"]["store"]), ([], {}))   # it works again: forgotten

    def test_without_an_error_nothing_ends(self):
        self.assertEqual((self.result["fine"]["calls"], self.result["fine"]["log"], self.result["fine"]["last"]), ([], [], 2))

    def test_every_changing_call_of_the_block_goes_through_act(self):
        block = re.search(BLOCK_RE, EJS, re.S).group(1)
        keeper = re.sub(r"/\*.*?\*/", "", block[block.index("var makePrivateViewKeeper"):block.index("var makeViewNotice")], flags=re.S)
        for call in ("asc_setActiveNamedSheetView(", "asc_addNamedSheetView(", ".asc_setName(", "original.apply("):
            for line in [x for x in keeper.splitlines() if call in x]:
                self.assertRegex(line, r"act\(function \(\) \{|try \{ api.asc_setActiveNamedSheetView\(name\); \} catch \(e\) \{ switchFailed\(key, true\); throw e; \}", line.strip())


@unittest.skipUnless(CHROME, "Chrome is not installed")
class PrivateSheetViewTests(unittest.TestCase):
    def run_simulation(self):
        block = re.search(r"/\* PRIVATE-VIEWS-BEGIN \*/(.*?)/\* PRIVATE-VIEWS-END \*/", EJS, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "sim.html"
            page.write_text("<!doctype html><title>x</title>" + HARNESS % (OLD, block))
            out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--virtual-time-budget=20000",
                                  "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
        return json.loads(re.search(r"<title>(\{.*?\})</title>", out).group(1).replace("&quot;", '"'))

    def test_old_logic_loops_and_new_logic_creates_exactly_one_named_view(self):
        result = self.run_simulation()
        self.assertGreater(result["old"], 3, "the simulation must reproduce the loop with the old algorithm")
        self.assertEqual(result["fixed"], ["Private - Asha"])

    def test_a_visit_makes_no_view_and_the_first_filter_goes_into_the_new_one(self):
        result = self.run_simulation()
        self.assertEqual(result["visit_only"], [], "a visit alone makes no view")
        self.assertEqual(result["fixed_applied"], ["Private - Asha"])

    def test_a_visit_moves_the_person_into_the_view_they_already_have(self):
        self.assertEqual(self.run_simulation()["own_on_visit"], ["Private - Asha*"])

    def test_at_the_cap_the_filter_applies_in_the_normal_view_as_before(self):
        self.assertEqual(self.run_simulation()["full_applied"], ["Default"])

    def test_a_sheet_with_many_views_gets_no_new_one(self):
        result = self.run_simulation()
        self.assertEqual(result["cap"], 20)
        self.assertEqual(result["full"], 20, "no view is added to a sheet that already has the cap")
        self.assertEqual(result["below"], ["Private - Asha"], "below the cap the person still gets one")

    def test_the_block_is_what_the_editor_page_uses(self):
        self.assertIn("var keeper = makePrivateViewKeeper(api, name, w, makeSortQuestion(doc), file);", EJS)
        self.assertIn("registerCallback('asc_onActiveSheetChanged', keeper.schedule)", EJS)


if __name__ == "__main__":
    unittest.main()
