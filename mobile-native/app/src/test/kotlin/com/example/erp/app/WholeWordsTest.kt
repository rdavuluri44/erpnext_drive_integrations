package com.example.erp.app

import android.content.res.Configuration
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Density
import com.example.erp.core.Approvals
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Snooze
import com.example.erp.core.TeamDecisions
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * P320: on small phones, at each text size, in Light and Outdoor: an amount, a reminder's pill and its button never
 * break inside a number or a word, and a question longer than its window can be read to its end.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w320dp-h640dp")
class WholeWordsTest {
    private companion object {
        const val WAIT_MS = 30_000L
        val AMOUNTS = mapOf("150000.00" to "₹1,50,000.00", "1234567.00" to "₹12,34,567.00", "12345678.00" to "₹1,23,45,678.00")
        val KINDS = listOf("Purchase Order" to "purchase", "Expense Claim" to "petty_cash", "Stock Entry" to "store")
    }

    @get:Rule
    val compose = createComposeRule()

    private class Thing(val mark: String, val doctype: String, val about: String, val amount: String) {
        val fields = mapOf(
            "doctype" to doctype, "name" to "DOC-$mark", "path" to "/desk/x/DOC", "about" to about, "title" to "Title of $about", "state" to "Pending",
            "version" to "v1", "since" to "2026-12-02 08:00:00.000001", "amount" to amount, "currency" to "INR", "own" to "false",
        )
    }

    /** Each kind with each amount. */
    private val things = KINDS.flatMap { kind -> AMOUNTS.keys.map { kind to it } }.mapIndexed { i, (kind, amount) -> Thing("$i".repeat(32), kind.first, kind.second, amount) }

    private val reader = Transport { method, args, _ ->
        when (method) {
            Approvals.WAITING -> Reply.Answer(200, fields = mapOf("items" to things.joinToString(",", "[", "]") {
                """{"mark": "${it.mark}", "reason": "approval", "about": "${it.about}", "doctype": "${it.doctype}", "docname": "DOC-${it.mark}", "waiting_since": "2026-12-02 08:00:00", "deadline": null, "path": "/desk/x/DOC"}"""
            }))
            OtherApprovals.LIST -> Reply.Answer(200, fields = mapOf("more" to "false", "next" to null, "items" to things.joinToString(",", "[", "]") {
                org.json.JSONObject(it.fields).put("mark", it.mark).put("own", false).put("actions", org.json.JSONArray(listOf("Approve"))).put("others", org.json.JSONArray()).toString()
            }))
            OtherApprovals.ONE -> Reply.Answer(200, fields = things.single { "DOC-${it.mark}" == args["name"] }.fields + mapOf("actions" to """["Approve"]""", "others" to "[]"))
            TeamDecisions.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }

    private data class Drawn(val text: Float, val palette: Palette, val turn: Int = 0) {
        override fun toString() = "text $text, ${palette.name}"
    }

    private var look by mutableStateOf(Drawn(1.0f, Palettes.LIGHT))

    /**
     * Inbox in each look in turn: 1.0 and 2.0 are the phone's own text size, 1.3 is the app's "Large"; Outdoor caps the
     * largest by itself ([textScale]).
     */
    private fun inEachLook(reminded: Map<String, Snooze> = emptyMap(), turns: Int = 1, check: (Drawn) -> Unit) {
        var first = true
        for (palette in listOf(Palettes.LIGHT, Palettes.OUTDOOR)) for (text in listOf(1.0f, 1.3f, 2.0f)) for (turn in 0 until turns) {
            InboxIds.clear()
            look = Drawn(text, palette, turn)
            if (first) compose.setContent {
                key(look) {
                    val context = LocalContext.current
                    val phone = Density(context.createConfigurationContext(Configuration(LocalConfiguration.current).apply { fontScale = if (look.text == 1.3f) 1f else look.text }))
                    CompositionLocalProvider(LocalDensity provides phone) {
                        ErpTheme(look.palette, if (look.text == 1.3f) TextSize.LARGE else TextSize.PHONE) {
                            ServerInboxScreen(ServerInbox(reader, reader, Tracer()) { null }, { _, _ -> }, reminders = Reminders(read = { reminded }))
                        }
                    }
                }
            }
            first = false
            compose.waitForIdle()
            waitFor("₹1,50,000.00")
            check(look)
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun nodes(text: String) = compose.onAllNodes(hasText(text, substring = true), useUnmergedTree = true).fetchSemanticsNodes()

    private fun laid(node: SemanticsNode) = mutableListOf<TextLayoutResult>().also { node.config[SemanticsActions.GetTextLayoutResult].action!!(it) }.single()

    /** The room it got is less than its lines need (as DrawFenceScreenTest asks it). */
    private fun cutOff(it: TextLayoutResult) = it.getLineBottom(it.lineCount - 1) > it.size.height + 1 || it.isLineEllipsized(it.lineCount - 1)

    /** Its text is drawn whole, and its lines part only between words. */
    private fun whole(node: SemanticsNode, look: Drawn): TextLayoutResult = laid(node).also {
        val words = it.layoutInput.text.text
        val lines = (0 until it.lineCount).map { line -> words.substring(it.getLineStart(line), it.getLineEnd(line)) }
        assertFalse("$look: cut off: $lines", cutOff(it))
        assertTrue("$look: broken inside a word: $lines", lines.dropLast(1).all { line -> line.last().isWhitespace() })
    }

    private fun amountsInTheList() = inEachLook { look ->
        for (amount in AMOUNTS.values) nodes(amount).also { assertEquals(KINDS.size, it.size) }.forEach {
            assertEquals("$look: $amount on one line", 1, whole(it, look).lineCount)
            assertTrue("$look: 15 sp or more", laid(it).layoutInput.style.fontSize.value >= 15f)
        }
        for (kind in listOf("Purchase", "Petty cash", "Store issue")) nodes(kind).forEach { whole(it, look) }
    }

    @Test fun s1_anAmountInTheListIsNeverBroken() = amountsInTheList()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s1_anAmountInTheListIsNeverBrokenAt360() = amountsInTheList()

    private fun amountsOnThePage() = inEachLook(turns = AMOUNTS.size) { look ->
        val amount = AMOUNTS.values.elementAt(look.turn)
        // The purchase row with this amount: the rows are in the order of [things].
        compose.onAllNodes(hasText(amount) and hasClickAction())[0].performScrollTo().performClick()
        waitFor("Amount: $amount")
        val said = whole(nodes("Amount: $amount").single(), look)
        assertTrue("$look: 18 sp or more", said.layoutInput.style.fontSize.value >= 18f)
        if (look.text == 1.0f) assertEquals("$look: on one line", 1, said.lineCount)
    }

    @Test fun s2_theAmountOnThePageIsNeverBroken() = amountsOnThePage()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s2_theAmountOnThePageIsNeverBrokenAt360() = amountsOnThePage()

    /** One reminder a minute from now, one tomorrow (its line has the day too). */
    private fun reminded() = things.take(2).zip(listOf(60_000L, 86_400_000L)).associate { (thing, wait) -> thing.mark to Snooze(thing.mark, System.currentTimeMillis() + wait) }

    private fun reminders() = inEachLook(reminded()) { look ->
        waitFor("Rings again")
        for (words in listOf("Rings again", "Decide now")) nodes(words).also { assertEquals(2, it.size) }.forEach { whole(it, look) }
    }

    @Test fun s3_aReminderIsNeverBroken() = reminders()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s3_aReminderIsNeverBrokenAt360() = reminders()

    /** Where there is room, the amount stays beside its kind and "Decide now" beside its reminder. */
    @Test
    @Config(qualifiers = "w600dp-h800dp")
    fun s1_s3_besideEachOtherWhereBothFit() = inEachLook(reminded()) { look ->
        if (look.text == 2.0f) return@inEachLook
        fun beside(left: String, right: String) {
            val (a, b) = nodes(left).first() to nodes(right).first() // where they are, also below the screen's edge
            val middle = a.positionInRoot.y + a.size.height / 2
            assertTrue("$look: $left beside $right", a.positionInRoot.x + a.size.width < b.positionInRoot.x && middle in b.positionInRoot.y..b.positionInRoot.y + b.size.height)
        }
        waitFor("Rings again")
        beside("Rings again", "Decide now")
        beside("Petty cash", "₹1,50,000.00")
    }

    /** A mail link's question with an address of 200 letters: read to its end by scrolling, both buttons always there. */
    private fun longQuestion(palette: Palette) {
        val host = "files.example.com"
        val address = "https://$host/" + "abcdefghi/".repeat(18).dropLast(6)
        assertEquals(200, address.length)
        compose.setContent { ErpTheme(palette) { MailLinks("See $address", {}) } }
        compose.onNodeWithText("Link to $host").performClick()
        fun buttons() = listOf("Open $host", "Do not open").forEach { compose.onNodeWithText(it).assertIsDisplayed() }
        buttons()
        compose.onNodeWithTag(MORE_BELOW).assertIsDisplayed() // it goes on below, and says so
        val window = compose.onNode(SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange))
        window.performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, 100_000f) }
        compose.waitForIdle()
        val text = nodes("Full address: $address").single()
        assertFalse("cut off", cutOff(laid(text)))
        val end = text.positionInRoot.y + text.size.height
        assertTrue("its end is in the window", end <= window.fetchSemanticsNode().boundsInRoot.bottom + 1)
        compose.onNodeWithTag(MORE_BELOW).assertDoesNotExist()
        buttons()
    }

    @Test @Config(qualifiers = "w320dp-h480dp", fontScale = 2.0f) fun s6_aLongQuestionIsReadToItsEnd() = longQuestion(Palettes.LIGHT)

    @Test @Config(qualifiers = "w320dp-h480dp", fontScale = 2.0f) fun s6_aLongQuestionIsReadToItsEndOutdoors() = longQuestion(Palettes.OUTDOOR)

    /** The map's credit is such a question: without an end to its height the app stops as it opens. */
    @Test @Config(qualifiers = "w320dp-h480dp", fontScale = 2.0f)
    fun s6_aQuestionThatScrollsByItselfOpensToo() {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppAlertDialog({}, { Text("Yes") }, { Text("No") }) { Text("A long text. ".repeat(80) + "Its end.", Modifier.verticalScroll(rememberScrollState())) }
            }
        }
        compose.onNodeWithText("Yes").assertIsDisplayed()
        compose.onNodeWithTag(MORE_BELOW).assertIsDisplayed()
        compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange)).onFirst().performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, 100_000f) }
        compose.waitForIdle()
        compose.onNodeWithTag(MORE_BELOW).assertDoesNotExist() // read to its end
    }

    /** "Read one personal record": the list, the question, its answer, a refusal and the end, then every sentence it can say (core PersonalRecords). */
    private fun oneRecord() {
        val at = java.time.LocalDateTime.of(2026, 12, 27, 11, 30)
        val named = com.example.erp.core.RecordRequest("PDC-1", "Meena", "Ravi", "Salary Slip", "SAL-0001", "Bank asks for the slip", at, at)
        val said = with(com.example.erp.core.PersonalRecords) {
            listOf(ROW, READING, NOBODY_ASKS, UNREAD_ROW, ANSWERED_THERE, OPEN_NOW, NO_NAME, TOO_LATE, CANNOT_END, CHANGED, CLOSED, GONE, askerGone("Meena"), askerGone(null), ADMINISTRATOR, NOT_DONE, NO_ANSWER_YET, limits(null), limits(60)) +
                listOf("hr_head_only", "own_request", "owner_only", "no_hr_head", "phone_only", "phone_not_confirmed").map { refusal(it, null) } +
                listOf(named, named.copy(asker = null)).flatMap { row -> listOf("left", "asker").mapNotNull { notTold(row.copy(personIs = it)) } } +
                listOf(named, named.copy(asker = null, whose = null)).flatMap { row ->
                    listOf(
                        rowTitle(row), rowText(row), question(row), about(row), why(row), yes(row), signs(row, true), signs(row, false), openText(row), endQuestion(row),
                        result(row, mapOf("code" to "done", "state" to "Open", "until" to "2026-12-27T11:30:00")).second, result(row, mapOf("code" to "done", "state" to "Refused")).second,
                    )
                }
        }
        fun row(name: String, state: String) =
            """[{"name": "$name", "kind": "record", "state": "$state", "administrator_name": "Meena", "whose": "Ravi", "person_is": "asker", "reason": "Bank asks for the slip", "record_type": "Salary Slip", "record_name": "SAL-0001", "creation": "2026-12-27 10:42:07", "ends_at": "2026-12-27 11:30:00"}]"""
        val lists = Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("waiting" to row("PDC-1", "Waiting"), "open" to row("PDC-2", "Open"), "minutes" to "60")) }
        val sends = Transport { _, args, _ ->
            if (args["approve"] == "1") Reply.Answer(200, fields = mapOf("code" to "done", "state" to "Open", "until" to "2026-12-27T11:30:00"))
            else Reply.Answer(403, "case_closed", mapOf("code" to "case_closed"), frappe = true)
        }
        val server = ServerPersonalRecords(lists, ServerAdminLists(lists, sends, Tracer(), openSms = { _, _ -> true }))
        fun everyWord(look: Drawn) {
            val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue("$look: nothing is drawn", texts.size > 2)
            for (text in texts) assertTrue("$look: 15 sp or more", whole(text, look).layoutInput.style.fontSize.value >= 15f)
        }
        fun tap(label: String) {
            waitFor(label)
            compose.onNode(hasText(label) and hasClickAction()).performScrollTo().performClick()
            compose.waitForIdle()
        }
        var first = true
        for (palette in listOf(Palettes.LIGHT, Palettes.OUTDOOR)) for (text in listOf(1.0f, 1.3f, 2.0f)) for (turn in 0..1) {
            AdminListIds.clear()
            look = Drawn(text, palette, turn)
            if (first) compose.setContent {
                key(look) {
                    val context = LocalContext.current
                    val phone = Density(context.createConfigurationContext(Configuration(LocalConfiguration.current).apply { fontScale = if (look.text == 1.3f) 1f else look.text }))
                    CompositionLocalProvider(LocalDensity provides phone) {
                        ErpTheme(look.palette, if (look.text == 1.3f) TextSize.LARGE else TextSize.PHONE) {
                            if (look.turn == 0) PersonalRecordsScreen(server, { _, done -> done(true, null) }, onLeave = {})
                            else AdminPage({}, com.example.erp.core.PersonalRecords.TITLE) { for (words in said) Notice(StatusKind.BAD, words) }
                        }
                    }
                }
            }
            first = false
            compose.waitForIdle()
            if (turn == 1) {
                waitFor(said.last())
                everyWord(look)
                continue
            }
            waitFor("Allowed")
            everyWord(look)
            tap(com.example.erp.core.PersonalRecords.rowTitle(named))
            waitFor("Nobody will be told.")
            everyWord(look)
            tap("Yes, let Meena read it")
            waitFor("Done. ")
            everyWord(look)
            tap("Back to the list")
            tap(com.example.erp.core.PersonalRecords.rowTitle(named))
            tap("No")
            waitFor(com.example.erp.core.PersonalRecords.CLOSED)
            waitFor("Allowed")
            everyWord(look)
            tap("End it now")
            waitFor("End it now?")
            everyWord(look)
        }
    }

    @Test fun s7_oneRecordsPagesAndSentencesAreNeverBroken() = oneRecord()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s7_oneRecordsPagesAndSentencesAreNeverBrokenAt360() = oneRecord()

    /** "Mailboxes": every page and every sentence it can say; a long address goes on in the next line at an "@" or a dot, and is never cut. */
    private fun mailboxes() {
        val zone = java.time.ZoneId.of("Asia/Kolkata")
        val until = 1_790_000_000L
        val group = "accounts.payable@site.example.com"
        fun open(kind: String, more: String = "") =
            """{"id": "$kind", "mailbox": "$group", "kind": "$kind", "whose": "Priya", "name": "Meena", "user": "meena.rao@site.example.com", "until": $until, "may_extend": ${kind == "left"}, "ends_soon": false$more}"""
        val fields = mapOf(
            "decides" to "hr_head", "hours" to "24", "left_days" to "90",
            "open" to "[${open("left")}]",
            "mailboxes" to """[{"address": "priya.kumar@site.example.com", "kind": "personal", "whose": "Priya", "left": true, "may_decide": true}, {"address": "$group", "kind": "shared", "whose": "", "may_decide": true}]""",
            "readers" to """[{"user": "meena.rao@site.example.com", "name": "Meena", "shared": true, "personal": true}]""",
        )
        val all = com.example.erp.core.Mailboxes.read(
            ServerAttendance.nested("[${listOf("shared", "left", "emergency", "found").joinToString { open(it) }}]"), ServerAttendance.nested(fields["mailboxes"]), ServerAttendance.nested(fields["readers"]), "hr_head", "24", "90",
        )!!
        val said = with(com.example.erp.core.Mailboxes) {
            val who = all.readers.single()
            listOf(ROW, READING, UNREAD_ROW, NOTHING_OPEN, NO_MAILBOX, NO_PERSON, NOBODY, ONLY_OWNER, NOT_HERE, BY_ITSELF, CHANGED, GONE, NOT_FOUND, TOO_LATE, NOT_DONE, SIGN_IN_SERVICE, SERVER_PERSON) +
                listOf(
                    "hr_head_only", "no_hr_head", "two_roles", "owner_decides", "not_for_yourself", "reason", "still_here", "open_already", "own_already",
                    "reader_own", "reader_admin", "of_the_owner", "not_one_person", "name_waits", "not_longer", "not_ready",
                ).map { refusal("mailbox_$it", null) } +
                all.open.flatMap { listOf(rowText(it, zone), rowText(it, null), closeQuestion(it), extendQuestion(it)) } +
                all.boxes.flatMap { listOf(choiceTitle(it), choiceText(all, it), emergency(it, 24), why(it, who), takesOver(it, who), question(it, who), whoTakesOver(it), successorLine(it, who), successorLine(it, null)) }
        }
        val lists = Transport { _, _, _ -> Reply.Answer(200, fields = fields) }
        val sends = Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("code" to "done", "until" to "$until")) }
        val server = ServerMailboxes(lists, ServerAdminLists(lists, sends, Tracer(), openSms = { _, _ -> true }), { zone }, { until * 1000 })
        fun everyWord(look: Drawn) {
            val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue("$look: nothing is drawn", texts.size > 2)
            for (text in texts) {
                val laid = laid(text)
                val words = laid.layoutInput.text.text
                val lines = (0 until laid.lineCount).map { words.substring(laid.getLineStart(it), laid.getLineEnd(it)) }
                assertFalse("$look: cut off: $lines", cutOff(laid))
                assertTrue("$look: broken inside a word: $lines", lines.dropLast(1).all { it.isEmpty() || it.last().isWhitespace() || it.last() == '\u200B' })
            }
        }
        fun tap(label: String) {
            waitFor(label)
            compose.onNode(hasText(label) and hasClickAction()).performScrollTo().performClick()
            compose.waitForIdle()
        }
        var first = true
        for (palette in listOf(Palettes.LIGHT, Palettes.OUTDOOR)) for (text in listOf(1.0f, 1.3f, 2.0f)) for (turn in 0..1) {
            AdminListIds.clear()
            look = Drawn(text, palette, turn)
            if (first) compose.setContent {
                key(look) {
                    val context = LocalContext.current
                    val phone = Density(context.createConfigurationContext(Configuration(LocalConfiguration.current).apply { fontScale = if (look.text == 1.3f) 1f else look.text }))
                    CompositionLocalProvider(LocalDensity provides phone) {
                        ErpTheme(look.palette, if (look.text == 1.3f) TextSize.LARGE else TextSize.PHONE) {
                            if (look.turn == 0) MailboxesScreen(server, { _, done -> done(true, null) }, onLeave = {})
                            else AdminPage({}, com.example.erp.core.Mailboxes.TITLE) { for (words in said) Notice(StatusKind.WARN, words) }
                        }
                    }
                }
            }
            first = false
            compose.waitForIdle()
            if (turn == 1) {
                waitFor(said.last())
                everyWord(look)
                continue
            }
            waitFor("Priya (left)")
            everyWord(look)
            tap("Open a mailbox")
            waitFor("Shared mailbox")
            everyWord(look)
            tap("Shared mailbox")
            waitFor("Who should open it?")
            everyWord(look)
            tap("Meena")
            waitFor("next to their own mailbox?")
            everyWord(look)
            tap("Open")
            waitFor("Done. ")
            everyWord(look)
            tap("Back to the list")
            tap("Extend")
            waitFor("Why does Meena")
            everyWord(look)
            tap("Cancel")
            tap("Close")
            waitFor("Close Priya's mailbox")
            everyWord(look)
            tap("Cancel")
            tap("Open a mailbox")
            tap("Priya's mailbox")
            tap("Who takes over from Priya?")
            waitFor("Nobody takes over")
            everyWord(look)
            tap("Meena")
            waitFor("will be told to write to")
            everyWord(look)
        }
    }

    @Test fun s8_mailboxesPagesAndSentencesAreNeverBroken() = mailboxes()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s8_mailboxesPagesAndSentencesAreNeverBrokenAt360() = mailboxes()

    /** "Heads and administrators": every page and every sentence it can say, with a long name and a long department. As in Mailboxes, a long address goes on in the next line at an "@" or a dot. */
    private fun headsAndAdministrators() {
        fun row(role: String, more: String, user: String = "p@example.com") =
            """{"role": "$role", "user": "$user", "full_name": "Priya Raghunathan", "by_name": "Anita", "at": "2026-12-27T10:15:00", "enabled": false, "owner": true, "unknown": false, "both_roles": null, "until_handover": false, "same_name": true, "was_hr_head": true, $more}"""
        val fields = mapOf(
            "code" to "done", "mark" to "m1", "to_confirm" to "true", "no_hr_head" to "true", "both_until_handover" to "p@example.com",
            "setup_line" to "During set-up, 3 mailboxes were opened in an emergency and 5 personal records were read.", "no_top_line" to "Nobody can let people in here yet: project A, Stores.",
            // Another person of the same name: the accounts are shown too.
            "items" to "[${row("administrator", "\"department\": null")}, ${row("administrator", "\"department\": null", "priya.raghunathan@site.example.com")}, ${row("department_head", "\"department\": \"Accounts and Purchasing - X\"")}]",
            "ended" to """[{"full_name": "Priya Raghunathan", "department": "Accounts and Purchasing - X"}]""",
            "people" to """[{"user": "p@example.com", "full_name": "Priya Raghunathan", "department": "Accounts and Purchasing - X", "sign_in_name": "priya", "head_until_handover": true}]""",
            "departments" to """[{"name": "Accounts and Purchasing - X", "label": "Accounts and Purchasing"}]""",
        )
        val said = with(com.example.erp.core.Installed) {
            val all = read(fields, ServerAttendance.nested(fields["items"]), ServerAttendance.nested(fields["ended"]), ServerAttendance.nested(fields["people"]), ServerAttendance.nested(fields["departments"]), null)!!
            val who = all.people.single()
            val done = mapOf<String, String?>("code" to "done", "owner_is_administrator" to "true")
            listOf(ROW, READING, UNREAD_ROW, NO_PERSON, NO_DEPARTMENT, UNKNOWN, OFF, BOTH, SAME_NAME, WAS_HR_HEAD, BEFORE, NOT_SIGNED_IN, YOU_ARE_ONE, DONE_ALREADY, NOT_FOUND, TOO_OLD, CHANGED, TOO_LATE, NOT_DONE, TWO_ROLES, CONFIRMED, UNTIL_HANDOVER, NOT_HANDED_OVER, LIST_WAITS, ROLES_ALIKE, LIST_CHANGED) +
                com.example.erp.core.InstalledRole.entries.flatMap { listOfNotNull(question(all, who, it, "Accounts and Purchasing - X"), explained(it), given(all, who, it, "Accounts and Purchasing - X", null, done).second) } +
                all.rows.flatMap { row -> listOf(row, row.copy(role = com.example.erp.core.InstalledRole.HR_HEAD)).flatMap { listOf(takeQuestion(all, it), taken(all, it, done).second, takenBefore(done), chosen(it.copy(by = null))) } }
        }
        val lists = Transport { _, _, _ -> Reply.Answer(200, fields = fields) }
        val sends = Transport { _, _, _ -> Reply.Answer(200, fields = mapOf("code" to "done")) }
        val server = ServerInstalled(lists, ServerAdminLists(lists, sends, Tracer(), openSms = { _, _ -> true }))
        fun everyWord(look: Drawn) {
            val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsActions.GetTextLayoutResult), useUnmergedTree = true).fetchSemanticsNodes()
            assertTrue("$look: nothing is drawn", texts.size > 2)
            for (text in texts) {
                val laid = laid(text)
                val words = laid.layoutInput.text.text
                val lines = (0 until laid.lineCount).map { words.substring(laid.getLineStart(it), laid.getLineEnd(it)) }
                assertFalse("$look: cut off: $lines", cutOff(laid))
                assertTrue("$look: broken inside a word: $lines", lines.dropLast(1).all { it.isEmpty() || it.last().isWhitespace() || it.last() == '-' || it.last() == '\u200B' })
            }
        }
        fun tap(label: String) {
            waitFor(label)
            compose.onNode(hasText(label) and hasClickAction()).performScrollTo().performClick()
            compose.waitForIdle()
        }
        var first = true
        for (palette in listOf(Palettes.LIGHT, Palettes.OUTDOOR)) for (text in listOf(1.0f, 1.3f, 2.0f)) for (turn in 0..1) {
            AdminListIds.clear()
            look = Drawn(text, palette, turn)
            if (first) compose.setContent {
                key(look) {
                    val context = LocalContext.current
                    val phone = Density(context.createConfigurationContext(Configuration(LocalConfiguration.current).apply { fontScale = if (look.text == 1.3f) 1f else look.text }))
                    CompositionLocalProvider(LocalDensity provides phone) {
                        ErpTheme(look.palette, if (look.text == 1.3f) TextSize.LARGE else TextSize.PHONE) {
                            if (look.turn == 0) InstalledScreen(server, { _, done -> done(true, null) }, onLeave = {})
                            else AdminPage({}, com.example.erp.core.Installed.TITLE) { for (words in said) Notice(StatusKind.WARN, words) }
                        }
                    }
                }
            }
            first = false
            compose.waitForIdle()
            if (turn == 1) {
                waitFor(said.last())
                everyWord(look)
                continue
            }
            waitFor("Do you know them all?")
            everyWord(look)
            tap("Later")
            tap("Choose a person")
            waitFor("Sign-in name: priya")
            everyWord(look)
            tap("Priya Raghunathan")
            waitFor("What should Priya Raghunathan be?")
            everyWord(look)
            tap("Head of a department")
            waitFor("Which department does")
            everyWord(look)
            tap("Accounts and Purchasing")
            waitFor("Until the handover only.")
            everyWord(look)
            tap("Choose")
            waitFor("is now the head of")
            everyWord(look)
            tap("Back")
            waitFor("Take off")
            compose.onAllNodes(hasText("Take off") and hasClickAction())[2].performScrollTo().performClick()
            waitFor("off as head of")
            everyWord(look)
        }
    }

    @Test fun s9_headsAndAdministratorsAreNeverBroken() = headsAndAdministrators()

    @Test @Config(qualifiers = "w360dp-h640dp") fun s9_headsAndAdministratorsAreNeverBrokenAt360() = headsAndAdministrators()
}
