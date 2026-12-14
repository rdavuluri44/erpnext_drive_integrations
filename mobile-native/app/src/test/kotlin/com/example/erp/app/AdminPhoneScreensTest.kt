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
    private val reader = Transport { method, args, _ ->
        when (method) {
            AdminPhone.USERS -> Reply.Answer(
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
            )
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
            )
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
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
        reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true))).performTextInput(text)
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
        shown("Another admin changes your own account.")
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

    @Test
    fun settings_ownerOnlyReadOnly_aChangeSigned() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AdminSettingsScreen(server, sign, onLeave = {}) } }
        shown("Phone app")
        shown("Grace minutes")
        shown("Allowed: 0 to 120")
        shown(AdminPhone.OWNER_ONLY)
        checkLayout("settings")
        // The owner's security setting opens nothing.
        assertEquals(0, compose.onAllNodes(hasText("Signed decisions", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        tap("Grace minutes")
        reach(compose.onNode(hasSetTextAction() and hasText("New value", substring = true))).performTextReplacement("20")
        type("Reason", "Traffic in the rains")
        tap("Save with your fingerprint")
        shown("Saved. The new value applies from now.")
        val change = writes().single()
        assertEquals(mapOf("page" to "app", "key" to "grace_minutes", "value" to "20", "before" to "15", "reason" to "Traffic in the rains", "request_id" to change.id), change.args)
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

    @Test
    fun siteSetup_changedSinceItWasRead_saysSoAndReadsAgain() {
        answers += Reply.Answer(409, fields = mapOf("code" to "stale_decision"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { SiteSetupScreen(server, sign, onLeave = {}) } }
        tap("Site A")
        type("Reason", "Radius corrected")
        tap("Save the site with your fingerprint")
        shown(AdminPhone.refusal("stale_decision")!!)
        shown("Read the list again")
        absent("Try again")
    }

    /** SD6: a signed change whose answer was lost is kept and sends by itself: no Try again. */
    @Test
    fun aKeptChange_saysItSendsByItself() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { PeopleScreen(server, sign, onLeave = {}) } }
        tap("Engineer One")
        tap("Give the role HR User")
        type("Reason", "New HR helper")
        tap("Give the role HR User with your fingerprint")
        shown(com.example.erp.core.SignedDecision.KEPT)
        absent("Try again")
        shown("Back to the list")
    }

    /** SD6 on the receivers (b113: their changes are signed decisions now). */
    @Test
    fun aKeptReceiverChange_saysItSendsByItself() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReceiversScreen(server, sign, onLeave = {}) } }
        tap("Switch off Receiver One")
        type("Reason", "Phone given back")
        tap("Switch off the receiver with your fingerprint")
        shown(com.example.erp.core.SignedDecision.KEPT)
        absent("Try again")
        assertEquals(com.example.erp.core.AdminLists.RECEIVER_REMOVE, writes().single().method)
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
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        for (tool in listOf(Tool.PEOPLE, Tool.ADMIN_SETTINGS, Tool.SITES, Tool.RECEIVERS)) shown(tool.title)
        absent("Done on a computer")
        calls = AdminPhone.server("2fcbbe845df8")
        compose.waitForIdle()
        absent(Tool.PEOPLE.title)
        absent(Tool.SITES.title)
        shown(Tool.RECEIVERS.title)
        calls = true
        who = facts("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true)))
        compose.waitForIdle()
        absent(Tool.PEOPLE.title)
        absent(Tool.SITES.title)
    }
}
