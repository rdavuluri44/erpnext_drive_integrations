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
import sys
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
var full = simulate(makePrivateViewKeeper, 25);
var visit = simulate(makePrivateViewKeeper, 0, true), own = fakeEditor(0);
own.views.push((function () { var v = { visible: 'Private - Asha', active: false };
  v.asc_getName = function () { return v.visible; }; v.asc_getIsActive = function () { return v.active; }; return v; })());
var ownKeeper = makePrivateViewKeeper(own.api, 'Private - Asha', window); ownKeeper.run();
setTimeout(function () {
  var names = function (ed) { return ed.views.map(function (v) { return v.visible; }); };
  var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
  document.title = JSON.stringify({ old: names(a).length, fixed: names(b),
    full: names(full).length, full_own: names(full).filter(function (x) { return x.indexOf('Person') < 0; }),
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
function lockingEditor(createLock, renameLock, deleteLock) {
  var views = [], n = 0, listeners = [], canCreate = !createLock, canRename = !renameLock, canDelete = !deleteLock;
  setTimeout(function () { canDelete = true; }, deleteLock || 0);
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
  var applied = [], asks = [];
  api.asc_deleteNamedSheetViews = function (list) { asks.push(list.length); if (canDelete) list.forEach(function (v) { views.splice(views.indexOf(v), 1); }); };
  return { api: api, views: views, applied: applied, asks: asks };
}
function start(factory, createLock, renameLock, doc, deleteLock) {
  var ed = lockingEditor(createLock, renameLock, deleteLock);
  var k = factory(ed.api, 'Private - Test User', window, null, '', doc && makeFilterNotice(doc, window));
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', k.schedule); k.run(); ed.keeper = k;
  ed.api.asc_applyAutoFilter({});   /* the person's first filter on the sheet */
  return ed;
}
var where = function (ed) { return ed.applied.map(function (v) { return v === 'Default' ? v : v.visible; }); };
var names = function (ed) { return ed.views.map(function (v) { return v.visible + (v.active ? '*' : ''); }); };
var out = {};
var c1 = start(makePrivateViewKeeper, 6000, 0), c0 = start(makeOnce, 6000, 0);       /* creation refused at first */
var r1 = start(makePrivateViewKeeper, 0, 2000), r0 = start(makeOnce, 0, 2000);       /* rename refused at first */
/* the person picks Default by hand after their filter: nothing on the screen says anything about views */
var nv = start(makePrivateViewKeeper, 0, 0, document);
var bar = function (d) { var b = d.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.textContent : ''; };
setTimeout(function () { nv.views.forEach(function (v) { v.active = false; }); }, 4000);
setTimeout(function () { out.default_bar = bar(document); }, 11000);
setTimeout(function () { out.r1_early = [names(r1), r1.applied.length]; }, 1500);
/* creation refused for longer than a filter waits: it is never applied, one line says so and goes by itself */
/* the rename refused twice: the view the page made goes, the ones that were there or are made by hand stay, the filter is not applied */
var frames = [0, 1, 2, 3].map(function () { var f = document.createElement('iframe'); document.body.appendChild(f); return f.contentDocument; });
var never = start(makePrivateViewKeeper, 1e9, 0, frames[0]), again = start(makePrivateViewKeeper, 25000, 0, frames[1]);
setTimeout(function () { out.never_bar = bar(frames[0]); out.never_buttons = frames[0].querySelectorAll('button').length; }, 22000);
setTimeout(function () { out.never_gone = bar(frames[0]); }, 28500);
var hand = function (ed, name, active) { var v = { visible: name, active: !!active }; v.asc_getName = function () { return v.visible; };
  v.asc_getIsActive = function () { return v.active; }; v.asc_setName = function () { out.touched_by_hand = true; }; if (active) ed.views.forEach(function (x) { x.active = false; }); ed.views.push(v); };
var refused = start(makePrivateViewKeeper, 0, 1e9, frames[2], 9000);         /* and the delete is refused at first */
hand(refused, 'View7');
setTimeout(function () { out.refused_line = bar(frames[2]); out.refused_early = names(refused); }, 7500);
setTimeout(function () { hand(refused, 'View8'); }, 8000);
/* the person makes a view by hand in the same moment: it is never taken for ours */
var both = start(makePrivateViewKeeper, 1e9, 0, frames[3]);
both.api.asc_addNamedSheetView(null, true); hand(both, 'View1', true);
/* the next filter takes the line away at once, and it works */
setTimeout(function () { out.again_before = bar(frames[1]); again.api.asc_applyAutoFilter({}); out.again_after = bar(frames[1]); }, 23000);
setTimeout(function () {
  out.create_new = names(c1); out.create_old = names(c0); out.rename_new = names(r1); out.rename_old = names(r0);
  out.create_applied = where(c1); out.rename_applied = where(r1);
}, 30000);
setTimeout(function () {
  out.refused_views = names(refused); out.refused_applied = where(refused); out.refused_asks = refused.asks.length;
  out.both_views = names(both); out.both_applied = where(both);
  out.never_views = names(never); out.never_applied = where(never); out.again_applied = where(again);
  document.title = JSON.stringify(out);
}, 50000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class RefusedViewChangeTests(unittest.TestCase):
    """When ONLYOFFICE refuses a create or rename (another person in View manager), the keeper tries again
    instead of leaving the person in the shared Default view; one line tells a filter that could not be applied, nothing else."""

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

    def test_nothing_on_the_screen_says_in_which_view_a_person_is(self):
        # Owner, 30 December 2026, replacing the notice of 23 November 2026 with its button "Back to my view".
        self.assertEqual(self.result["r1_early"], [["Temporary View 1*"], 0], "the filter waits until the view has its name")
        self.assertEqual(self.result["default_bar"], "")
        for gone in ("Back to my view", "shared Default view", "person\u2019s view", "makeViewNotice", "keeper.back"):
            self.assertNotIn(gone, EJS)

    def test_the_one_line_has_no_button_and_goes_by_itself_or_at_the_next_filter(self):
        line = "Your filter did not work just now. Try again."
        self.assertEqual((self.result["never_bar"], self.result["never_buttons"], self.result["never_gone"]), (line, 0, ""))
        self.assertEqual((self.result["again_before"], self.result["again_after"]), (line, ""))
        self.assertEqual(self.result["again_applied"], ["Private - Test User"])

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

    def test_a_view_that_could_not_be_named_goes_again_and_nobody_elses(self):
        # One more "ViewN" would be left in the file at every visit (30 December 2026).
        self.assertEqual(self.result["refused_early"], ["Temporary View 1", "View7"], "the delete was refused too: the person is out of it, tried again later")
        self.assertEqual(self.result["refused_views"], ["View7", "View8"])
        self.assertEqual((self.result["refused_applied"], self.result["refused_line"]), ([], "Your filter did not work just now. Try again."))
        self.assertLess(self.result["refused_asks"], 5)
        self.assertEqual((self.result["both_views"], self.result["both_applied"]), (["View1*"], []))
        self.assertNotIn("touched_by_hand", self.result)

    def test_the_line_is_plain_text(self):
        self.assertNotIn("innerHTML", re.search(r"var makeFilterNotice = (.*?)PRIVATE-VIEWS-END", EJS, re.S).group(1))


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
  var ed = editor(), k = makePrivateViewKeeper(ed.api, 'Private - Asha', window, makeSortQuestion(d), '', makeFilterNotice(d, window)); k.run();
  var q = function () { return d.getElementById('cloud-sort-question'); };
  ed.question = function () { var b = q(); return b ? b.querySelector('p').textContent : ''; };
  ed.buttons = function () { var b = q(); return b ? [].map.call(b.querySelectorAll('button'), function (x) { return x.textContent; }) : []; };
  ed.focused = function () { return d.activeElement ? d.activeElement.textContent || d.activeElement.id : ''; };
  ed.press = function (label) { [].filter.call(q().querySelectorAll('button'), function (x) { return x.textContent === label; })[0].click(); };
  ed.key = function (key) { var t = d.activeElement || q(); t.dispatchEvent(new KeyboardEvent('keydown', { key: key, bubbles: true })); };
  ed.bar = function () { var b = d.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.textContent : ''; };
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
        self.assertIn("var keeper = makePrivateViewKeeper(api, name, w, makeSortQuestion(doc), file, makeFilterNotice(doc, w), makeNameMark(w, user));", EJS)
        self.assertIn("var SORT_CALLS = ['asc_sortColFilter', 'asc_sortCells', 'asc_setSortProps'];", block)
        self.assertNotIn("innerHTML", re.search(r"var makeSortQuestion = (.*?)var makePrivateViewKeeper", block, re.S).group(1))
        self.assertNotIn("filters and sorting you change", EJS)
        self.assertNotIn("filters and sorting do not change", EJS)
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
  var on = {}, heardBy = [], said = function () { var a = arguments; heardBy.forEach(function (f) { f.apply(null, a); }); }, store = o.store || {};
  var api = {
    asc_getNamedSheetViews: function () { if (o.fails === 'read' && ++reads > 3) throw new Error('read'); return views.slice(); },
    asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { if (o.fails === 'create') throw new Error('create');
      views.forEach(function (v) { v.active = false; }); views.push(mk('View1', true)); },
    asc_setActiveNamedSheetView: function (name) { if (o.fails === 'switch') throw new Error('switch');
      views.forEach(function (v) { v.active = v.visible === name; }); },
    asc_registerCallback: function (name, f) { if (name === 'asc_onError') heardBy.push(f); },
    asc_applyAutoFilter: function () { fail('filter'); },
    asc_sortColFilter: function () { fail('sort'); },
    asc_coAuthoringDisconnect: function () { out.calls.push('read only'); },
    sendEvent: function (name, id, level) { out.calls.push(name + ' ' + id + ' ' + level); said(id, level); }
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
  var k = makePrivateViewKeeper(api, 'Private - Asha', w, o.ask ? function (go) { setTimeout(go, 100); } : null, 'https://drive.example.com/wopi/files/one', makeFilterNotice(f.contentDocument, window));
  (o.heard || []).forEach(function (h) { setTimeout(function () { h(on, api, said, out); }, 3000); });
  if (o.quiet) { k.run(); setTimeout(function () { out.last = views.filter(function (v) { return v.active; }).length; }, 9000); return out; }
  if (!o.late) k.run();
  if (o.leave) views.forEach(function (v) { v.active = false; });
  try { api[o.ask ? 'asc_sortColFilter' : 'asc_applyAutoFilter']({}); } catch (e) { out.thrown = String(e); }
  var bar = function () { var b = f.contentDocument.getElementById('cloud-view-notice'); return b && b.style.display !== 'none' ? b.textContent : ''; };
  setTimeout(function () { out.early = bar(); }, 2500);
  setTimeout(function () { out.first = out.applied; try { api.asc_applyAutoFilter({}); } catch (e) { out.thrown = String(e); } }, 12000);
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
        keeper = re.sub(r"/\*.*?\*/", "", block[block.index("var makePrivateViewKeeper"):block.index("var makeFilterNotice")], flags=re.S)
        for call in ("asc_setActiveNamedSheetView(", "asc_deleteNamedSheetViews(", "asc_addNamedSheetView(", ".asc_setName(", "original.apply("):
            for line in [x for x in keeper.splitlines() if call in x]:
                self.assertRegex(line, r"act\(function \(\) \{|try \{ api.asc_setActiveNamedSheetView\(mine.asc_getName\(\)\); \} catch \(e\) \{ switchFailed\(true\); throw e; \}", line.strip())


# Sheets by their own id, somebody else's view, and a file opened again in the same tab (owner, 30 December 2026).
SHEETS = """<script>
%s
function book() {
  var n = 0, on = {}, sheets = ['a', 'b', 'c'].map(function (id) { return { id: id, views: [] }; }), at = 0;
  var fire = function (name) { (on[name] || []).forEach(function (f) { f(); }); };
  var mk = function (name, active, filters) { var v = { name: name, active: active, filters: filters || [] };
    v.asc_getName = function () { return v.name; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { setTimeout(function () { v.name = x; }, 300); }; return v; };
  var ed = { applied: [], active: function () { return sheets[at].views.filter(function (v) { return v.active; })[0]; }, mk: mk,
    sheets: function () { return sheets; }, go: function (id) { at = sheets.map(function (s) { return s.id; }).indexOf(id); fire('asc_onActiveSheetChanged'); },
    put: function (id, place) { sheets.splice(place, 0, { id: id, views: [] }); at = place; fire('asc_onActiveSheetChanged'); },
    reopen: function () { fire('asc_onCloseFile'); var old = sheets; sheets = null;
      setTimeout(function () { sheets = old.map(function (s) { return { id: 'new-' + s.id, views: [] }; }); at = 0; fire('asc_onDocumentContentReady'); }, 2000); } };
  ed.api = {
    asc_getActiveWorksheetId: function () { return sheets[at].id; }, asc_getActiveWorksheetIndex: function () { return at; },
    asc_getNamedSheetViews: function () { return sheets[at].views.slice(); }, asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { var from = ed.active(); sheets[at].views.forEach(function (v) { v.active = false; });
      sheets[at].views.push(mk('View' + (++n), true, from ? from.filters.slice() : [])); },     /* as theirs: a copy of the active view */
    asc_setActiveNamedSheetView: function (name) { sheets[at].views.forEach(function (v) { v.active = v.name === name; }); },
    asc_registerCallback: function (e, f) { (on[e] = on[e] || []).push(f); },
    asc_applyAutoFilter: function (what) { var v = ed.active(); ed.applied.push((v ? v.name : 'Default') + ':' + what); if (v) v.filters.push(what); }
  };
  ed.keeper = makePrivateViewKeeper(ed.api, 'Private - Asha', window, null, '', makeFilterNotice(document, window));
  ed.api.asc_registerCallback('asc_onActiveSheetChanged', ed.keeper.schedule); ed.keeper.run();
  ed.names = function () { var o = {}; sheets.forEach(function (s) { o[s.id] = s.views.map(function (v) { return v.name + (v.active ? '*' : '') + ':' + v.filters.join('+'); }); }); return o; };
  return ed;
}
var out = {}, moved = book(), theirs = book(), full = book(), again = book(), left = book();
moved.api.asc_applyAutoFilter('one');
setTimeout(function () { moved.put('x', 0); }, 2000);                    /* every sheet has another place now */
['a', 'b', 'c', 'x', 'b'].forEach(function (id, i) { setTimeout(function () { moved.go(id); }, 4000 + i * 1500); });
theirs.sheets()[0].views.push(theirs.mk('Private - Ravi', true, ['his']));
theirs.api.asc_applyAutoFilter('mine');
for (var i = 0; i < 25; i++) full.sheets()[0].views.push(full.mk('Private - Person ' + i, i === 0, ['his']));
full.api.asc_applyAutoFilter('mine');
/* the filter waited, the person went to another sheet: it is dropped, and no view is made when they come back */
left.api.asc_addNamedSheetView = function () {}; left.api.asc_applyAutoFilter('one'); setTimeout(function () { left.go('b'); }, 500);
again.api.asc_applyAutoFilter('one');
setTimeout(function () { again.reopen(); out.closed = again.applied.slice(); again.api.asc_applyAutoFilter('lost'); 
  out.line = document.getElementById('cloud-view-notice').textContent; }, 3000);
setTimeout(function () { out.opened_again = again.names(); again.api.asc_applyAutoFilter('two'); }, 9000);
setTimeout(function () { var made = 0; left.api.asc_addNamedSheetView = function () { made++; }; left.go('a'); setTimeout(function () { out.left = [made, left.applied]; }, 3000); }, 11000);
setTimeout(function () { out.moved = moved.names(); out.theirs = theirs.names().a; out.theirs_applied = theirs.applied; out.full = full.names().a[0];
  out.full_count = full.names().a.length; out.full_applied = full.applied; out.again = again.names(); out.again_applied = again.applied;
  document.title = JSON.stringify(out); }, 15000);
</script>"""

SIGN = """<script>
%s
function editor(o) {
  var on = {}, drawn = [], heard = [], w = document.createElement('iframe'); document.body.appendChild(w); w = w.contentWindow;
  var loaded = o.loaded, api = { asc_registerCallback: function (e, f) { on[e] = f; },
    asc_Resize: function () { drawn.push(loaded ? 'resize' : 'TOO EARLY'); }, asc_setSkin: function (x) { drawn.push(loaded ? 'skin ' + x : 'TOO EARLY'); }, asc_setZoom: function (x) { drawn.push(loaded ? 'zoom ' + x : 'TOO EARLY'); } };
  w.Asc = { editor: api };
  var ed = { w: w, api: api, drawn: drawn, layouts: 0, on: on, load: function (yes) { loaded = yes; on[yes ? 'asc_onDocumentContentReady' : 'asc_onCloseFile'](); } };
  ed.sign = makeOpenSign(w, function () { ed.layouts++; });
  if (!o.unfollowed) ed.sign.follow();
  w.addEventListener('resize', function (e) { if (!e.isTrusted) api.asc_Resize(); });   /* as the editor's own listeners; the browser's own at a new empty frame is left out */
  return ed;
}
var out = {}, soon = function (f, ms) { setTimeout(f, ms); };
var first = editor({}), text = editor({ unfollowed: true });
first.sign.redraw(); first.sign.redraw(); first.sign.whenOpen(function () { first.api.asc_setSkin('ours'); }); text.sign.redraw();
soon(function () { out.before = first.drawn.slice(); out.text_before = text.drawn.length;
  first.load(true); first.sign.redraw(); first.sign.redraw(); out.at_once = first.drawn.slice();
  Promise.resolve().then(function () {}).then(function () {}).then(function () { out.before_the_paint = first.drawn.slice(); });
  text.sign.ready(); }, 100);
soon(function () { out.after = first.drawn.slice(); out.layouts = first.layouts; out.text_after = text.drawn.length;
  first.drawn.length = 0; first.w.dispatchEvent(new Event('resize')); first.api.asc_setZoom(1); out.open = first.drawn.slice();
  first.drawn.length = 0; first.load(false); first.sign.redraw(); first.w.dispatchEvent(new Event('resize')); first.api.asc_Resize();
  first.api.asc_setZoom(2); first.api.asc_setSkin('theirs'); first.sign.whenOpen(function () { first.api.asc_setSkin('ours'); }); }, 300);
soon(function () { out.reading = first.drawn.slice(); first.load(true); }, 500);
soon(function () { out.read = first.drawn.slice(); document.title = JSON.stringify(out); }, 700);
</script>"""


def in_chrome(html, budget=30000):
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text("<!doctype html><title>x</title><body></body>" + html, encoding="utf-8")
        out = subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--virtual-time-budget={budget}",
                              "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=120).stdout
    return json.loads(re.search(r"<title>(\{.*?\})</title>", out, re.S).group(1).replace("&quot;", '"').replace("&gt;", ">"))


@unittest.skipUnless(CHROME, "Chrome is not installed")
class SheetsByTheirOwnId(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = in_chrome(SHEETS % re.search(BLOCK_RE, EJS, re.S).group(1))

    def test_a_sheet_put_in_makes_no_view_on_sheets_nobody_filtered(self):
        self.assertEqual(self.result["moved"], {"x": [], "a": ["Private - Asha*:one"], "b": [], "c": []})

    def test_a_filter_in_somebody_elses_view_goes_into_a_fresh_own_one(self):
        self.assertEqual(self.result["theirs"], ["Private - Ravi:his", "Private - Asha*:mine"])
        self.assertEqual(self.result["theirs_applied"], ["Private - Asha:mine"])

    def test_with_25_views_it_still_goes_into_a_fresh_own_one(self):
        self.assertEqual((self.result["full_applied"], self.result["full"], self.result["full_count"]), (["Private - Asha:mine"], "Private - Person 0:his", 26))

    def test_a_filter_dropped_with_its_sheet_leaves_no_view_behind(self):
        self.assertEqual(self.result["left"], [0, []])

    def test_a_file_opened_again_in_the_tab_starts_clean(self):
        self.assertEqual(self.result["closed"], ["Private - Asha:one"])
        self.assertEqual(self.result["line"], "Your filter did not work just now. Try again.")
        self.assertEqual(self.result["opened_again"], {"new-a": [], "new-b": [], "new-c": []})
        self.assertEqual(self.result["again"]["new-a"], ["Private - Asha*:two"])
        self.assertEqual(self.result["again_applied"], ["Private - Asha:one", "Private - Asha:two"])


# Never the wrong view, and two people of the same name (review of 30 December 2026). As theirs: a delete goes by name.
WRONG = """<script>
%s
function sheet() {
  var s = { views: [], deleted: [] };
  s.mk = function (name, active, refuses) { var v = { name: name, active: !!active };
    v.asc_getName = function () { return v.name; }; v.asc_getIsActive = function () { return v.active; };
    v.asc_setName = function (x) { v.asked = x; if (!refuses || Date.now() - start > refuses) setTimeout(function () { v.name = x; }, 300); }; return v; };
  s.pick = function (name) { s.views.forEach(function (v) { v.active = v.name === name; }); };
  s.names = function () { return s.views.map(function (v) { return v.name; }); };
  return s;
}
function person(s, o) {
  var api = { applied: [], asc_getNamedSheetViews: function () { return s.views.slice(); }, asc_isProtectedSheet: function () { return false; },
    asc_addNamedSheetView: function () { if (o.none) return; s.pick(null); s.views.push(s.mk(o.made || 'View1', true, o.unnamed)); },
    asc_setActiveNamedSheetView: s.pick, asc_registerCallback: function () {},
    asc_deleteNamedSheetViews: function (list) { if (o.undeleted && !o.undeleted()) return;
      list.forEach(function (d) { s.deleted.push(d.name); for (var i = 0; i < s.views.length; i++) if (s.views[i].name === d.name) { s.views.splice(i, 1); break; } }); },
    asc_applyAutoFilter: function () { var a = s.views.filter(function (v) { return v.active; })[0]; api.applied.push(a ? a.name : 'Default'); } };
  var keeper = makePrivateViewKeeper(api, o.plain || 'Private - Asha', window, null, '', null, o.mark);
  keeper.run(); return api;
}
/* two people, each with their own eyes on the same views: what is active is each one's own; both new views get the same name */
function together(s, who) {
  var active = null, seen = [], mine = function (v) { var m = seen.filter(function (x) { return x.of === v; })[0];
    if (!m) { m = { of: v, asc_getName: function () { return v.name; }, asc_getIsActive: function () { return active === v; }, asc_setName: v.asc_setName }; seen.push(m); } return m; };
  var api = { applied: [], asc_getNamedSheetViews: function () { return s.views.map(mine); }, asc_isProtectedSheet: function () { return false; }, asc_registerCallback: function () {},
    asc_addNamedSheetView: function () { var v = s.mk('View1', false, 12000); active = v; setTimeout(function () { s.views.push(v); }, 50); },
    asc_setActiveNamedSheetView: function (name) { active = s.views.filter(function (v) { return v.name === name; })[0] || null; },
    asc_deleteNamedSheetViews: function (list) { list.forEach(function (m) { s.deleted.push(m.of.name); s.views.splice(s.views.indexOf(m.of), 1); }); },
    asc_applyAutoFilter: function () { api.applied.push(active ? active.name : 'Default'); } };
  makePrivateViewKeeper(api, 'Private - ' + who, window, null, '', null).run(); return api;
}
var out = {}, start = Date.now();
var pair = sheet(), asha = together(pair, 'Asha'), ravi = together(pair, 'Ravi');
asha.asc_applyAutoFilter(); ravi.asc_applyAutoFilter();
setTimeout(function () { out.pair_early = [pair.names(), asha.applied, ravi.applied].map(function (x) { return x.slice(); }); }, 11000);
setTimeout(function () { asha.asc_applyAutoFilter(); ravi.asc_applyAutoFilter(); }, 20000);
/* a colleague's new view comes while ours is refused, and the person goes into it */
var theirs = sheet(), one = person(theirs, { none: true }); one.asc_applyAutoFilter();
var his = theirs.mk('View9', false);
setTimeout(function () { theirs.views.push(his); }, 1000); setTimeout(function () { theirs.pick('View9'); }, 2000);
/* a colleague's view gets the same name in the same moment, and keeps it for good */
var same = sheet(), two = person(same, { unnamed: 12000 }), other = same.mk('View1', false);
two.asc_applyAutoFilter(); setTimeout(function () { same.views.push(other); }, 100);
setTimeout(function () { out.same_early = [same.names(), same.deleted.slice()]; }, 11000);
/* the person names the view that is to go; and one that still waits for its name */
var named = sheet(), three = person(named, { unnamed: 1e9, undeleted: function () { return Date.now() - start > 9000; } }); three.asc_applyAutoFilter();
setTimeout(function () { named.views[0].name = 'My look'; }, 8000);
var early = sheet(), four = person(early, { unnamed: 1e9 }); four.asc_applyAutoFilter();
setTimeout(function () { early.views[0].name = 'My look'; }, 1500);
/* another person's view has the same name, so the editor puts a number behind ours while it waits for its own name */
var numbered = sheet(), five = person(numbered, { unnamed: 1500 }); five.asc_applyAutoFilter();
setTimeout(function () { numbered.views[0].name = 'View1 (2)'; }, 1000);
/* two people of one name filter at the same moment, before the list of people is complete; the editor puts a number behind the second one's name, as patch 20 does.
   Then the first one's view goes, and the second one's gets its name back; the first one filters again */
var at_once = sheet(), complete = false, list_later = function (id) { return function () { return complete ? ' (' + id + ')' : ''; }; };
var eyes = function (id) { var active = null, seen = [], mine = function (v) { var m = seen.filter(function (x) { return x.of === v; })[0];
    if (!m) { m = { of: v, asc_getName: function () { return v.name; }, asc_getIsActive: function () { return active === v; }, asc_setName: function (x) { setTimeout(function () { v.asked = x; number(); }, 600); } }; seen.push(m); } return m; };
  var number = function () { var taken = []; at_once.views.forEach(function (v) { var n = v.asked, i = 2; while (taken.indexOf(n) >= 0) n = v.asked + ' (' + i++ + ')'; taken.push(n); v.name = n; }); };
  var api = { applied: [], asc_getNamedSheetViews: function () { return at_once.views.map(mine); }, asc_isProtectedSheet: function () { return false; }, asc_registerCallback: function () {},
    asc_addNamedSheetView: function () { var v = { asked: 'View1' }; active = v; at_once.views.push(v); number(); },
    asc_setActiveNamedSheetView: function (name) { active = at_once.views.filter(function (v) { return v.name === name; })[0] || null; },
    asc_deleteNamedSheetViews: function (list) { list.forEach(function (m) { at_once.views.splice(at_once.views.indexOf(m.of), 1); }); number(); },
    asc_applyAutoFilter: function () { api.applied.push(active ? at_once.views.indexOf(active) + ' ' + active.name : 'Default'); } };
  makePrivateViewKeeper(api, 'Private - Asha', window, null, '', null, list_later(id)).run(); return api; };
var asha1 = eyes('1abc'), asha2 = eyes('2abc'); asha1.asc_applyAutoFilter(); asha2.asc_applyAutoFilter();
setTimeout(function () { complete = true; }, 6000);
setTimeout(function () { asha1.asc_applyAutoFilter(); asha2.asc_applyAutoFilter(); }, 7500);
setTimeout(function () { out.at_once = [at_once.views.map(function (v) { return v.name; }), asha1.applied.slice(), asha2.applied.slice()];
  asha1.asc_setActiveNamedSheetView(''); asha1.asc_deleteNamedSheetViews([asha1.asc_getNamedSheetViews()[0]]); asha2.asc_applyAutoFilter(); asha1.asc_applyAutoFilter(); }, 10000);
setTimeout(function () { out.at_once_later = [at_once.views.map(function (v) { return v.name; }), asha1.applied.slice(2), asha2.applied.slice(2)]; }, 14000);
/* the first one has filtered; the second one of that name comes and looks before the list of people is there (null), and it comes 4 seconds later; or never */
var joined = function (comes) {
  var s = sheet(), first = person(s, { mark: function () { return ''; } }), r = { sheet: s, first: first }; first.asc_applyAutoFilter();
  setTimeout(function () { s.pick(null); var there = false; setTimeout(function () { there = comes; }, 4000);
    r.second = person(s, { mark: function () { return there ? ' (2abc)' : null; }, made: 'View2' }); r.starts = s.views.filter(function (v) { return v.active; }).length;
    r.second.asc_applyAutoFilter(); setTimeout(function () { r.waits = [s.names(), r.second.applied.slice()]; }, 3000); }, 2000);
  return r; };
var late = joined(true), never = joined(false);
/* no filter waits, the own view is there, and the list of people comes 12 seconds after the opening */
var slow = sheet(), known = false; slow.views.push(slow.mk('Private - Asha', false)); slow.views.push(slow.mk('Private - Asha (2abc)', false));
person(slow, { mark: function () { return known ? ' (2abc)' : null; } });
setTimeout(function () { out.slow = [slow.views.filter(function (v) { return v.active; }).length]; known = true; }, 12000);
/* three at once: the number behind the new view's name goes down before it has its own */
var third = sheet(), seven = person(third, { unnamed: 1500, made: 'View1 (3)' }); seven.asc_applyAutoFilter();
setTimeout(function () { third.views[0].name = 'View1 (2)'; }, 1000);
/* a very long name: never over 127 characters is asked for */
var wide = sheet(), six = person(wide, { plain: 'Private - ' + 'N'.repeat(140) }); six.asc_applyAutoFilter();
/* two people of one name in a file, the second comes later; the same person in two windows */
var people = [], asPerson = function (id) { return makeNameMark({ SSE: { getCollection: function () { return people; } } }, { id: id, fullname: 'Asha' }); };
var enters = function (id, name) { people.push({ get: function (k) { return k === 'username' ? name : id; } }); };
var twins = sheet(), first, second, again;
out.not_there = [asPerson('u-1')()]; enters('u-1', 'Asha'); enters('u-3', 'Ravi'); out.not_there.push(asPerson('u-1')());
first = person(twins, { mark: asPerson('u-1') }); first.asc_applyAutoFilter();
setTimeout(function () { enters('u-2', 'Asha'); twins.pick(null); second = person(twins, { mark: asPerson('u-2') });
  out.second_starts_in = twins.views.filter(function (v) { return v.active; }).length; second.asc_applyAutoFilter(); }, 3000);
setTimeout(function () { twins.pick('Private - Asha'); first.asc_applyAutoFilter(); again = person(twins, { mark: asPerson('u-2') }); }, 7000);
setTimeout(function () { out.marks = [asPerson('u-1')(), asPerson('u-2')(), asPerson('u-2')()]; out.twins = twins.names(); out.first = first.applied; out.second = second.applied;
  out.back = twins.views.filter(function (v) { return v.active; })[0].name;
  people = []; enters('u-1', 'Asha'); enters('u-1', 'Asha'); out.alone = asPerson('u-1')(); }, 11000);
setTimeout(function () { out.theirs = [theirs.names(), his.asked || '', theirs.deleted, one.applied]; out.same = [same.names(), same.deleted, two.applied]; out.pair = [pair.names().sort(), asha.applied, ravi.applied];
  out.late = [late.starts, late.waits, late.sheet.names(), late.second.applied]; out.never = [never.starts, never.sheet.names().length, never.second.applied.length];
  out.slow.push(slow.views.filter(function (v) { return v.active; }).map(function (v) { return v.name; })); out.third = [third.names(), third.deleted, seven.applied]; out.wide = [wide.names().map(function (n) { return n.length; }), six.applied.length]; out.numbered = [numbered.names(), numbered.deleted, five.applied]; out.named = [named.names(), named.deleted]; out.early = [early.names(), early.deleted, early.views[0].asked, four.applied]; document.title = JSON.stringify(out); }, 26000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class NeverTheWrongView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = in_chrome(WRONG % re.search(BLOCK_RE, EJS, re.S).group(1))

    def test_a_colleagues_new_view_is_never_taken_for_ours(self):
        self.assertEqual(self.result["theirs"], [["View9"], "", [], []])

    def test_nothing_is_deleted_while_another_view_has_the_same_name(self):
        self.assertEqual(self.result["same_early"], [["View1", "View1"], []])

    def test_a_view_that_waits_gets_its_name_while_the_other_stays_for_good(self):
        self.assertEqual(self.result["same"], [["Private - Asha", "View1"], [], []])

    def test_two_people_at_the_same_moment_do_not_block_each_other(self):
        self.assertEqual(self.result["pair_early"], [["View1", "View1"], [], []], "both were refused their name twice")
        self.assertEqual(self.result["pair"], [["Private - Asha", "Private - Ravi"], ["Private - Asha"], ["Private - Ravi"]])

    def test_a_view_the_person_named_stays_and_keeps_its_name(self):
        self.assertEqual(self.result["named"], [["My look"], []])
        self.assertEqual(self.result["early"], [["My look"], [], "Private - Asha", []])

    def test_a_number_behind_the_name_is_not_a_name_the_person_gave(self):
        self.assertEqual(self.result["numbered"], [["Private - Asha"], [], ["Private - Asha"]])

    def test_two_people_of_one_name_who_filter_at_the_same_moment_keep_their_own_views(self):
        self.assertEqual(self.result["at_once"], [["Private - Asha", "Private - Asha (2)"], ["0 Private - Asha"] * 2, ["1 Private - Asha (2)"] * 2])
        names, first, second = self.result["at_once_later"]
        self.assertEqual((names[0], second), ("Private - Asha", ["0 Private - Asha"]), "its name came back, and it is still theirs")
        self.assertEqual((names[1], first), ("Private - Asha (1abc)", ["1 Private - Asha (1abc)"]))

    def test_who_joins_never_goes_into_the_view_of_a_person_of_the_same_name(self):
        waiting = [["Private - Asha"], []]
        self.assertEqual(self.result["late"], [0, waiting, ["Private - Asha", "Private - Asha (2abc)"], ["Private - Asha (2abc)"]])
        self.assertEqual(self.result["never"], [0, 2, 1], "without the list a view of one's own, never the other one's")

    def test_the_own_view_opens_also_when_the_list_comes_late(self):
        self.assertEqual(self.result["slow"], [0, ["Private - Asha (2abc)"]])

    def test_the_mark_is_not_known_while_ones_own_entry_is_missing(self):
        self.assertEqual(self.result["not_there"], [None, ""])

    def test_a_number_that_goes_down_is_not_a_name_the_person_gave(self):
        self.assertEqual(self.result["third"], [["Private - Asha"], [], ["Private - Asha"]])

    def test_a_long_name_is_never_over_what_excel_opens(self):
        self.assertEqual(self.result["wide"], [[127], 1])

    def test_two_people_of_one_name_never_share_a_view(self):
        first, second, again = self.result["marks"]
        self.assertEqual(second, again)
        self.assertNotEqual(first, second)
        self.assertRegex(second, r"^ \([0-9a-z]{4}\)$")
        self.assertEqual(self.result["second_starts_in"], 0)
        self.assertEqual(self.result["twins"], ["Private - Asha", "Private - Asha" + second])
        self.assertEqual((self.result["first"], self.result["second"]), (["Private - Asha"] * 2, ["Private - Asha" + second]))
        self.assertEqual(self.result["back"], "Private - Asha" + second)

    def test_one_person_in_two_windows_is_one_person(self):
        self.assertEqual(self.result["alone"], "")

    def test_missing_parts_of_the_editor_are_waited_for(self):
        step = EJS[EJS.index("var cloudEditorReady = function"):EJS.index("cloudLogoAbout(doc);")]
        self.assertIn("if (++tries === 600)", step)
        self.assertIn("timer = setInterval(step, 3000);", step)
        self.assertIn("if (tries >= 600 && !told)", step)


STUCK = """<script>
%s
/* our new view never gets a name, and another one with the same name stays: when is the name asked for? */
var asked = [], start = Date.now(), views = [], mk = function (name) { return { active: false, asc_getName: function () { return name; }, asc_getIsActive: function () { return this.active; },
  asc_setName: function () { asked.push(Math.round((Date.now() - start) / 1000)); } }; };
var api = { asc_getNamedSheetViews: function () { return views.slice(); }, asc_isProtectedSheet: function () { return false; }, asc_registerCallback: function () {},
  asc_addNamedSheetView: function () { var v = mk('View1'); v.active = true; views.push(v); setTimeout(function () { views.push(mk('View1')); }, 100); },
  asc_setActiveNamedSheetView: function () { views.forEach(function (v) { v.active = false; }); }, asc_deleteNamedSheetViews: function () { asked.push('deleted'); }, asc_applyAutoFilter: function () {} };
makePrivateViewKeeper(api, 'Private - Asha', window, null, '', null).run(); api.asc_applyAutoFilter();
setTimeout(function () { document.title = JSON.stringify({ asked: asked }); }, 50000);
</script>"""


@unittest.skipUnless(CHROME, "Chrome is not installed")
class AskedLessOften(unittest.TestCase):
    def test_after_three_tries_only_every_30_seconds(self):
        asked = in_chrome(STUCK % re.search(BLOCK_RE, EJS, re.S).group(1), 60000)["asked"]
        self.assertNotIn("deleted", asked)
        late = [b - a for a, b in zip(asked[-4:], asked[-3:])]
        self.assertTrue(all(4 <= x <= 6 for x in late[:2]) and 29 <= late[2] <= 32, asked)


class WhichCasesTheTrialRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "integrations/onlyoffice"))
        cls.addClassCleanup(sys.path.pop, 0)
        import page_trial
        cls.trial = page_trial

    def test_the_ordinary_run_names_what_it_leaves_out(self):
        for args in ([], ["ordinary"]):
            self.assertEqual(self.trial.chosen(args), self.trial.CASES)
        left = self.trial.not_run(self.trial.CASES)
        self.assertEqual(len(left), len(self.trial.BESIDE))
        for name in self.trial.BESIDE:
            self.assertTrue(any(line.startswith(f"NOT RUN {name} (") for line in left), name)

    def test_line_and_tab(self):
        self.assertEqual((len(self.trial.chosen(["line"])), len(self.trial.chosen(["tab"]))), (6, 1))

    def test_a_name_that_fits_nothing_is_an_error(self):
        for args in (["lines"], [""], ["line", "tab"]):
            with self.assertRaises(SystemExit):
                self.trial.chosen(args)

    def at_once(self, **other):
        own = [["Private - Tester *"], ["Private - Tester (2) *"]]
        return {"errors": [], "the second one's page": [], "rows": [[4, 6, 10, 12], [2, 6, 10, 14]], "rows, next filter": [[6, 12, 18, 24], [4, 8, 12, 16]],
                "in": own, "in, next filter": own, "views": ["Private - Tester *", "Private - Tester (2)"], "windows": [[], []], "filtered again": [False, False],
                "our line": [[], []], **other}

    def test_two_at_the_same_moment_one_may_be_refused_and_filters_again(self):
        right, known, line = self.trial.right_at_once, self.trial.BEING_EDITED, self.trial.LINE
        self.assertIn(line, EJS)
        refused = {"windows": [[], [known]], "filtered again": [False, True], "our line": [[], [line]]}
        for said in ({}, refused, {"windows": [[known], []]}):                  # no refusal; refused and filtered again; refused and our page's second try worked
            self.assertTrue(right(self.at_once(**said)), said)
        for wrong in ({"windows": [[], ["Another text"]]}, {"windows": [[], [known, "Another text"]]}, {**refused, "our line": [[], []]}, {**refused, "windows": [[], []]},
                      {"our line": [[line], []]}, {**refused, "rows": [[4, 6, 10, 12], [1, 2, 3, 4]]}, {**refused, "rows, next filter": [[6, 12, 18, 24], [2, 6, 10, 14]]}):
            self.assertFalse(right(self.at_once(**wrong)), wrong)


@unittest.skipUnless(CHROME, "Chrome is not installed")
class NoDrawingBeforeTheDocumentIsOpen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = in_chrome(SIGN % re.search(r"/\* OPEN-SIGN-BEGIN \*/(.*?)/\* OPEN-SIGN-END \*/", EJS, re.S).group(1))

    def test_it_waits_for_the_document_and_draws_once_before_the_paint(self):
        self.assertEqual((self.result["before"], self.result["at_once"]), ([], []))
        self.assertEqual(self.result["before_the_paint"], ["skin ours", "resize"])
        self.assertEqual(self.result["after"], ["skin ours", "resize"])
        self.assertEqual(self.result["layouts"], 1)

    def test_texts_and_slides_wait_for_their_ready_event(self):
        self.assertEqual((self.result["text_before"], self.result["text_after"]), (0, 1))

    def test_an_open_document_is_left_alone(self):
        self.assertEqual(self.result["open"], ["resize", "zoom 1"])

    def test_a_file_opened_again_is_not_drawn_while_it_is_read(self):
        self.assertEqual(self.result["reading"], [])
        self.assertEqual(self.result["read"], ["zoom 2", "skin theirs", "skin ours", "resize"])

    def test_the_page_has_one_place_that_redraws(self):
        self.assertEqual(EJS.count("dispatchEvent(new w.Event('resize'))"), 1)
        block = EJS[EJS.index("OPEN-SIGN-BEGIN"):EJS.index("OPEN-SIGN-END")]
        self.assertIn("dispatchEvent(new w.Event('resize'))", block)
        self.assertEqual(EJS.count("cloudSign(w).redraw();"), 4)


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

    def test_the_number_of_views_never_sends_a_filter_to_everybody(self):
        # Until 30 December 2026 our page made no view on a sheet with 20: the filter went into the shared one.
        result = self.run_simulation()
        self.assertEqual((result["full"], result["full_own"], result["full_applied"]), (26, ["Private - Asha"], ["Private - Asha"]))
        self.assertNotIn("MAX_VIEWS", EJS)

    def test_the_block_is_what_the_editor_page_uses(self):
        self.assertIn("var keeper = makePrivateViewKeeper(api, name, w, makeSortQuestion(doc), file, makeFilterNotice(doc, w), makeNameMark(w, user));", EJS)
        self.assertIn("registerCallback('asc_onActiveSheetChanged', keeper.schedule)", EJS)


if __name__ == "__main__":
    unittest.main()
