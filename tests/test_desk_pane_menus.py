"""P179: the left column inside the Desk, a module list that can be clicked, and one open section."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'erpnext_drive_integrations/public/module-header-20261115.js').read_text(encoding='utf-8')


class PaneAndMenus(unittest.TestCase):
    def test_pane_stays_on_computers_and_phones_keep_the_drawer(self):
        self.assertIn("if(window.self===window.top||sidebar.__ufPane", HEADER)
        self.assertIn("if(!frappe.is_mobile()){if(shown.page)shown.page.hide_sidebar=false;return true;}", HEADER)
        self.assertIn("if(!shown.page)return true;", HEADER)
        self.assertIn("return own.call(this);", HEADER)

    def test_open_list_is_rebuilt_only_when_it_changed(self):
        self.assertIn("if(menuEl.dataset.list!==listKey){menuEl.dataset.list=listKey;menuEl.replaceChildren();", HEADER)
        self.assertEqual(HEADER.count('menuEl.replaceChildren()'), 1)

    def test_phones_get_one_menu_with_screens_indented(self):
        self.assertIn("if(!matchMedia(PHONE_QUERY).matches){tree?.remove();return;}", HEADER)
        self.assertIn('if(tree.dataset.key===key)return;', HEADER)
        self.assertIn('frappe.ui.sidebar_item.get_route(item,false,module)', HEADER)
        self.assertIn('slimHead(label);', HEADER)

    def test_an_application_opens_on_the_module_used_last(self):
        self.assertIn("if(own.some(([k])=>k===kept))return kept;if(app!=='erpnext')return null;", HEADER)
        self.assertIn("return(own.find(([,v])=>v.label==='Accounts')||own[0])?.[0]||null;}", HEADER)
        self.assertIn('if(entryHandled)remember(appName,module);', HEADER)

    def test_accounts_crm_and_setup_follow_the_other_modules(self):
        self.assertIn("const HOME_NAMES={Accounting:'Accounts',Home:'Setup'};", HEADER)
        self.assertIn("get_route({type:'Link',link_type:'Workspace',link_to:'CRM'},false,'CRM')", HEADER)
        self.assertIn('node.nodeValue=node.nodeValue.replace(shown,wanted)', HEADER)
        self.assertNotIn('leaveHome', HEADER)

    def test_one_section_open_at_a_time(self):
        self.assertIn('if(picked&&!picked.collapsed){for(const s of list)if(s!==picked)shut(s);return;}', HEADER)
        self.assertIn('oneSection(sidebar);', HEADER)


class PhoneTitleArrowTests(unittest.TestCase):
    def test_a_tap_on_the_title_arrow_presses_the_title(self):
        self.assertIn("item.matches?.('.page-head .es-breadcrumbs li:only-child')", HEADER)
        self.assertIn('setTimeout(()=>button.click(),0)', HEADER)


if __name__ == '__main__':
    unittest.main()
