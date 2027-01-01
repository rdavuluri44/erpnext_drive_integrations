"""P53: sign-out lives on the Desk (the portal page), not in each application.

The Desk shows one Sign out control. Before it ends the single sign-on session it asks every open
application for unsaved work and tells each one to end its own session. Each application's own script
hides that application's sign-out item inside the Desk, and turns it into the way back to the Desk when
the application is opened on its own. These tests pin both halves of that agreement, so a change to one
side that the other no longer understands fails here.
"""
import hashlib
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESK = (ROOT / "erpnext_drive_integrations/www/place_holder.html").read_text(encoding="utf-8")
ERP = (ROOT / "erpnext_drive_integrations/public/session.js").read_text(encoding="utf-8")
DRIVE = (ROOT / "integrations/drive/workspace.js").read_text(encoding="utf-8")
DMS = (ROOT / "integrations/dms/cloud_session/session.js").read_text(encoding="utf-8")
MAIL = (ROOT / "integrations/mail/overlay/components/cloud-session-guard.tsx").read_text(encoding="utf-8")
MAIL_LIB = (ROOT / "integrations/mail/overlay/lib/cloud-session.ts").read_text(encoding="utf-8")
APPS = {"erp": ERP, "drive": DRIVE, "dms": DMS, "mail": MAIL}
FINISH = "/api/method/erpnext_drive_integrations.portal.sso.finish_logout"


class DeskSide(unittest.TestCase):
    def test_the_desk_has_one_sign_out_control_in_the_persons_menu(self):
        # P111 (28 November 2026): the always-visible top bar replaced the small bar at the top right;
        # Sign out is in the menu of the person's button.
        self.assertEqual(DESK.count('id="ph-signout"'), 1)
        self.assertIn('<header id="ph-top" role="toolbar"', DESK)
        self.assertIn('aria-controls="ph-user-menu"', DESK)

    def test_the_bar_never_covers_an_application(self):
        # Owner, 27 November 2026: over an application the old bar hid that application's own controls.
        # The new bar has its own row; the applications start below it.
        self.assertIn("#ph-frames{display:none;position:fixed;inset:var(--ph-bar) 0 0 0;", DESK)

    def test_the_bottom_of_the_menu(self):
        # P198 (25 December 2026): Commands, Lock just above Sign out, and on a thin client Switch off
        menu = re.search(r'<div id="ph-user-menu".*?</div><dialog', DESK, re.S).group(0)
        rows = re.findall(r'<button class="ph-row" id="([a-z-]+)" type="button" role="menuitem"( hidden)?>', menu)
        self.assertEqual(rows[-4:], [('ph-put-away', ' hidden'), ('ph-lock', ' hidden'), ('ph-signout', ''), ('ph-switch-off', ' hidden')])

    def test_it_asks_for_unsaved_work_before_it_signs_out(self):
        self.assertIn("tell(f,'unsaved?')", DESK)
        self.assertIn("const dirty=await askUnsaved(),reports=deskReport.leaving();if(!dirty.length&&!reports){leave();return;}", DESK)
        self.assertIn('<button value="stay" autofocus>', DESK)
        # Closing the question any other way (Escape) keeps the person signed in.
        self.assertIn("leaveDialog.returnValue='stay';leaveDialog.showModal()", DESK)
        # The copies of the forms the person gives up are deleted first (form_copy); it goes on without the answer too.
        self.assertIn("if(leaveDialog.returnValue==='leave')void giveUpForms(leave);", DESK)

    def test_it_lets_every_open_application_end_its_session_and_never_waits_forever(self):
        self.assertIn("tell(f,'signout')", DESK)
        self.assertIn("leaving.delete(e.source);if(!leaving.size)finish();", DESK)
        self.assertIn("setTimeout(finish,2500)", DESK)
        self.assertIn("location.assign('" + FINISH + "')", DESK)

    def test_the_sign_in_service_s_sign_out_page_is_never_cut_off(self):
        # P133 (owner, 30 November 2026: "signin again didn't chk for passkey"): the logout cookie changed while the
        # Desk was still leaving, its own guard sent it to /signed-out, and the sign-in service's sign-out page,
        # which ends the session, never ran. The Desk marks itself as leaving; the guard and a second finish wait.
        self.assertIn("const finish=()=>{if(window.__cloudSigningOut)return;window.__cloudSigningOut=true;"
                      "setTimeout(()=>{window.__cloudSigningOut=false;},20000);", DESK)
        self.assertIn(".then(()=>{window.__cloudEndFrames?.();const go=()=>location.assign('" + FINISH + "');", DESK)
        self.assertIn("setInterval(go,30000);go();});};", DESK)
        self.assertIn("if (to === finish) location.replace(to); else location.reload(); }, 30000);", ERP)
        self.assertIn("if (busy || window.__cloudSigningOut || location.pathname.includes('finish_logout')) return;", ERP)

    def test_it_only_talks_to_its_own_application_frames(self):
        self.assertIn("if((!trusted.has(o)&&o!==location.origin)||!f.contentWindow)return false;", DESK)
        self.assertIn("f.contentWindow.postMessage(Object.assign({source:'cloud-desk',type},extra||{}),o)", DESK)
        self.assertNotIn("postMessage({source:'cloud-desk',type},'*')", DESK)

    def test_an_application_that_signs_out_by_itself_still_ends_everything(self):
        # An older application script, or a session that ended inside the frame.
        self.assertIn("if(leaving){leaving.delete(e.source);if(!leaving.size)finish();}else finish();", DESK)


class ApplicationSide(unittest.TestCase):
    def test_every_application_listens_only_to_the_desk_that_frames_it(self):
        for name, text in APPS.items():
            flat = re.sub(r"\s+", "", text)
            self.assertIn("e.source!==window.parent||e.data?.source!=='cloud-desk'", flat, name)
            self.assertRegex(flat, r"e\.origin!==DESK", name)
        for text in (ERP, DRIVE, DMS, MAIL_LIB):
            self.assertRegex(text, r"DESK ?= ?'https://erp\.example\.com'")

    def test_every_application_answers_both_questions(self):
        for name, text in APPS.items():
            flat = re.sub(r"\s+", "", text)
            self.assertIn("e.data.type==='unsaved?'", flat, name)
            self.assertIn("source:'cloud-session',type:'unsaved',value:", flat, name)
            self.assertIn("e.data.type==='signout'", flat, name)

    def test_the_erp_menu_loses_its_logout_row_only_inside_the_desk(self):
        self.assertIn("if (window.self !== window.top) {\n    const DESK", ERP)
        self.assertIn("filter(option => option.name !== 'logout')", ERP)
        self.assertIn("window.cur_frm?.is_dirty?.()", ERP)

    def test_drive_hides_its_row_inside_the_desk_and_offers_the_way_back_outside(self):
        self.assertIn("html.uf-in-desk #oc-topbar-account-logout", DRIVE)
        self.assertIn("if(FRAMED)void logout(true);else location.assign(DESK+'/');", DRIVE)
        self.assertIn("HOME='Back to home'", DRIVE)

    def test_dms_hides_its_row_inside_the_desk_and_offers_the_way_back_outside(self):
        self.assertIn("OWN+'{display:none!important}'", DMS)
        self.assertEqual(DMS.count("if(window.self!==window.top)void leave(true);else location.assign('https://erp.example.com/');"), 2)
        self.assertIn("pngx-document-detail form.ng-dirty", DMS)
        middleware = (ROOT / "integrations/dms/cloud_session/middleware.py").read_text(encoding="utf-8")
        self.assertIn("/cloud-session.js?v=20261229-account", middleware)

    def test_a_changed_script_gets_a_new_version_mark(self):
        # Browsers keep these scripts by their address: a changed script under the old mark reaches nobody who was here before.
        # Failed? Give the script a new mark (all places), then write its new mark and fingerprint here.
        for path, mark, fingerprint, places in (
            ("erpnext_drive_integrations/public/session.js", "20261229-reload", "41e8d6acbea609e4",
             {"erpnext_drive_integrations/portal/hooks.py": 2, "erpnext_drive_integrations/portal/sso.py": 1}),
            ("integrations/dms/cloud_session/session.js", "20261229-account", "82a1b3a1a74f18f9",
             {"integrations/dms/cloud_session/middleware.py": 1}),
        ):
            with self.subTest(path):
                content = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(hashlib.sha256(content).hexdigest()[:16], fingerprint)
                for place, count in places.items():
                    self.assertEqual((ROOT / place).read_text(encoding="utf-8").count("session.js?v=" + mark), count, place)

    def test_mail_hides_its_controls_inside_the_desk_and_keeps_the_timeout_button(self):
        self.assertIn("/^(sign out( of .+)?|log ?out)$/i", MAIL)
        self.assertIn("if (framed) { el.style.display = 'none'; continue; }", MAIL)
        self.assertIn("window.location.assign(DESK + '/')", MAIL)
        self.assertIn("useAuthStore.getState().logoutAll()", MAIL)
        # "Sign out now" (the idle-limit dialog) is not an application sign-out item and stays.
        self.assertIsNone(re.match(r"^(sign out( of .+)?|log ?out)$", "sign out now"))

    def test_no_application_ends_the_session_for_an_unknown_sender(self):
        for name, text in APPS.items():
            self.assertNotIn("postMessage({source:'cloud-session',type:'logout'},'*')", re.sub(r"\s+", "", text), name)


class TestSignOutEndsOnTheLandingPage(unittest.TestCase):
    def test_test_providers_sign_out_in_production_s_two_steps(self):
        # P133, owner, 1 December 2026: "on the landing page". The test sign-in service ends the session, then goes to
        # the ERP's /signed-out page (which forwards to the landing page), as production's cloud-app-logout does.
        script = (ROOT / "integrations/authentik/configure_test_clients.py").read_text(encoding="utf-8")
        self.assertIn("target=erp_url.rstrip('/')+'/signed-out'", script)
        self.assertIn("for order,stage in ((0,end),(10,back)):", script)
        self.assertIn("'mode':RedirectMode.STATIC,'target_static':target", script)
        self.assertIn("use_test_signout_flow(prefix, profile['applications']['erpnext']['url'])", script)
        blueprint = json.loads((ROOT / "integrations/authentik/configuration.json").read_text(encoding="utf-8"))
        redirect = next(e for e in blueprint["entries"] if e["identifiers"].get("name") == "cloud-return-erp-login")
        self.assertTrue(redirect["attrs"]["target_static"].endswith("/signed-out"), "production does the same")

if __name__ == "__main__":
    unittest.main()
