"""P153 (owner, 1 December 2026): the business apps at phone width look like Mail.

The page title opens the module's menu as a panel under it (the module picker, then the same two levels as on a
desktop), instead of Frappe's bottom panel; there is no separate menu button (owner, 2 December 2026); every menu is
only as big as its items; the module header's rows sit in a bar along the bottom, and the page follows the window
without a reload. Checked in a browser on the test site; these checks keep the parts in
place.
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'erpnext_drive_integrations/public/narrow-layout-20261201.js').read_text(encoding='utf-8')
HOOKS = (ROOT / 'erpnext_drive_integrations/portal/hooks.py').read_text(encoding='utf-8')


class NarrowLayoutTests(unittest.TestCase):
    def test_loaded_after_the_module_header_in_every_desk_app(self):
        self.assertIn("'/assets/erpnext_drive_integrations/two-level-menu-20261202.js?v=1', "
                      "'/assets/erpnext_drive_integrations/module-header-20261115.js?v=15', "
                      "'/assets/erpnext_drive_integrations/narrow-layout-20261201.js?v=2'", HOOKS)

    def test_same_phone_line_as_frappe(self):
        self.assertIn("const PHONE='(max-width: 767.98px)'", SCRIPT)

    def test_there_is_no_menu_button_the_title_is_the_menu(self):
        # owner, 2 December 2026: "remove hamburger and make the original dropdown functional"
        self.assertNotIn("area.prepend(b)", SCRIPT)
        self.assertIn("document.querySelectorAll('.page-head .uf-menu-button').forEach(b=>b.remove());", SCRIPT)
        self.assertIn("nav.open_navigation=openPanel", SCRIPT)

    def test_the_title_opens_the_panel_after_its_click_has_finished(self):
        # the sidebar closes on a click outside it; opening it in the same click closed it again at once
        self.assertIn("function openPanel(){setTimeout(()=>{", SCRIPT)
        self.assertIn("placePanel();s.wrapper.show();s.open();", SCRIPT)

    def test_the_panel_is_only_as_big_as_its_items_under_the_title(self):
        # owner, 2 December 2026: "limit hamburger menu's length and width only to the menu items"
        self.assertIn("top:var(--uf-panel-top,52px)!important;left:8px!important;bottom:auto!important;height:auto!important;", SCRIPT)
        self.assertIn("width:max-content!important;min-width:240px!important;max-width:min(320px,calc(100vw - 16px))!important;", SCRIPT)
        self.assertIn("document.body.style.setProperty('--uf-panel-top',", SCRIPT)

    def test_the_panel_has_the_module_picker_and_the_modules_own_menu(self):
        # the rows that are in the bottom bar, the framework's band and the logo stay out of the panel
        self.assertIn(".body-sidebar .uf-fixed-actions,body.uf-module-header .body-sidebar .standard-items-band,", SCRIPT)
        self.assertIn(".body-sidebar .uf-app-heading .uf-app-home{display:none!important}", SCRIPT)
        self.assertNotIn(".uf-module-picker{display:none", SCRIPT.split('@media not')[0])

    def test_a_page_picked_in_the_panel_closes_it(self):
        self.assertIn("frappe.router.on('change',closePanel)", SCRIPT)
        self.assertIn("e.target.closest?.('.body-sidebar a[href]')", SCRIPT)

    def test_bottom_bar_has_the_five_rows_in_order(self):
        labels = ["'Search'", "'My Settings'", "'Manage Dock'", "'Reload'", "'Edit Sidebar'"]
        positions = [SCRIPT.index(label) for label in labels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("closePanel();row?.click();", SCRIPT, 'each button presses the row it stands for')
        self.assertIn("const off=!row||row.hidden;", SCRIPT, 'hidden whenever its row is')

    def test_the_bar_is_hidden_while_the_panel_is_open(self):
        self.assertIn("body.uf-module-header:not(.sidebar-collapsed) .uf-bottom-bar{display:none!important}", SCRIPT)

    def test_the_page_follows_the_window_without_a_reload(self):
        self.assertIn("phone.addEventListener('change',follow);", SCRIPT)
        self.assertIn("s.load_expanded_state();s.apply_expanded_state();", SCRIPT)
        self.assertIn("frappe.ui.mobile_nav?.close_sheet?.()", SCRIPT)

    def test_the_desktop_rail_shows_icons_only(self):
        self.assertIn(".body-sidebar-container:not(.expanded) .uf-fixed-actions button>span", SCRIPT)


class OtherAppsAtPhoneWidthTests(unittest.TestCase):
    def test_documents_menu_button_is_at_the_top_left(self):
        dms = (ROOT / 'integrations/dms/cloud_session/session.js').read_text(encoding='utf-8')
        self.assertIn("#uf-dms-menu{display:none;position:fixed;left:8px;top:8px;", dms)
        self.assertNotIn("left:8px;bottom:8px", dms)
        # its menu is a panel only as big as its items, closed by a tap outside it
        self.assertIn("pngx-app-frame #sidebarMenu.show,pngx-app-frame #sidebarMenu.collapsing{position:fixed!important;top:50px!important;left:8px!important;right:auto!important;bottom:auto!important;width:max-content!important;", dms)
        self.assertIn("if(!side.contains(e.target)){shut();return;}", dms)

    def test_documents_attributes_is_a_header_of_its_own_after_manage(self):
        # owner, 2 December 2026: Manage's entries opened under "Attributes"
        dms = (ROOT / 'integrations/dms/cloud_session/session.js').read_text(encoding='utf-8')
        self.assertIn("#sidebarMenu ul.uf-group-items{display:flex!important;flex-direction:column}", dms)
        self.assertIn("#sidebarMenu ul.uf-group-items>li.uf-keep{order:99}", dms)
        self.assertIn("/cloud-session.js?v=20261229-account", (ROOT / 'integrations/dms/cloud_session/middleware.py').read_text(encoding='utf-8'))

    def test_drive_menu_has_a_menu_icon_and_search_first(self):
        drive = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
        self.assertIn("i.className='uf-menu-icon'", drive)
        self.assertIn("li.id='uf-drive-search-item'", drive)
        self.assertIn("first.before(li);", drive, 'Search is the first entry')
        self.assertIn("html.uf-in-desk.uf-drive-search-open #files-global-search{display:flex!important;", drive)
        # owner, 2 December 2026: the button is the menu icon only ("Personal" and its arrow repeated the menu),
        # and Search is drawn from an entry that is not the current place, like the entries under it
        self.assertIn("#mobile-nav-button{font-size:0!important;gap:0!important}#mobile-nav-button>.oc-icon{display:none!important}", drive)
        self.assertIn("const model=items.find(l=>!l.querySelector('.router-link-active,.active,[aria-current=\"page\"]'))||first;", drive)
        self.assertIn("workspace-20261231-versions.js", (ROOT / 'integrations/drive/config/web-with-picker.json').read_text(encoding='utf-8'))

    def test_drive_details_pane_is_a_panel_from_the_right(self):
        drive = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
        self.assertIn("html.uf-in-desk #app-sidebar.files-side-bar{position:fixed!important;top:var(--uf-drive-top,60px)!important;right:8px!important;left:auto!important;", drive)
        self.assertIn("s.style.setProperty('--uf-drive-panel',h+'px')", drive)

    def test_insights_pane_is_a_drawer_at_phone_width(self):
        session = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
        self.assertIn("pane.classList.add('uf-insights-pane')", session)
        self.assertIn("header.prepend(b)", session)
        self.assertIn("if (e.target.closest('a[href]')) setTimeout(close, 50);", session, 'a chosen page closes it')
        # owner, 2 December 2026: a panel as big as its items, names beside the icons, no "Collapse" there
        self.assertIn("width:max-content!important;min-width:200px;", session)
        self.assertIn(".uf-insights-pane span.flex-1{width:auto!important;margin-left:.5rem!important;opacity:1!important;", session)
        self.assertIn(".uf-insights-pane .uf-insights-fold{display:none!important}", session)

    def test_insights_own_drop_down_is_gone_at_every_width(self):
        # owner, 2 December 2026: "you can remove that insights menu with the 4 items in that"
        session = (ROOT / 'erpnext_drive_integrations/public/session.js').read_text(encoding='utf-8')
        self.assertIn("css.textContent = '.uf-insights-pane .uf-insights-app-menu{display:none!important}'", session)
        self.assertIn("const menu = pane.querySelector('button[aria-haspopup=\"menu\"]')?.parentElement;", session)
    def test_chat_room_keeps_the_width_and_the_list_is_a_drawer(self):
        chat = (ROOT / 'integrations/chat/web-module/index.js').read_text(encoding='utf-8')
        self.assertIn(".mx_MatrixChat>[data-group] .mx_Separator{display:none!important}", chat, 'no narrow strip')
        self.assertIn(".mx_MatrixChat>[data-group]>#left-panel{display:none!important}", chat)
        self.assertIn("header.prepend(button);", chat)
        self.assertIn("root.classList.toggle('uf-chat-home', home);", chat, 'the list fills the home page')
        # owner, 2 December 2026: in a room the list is a panel under the header, only as big as the list
        self.assertIn("html.uf-chat-open:not(.uf-chat-home) .mx_MatrixChat>[data-group]>#left-panel{display:flex!important;position:fixed!important;top:var(--uf-chat-top,60px);left:8px;bottom:auto;height:auto!important;", chat)
        self.assertIn("root.style.setProperty('--uf-chat-top',", chat)
        self.assertIn("window.addEventListener('hashchange', () => { document.documentElement.classList.remove('uf-chat-open'); narrow(); });", chat)


if __name__ == '__main__':
    unittest.main()
