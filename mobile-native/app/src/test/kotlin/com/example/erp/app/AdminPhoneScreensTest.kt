package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.unit.dp
import androidx.compose.ui.semantics.getOrNull
import com.example.erp.core.Access
import com.example.erp.core.AdminPhone
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The admin's jobs on the phone (b113): People, Settings and Site setup against a pretend server: each change signed
 * with the fingerprint and sent once under one request ID, the switch-off warning about mail and files, the owner's
 * security settings read only, a site saved whole, and the rows in More only for the admin on a server with the calls.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AdminPhoneScreensTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    /** AC84: set, the people's list comes back empty. */
    @Volatile
    private var nobody = false
    private val settingsReads = java.util.concurrent.atomic.AtomicInteger()
    private val reader = Transport { method, args, _ ->
        when (method) {
            AdminPhone.USERS -> if (nobody) Reply.Answer(200, fields = mapOf("items" to "[]", "count" to "0", "limit" to "500", "assignable" to """["HR User"]""")) else Reply.Answer(
                200,
                fields = mapOf(
                    "items" to """[{"user": "eng@example.com", "full_name": "Engineer One", "enabled": true, "roles": ["Field Supervisor"], "admin": false, "own": false},
                        {"user": "me@example.com", "full_name": "Admin Me", "enabled": true, "roles": ["System Manager"], "admin": true, "own": true}]""",
                    "count" to "2", "limit" to "500", "assignable" to """["Field Supervisor", "HR User"]""",
                ),
            ).also { sent += Sent(method, args, "") }
            AdminPhone.SETTINGS -> Reply.Answer(
                200,
                fields = mapOf(
                    "pages" to """[{"page": "app", "items": [
                        {"key": "grace_minutes", "label": "Grace minutes", "value": 15, "default": 10, "range": "0 to 120", "owner_only": false, "may_change": true},
                        {"key": "decision_signature", "label": "Signed decisions", "value": "yes", "default": "yes", "range": "yes or no", "owner_only": true, "may_change": false}]}]""",
                    "owner" to "false",
                ),
            ).also { settingsReads.incrementAndGet() }
            com.example.erp.core.HrRead.LIST -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "abc123", "site_name": "Site A", "company": "Company A", "enabled": 1}]"""))
            AdminPhone.SETUP_OPTIONS -> Reply.Answer(
                200,
                fields = mapOf(
                    "companies" to """[{"name": "Company A"}]""", "projects" to """[{"name": "PRJ-1", "project_name": "Tower", "company": "Company A"}]""",
                    "shifts" to """[{"name": "Day Shift"}, {"name": "Night Shift"}]""", "users" to """[{"name": "sup@example.com", "full_name": "Supervisor One"}]""",
                    "assets" to "[]",
                ),
            )
            com.example.erp.core.AdminLists.RECEIVERS -> Reply.Answer(
                200,
                fields = mapOf(
                    "items" to """[{"name": "NCR-1", "user": "rec@example.com", "full_name": "Receiver One", "number": "xxxxxxxx4321", "enabled": true, "state": "Confirmed"}]""",
                    "count" to "1", "limit" to "5",
                ),
            )
            AdminPhone.SITE_GET -> Reply.Answer(
                200,
                fields = mapOf(
                    "name" to "abc123", "site_name" to "Site A", "company" to "Company A", "project" to "PRJ-1", "day_shift" to "Day Shift", "night_shift" to "Night Shift",
                    "latitude" to "12.5", "longitude" to "77.25", "radius_m" to "150", "maximum_accuracy_m" to "200", "enabled" to "0", "modified" to "2026-12-13 10:00:00.000001",
                    "members" to """[{"user": "sup@example.com", "team_role": "Supervisor", "verifier": "pm@example.com", "department": "Civil", "enabled": 0}]""",
                    "assets" to """[{"asset": "AST-1"}]""",
                ),
            ).also {
                siteGate?.let { gate ->
                    gate.await(20, java.util.concurrent.TimeUnit.SECONDS)
                    Thread.sleep(300) // the test already looks for the field by now; a longer wait never fails it
                }
            }
            else -> Reply.Answer(404)
        }
    }
    /** Set: the answer to a change waits until the test lets it go. */
    @Volatile
    private var gate: java.util.concurrent.CountDownLatch? = null
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        gate?.await(20, java.util.concurrent.TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done"))
    }
    private val server = ServerAdminLists(reader, writer, Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" })
    private val sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signed += what; done(true, null) }

    @Before
    fun forget() = AdminListIds.clear()

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun type(label: String, text: String) {
        // The field is there only once the page has read what it shows (one site).
        val field = hasSetTextAction() and hasText(label, substring = true)
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(field).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(field)).performTextInput(text)
        compose.waitForIdle()
    }
    private fun writes() = sent.filter { it.id.isNotEmpty() }

    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
    }

    @Test
    fun people_giveARoleAndSwitchOff_signedOnceWithTheMailWarning() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        shown("Engineer One")
        shown("Roles: Field Supervisor")
        shown("This is you")
        absent("@example.com")
        checkLayout("people")
        tap("Admin Me")
        shown(AdminPhone.OWN_ACCOUNT)
        absent("Turn off company system access")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
        tap("Engineer One")
        shown("Take the role Field Supervisor away")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown("Given: HR User.")
        val give = writes().single()
        assertEquals(AdminPhone.ROLE_SET, give.method)
        assertEquals(mapOf("user" to "eng@example.com", "role" to "HR User", "action" to "add", "reason" to "New HR helper", "request_id" to give.id), give.args)
        assertTrue(signed.single().startsWith("Give the role HR User: Engineer One."))
        tap("Back to the list")
        tap("Engineer One")
        tap("Turn off company system access")
        shown("does NOT stop their sign-in, mail and files")
        shown("Block this person now")
        checkLayout("switch off")
        type("Reason", "Left the company")
        tap("Turn off company system access with your fingerprint")
        shown("mail and files still work.")
        val off = writes().last()
        assertEquals(AdminPhone.USER_ENABLE, off.method)
        assertEquals("0", off.args["enabled"])
    }

    /** P242: a rule of the system (account_rule) is shown in the server's own sentence; owner_only says why. */
    @Test
    fun people_theSystemsRuleInItsOwnWords() {
        answers += Reply.Answer(409, message = "Reassign this user's workers before disabling the supervisor or removing their supervisor role.", fields = mapOf("code" to "account_rule"))
        answers += Reply.Answer(403, fields = mapOf("code" to "owner_only"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        shown("Company system access on")
        tap("Turn off company system access")
        type("Reason", "Left the company")
        tap("Turn off company system access with your fingerprint")
        shown("Reassign this user's workers before disabling the supervisor")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
        tap("Engineer One")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown("It touches the owner's account or rights only the owner gives.")
    }

    /** AC84: the filters are there only when people were found; one that leaves nobody stays, so it can be taken off. */
    @Test
    fun people_nobodyFound_showsNoFilters() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Access off (0)")
        shown("Nobody found.")
        shown("Access off (0)")
        nobody = true
        reach(compose.onNode(hasText("Search") and hasClickAction())).performClick()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Access on (", substring = true).fetchSemanticsNodes().isEmpty() }
        shown("Nobody found.")
        absent("Access off (")
        absent("Admins (")
    }

    @Test
    fun people_aRefusalInWords() {
        answers += Reply.Answer(409, fields = mapOf("code" to "last_admin"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Turn off company system access")
        type("Reason", "Left the company")
        tap("Turn off company system access with your fingerprint")
        shown(AdminPhone.refusal("last_admin")!!)
    }

    /** AD15: the value now beside the new one, then the reason and one fingerprint, then what was saved with its request ID. */
    @Test
    fun settings_aChangeSigned_oldToNewAndTheRequestId() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}, settingsVersion = 42) } }
        shown("Phone app")
        shown("Phone app and face check settings on this phone: version 42.")
        shown("Changed (1)")
        shown("Owner only (1)")
        // The server sends no scope yet, so nothing says it.
        absent("One site only")
        checkLayout("settings")
        tap("Grace minutes")
        shown("Allowed: 0 to 120")
        shown("Default: 10")
        // Nothing new typed yet: a sentence in the place of the button.
        shown("This is the value now. Change it first.")
        assertEquals(0, compose.onAllNodes(hasText("Next") and hasClickAction()).fetchSemanticsNodes().size)
        reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("20")
        shown("After")
        checkLayout("a setting")
        tap("Next")
        tap("Change it with your fingerprint")
        assertTrue("no reason, nothing signed", signed.isEmpty())
        type("Reason", "Traffic in the rains")
        checkLayout("the confirm step")
        tap("Change it with your fingerprint")
        shown("Saved. Grace minutes: 15 -> 20.")
        val change = writes().single()
        shown("Request ID: ${change.id}")
        assertEquals(mapOf("page" to "app", "key" to "grace_minutes", "value" to "20", "before" to "15", "reason" to "Traffic in the rains", "request_id" to change.id), change.args)
        assertEquals("Change Grace minutes: 15 -> 20. Reason: Traffic in the rains", signed.single())
        tap("Back to settings")
        shown("Owner only (1)")
    }

    /** The server refuses the value: back at the value, with what was typed and the reason kept, and the server's own words. */
    @Test
    fun settings_aRefusedValue_backAtTheValue() {
        answers += Reply.Answer(400, message = "Grace minutes: a whole number from 0 to 120.", fields = mapOf("code" to "setting_invalid"))
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "page" to "app", "key" to "grace_minutes", "value" to "20"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        tap("Grace minutes")
        val value = { compose.onNode(hasSetTextAction() and hasText("New value", substring = true)) }
        reach(value()).performTextReplacement("500")
        tap("Next")
        type("Reason", "Traffic in the rains")
        tap("Change it with your fingerprint")
        shown("Not saved: Grace minutes: a whole number from 0 to 120.")
        absent("Change it with your fingerprint")
        reach(compose.onNode(hasSetTextAction() and hasText("500"))).assertIsDisplayed()
        reach(value()).performTextReplacement("20")
        compose.waitForIdle()
        absent("Not saved")
        tap("Next")
        shown("Traffic in the rains")
        tap("Change it with your fingerprint")
        shown("Saved. Grace minutes: 15 -> 20.")
        assertEquals(listOf("500", "20"), writes().map { it.args["value"] })
        assertEquals(2, writes().map { it.id }.toSet().size)
    }

    /** What the server stored is what is said. */
    @Test
    fun settings_theStoredValueIsSaid() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "page" to "app", "key" to "grace_minutes", "value" to "21"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        tap("Grace minutes")
        reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("20.6")
        tap("Next")
        type("Reason", "Traffic in the rains")
        tap("Change it with your fingerprint")
        shown("Saved. Grace minutes: 15 -> 21.")
    }

    /** The owner: a security setting opens to a change, and says that it is one. */
    @Test
    fun settings_theOwnersOwnView() {
        val owners = Transport { method, _, _ ->
            if (method != AdminPhone.SETTINGS) Reply.Answer(404) else Reply.Answer(200, fields = mapOf("owner" to "true", "pages" to """[
                {"page": "app", "items": [{"key": "decision_signature", "label": "Signed decisions", "value": "yes", "default": "yes", "range": "yes or no", "owner_only": true, "may_change": true}]}]"""))
        }
        val own = ServerAdminLists(owners, writer, Tracer(), openSms = { _, _ -> true }, user = { "owner@example.com" })
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(own, sign, onLeave = {}, settingsVersion = 0) } }
        shown("Owner only (1)")
        absent("version 0")
        tap("Signed decisions")
        absent(AdminPhone.OWNER_ONLY)
        shown("This is a security setting.")
        reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("no")
        tap("Next")
        shown("This is a security setting.")
        type("Reason", "A test of one day")
        tap("Change it with your fingerprint")
        shown("Saved. Signed decisions: yes -> no.")
        assertEquals("no", writes().single().args["value"])
    }

    @Test
    fun settings_theOwnersOpensToReadOnly() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        tap("Signed decisions")
        shown("Now: yes")
        shown(AdminPhone.OWNER_ONLY)
        shown(AdminPhone.OWNER_ONLY_READ)
        absent("Next")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        checkLayout("the owner's setting")
    }

    @Test
    fun settings_searchAndFilters() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        shown("Grace minutes")
        tap("Owner only (1)")
        absent("Grace minutes")
        shown("Signed decisions")
        type("Search: lock", "grace")
        shown("No setting found.")
        tap("Owner only (1)")
        shown("Grace minutes")
        absent("Signed decisions")
    }

    /** One value of the approval rules is picked from what the server allows, never typed. */
    @Test
    fun settings_theApprovalRulesArePicked() {
        val approvals = Transport { method, _, _ ->
            if (method != AdminPhone.SETTINGS) Reply.Answer(404) else Reply.Answer(200, fields = mapOf("owner" to "false", "pages" to """[
                {"page": "app", "items": [{"key": "grace_minutes", "label": "Grace minutes", "value": 15, "default": 10, "range": "0 to 120", "owner_only": false, "may_change": true}]},
                {"page": "approvals", "items": [{"key": "team_first", "label": "A worker's first team", "value": "Project manager", "default": "Project manager",
                "range": "Project manager, HR Head, Either", "owner_only": false, "may_change": true}]}]"""))
        }
        val only = ServerAdminLists(approvals, writer, Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" })
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(only, sign, onLeave = {}, page = AdminPhone.APPROVALS, title = "Approval rules") } }
        tap("A worker's first team")
        absent("Grace minutes")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        reach(compose.onNode(hasText("HR Head") and isSelectable())).performClick()
        compose.waitForIdle()
        tap("Next")
        type("Reason", "The HR Head knows them")
        tap("Change it with your fingerprint")
        shown("Saved. A worker's first team: Project manager -> HR Head.")
        assertEquals("HR Head", writes().single().args["value"])
    }

    /** A block done only in part: each step with its own mark, and "Try again" under a new request ID with a new fingerprint. */
    @Test
    fun people_aBlockDoneInPart_triedAgain() {
        answers += Reply.Answer(200, fields = mapOf("code" to "partial", "steps" to """{"face_phones": {"outcome": "done"}, "phone_key": {"outcome": "done"}, "sessions": {"outcome": "failed"}}"""))
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "steps" to """{"face_phones": {"outcome": "nothing_to_do"}, "phone_key": {"outcome": "nothing_to_do"}, "sessions": {"outcome": "done"}}"""))
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Block this person now")
        type("Reason", "Left with the keys")
        tap("Block this person now with your fingerprint")
        shown("Partly done. See what failed below.")
        shown("Their phone key is stopped.")
        shown("Back to the list")
        checkLayout("partly blocked")
        tap("Try again")
        shown("Blocked. Each step is listed below.")
        absent("Partly done.")
        absent("Try again")
        assertEquals(2, signed.size)
        assertEquals(2, writes().map { it.id }.toSet().size)
        assertEquals(listOf("Left with the keys", "Left with the keys"), writes().map { it.args["reason"] })
    }

    /** A second try the fingerprint did not sign: nothing sent, and "Partly done" with its steps still stands. */
    @Test
    fun people_aBlockDoneInPart_theSecondTryNotSigned() {
        answers += Reply.Answer(200, fields = mapOf("code" to "partial", "steps" to """{"face_phones": {"outcome": "done"}, "phone_key": {"outcome": "done"}, "sessions": {"outcome": "failed"}}"""))
        var signs = true
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, { _, done -> if (signs) done(true, null) else done(false, "Cancelled. Nothing was sent.") }, onLeave = {}) } }
        tap("Engineer One")
        tap("Block this person now")
        type("Reason", "Left with the keys")
        tap("Block this person now with your fingerprint")
        shown("Partly done. See what failed below.")
        signs = false
        tap("Try again")
        shown("Cancelled. Nothing was sent.")
        shown("Partly done. See what failed below.")
        shown("Their phone key is stopped.")
        shown("Try again")
        assertEquals(1, writes().size)
    }

    @Test
    fun people_theFilters() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Admins (1)")
        shown("Admin Me")
        absent("Engineer One")
        tap("Admins (1)")
        shown("Engineer One")
        tap("Access off (0)")
        shown("Nobody found.")
    }

    @Test
    fun siteSetup_theShiftsAndANewSite_savedWhole() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { SiteSetupScreen(server, sign, onLeave = {}) } }
        shown("Site A")
        checkLayout("sites")
        tap("Make the two standard shifts")
        type("Reason", "First site setup")
        answers += Reply.Answer(200, fields = mapOf("created_or_existing" to "[\"Day Shift\",\"Night Shift\"]"))
        tap("Make the shifts with your fingerprint")
        shown("The day shift (07:00 to 19:00) and the night shift (19:00 to 07:00) are there.")
        waitFor("Back to the list")
        assertEquals(AdminPhone.CREATE_SHIFTS, writes().single().method)
        tap("Back to the list")
        tap("Set up a new site")
        type("Site name", "Site B")
        tap("Company A")
        type("Search project", "Tow")
        tap("Tower")
        reach(compose.onAllNodes(hasText("Day Shift") and hasClickAction())[0]).performClick()
        reach(compose.onAllNodes(hasText("Night Shift") and hasClickAction())[1]).performClick()
        type("Add a person", "Supervisor")
        tap("Add Supervisor One as Supervisor")
        type("Reason", "New tower site")
        answers += Reply.Answer(200, fields = mapOf("name" to "def456"))
        tap("Save the site with your fingerprint")
        shown("Saved. The site is set up.")
        val save = writes().last()
        assertEquals(AdminPhone.SAVE_SITE, save.method)
        val payload = save.args["payload"]!!
        assertTrue(payload, "\"site_name\":\"Site B\"" in payload && "\"project\":\"PRJ-1\"" in payload && "\"night_shift\":\"Night Shift\"" in payload)
        assertTrue(payload, "\"members\":[{\"user\":\"sup@example.com\",\"team_role\":\"Supervisor\"" in payload)
    }

    @Test
    fun siteSetup_anEditKeepsEveryRowAndSendsWhatItRead() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { SiteSetupScreen(server, sign, onLeave = {}) } }
        tap("Site A")
        shown("Supervisor One")
        shown("Switched off")
        type("Reason", "Radius corrected")
        answers += Reply.Answer(200, fields = mapOf("name" to "abc123"))
        tap("Save the site with your fingerprint")
        shown("Saved. The site is set up.")
        val payload = writes().single().args["payload"]!!
        for (part in listOf(
            "\"name\":\"abc123\"", "\"modified\":\"2026-12-13 10:00:00.000001\"", "\"assets\":[\"AST-1\"]",
            "{\"user\":\"sup@example.com\",\"team_role\":\"Supervisor\",\"verifier\":\"pm@example.com\",\"department\":\"Civil\",\"enabled\":0}",
        )) assertTrue(payload, part in payload)
    }

    /** Set: the read of one site, and so its form, waits until the test lets it go. */
    @Volatile
    private var siteGate: java.util.concurrent.CountDownLatch? = null

    @Test
    fun siteSetup_changedSinceItWasRead_saysSoAndReadsAgain() {
        val gate = java.util.concurrent.CountDownLatch(1)
        siteGate = gate
        answers += Reply.Answer(409, fields = mapOf("code" to "stale_decision"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { SiteSetupScreen(server, sign, onLeave = {}) } }
        try {
            tap("Site A")
            shown("Reading the site.")
        } finally {
            gate.countDown()
        }
        type("Reason", "Radius corrected")
        tap("Save the site with your fingerprint")
        shown(AdminPhone.refusal("stale_decision")!!)
        shown("Read the list again")
        absent("Try again")
    }

    /** SD6: a signed change whose answer was lost: no promise that it is sent by itself, and no Try again. */
    @Test
    fun aKeptChange_saysNoAnswerYet() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown("No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again.")
        absent(com.example.erp.core.SignedDecision.KEPT)
        absent("by itself")
        absent("Try again")
        shown("Back to the list")
    }

    /** The same for a block whose answer was lost. */
    @Test
    fun aKeptBlock_saysNoAnswerYet() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Block this person now")
        type("Reason", "Phone lost on site")
        tap("Block this person now with your fingerprint")
        shown(com.example.erp.core.SignedDecision.noAnswer())
        absent("by itself")
        absent("Try again")
    }

    /** A setting kept to be sent later is never said to be saved or approved. */
    @Test
    fun aKeptSetting_isNotSaidToBeSaved() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        tap("Grace minutes")
        reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("20")
        tap("Next")
        type("Reason", "Traffic in the rains")
        tap("Change it with your fingerprint")
        shown(com.example.erp.core.SignedDecision.noAnswer())
        shown("Request ID: ")
        shown("Back to settings")
        absent("saved")
        absent("Saved")
    }

    /** SD13: a setting or a person opened again while the outbox keeps the change: the sentence, and no button to do it again. */
    private fun heldInTheOutbox(method: String, args: Map<String, String?>, open: () -> Unit) {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "me@example.com" } }
        try {
            assertTrue(box.keepDecision(method, args + ("request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            open()
            shown(com.example.erp.core.SignedDecision.noAnswer())
            absent("with your fingerprint")
            absent("Next")
            absent("Try again")
            assertEquals(0, writes().size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun aSettingOpenedAgain_whileItsChangeIsKept_offersNoButton() = heldInTheOutbox(AdminPhone.SETTING_SET, mapOf("page" to "app", "key" to "grace_minutes", "value" to "20")) {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        tap("Grace minutes")
    }

    /** SD13: the outbox closed the setting's change while its page is open: the list is read again, so an old value is never offered for a change. */
    @Test
    fun aSettingOpenedAgain_isReadAgainOnceItsChangeIsClosed() {
        heldInTheOutbox(AdminPhone.SETTING_SET, mapOf("page" to "app", "key" to "grace_minutes", "value" to "20")) {
            compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}, open = "app\ngrace_minutes") } }
        }
        shown("Search: lock, photo, check-in")
        assertEquals("read again", 2, settingsReads.get())
    }

    @Test
    fun aPersonOpenedAgain_whileTheirChangeIsKept_offersNoButton() = heldInTheOutbox(AdminPhone.ROLE_SET, mapOf("user" to "eng@example.com", "role" to "HR User")) {
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Give the role HR User")
    }

    /** SD13: a site's change waits: its own page has no button; another site's page, a new site's and the shifts' have theirs. */
    @Test
    fun aSiteWhoseChangeWaits_holdsOnlyItsOwnPage() {
        for ((waits, pages) in mapOf("abc123" to listOf(true, false), "other1" to listOf(false, false), null to listOf(false, true))) {
            val payload = AdminPhone.payload(com.example.erp.core.SiteForm(name = waits, siteName = "Site X"))
            whileHeld(AdminPhone.SAVE_SITE, mapOf("payload" to payload)) { _ ->
                shownSites++
                if (shownSites == 1) compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.runtime.key(shownSites) { SiteSetupScreen(server, sign, onLeave = {}) } } }
                for ((open, held) in listOf("Site A", "Set up a new site", "Make the two standard shifts").zip(pages + false)) {
                    tap(open)
                    if (held) shown(com.example.erp.core.SignedDecision.noAnswer()) else shown("with your fingerprint")
                    if (held) absent("with your fingerprint") else absent("No answer yet")
                    reach(compose.onNodeWithContentDescription("Back")).performClick()
                    shown("Set up a new site")
                }
            }
        }
    }
    private var shownSites by mutableStateOf(0)

    /** P311: the phone's clock is ahead: the page gives the company system's own sentence, never "could not be sent in time". */
    @Test
    fun aClockThatIsAhead_isSaidOnThePage() {
        val said = "The phone's clock is ahead. Check the date and time, then do it again."
        answers += Reply.Answer(417, said, mapOf("code" to "signature_expired", "reason" to "clock_ahead"), frappe = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown(said)
        absent(com.example.erp.core.SignedDecision.EXPIRED)
    }

    /** A lost answer: the reason typed stands under it (a change without one shows no such line, PersonalRecordsScreenTest). */
    @Test
    fun aLostAnswer_stillShowsTheReason() {
        answers += Reply.NoConnection("lost", sent = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown("Reason: New HR helper")
        shown("Try again")
    }

    /** SD21 on the receivers (b113: their changes are signed decisions now). */
    @Test
    fun aKeptReceiverChange_saysThatItMayNotGoThrough() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReceiversScreen(server, sign, onLeave = {}) } }
        tap("Switch off Receiver One")
        type("Reason", "Phone given back")
        tap("Switch off the receiver with your fingerprint")
        shown("No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again.")
        absent(com.example.erp.core.SignedDecision.KEPT)
        absent("Try again")
        assertEquals(com.example.erp.core.AdminLists.RECEIVER_REMOVE, writes().single().method)
    }

    /** SD22: "Open" on a change that was not made leads to that person, setting or site; Back leads to the whole list. */
    @Test
    fun open_leadsToThePersonTheSettingAndTheSite() {
        var open by mutableStateOf("eng@example.com")
        var tool by mutableStateOf(Tool.PEOPLE)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                androidx.compose.runtime.key(open) {
                    when (tool) {
                        Tool.PEOPLE -> PeopleScreen(server, sign, onLeave = {}, open = open)
                        Tool.ADMIN_SETTINGS -> AdminSettingsScreen(server, sign, onLeave = {}, open = open)
                        else -> SiteSetupScreen(server, sign, onLeave = {}, first = open)
                    }
                }
            }
        }
        shown("Give the role HR User")
        assertEquals("found by the sign-in name, however long the list", "eng@example.com", sent.last { it.method == AdminPhone.USERS }.args["search"])
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        shown("Admin Me")
        assertEquals("the whole list again", "", sent.last { it.method == AdminPhone.USERS }.args["search"].orEmpty())
        tool = Tool.ADMIN_SETTINGS
        open = "app\ngrace_minutes"
        shown("Allowed: 0 to 120")
        tool = Tool.SITES
        open = "abc123"
        shown("Save the site with your fingerprint")
    }

    @Test
    fun people_blockFromThePersonsPage() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "steps" to """{"face_phones": {"outcome": "nothing_to_do"}, "phone_key": {"outcome": "done"}, "sessions": {"outcome": "done"}}"""))
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Block this person now")
        shown(com.example.erp.core.AdminLists.BLOCK_WARNING)
        type("Reason", "Left with the keys")
        tap("Block this person now with your fingerprint")
        shown("Their phone key is stopped.")
        val block = writes().single()
        assertEquals(com.example.erp.core.AdminLists.BLOCK, block.method)
        assertEquals(mapOf("user" to "eng@example.com", "reason" to "Left with the keys", "request_id" to block.id), block.args)
    }

    @Test
    fun theRowsInMore_forTheAdminOnAServerWithTheCalls() {
        fun facts(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))
        var who by mutableStateOf(facts("manager" to true))
        var calls by mutableStateOf(true)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    adminLists = if (Access.adminLists(who)) server else null, adminPhone = calls,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        for (tool in listOf(Tool.ADMIN_HOME, Tool.PEOPLE, Tool.ADMIN_SETTINGS, Tool.SITES, Tool.RECEIVERS)) shown(tool.title)
        absent("Done on a computer")
        calls = AdminPhone.server("2fcbbe845df8")
        compose.waitForIdle()
        absent(Tool.ADMIN_HOME.title)
        absent(Tool.PEOPLE.title)
        absent(Tool.SITES.title)
        shown(Tool.RECEIVERS.title)
        calls = true
        who = facts("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true)))
        compose.waitForIdle()
        absent(Tool.ADMIN_HOME.title)
        absent(Tool.PEOPLE.title)
        absent(Tool.SITES.title)
    }

    /** SD22: the outbox finishes a kept change while its page still sends it: the page stays and reads its own answer. */
    @Test
    fun theOutboxFinishesASettingWhileItsPageSends_theAnswerIsStillRead() {
        val answer = java.util.concurrent.CountDownLatch(1).also { gate = it }
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        finishedWhileSending(AdminPhone.SETTING_SET, mapOf("page" to "app", "key" to "grace_minutes", "value" to "20"), answer, compose::waitForIdle) {
            tap("Grace minutes")
            reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("20")
            tap("Next")
            type("Reason", "Traffic in the rains")
            tap("Change it with your fingerprint")
            compose.waitUntil(WAIT_MS) { writes().size == 1 }
        }
        shown("Saved. Grace minutes: 15 -> 20.")
    }

    /** SD22: "Open" on the line at the bottom leads to that person's page each time, also from People's own list after the first time. */
    @Test
    fun openOnTheLine_leadsToTheSamePersonAgain() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val now = 1_800_000_000_000L
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "me@example.com" }; it.phoneClock = { com.example.erp.core.ClockMark(now, 50_000, 3) } }
        // Changed meanwhile (SD23): told at once, with "Open".
        val changed = Transport { method, _, _ ->
            if (method == com.example.erp.core.Requests.STATUS) Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]"))
            else Reply.Answer(417, "changed", mapOf("code" to "stale_decision"), frappe = true)
        }
        try {
            compose.setContent {
                ErpTheme(Palettes.LIGHT) {
                    val state = FrameState(
                        Palettes.LIGHT, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        adminLists = server, adminPhone = true,
                    )
                    AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { true }, {}), {}, {}, {})
                }
            }
            for (id in listOf("req-changed-00000001", "req-changed-00000002")) {
                absent("Take the role Field Supervisor away")
                assertTrue(box.keepDecision(AdminPhone.ROLE_SET, mapOf("user" to "eng@example.com", "role" to "HR User", "request_id" to id), id, "eyJ1Ijoi.MEUCIQ"))
                box.flush(changed, changed, Tracer(), now = { now }, pause = {})
                waitFor("The account has changed meanwhile")
                compose.onNode(hasText("Open") and hasClickAction()).performClick()
                shown("Take the role Field Supervisor away")
                reach(compose.onNodeWithContentDescription("Back")).performClick()
                shown("Engineer One")
            }
        } finally {
            box.forget()
            OutboxStoreTest.newStore()
            Session.lock()
        }
    }
}
