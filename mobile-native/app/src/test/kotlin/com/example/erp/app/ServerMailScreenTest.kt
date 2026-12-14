package com.example.erp.app

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Jmap
import com.example.erp.core.MailGate
import com.example.erp.core.MailReply
import com.example.erp.core.MailSignInConfig
import com.example.erp.core.MailTrouble
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Tokens
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The real Mail place (b74, mail phase 3) against a pretend mail host: the gate before anything kept (locked, past the
 * offline hours, signed out of mail), the mail sign-in, the list with its folders, one mail opened, the kept list
 * without signal, an attachment opened inside the app and gone on Close, an alert reading again, every look, double
 * font and a tablet. Made-up hosts and people only.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerMailScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val mailHost = "mail.example.com"
    private val ssoHost = "sso.example.com"
    private val me = "office@example.com"
    private val config = MailSignInConfig("https://$ssoHost", "office-mail", "app.example.com", "/mail-signed-in", "https://$mailHost/.well-known/jmap")

    @Volatile
    private var offline = false

    /** b80 review: how often Mail asked its gate, and what the last ask said. */
    private val gateAsks = java.util.concurrent.CopyOnWriteArrayList<MailGate>()

    @Volatile
    private var noSignal = false

    @Volatile
    private var withSecondMail = false

    /** Set: an attachment waits until the test lets it go. */
    @Volatile
    private var fileGate: java.util.concurrent.CountDownLatch? = null

    /** The time until the offline limit, as the account would say it. */
    @Volatile
    private var hiddenIn = Long.MAX_VALUE
    private var view: android.view.View? = null
    private val calls = CopyOnWriteArrayList<String>()
    private val files = CopyOnWriteArrayList<String>()

    private inner class Pretend : HttpTransport("https://$mailHost", signIn = "https://$ssoHost") {
        override fun mail(address: String, json: Map<String, Any?>?, bearer: String): MailReply {
            if (noSignal) return MailReply.NoConnection
            if (json == null) return MailReply.Answer(200, sessionBody())
            @Suppress("UNCHECKED_CAST")
            val asked = (json["methodCalls"] as List<List<Any?>>).map { it[0] as String to it[2] as String }
            calls += asked.joinToString(",") { it.first }
            val responses = if (asked.any { it.second == "o" }) listOf(listOf("Email/get", mapOf("state" to "e1", "list" to listOf(openedMail)), "o"))
            else listOf(
                listOf("Mailbox/get", mapOf("list" to listOf(folder("i", "Inbox", "inbox", 1, 1), folder("s", "Sent", "sent", 2, 0))), "f"),
                listOf("Email/query", mapOf("ids" to listOf("m1", "m2")), "q"),
                listOf("Email/get", mapOf("state" to "e1", "list" to listOf(item("m1", "i", "Pour checklist", seen = false), item("m2", "s", "Cement order", seen = true)) + if (withSecondMail) listOf(item("m3", "i", "Rebar delivery", seen = true)) else emptyList()), "m"),
            )
            return MailReply.Answer(200, mapOf("methodResponses" to responses, "sessionState" to "s1"))
        }

        override fun mailFile(address: String, bearer: String, part: java.io.File, size: Long): Fetched {
            files += address
            // A PNG's first bytes, then made-up ones (no real picture: the viewer says it cannot show it).
            part.writeBytes(byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A) + ByteArray(size.toInt() - 8) { 1 })
            fileGate?.await(20, java.util.concurrent.TimeUnit.SECONDS)
            return Fetched.Whole
        }
    }

    private fun sessionBody() = mapOf(
        "capabilities" to mapOf(Jmap.CORE to mapOf("maxCallsInRequest" to 16, "maxObjectsInGet" to 500), Jmap.MAIL to emptyMap<String, Any>()),
        "accounts" to mapOf("a" to mapOf("name" to me, "isReadOnly" to false, "accountCapabilities" to mapOf(Jmap.MAIL to emptyMap<String, Any>()))),
        "primaryAccounts" to mapOf(Jmap.MAIL to "a"), "username" to me,
        "apiUrl" to "https://$mailHost/jmap/", "downloadUrl" to "https://$mailHost/jmap/download/{accountId}/{blobId}/{name}?type={type}", "state" to "s1",
    )

    private fun folder(id: String, name: String, role: String, order: Int, unread: Int) = mapOf("id" to id, "name" to name, "role" to role, "sortOrder" to order, "unreadEmails" to unread)

    private fun item(id: String, box: String, subject: String, seen: Boolean) = mapOf(
        "id" to id, "mailboxIds" to mapOf(box to true), "from" to listOf(mapOf("name" to "Site office", "email" to "site@example.com")),
        "subject" to subject, "receivedAt" to "2026-12-08T09:00:00Z", "keywords" to if (seen) mapOf("\$seen" to true) else emptyMap(),
        "preview" to "Please check the pour.", "hasAttachment" to true,
    )

    private val openedMail get() = mapOf(
        "id" to "m1", "from" to listOf(mapOf("name" to "Site office", "email" to "site@example.com")), "to" to listOf(mapOf("name" to "Office", "email" to me)), "cc" to null,
        "subject" to "Pour checklist", "receivedAt" to "2026-12-08T09:00:00Z",
        "textBody" to listOf(mapOf("partId" to "1", "blobId" to "b1", "type" to "text/plain", "name" to null, "size" to 10)),
        "bodyValues" to mapOf("1" to mapOf("value" to "Please check the pour before 10 am.", "isTruncated" to false, "isEncodingProblem" to false)),
        "attachments" to listOf(
            mapOf("partId" to "2", "blobId" to "b2", "type" to "image/png", "name" to "drawing.png", "size" to 2_000),
            mapOf("partId" to "3", "blobId" to "b3", "type" to "application/x-msdownload", "name" to "tool.exe", "size" to 2_000),
        ),
    )

    private val link by lazy { MailLink(app, config, Pretend(), running = { 1_000L }, user = { "pm@example.com" }, wall = { 1_000L }) }
    private var version by mutableIntStateOf(0)
    private val browser = CopyOnWriteArrayList<String>()
    private var left = 0

    @Before
    fun clean() {
        Safe.wipe(app)
        DriveOpen.sweep(app)
        Session.open(ByteArray(32) { 7 })
    }

    @After
    fun lock() {
        fileGate?.countDown()
        Safe.wipe(app)
        DriveOpen.sweep(app)
        Session.lock()
    }

    private fun signedIn() = assertTrue(Safe(app, Safe.MAIL).put(MailLink.TOKENS, Tokens("a1", "r1", 10_000_000).sealed()))

    private fun show(palette: Palette = Palettes.LIGHT, asked: String? = null) = compose.setContent {
        ErpTheme(palette) {
            view = androidx.compose.ui.platform.LocalView.current
            val here = MailHere(
                link, version, gate = { link.gate(listOf("mail"), hasMailbox = true, open = Session.isOpen, offlineDue = offline).also { gateAsks += it } }, mailboxes = listOf(me), open = { browser += it; true },
                hiddenIn = { hiddenIn },
            )
            ServerMailScreen(here, AppSettings.DEFAULTS, asked = asked, onOpened = {}, onLeave = { left++ }, maxSide = 1024)
        }
    }

    private fun texts() = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes()
        .flatMap { it.config[SemanticsProperties.Text].map { t -> t.text } }

    private fun waitFor(text: String) = try {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        throw AssertionError("\"$text\" never shown; on screen: ${texts()}", e)
    }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onAllNodes(hasText(label, substring = true) and hasClickAction())[0]).performClick()
        compose.waitForIdle()
    }

    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the window's side. */
    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val width = roots.maxOf { it.size.width }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= width + 1)
        }
    }

    private fun walk(palette: Palette, wide: Boolean = false) {
        signedIn()
        show(palette)
        // The received mail first, with its new mark in words, the attachment said, and the sender outside the company.
        shown("Pour checklist")
        shown("New")
        shown("Received (1 new)")
        shown("Attachment")
        absent("Cement order")
        if (wide) shown("Choose a mail on the left.")
        checkLayout("${palette.name} / the list")
        tap("Site office")
        shown("Please check the pour before 10 am.")
        shown("This sender is not in the company.")
        shown("To: Office")
        shown("drawing.png")
        shown("Tap to open it in the app.")
        shown("tool.exe")
        shown(MailTrouble.FILE_NOT_SHOWN.sentence)
        checkLayout("${palette.name} / one mail")
        if (!wide) {
            // Back leads to the list, and the mail goes from the screen.
            reach(compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Back"))[0]).performClick()
            compose.waitForIdle()
            shown("Received (1 new)")
            absent("Please check the pour before 10 am.")
        }
        // Sent holds the other mail.
        if (wide) {
            tap("Sent")
            shown("Cement order")
        }
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun atTabletWidth() = walk(Palettes.LIGHT, wide = true)

    @Test
    fun withoutTheMailSignInOnlyTheButtonShowsAndItOpensTheBrowser() {
        show()
        tap(SIGN_IN_TO_MAIL)
        compose.waitUntil(WAIT_MS) { browser.isNotEmpty() }
        assertTrue(browser.single().startsWith("https://$ssoHost/application/o/authorize/?"))
        absent("Pour checklist")
        assertTrue("nothing asked of the mail host", calls.isEmpty())
        checkLayout("sign in")
    }

    @Test
    fun pastTheOfflineHoursNothingKeptIsShown() {
        signedIn()
        val session = (link.session(listOf(me)) as com.example.erp.core.MailResult.Got).value
        link.refresh(session, "a")
        assertTrue(link.kept("a") != null)
        calls.clear()
        offline = true
        show()
        shown(MailGate.OFFLINE_TOO_LONG.sentence!!)
        absent("Pour checklist")
        absent("Site office")
        assertTrue("the gate came first: nothing read", calls.isEmpty())
    }

    @Test
    fun withoutSignalTheKeptListIsShownAndSaysSo() {
        signedIn()
        val session = (link.session(listOf(me)) as com.example.erp.core.MailResult.Got).value
        link.refresh(session, "a")
        noSignal = true
        show()
        // The session too is kept, so the list is read from the phone and the trouble said over it.
        shown(MailTrouble.NO_CONNECTION.sentence)
        shown(KEPT_MAIL)
        shown("Pour checklist")
        tap("Site office")
        shown(MailTrouble.NO_CONNECTION.sentence)
        absent("Please check the pour before 10 am.")
    }

    @Test
    fun anAttachmentOpensInsideTheAppAndGoesOnClose() {
        signedIn()
        show()
        tap("Site office")
        tap("drawing.png")
        // The viewer's own page (Robolectric draws no PDF); the made-up bytes are no real picture, so it says it cannot show them.
        shown("Close")
        assertEquals(1, files.size)
        assertTrue(files.single().startsWith("https://$mailHost/jmap/download/a/b2/drawing.png"))
        val root = DriveOpen.root(app)
        assertEquals(1, root.listFiles().orEmpty().size)
        tap("Close")
        shown("Please check the pour before 10 am.")
        assertTrue("nothing stays after Close", root.listFiles().orEmpty().isEmpty())
        // The other kind is no button and never fetched.
        assertEquals(0, compose.onAllNodes(hasText("tool.exe", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(1, files.size)
    }

    @Test
    fun anAlertReadsAgainAndAnAlertForOneMailOpensIt() {
        signedIn()
        show(asked = "m1")
        shown("Please check the pour before 10 am.")
        compose.waitForIdle()
        val before = calls.count { "Mailbox/get" in it }
        // The alert's bump, as the activity makes it on the main thread.
        compose.runOnIdle { version++ }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        compose.mainClock.advanceTimeBy(1_000)
        compose.waitUntil(WAIT_MS) { calls.count { "Mailbox/get" in it } > before }
        // And by itself every minute while Mail is shown.
        compose.waitForIdle()
        val later = calls.count { "Mailbox/get" in it }
        // The clock moved on in steps: the loop may still be reading on another thread when the first step comes.
        compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(10_000); calls.count { "Mailbox/get" in it } > later }
    }

    /** b80 (cleanup 3.50 b): the repeat every minute is a background read: during the busy hold it is not sent, the list stays. */
    @Test
    fun b80_theMinuteRepeatWaitsDuringTheBusyHold() {
        signedIn()
        show()
        shown("Pour checklist")
        compose.waitForIdle()
        try {
            APP_HOLDS.note("lane.test_only", 429, "600", System.currentTimeMillis())
            val before = calls.count { "Mailbox/get" in it }
            repeat(8) {
                compose.mainClock.advanceTimeBy(10_000)
                compose.waitForIdle()
            }
            assertEquals("not sent during the hold", before, calls.count { "Mailbox/get" in it })
            shown("Pour checklist")
            APP_HOLDS.clearBusy()
            compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(10_000); calls.count { "Mailbox/get" in it } > before }
        } finally {
            APP_HOLDS.clearBusy()
        }
    }

    /**
     * Review of 18a9ea72 (and of d5e58e74): a minute repeat whose gate said RUN, then waited for its place, asks the gate
     * again inside the place: past the offline limit nothing goes out. Without that ask the waiting repeat would send.
     */
    @Test
    fun b80_aRepeatThatWaitedForItsPlaceNeverGoesOutPastTheOfflineLimit() {
        signedIn()
        show()
        shown("Pour checklist")
        compose.waitForIdle()
        // Two other background reads hold both places.
        val release = java.util.concurrent.CountDownLatch(1)
        val onWay = java.util.concurrent.atomic.AtomicInteger()
        val others = List(2) { n -> Thread { APP_LANES.read("other$n", { com.example.erp.core.Lanes.HELD }) { onWay.incrementAndGet(); release.await(20, java.util.concurrent.TimeUnit.SECONDS); com.example.erp.core.Reply.Answer(200) } }.apply { start() } }
        try {
            compose.waitUntil(WAIT_MS) { onWay.get() == 2 }
            val before = calls.size
            val asked = gateAsks.size
            // The minute passes: the repeat's gate says RUN, then the repeat waits for a place.
            compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(10_000); gateAsks.size > asked }
            assertEquals(MailGate.RUN, gateAsks.last())
            Thread.sleep(500)
            assertEquals("waiting for its place: nothing sent and the gate not asked again yet", before to asked + 1, calls.size to gateAsks.size)
            offline = true
            release.countDown()
            others.forEach { it.join(10_000) }
            compose.waitUntil(WAIT_MS) { gateAsks.size > asked + 1 }
            assertTrue("asked inside the place, after the limit", gateAsks.drop(asked + 1).first() != MailGate.RUN)
            compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(1_000); compose.onAllNodesWithText("Pour checklist", substring = true).fetchSemanticsNodes().isEmpty() }
            assertEquals("never sent past the offline limit", before, calls.size)
        } finally {
            release.countDown()
        }
    }

    private fun secure(): Boolean = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    /** Review 1: Mail's words, addresses and files are kept off screenshots and the recent apps, the viewer too. */
    @Test
    fun mailKeepsTheScreenOffScreenshotsAndRecents() {
        signedIn()
        show()
        shown("Pour checklist")
        assertTrue(secure())
        tap("Site office")
        tap("drawing.png")
        shown("Close")
        assertTrue("the attachment's viewer too", secure())
    }

    /** Review 3: an attachment that comes after another mail was chosen never stays on the phone. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun anAttachmentThatComesAfterAnotherMailWasChosenLeavesNothing() {
        signedIn()
        withSecondMail = true
        fileGate = java.util.concurrent.CountDownLatch(1)
        show()
        tap("Pour checklist")
        tap("drawing.png")
        compose.waitUntil(WAIT_MS) { files.isNotEmpty() }
        tap("Rebar delivery")
        fileGate!!.countDown()
        val root = DriveOpen.root(app)
        try {
            compose.waitUntil(WAIT_MS) { root.listFiles().orEmpty().isEmpty() }
        } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
            throw AssertionError("left: ${root.walk().toList()}, on screen: ${texts()}", e)
        }
        compose.waitForIdle()
        assertTrue("nothing stays", root.listFiles().orEmpty().isEmpty())
        absent("Close")
    }

    /** Review 3: an attachment that comes after Back never stays on the phone. */
    @Test
    fun anAttachmentThatComesAfterBackLeavesNothing() {
        signedIn()
        fileGate = java.util.concurrent.CountDownLatch(1)
        show()
        tap("Site office")
        tap("drawing.png")
        compose.waitUntil(WAIT_MS) { files.isNotEmpty() }
        reach(compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Back"))[0]).performClick()
        compose.waitForIdle()
        shown("Received (1 new)")
        fileGate!!.countDown()
        val root = DriveOpen.root(app)
        compose.waitUntil(WAIT_MS) { root.listFiles().orEmpty().isEmpty() }
        compose.waitForIdle()
        assertTrue("nothing stays", root.listFiles().orEmpty().isEmpty())
        absent("Close")
    }

    /** Review 6 (rule 7): when the offline hours end while Mail is shown, the kept list goes then, not a minute later. */
    @Test
    fun theOfflineLimitHidesTheListAtItsMoment() {
        signedIn()
        show()
        shown("Pour checklist")
        compose.waitForIdle()
        // The account says the limit ends in 5 seconds; then it has.
        hiddenIn = 5_000
        compose.runOnIdle { version++ }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        compose.waitUntil(WAIT_MS) { calls.size >= 2 }
        offline = true
        var moved = 0L
        compose.waitUntil(WAIT_MS) {
            compose.mainClock.advanceTimeBy(1_000)
            moved += 1_000
            compose.onAllNodesWithText(MailGate.OFFLINE_TOO_LONG.sentence!!, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        assertTrue("hidden after $moved ms", moved <= 10_000)
        absent("Pour checklist")
    }

    @Test
    fun lockedOrSignedOutTheMailGoesFromTheScreen() {
        signedIn()
        show()
        shown("Pour checklist")
        Safe.wipe(app) // sign-out, another person
        compose.runOnIdle { version++ }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        shown(SIGN_IN_TO_MAIL)
        absent("Pour checklist")
        assertFalse(link.signedIn)
    }
}
