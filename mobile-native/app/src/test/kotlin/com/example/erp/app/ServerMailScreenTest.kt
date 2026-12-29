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

    /** P392: the admin took the mailbox away: the account refuses, and the session lists none any more. */
    @Volatile
    private var boxGone = false

    @Volatile
    private var withSecondMail = false

    /** This many mails more in the received mail. */
    @Volatile
    private var moreMails = 0

    /** The host can say what changed since a kept list: "Rebar delivery" came. Else it knows no repeat's question. */
    @Volatile
    private var knowsChanges = false

    /** Set: the next readings wait until the test lets them go. */
    @Volatile
    private var readGate: java.util.concurrent.CountDownLatch? = null

    /** R24: the mail's text is longer than the first answer carries; its whole text is the text part's own file. */
    @Volatile
    private var longMail = false
    private val wholeText = "Please check the pour before 10 am.\n" + "More detail. ".repeat(6_000) + "\nThe last line of the long mail."

    /** J36: the mail's only text is HTML, longer than the phone makes plain text (mostly empty tags, a short text). */
    @Volatile
    private var htmlMail = false
    private val wholeHtml = "<p>Please check the pour before 10 am.</p>" + "<i></i>".repeat(Jmap.HTML_CAP / 7 + 10) + "<p>Never reached.</p>"
    private fun textBytes() = if (htmlMail) wholeHtml.toByteArray() else wholeText.toByteArray()

    /** The text part's size as the mail says it; null: its real size. */
    @Volatile
    private var declared: Int? = null

    /** The pretend phone's free room for files. */
    @Volatile
    private var roomLeft = Long.MAX_VALUE

    /** R24: the mail's text in two parts (two files); the first one waits for [partGate] once [inPart] is counted down. */
    @Volatile
    private var twoParts = false
    private val inPart = java.util.concurrent.CountDownLatch(1)

    /** b120: the first part's file is written and its fetch answered (a condition to wait on, never a fixed sleep). */
    private val partDone = java.util.concurrent.CountDownLatch(1)

    @Volatile
    private var partGate: java.util.concurrent.CountDownLatch? = null

    /** Whether the pretend phone is on mobile data. */
    @Volatile
    private var onData = false

    /** Set: an attachment waits until the test lets it go. */
    @Volatile
    private var fileGate: java.util.concurrent.CountDownLatch? = null

    /** The time until the offline limit, as the account would say it. */
    @Volatile
    private var hiddenIn: () -> Long = { Long.MAX_VALUE }

    /** The clock the page waits on, at the moment the offline hours end; a test sets it. */
    private val ends = java.util.concurrent.atomic.AtomicLong(Long.MAX_VALUE)
    private var view: android.view.View? = null
    private val calls = CopyOnWriteArrayList<String>()
    private val files = CopyOnWriteArrayList<String>()

    private inner class Pretend : HttpTransport("https://$mailHost", signIn = "https://$ssoHost") {
        override fun signInForm(path: String, fields: String) =
            com.example.erp.core.Reply.Answer(200, fields = mapOf("access_token" to "a1", "refresh_token" to "r1", "token_type" to "Bearer", "expires_in" to "9000"))

        override fun mail(address: String, json: Map<String, Any?>?, bearer: String): MailReply {
            if (noSignal) return MailReply.NoConnection
            if (boxGone) return if (json == null) MailReply.Answer(200, sessionBody() + ("accounts" to emptyMap<String, Any>())) else MailReply.Answer(403, null)
            if (json == null) return MailReply.Answer(200, sessionBody())
            @Suppress("UNCHECKED_CAST")
            val asked = (json["methodCalls"] as List<List<Any?>>).map { it[0] as String to it[2] as String }
            calls += asked.joinToString(",") { it.first }
            readGate?.await(20, java.util.concurrent.TimeUnit.SECONDS)
            val responses = if (asked.any { it.second == "o" }) listOf(listOf("Email/get", mapOf("state" to "e1", "list" to listOf(openedMail)), "o"))
            else if (knowsChanges && asked.any { it.second == "c" }) listOf(
                listOf("Mailbox/get", mapOf("list" to listOf(folder("i", "Inbox", "inbox", 1, 1), folder("s", "Sent", "sent", 2, 0))), "f"),
                listOf("Email/changes", mapOf("newState" to "e2", "hasMoreChanges" to false, "destroyed" to emptyList<String>()), "c"),
                listOf("Email/get", mapOf("list" to listOf(item("m3", "i", "Rebar delivery", seen = true))), "n"),
                listOf("Email/get", mapOf("list" to emptyList<Any>()), "u"),
            )
            else listOf(
                listOf("Mailbox/get", mapOf("list" to listOf(folder("i", "Inbox", "inbox", 1, 1), folder("s", "Sent", "sent", 2, 0))), "f"),
                listOf("Email/query", mapOf("ids" to listOf("m1", "m2")), "q"),
                listOf("Email/get", mapOf("state" to "e1", "list" to listOf(item("m1", "i", "Pour checklist", seen = false), item("m2", "s", "Cement order", seen = true)) + (if (withSecondMail) listOf(item("m3", "i", "Rebar delivery", seen = true)) else emptyList()) + List(moreMails) { item("n${it + 1}", "i", "Delivery ${it + 1}", seen = true) }), "m"),
            )
            return MailReply.Answer(200, mapOf("methodResponses" to responses, "sessionState" to "s1"))
        }

        override fun mailFile(address: String, bearer: String, part: java.io.File, size: Long): Fetched {
            files += address
            if ("/b5/" in address) {
                part.writeBytes("The second part.".toByteArray())
                return Fetched.Whole
            }
            if ("/b1/" in address) {
                partGate?.let { inPart.countDown(); it.await(20, java.util.concurrent.TimeUnit.SECONDS) }
                try {
                    part.writeBytes(textBytes())
                    return if (part.length() == size) Fetched.Whole else Fetched.Damaged
                } finally {
                    partDone.countDown()
                }
            }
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
        "textBody" to listOf(mapOf("partId" to "1", "blobId" to "b1", "type" to if (htmlMail) "text/html" else "text/plain", "name" to null, "size" to (declared ?: textBytes().size), "charset" to "utf-8")) +
            if (twoParts) listOf(mapOf("partId" to "5", "blobId" to "b5", "type" to "text/plain", "name" to null, "size" to 16, "charset" to "utf-8")) else emptyList(),
        "bodyValues" to mapOf("1" to mapOf("value" to "Please check the pour before 10 am.", "isTruncated" to longMail, "isEncodingProblem" to false)) +
            if (twoParts) mapOf("5" to mapOf("value" to "The second", "isTruncated" to true, "isEncodingProblem" to false)) else emptyMap(),
        "attachments" to listOf(
            mapOf("partId" to "2", "blobId" to "b2", "type" to "image/png", "name" to "drawing.png", "size" to 2_000),
            mapOf("partId" to "3", "blobId" to "b3", "type" to "application/x-msdownload", "name" to "tool.exe", "size" to 2_000),
        ),
    )

    /** The app's window as the page sees it: a test sends it behind another app and back ([backInFront]). */
    private val window = object : androidx.lifecycle.LifecycleOwner {
        override val lifecycle = androidx.lifecycle.LifecycleRegistry.createUnsafe(this).apply { currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
    }

    private val link by lazy { MailLink(app, config, Pretend(), running = { 1_000L }, user = { "pm@example.com" }, wall = { 1_000L }) }
    private var version by mutableIntStateOf(0)
    private val browser = CopyOnWriteArrayList<String>()

    /** The addresses walked to, and whether the walk comes back. */
    private val walked = CopyOnWriteArrayList<String>()
    private var walkFails = false
    private val walk: Walk = { address, back ->
        walked += address
        back(if (walkFails) null else "https://" + "app.example.com/mail-signed-in?code=code-1&state=" + address.substringAfter("&state=").substringBefore("&"))
    }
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
        readGate?.countDown()
        Safe.wipe(app)
        DriveOpen.sweep(app)
        Session.lock()
    }

    private fun signedIn() = assertTrue(Safe(app, Safe.MAIL).put(MailLink.TOKENS, Tokens("a1", "r1", 10_000_000).sealed()))

    private fun show(palette: Palette = Palettes.LIGHT, asked: String? = null) = compose.setContent {
        androidx.compose.runtime.CompositionLocalProvider(androidx.lifecycle.compose.LocalLifecycleOwner provides window) { ErpTheme(palette) {
            view = androidx.compose.ui.platform.LocalView.current
            val here = MailHere(
                link, version, gate = { link.gate(listOf("mail"), hasMailbox = true, open = Session.isOpen, offlineDue = offline || compose.mainClock.currentTime >= ends.get()).also { gateAsks += it } }, mailboxes = listOf(me), open = { browser += it; true }, walk = walk,
                hiddenIn = { hiddenIn() },
            )
            ServerMailScreen(here, AppSettings.DEFAULTS, asked = asked, onOpened = {}, onLeave = { left++ }, maxSide = 1024, metered = { onData }, room = { roomLeft })
        } }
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

    @Test
    fun aLongMailIsShownInFullInTheAppAPageAtATime() {
        longMail = true
        signedIn()
        show()
        tap("Site office")
        shown("Please check the pour before 10 am.")
        absent("on the web")
        tap("Show the rest")
        // The first page of the whole text, then the rest on "Show the rest" until the end; never kept on the phone.
        waitFor("More detail.")
        absent("The last line of the long mail.")
        tap("Show the rest")
        shown("The last line of the long mail.")
        absent("Show the rest")
        assertEquals(1, files.count { "/b1/" in it })
        checkLayout("a long mail")
        // Its file stays in the private folder only while the mail is shown; closing the mail deletes it.
        assertTrue(DriveOpen.root(app).walkTopDown().any { it.isFile })
        reach(compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Back"))[0]).performClick()
        compose.waitForIdle()
        shown("Received (1 new)")
        compose.waitUntil(WAIT_MS) { DriveOpen.root(app).walkTopDown().none { it.isFile } }
    }

    @Test
    fun theRestOfALongMailIsAskedAboutFirstOnMobileData() {
        longMail = true
        onData = true
        declared = 25_000_000 // the part says 25 MB: over the 20 MB of the question
        signedIn()
        show()
        tap("Site office")
        tap("Show the rest")
        shown(com.example.erp.core.DriveFiles.dataQuestion(25_000_000))
        tap("Cancel")
        assertEquals("nothing fetched after Cancel", 0, files.count { "/b1/" in it })
        tap("Show the rest")
        tap("Open now")
        compose.waitUntil(WAIT_MS) { files.count { "/b1/" in it } == 1 }
    }

    @Test
    fun aFullPhoneIsSaidAsSuchAndNothingIsFetched() {
        longMail = true
        roomLeft = 0
        signedIn()
        show()
        tap("Site office")
        tap("Show the rest")
        shown(MailTrouble.NO_ROOM.sentence)
        absent(MailTrouble.NO_CONNECTION.sentence)
        assertEquals(0, files.count { "/b1/" in it })
        // Room made, Try again fetches it.
        roomLeft = Long.MAX_VALUE
        tap("Try again")
        shown("More detail.")
    }

    @Test
    fun backWhileTheFirstPartComesFetchesNoFurtherPartAndKeepsNothing() {
        longMail = true
        twoParts = true
        partGate = java.util.concurrent.CountDownLatch(1)
        signedIn()
        show()
        tap("Site office")
        tap("Show the rest")
        assertTrue("the first part is on its way", inPart.await(20, java.util.concurrent.TimeUnit.SECONDS))
        reach(compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("Back"))[0]).performClick()
        compose.waitForIdle()
        partGate!!.countDown()
        // b120 (slower build machine): waited on the first part's answer, then on its removal; before, the folder was
        // still empty when the wait began, and a fixed 500 ms did not cover a slow machine's write. The parts are fetched
        // one after the other and the files go only once the fetching ended, so a second part would be asked by now.
        assertTrue("the first part answered", partDone.await(20, java.util.concurrent.TimeUnit.SECONDS))
        compose.waitUntil(WAIT_MS) { DriveOpen.root(app).walkTopDown().none { it.isFile } }
        assertEquals("the second part is never asked for", 0, files.count { "/b5/" in it })
        assertTrue(DriveOpen.root(app).walkTopDown().none { it.isFile })
    }

    @Test
    fun aLongHtmlMailShowsItsFirstPartAsTextAndSaysTheRestPlainly() {
        longMail = true
        htmlMail = true
        signedIn()
        show()
        tap("Site office")
        tap("Show the rest")
        shown(Jmap.HTML_CUT)
        absent("Never reached.")
        absent("Show the rest")
        assertTrue(DriveOpen.root(app).walkTopDown().any { it.isFile }) // kept while the mail is shown
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun atTabletWidth() = walk(Palettes.LIGHT, wide = true)

    /** P392: without a mail sign-in only the button shows; it signs in inside the app and the list opens by itself. */
    @Test
    fun theButtonSignsInInsideTheAppWithOneFingerprint() {
        walkFails = true
        show()
        shown(SIGN_IN_TO_MAIL)
        absent("Pour checklist")
        absent("browser")
        assertTrue("nothing by itself", walked.isEmpty() && calls.isEmpty())
        checkLayout("sign in")
        tap(SIGN_IN_TO_MAIL)
        shown("Mail could not be opened. Tap Sign in to mail to try again.")
        checkLayout("sign in, failed")
        compose.waitUntil(WAIT_MS) { !link.signingIn }
        walkFails = false
        reach(compose.onAllNodes(hasText(SIGN_IN_TO_MAIL) and hasClickAction())[0]).performClick()
        shown("Pour checklist")
        assertEquals("one walk a tap", 2, walked.size)
        assertTrue(walked.all { it.startsWith("https://$ssoHost/application/o/authorize/?") })
        assertTrue("no browser", browser.isEmpty())
    }

    /** P392: the mailbox goes away while Mail is open: the mail goes, one sentence says why, and no button that could not help. */
    @Test
    fun aMailboxTakenAwayWhileMailIsOpenIsSaidAndTheMailGoes() {
        signedIn()
        show()
        shown("Pour checklist")
        boxGone = true
        // The account's refusal first; the next look asks the mail server what is open now.
        compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(10_000); compose.onAllNodesWithText(MailTrouble.NO_MAILBOX.sentence).fetchSemanticsNodes().isNotEmpty() }
        compose.waitUntil(WAIT_MS) { !link.signedIn }
        compose.mainClock.advanceTimeBy(130_000)
        shown(MailTrouble.NO_MAILBOX.sentence)
        absent("Pour checklist")
        assertEquals(0, compose.onAllNodes(hasText(SIGN_IN_TO_MAIL) and hasClickAction()).fetchSemanticsNodes().size)
        assertTrue(Safe(app, Safe.MAIL).names().isEmpty())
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
        // As the account: the limit ends 5 seconds after it is next asked for; once it has, there is nothing more to wait
        // for. That question comes back from an IO thread, so it counts from its own moment.
        hiddenIn = {
            val now = compose.mainClock.currentTime
            ends.compareAndSet(Long.MAX_VALUE, now + 5_000)
            if (now >= ends.get()) Long.MAX_VALUE else ends.get() - now
        }
        mailHiddenSoonAfterTheLimit()
    }

    /** Mail asks again; it goes soon after [ends] on the page's clock, not at its next look a minute later, and never before. The 30 seconds are room for a slow computer. */
    private fun mailHiddenSoonAfterTheLimit(ask: Boolean = true) {
        if (ask) compose.runOnIdle { version++ }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        compose.waitUntil(WAIT_MS) {
            compose.mainClock.advanceTimeBy(50)
            compose.onAllNodesWithText(MailGate.OFFLINE_TOO_LONG.sentence!!, substring = true).fetchSemanticsNodes().isNotEmpty()
        }
        val late = compose.mainClock.currentTime - ends.get()
        assertTrue("hidden $late ms after the limit", late in 0..30_000)
        absent("Pour checklist")
    }

    /**
     * The limit ends just while the page asks how long until then, so the answer is already "nothing to wait for" (the
     * owner, 23 Dec 2026): before the gate's look after the reading, which then says so, or right after it ([afterTheGate]).
     */
    private fun theLimitEndsWhileItIsAskedFor(afterTheGate: Boolean) {
        signedIn()
        show()
        shown("Pour checklist")
        compose.waitForIdle()
        val asked = gateAsks.size
        hiddenIn = {
            val now = compose.mainClock.currentTime
            when {
                now >= ends.get() -> Long.MAX_VALUE
                afterTheGate && gateAsks.size < asked + 2 -> 200 // nearly there; the gate is asked before and after the reading
                else -> { ends.set(now); Long.MAX_VALUE }
            }
        }
        mailHiddenSoonAfterTheLimit()
    }

    @Test
    fun mailIsHiddenAtOnceWhenTheLimitEndsWhileItIsAskedFor() = theLimitEndsWhileItIsAskedFor(afterTheGate = false)

    @Test
    fun mailIsHiddenAtOnceWhenTheLimitEndsRightAfterTheGate() = theLimitEndsWhileItIsAskedFor(afterTheGate = true)

    /** Mail read and shown, and waiting its minute; the limit is far away. */
    private fun waitingItsMinute() {
        val asks = java.util.concurrent.atomic.AtomicInteger()
        hiddenIn = { asks.incrementAndGet(); if (offline) Long.MAX_VALUE else 600_000 }
        signedIn()
        show()
        shown("Pour checklist")
        compose.waitUntil(WAIT_MS) { asks.get() >= 2 } // before the gate that follows the reading, and after it
        compose.waitForIdle()
    }

    /**
     * Another app in front and back again, with the page's clock standing still (as while the phone sleeps); [away] is what
     * happened meanwhile. One frame after the return the result can be read.
     */
    private fun backInFront(away: () -> Unit) {
        compose.mainClock.autoAdvance = false
        val before = compose.mainClock.currentTime
        compose.runOnUiThread { window.lifecycle.currentState = androidx.lifecycle.Lifecycle.State.CREATED }
        away()
        compose.runOnUiThread { window.lifecycle.currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications() // the phone does this before the next frame
        compose.mainClock.advanceTimeByFrame()
        assertTrue("the page's clock stood still", compose.mainClock.currentTime - before < 100)
    }

    private fun hiddenByTheLimit() {
        assertEquals(1, compose.onAllNodesWithText(MailGate.OFFLINE_TOO_LONG.sentence!!, substring = true).fetchSemanticsNodes().size)
        absent("Pour checklist")
        absent("Please check the pour")
    }

    /** The owner, 24 Dec 2026: the limit ended while the phone slept with a mail open: hidden at the return, before the page's own wait is over. */
    @Test
    fun mailIsHiddenAtTheReturnWhenTheLimitEndedMeanwhile() {
        waitingItsMinute()
        tap("Pour checklist")
        shown("Please check the pour before 10 am.")
        val read = calls.size
        backInFront { offline = true }
        hiddenByTheLimit()
        assertEquals("nothing read for it", read, calls.size)
    }

    @Test
    fun aReturnBeforeTheLimitLeavesTheOpenMailAndReadsNothing() {
        longMail = true
        waitingItsMinute()
        tap("Pour checklist")
        tap("Show the rest")
        waitFor("More detail.")
        reach(compose.onAllNodesWithText("Show the rest", substring = true)[0]) // under the first page of the text
        compose.waitForIdle()
        fun scrolled() = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.VerticalScrollAxisRange)).fetchSemanticsNodes()
            .map { it.config[SemanticsProperties.VerticalScrollAxisRange].value() }
        val place = scrolled()
        assertTrue("the test needs a scrolled page: $place", place.any { it > 0f })
        val read = calls.size
        val asked = gateAsks.size
        backInFront {}
        assertTrue("the gate was asked", gateAsks.size > asked)
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        assertTrue(compose.onAllNodesWithText("More detail.", substring = true).fetchSemanticsNodes().isNotEmpty())
        assertEquals(place, scrolled())
        assertEquals("nothing read again", read, calls.size)
    }

    /** The wait goes on where it stood when the phone fell asleep, so the time left is asked again at the return. */
    @Test
    fun mailIsHiddenAtTheLimitThatEndsSoonAfterTheReturn() {
        waitingItsMinute()
        backInFront {
            ends.set(compose.mainClock.currentTime + 5_000)
            hiddenIn = { compose.mainClock.currentTime.let { if (it >= ends.get()) Long.MAX_VALUE else ends.get() - it } }
        }
        assertTrue("not yet", compose.onAllNodesWithText("Pour checklist", substring = true).fetchSemanticsNodes().isNotEmpty())
        val read = calls.size
        mailHiddenSoonAfterTheLimit(ask = false)
        assertEquals("nothing read for it", read, calls.size)
    }

    /** A reading under way goes on over the return: neither stopped nor sent a second time. */
    @Test
    fun aReturnLeavesAReadingUnderWayAlone() {
        waitingItsMinute()
        readHeld()
        val read = calls.size
        backInFront {}
        compose.mainClock.autoAdvance = true
        compose.waitForIdle()
        absent(MailTrouble.UNREADABLE.sentence)
        readGate!!.countDown()
        shown(MailTrouble.UNREADABLE.sentence) // the pretend host knows no repeat's question: this reading's own answer
        assertEquals("the same reading", read, calls.size)
    }

    @Test
    fun theLimitHidesMailAtTheReturnAlsoDuringAReading() {
        waitingItsMinute()
        readHeld()
        backInFront { offline = true }
        hiddenByTheLimit()
        compose.mainClock.autoAdvance = true
        val asked = gateAsks.size
        readGate!!.countDown()
        compose.waitUntil(WAIT_MS) { gateAsks.size > asked } // the gate that follows the reading
        compose.waitForIdle()
        hiddenByTheLimit()
    }

    /** The list is read again, and that reading waits at the host. */
    private fun readHeld() {
        val read = calls.size
        readGate = java.util.concurrent.CountDownLatch(1)
        compose.runOnIdle { version++ }
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        compose.waitUntil(WAIT_MS) { calls.size > read }
    }

    /** The owner and the MD, 24 Dec 2026: with the offline sentence shown, Mail looks again after each recovery pass, long before its own minute. */
    @Test
    fun mailHiddenByTheLimitLooksAgainAtAPass() {
        offline = true
        signedIn()
        Recover.reset()
        try {
            show()
            shown(MailGate.OFFLINE_TOO_LONG.sentence!!)
            passNow()
            compose.waitForIdle()
            shown(MailGate.OFFLINE_TOO_LONG.sentence!!)
            assertEquals("nothing read while it is hidden", 0, calls.size)
            offline = false
            val before = compose.mainClock.currentTime
            passNow()
            shown("Pour checklist")
            assertTrue("not its own minute", compose.mainClock.currentTime - before < 30_000)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** Audit fault 24: "Read it again" stands on top, seen without scrolling however long the list is, and only once. */
    private fun readAgainOnTop(palette: Palette) {
        moreMails = 98 // with the two others the 100 the phone holds
        signedIn()
        show(palette)
        waitFor("Pour checklist")
        compose.waitForIdle()
        val height = compose.onAllNodes(isRoot()).fetchSemanticsNodes().first().size.height
        val last = compose.onAllNodesWithText("Delivery 98", substring = true).fetchSemanticsNodes().first()
        assertTrue("the test needs a list longer than the window", last.positionInRoot.y > height)
        val again = compose.onAllNodes(hasText("Read it again") and hasClickAction())
        val button = again.fetchSemanticsNodes().single()
        assertTrue("whole in the window: ${button.positionInRoot.y} + ${button.size.height} of $height", button.positionInRoot.y >= 0 && button.positionInRoot.y + button.size.height <= height)
        checkLayout("${palette.name} / a hundred mails")
        val read = calls.size
        again[0].performClick()
        compose.waitUntil(WAIT_MS) { calls.size > read }
    }

    @Test fun readItAgainIsSeenWithoutScrollingWithAHundredMails() = readAgainOnTop(Palettes.LIGHT)

    @Test fun readItAgainIsSeenWithoutScrollingDark() = readAgainOnTop(Palettes.DARK)

    @Test fun readItAgainIsSeenWithoutScrollingOutdoor() = readAgainOnTop(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun readItAgainIsSeenWithoutScrollingAtDoubleFontSize() = readAgainOnTop(Palettes.LIGHT)

    /** Mail read earlier is shown from the phone, its reading has ended with a trouble ([signal]: the host's, else no connection), then [test] at the recovery's passes. */
    private fun keptListInTrouble(signal: Boolean = false, test: () -> Unit) {
        signedIn()
        val session = (link.session(listOf(me)) as com.example.erp.core.MailResult.Got).value
        link.refresh(session, "a")
        noSignal = !signal
        val asks = java.util.concurrent.atomic.AtomicInteger()
        hiddenIn = { asks.incrementAndGet(); 600_000L }
        Recover.reset()
        try {
            show()
            shown((if (signal) MailTrouble.UNREADABLE else MailTrouble.NO_CONNECTION).sentence)
            shown("Pour checklist")
            compose.waitUntil(WAIT_MS) { asks.get() >= 2 } // the second ask comes after the reading and its gate
            compose.waitForIdle()
            calls.clear()
            test()
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** Audit fault 24: the connection is back: the kept list is read again at the recovery's pass, long before its own minute. */
    @Test
    fun theConnectionReturnsAndMailReadsAgainWithoutATap() {
        knowsChanges = true
        keptListInTrouble {
            shown(KEPT_MAIL)
            noSignal = false
            val before = compose.mainClock.currentTime
            passNow()
            shown("Rebar delivery")
            assertTrue("not its own minute", compose.mainClock.currentTime - before < 30_000)
            absent(MailTrouble.NO_CONNECTION.sentence)
            absent(KEPT_MAIL)
        }
    }

    /** The trouble is still said while the new reading is on its way: further passes start nothing. */
    @Test
    fun aRunningMailReadingIsNotStartedAgain() {
        knowsChanges = true
        keptListInTrouble {
            noSignal = false
            readGate = java.util.concurrent.CountDownLatch(1)
            passNow()
            compose.waitUntil(WAIT_MS) { calls.size == 1 }
            shown(MailTrouble.NO_CONNECTION.sentence)
            val asked = gateAsks.size
            repeat(3) {
                passNow()
                compose.mainClock.advanceTimeBy(5_000)
                compose.waitForIdle()
            }
            Thread.sleep(500) // a second reading would ask the gate on another thread
            assertEquals("the same reading", 1 to asked, calls.size to gateAsks.size)
            readGate!!.countDown()
            shown("Rebar delivery")
            assertEquals(1, calls.size)
        }
    }

    /** The reading after a return is a background read: it waits for its place, and never pushes in front. */
    @Test
    fun theReadingAfterAReturnWaitsWhileThePhoneIsBusy() {
        knowsChanges = true
        keptListInTrouble {
            // Two other background reads hold both places.
            val release = java.util.concurrent.CountDownLatch(1)
            val onWay = java.util.concurrent.atomic.AtomicInteger()
            repeat(2) { Thread { APP_LANES.slot({ }) { onWay.incrementAndGet(); release.await(20, java.util.concurrent.TimeUnit.SECONDS); Unit } }.start() }
            try {
                compose.waitUntil(WAIT_MS) { onWay.get() == 2 }
                noSignal = false
                val asked = gateAsks.size
                passNow()
                compose.waitUntil(WAIT_MS) { gateAsks.size > asked }
                Thread.sleep(500)
                compose.waitForIdle()
                assertEquals("waits for its place", 0, calls.size)
                shown("Pour checklist")
                release.countDown()
                shown("Rebar delivery")
            } finally {
                release.countDown()
            }
        }
    }

    /** A trouble that does not pass by itself keeps its button: no pass reads for it. */
    @Test
    fun aMailAnswerThatCannotBeReadIsNotReadAgainAtAPass() = keptListInTrouble(signal = true) {
        val asked = gateAsks.size
        repeat(3) {
            passNow()
            compose.waitForIdle()
        }
        Thread.sleep(500)
        assertEquals("nothing started", 0 to asked, calls.size to gateAsks.size)
    }

    /** The recovery asks the gate first: past the offline limit it hides the kept list, reads nothing and never brings it back. */
    @Test
    fun pastTheOfflineLimitTheRecoveryShowsNothingKept() {
        knowsChanges = true
        keptListInTrouble {
            noSignal = false
            offline = true
            passNow()
            shown(MailGate.OFFLINE_TOO_LONG.sentence!!)
            repeat(3) {
                passNow()
                compose.waitForIdle()
                hiddenByTheLimit()
            }
            assertEquals("nothing read", 0, calls.size)
        }
    }

    /** The offline limit ends while the recovery's own reading is on its way: its answer shows nothing. */
    @Test
    fun theLimitThatEndsDuringTheRecoverysReadingHidesMail() {
        knowsChanges = true
        keptListInTrouble {
            noSignal = false
            readGate = java.util.concurrent.CountDownLatch(1)
            passNow()
            compose.waitUntil(WAIT_MS) { calls.size == 1 }
            offline = true
            readGate!!.countDown()
            shown(MailGate.OFFLINE_TOO_LONG.sentence!!)
            hiddenByTheLimit()
            absent("Rebar delivery")
        }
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
