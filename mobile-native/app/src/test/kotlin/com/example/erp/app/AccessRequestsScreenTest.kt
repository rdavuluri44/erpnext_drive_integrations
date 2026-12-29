package com.example.erp.app

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.WindowInfo
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.example.erp.core.Access
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.SignupChecks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import com.example.erp.core.Why
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowDialog

/**
 * Access requests (AD0 to AD3) against a pretend server: who sees the Admin group (the admin, a project manager,
 * HR (b104), a line manager while `pending` lists one, nobody else), the list's sections in the design's order with kind, state and time left, one
 * request with its checks (`number_verified` yes and no), the reader's own check warned, never a photo for the admin,
 * the refusal sheet's counter and sentences, a decision signed and sent once, in every look, double font, tablet width;
 * 48 dp targets and no clipped text on the list, the page and the sheet; the project manager's identity check; on a
 * tablet, no other request opens while a decision is on its way.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AccessRequestsScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val PHOTO = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AVN//2Q=="
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val pendingReads = AtomicInteger()
    private val detailReads = AtomicInteger()
    private val pendingAnswers = AtomicInteger()

    @Volatile
    private var me = "admin@example.com"

    private val workerA = mapOf(
        "name" to "PSR-A", "state" to "Identity confirmed", "kind" to "First phone", "employee" to "EMP-1", "employee_name" to "Worker A", "person_name" to "Worker A",
        "email" to "worker.a@example.com", "mobile" to "+91 90000 00001", "requested_at" to "2026-12-06 10:00:00", "expires_at" to "2030-01-01 18:00:00",
        "checker_role" to "project_manager", "identity_by" to "pm@example.com", "identity_at" to "2026-12-06 11:20:00", "id_document" to "Driving licence",
        "approved_by" to null, "approved_at" to null, "link_handed" to false, "number_verified" to true, "version" to "v1", "actions" to listOf("approve", "refuse"),
    )
    private val workerB = workerA + mapOf(
        "name" to "PSR-B", "state" to "Pending identity", "kind" to null, "person_name" to "Worker B", "employee_name" to "Worker B", "identity_by" to null, "identity_at" to null,
        "id_document" to null, "expires_at" to "2026-01-01 10:00:00", "number_verified" to false, "actions" to listOf("refuse"),
    )
    private val workerC = workerA + mapOf(
        "name" to "PSR-C", "state" to "Face matched", "kind" to "Re-key", "person_name" to "Worker C", "employee_name" to "Worker C", "rekey_reason" to "new_phone",
        "face_passed_at" to "2026-12-06 09:00:00", "actions" to listOf("refuse"),
    )

    @Volatile
    private var items = listOf(workerC, workerB, workerA)

    /** Set: the admin's `detail` answer carries a photo anyway (it never should). */
    @Volatile
    private var photoInDetail = false

    /** Set: `detail` sends no `number_verified` (round 8 documents it on `pending` only). */
    @Volatile
    private var detailWithoutNumber = false

    /** Set: `pending` answers something that is not a list. */
    @Volatile
    private var listDamaged = false

    /** Set: `pending` answers this instead of the list (no connection, refused). */
    @Volatile
    private var pendingFails: Reply? = null

    /** Set: a decision waits at the server until it is counted down. */
    @Volatile
    private var hold: CountDownLatch? = null

    private fun json(row: Map<String, Any?>) = JSONObject().also { o -> row.forEach { (k, v) -> o.put(k, if (v is List<*>) JSONArray(v) else v ?: JSONObject.NULL) } }

    /** b80: set, the list's read waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null
    private val reader = Transport { method, args, _ ->
        when (method) {
            SignupChecks.PENDING -> {
                pendingReads.incrementAndGet()
                hang?.await(20, java.util.concurrent.TimeUnit.SECONDS)
                pendingFails?.let { return@Transport it.also { pendingAnswers.incrementAndGet() } }
                Reply.Answer(200, fields = mapOf("items" to if (listDamaged) "not a list" else JSONArray(items.map(::json)).toString())).also { pendingAnswers.incrementAndGet() }
            }
            SignupChecks.DETAIL -> {
                detailReads.incrementAndGet()
                val row = items.first { it["name"] == args["name"] }.let { if (detailWithoutNumber) it - "number_verified" else it } + if (photoInDetail) mapOf("photo" to PHOTO) else emptyMap()
                // A top-level answer, as the connection gives it: a list as JSON text, a yes/no as its word.
                Reply.Answer(200, fields = row.mapValues { (_, v) -> if (v is List<*>) JSONArray(v).toString() else v?.toString() })
            }
            else -> Reply.Answer(404, fields = emptyMap())
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        hold?.await(WAIT_MS, TimeUnit.MILLISECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "name" to args["name"], "state" to "Approved", "version" to "v2"))
    }
    private val server = ServerSignups(reader, writer, Tracer()) { me }

    @Before
    fun forget() = InboxIds.clear()

    /** Set: the fingerprint is not recognised. */
    @Volatile
    private var fingerprintFails = false

    /** The window's width the screen sees, in dp; null: the real window's. */
    private var windowDp by mutableStateOf<Int?>(null)
    private var view: android.view.View? = null

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) {
            view = LocalView.current
            val base = LocalWindowInfo.current
            val density = LocalDensity.current
            val window = remember(base, density) {
                object : WindowInfo by base {
                    override val containerSize: IntSize
                        get() = windowDp?.let { IntSize(with(density) { it.dp.roundToPx() }, base.containerSize.height) } ?: base.containerSize
                }
            }
            CompositionLocalProvider(LocalWindowInfo provides window) {
                AccessRequestsScreen(server, { what, done -> signed += what; if (fingerprintFails) done(false, "Not recognised.") else done(true, null) }, onLeave = {})
            }
        }
    }

    private fun texts() = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes()
        .flatMap { it.config[SemanticsProperties.Text].map { t -> t.text } }

    private fun waitFor(text: String) = try {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        throw AssertionError("\"$text\" never shown; pending read ${pendingReads.get()} times, answered ${pendingAnswers.get()}; on screen: ${texts()}", e)
    }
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
    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past its window's side, in every window (the sheet is its own). */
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
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= width + 1)
        }
    }

    private fun top(text: String) = compose.onNodeWithText(text).fetchSemanticsNode().positionInRoot.y

    private fun walk(palette: Palette, wide: Boolean = false) {
        show(palette)
        shown("Worker A")
        // SC15: the design's order; a section without items is left out.
        assertTrue(top("To approve") < top("Waiting for the identity check"))
        assertTrue(top("Waiting for the identity check") < top("New phones"))
        absent("Approved, not on their phone yet")
        // Kind, state in mark and words, time left.
        shown("First phone")
        shown("Identity checked, waiting for you")
        shown("Has run out")
        shown("New phone check")
        shown("Runs out 01-Jan-30, 18:00")
        if (wide) shown("A request you open is shown here.")
        checkLayout("${palette.name} / the list")
        tap("Worker A")
        shown("Phone sign-up to approve")
        shown("Identity checked by the project manager (")
        shown("Document seen: Driving licence.")
        shown("Their number is verified.")
        shown("Mail and mobile matched one person on record.")
        shown("Requested at")
        shown("Approve with fingerprint")
        shown("Refuse")
        // Never the checker's user ID, never a check code.
        absent("pm@example.com")
        checkLayout("${palette.name} / the request")
        tap("Refuse")
        shown("Refuse this request")
        checkLayout("${palette.name} / the refusal sheet")
        tap("Cancel")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Refuse this request").fetchSemanticsNodes().isEmpty() }
        if (!wide) {
            reach(compose.onNodeWithContentDescription("Back")).performClick()
            compose.waitForIdle()
            shown("New phones")
        }
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun outdoorAtDoubleFontSize() = walk(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun atTabletWidth() = walk(Palettes.LIGHT, wide = true)

    @Test
    fun numberVerified_yesAndNo_isALineOfTheChecks() {
        show()
        tap("Worker A")
        shown("Their number is verified.")
        absent("Their number is not verified yet.")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        tap("Worker B")
        shown("Their number is not verified yet.")
        absent("Their number is verified.")
    }

    @Test
    fun theAdminNeverSeesAPhoto_evenWhenAnAnswerCarriesOne() {
        photoInDetail = true
        show()
        tap("Worker A")
        shown("Approve with fingerprint")
        assertEquals(0, compose.onAllNodesWithContentDescription("The person's photo").fetchSemanticsNodes().size)
        absent(PHOTO_NOT_SHOWN)
    }

    @Test
    fun whoCheckedTheIdentityIsWarnedThatAnotherAdminApproves() {
        me = "pm@example.com"
        show()
        tap("Worker A")
        shown("You confirmed this person's identity, so another admin approves.")
    }

    @Test
    fun approvingIsSignedAndSentOnce_andTheListIsReadAgain() {
        show()
        tap("Worker A")
        val reads = pendingReads.get()
        tap("Approve with fingerprint")
        shown("Approved. The person's phone makes its key the next time the app is open.")
        val one = sent.single()
        assertEquals(SignupChecks.APPROVE, one.method)
        assertEquals(mapOf("name" to "PSR-A", "version" to "v1", "request_id" to one.id), one.args)
        assertEquals("Approve ${com.example.erp.core.AppName.shown(BuildConfig.APP_NAME)} for Worker A on the phone they asked from.", signed.single())
        compose.waitUntil(WAIT_MS) { pendingReads.get() > reads }
    }

    /** P395: the server found the key on the person's phone: said so, and no word of a new link. */
    @Test
    fun approvingAPhoneThatIsSetUpAlreadySaysSo() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "name" to "PSR-A", "state" to "Enrolled", "version" to "v2"))
        show()
        tap("Worker A")
        tap("Approve with fingerprint")
        shown("This person's phone is set up already. Nothing more to do.")
        absent("makes its key the next time")
    }

    @Test
    fun refusing_theSheetCountsAsTheServerAndSaysWhatThePersonSees() {
        show()
        tap("Worker A")
        tap("Refuse")
        shown("Refuse this request")
        shown("0 / 280")
        shown("The person is told.")
        tap("Refuse with fingerprint")
        shown("Say why the request is refused.")
        assertTrue(sent.isEmpty())
        compose.onNode(hasSetTextAction()).performTextInput("Not   our employee")
        shown("16 / 280")
        tap("Refuse with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        val one = sent.single()
        assertEquals(SignupChecks.REFUSE, one.method)
        assertEquals(mapOf("name" to "PSR-A", "reason" to "Not   our employee", "version" to "v1", "request_id" to one.id), one.args)
        assertEquals("Refuse the phone sign-up of Worker A.", signed.single())
        shown("Refused. The person is told.")
    }

    @Test
    fun refusingBeforeTheIdentityCheck_saysThePersonSeesWaiting() {
        show()
        tap("Worker B")
        tap("Refuse")
        shown("They will see the request as waiting until it ends; tell them in person.")
        tap("Cancel")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Refuse this request").fetchSemanticsNodes().isEmpty() }
        assertTrue(sent.isEmpty())
    }

    @Test
    fun aReKeyIsConfirmedWithTheFingerprintAndSentOnce() {
        items = listOf(workerC + ("actions" to listOf("confirm_rekey", "refuse")))
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "name" to "PSR-C", "state" to "Approved", "kind" to "Re-key", "confirmer_role" to "project_manager", "version" to "v2"))
        show()
        tap("Worker C")
        shown("Reason: A new phone.")
        shown(SignupChecks.WHO_CONFIRMS)
        shown(SignupChecks.SPEAK_FIRST)
        tap("Confirm new phone with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        val one = sent.single()
        assertEquals(SignupChecks.CONFIRM_REKEY, one.method)
        assertEquals(mapOf("name" to "PSR-C", "version" to "v1", "request_id" to one.id), one.args)
        assertTrue(signed.single().startsWith("Confirm the new key for Worker C"))
        shown("You confirmed the new phone as project manager.")
    }

    @Test
    fun aSuspendedKeyConfirmsNothing() {
        items = listOf(workerC + ("actions" to listOf("confirm_rekey", "refuse")))
        answers += Reply.Answer(403, fields = mapOf("code" to "key_suspended"))
        show()
        tap("Worker C")
        tap("Confirm new phone with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown(OtherApprovals.KEY_SUSPENDED)
    }

    @Test
    fun theAdminCanOnlyRefuseAReKey() {
        items = listOf(workerC)
        show()
        tap("Worker C")
        shown("Reason: A new phone.")
        assertTrue(compose.onAllNodesWithText("Confirm new phone with fingerprint").fetchSemanticsNodes().isEmpty())
    }

    /** R16 (MD, 13 Dec): no action for this person now: plain words and a fresh read of `detail`, never the web. */
    @Test
    fun aRequestWithoutActions_saysSoInPlainWords_andReadsItAgain() {
        items = listOf(workerA + ("actions" to emptyList<String>()))
        show()
        tap("Worker A")
        shown(SignupChecks.NOTHING_FOR_YOU)
        absent("web")
        absent("Approve with fingerprint")
        val before = detailReads.get()
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { detailReads.get() > before }
        shown(SignupChecks.NOTHING_FOR_YOU)
    }

    @Test
    fun anEmptyListAndAnUnreadableOne() {
        items = emptyList()
        show()
        shown("No access requests wait for you.")
        shown("Read it again")
    }

    @Test
    fun aListThatCannotBeRead_saysWhy_andTryAgainReadsIt() {
        listDamaged = true
        show()
        shown(Why.UNREADABLE.sentence)
        absent("No access requests wait for you.")
        listDamaged = false
        tap("Try again")
        shown("Worker A")
        assertEquals(2, pendingReads.get())
    }

    /** Fault 15: the list that could not be read is read again by itself, without a tap. */
    @Test
    fun theAccessListIsReadAgainWhenTheConnectionReturns() {
        pendingFails = Reply.NoConnection("no signal")
        show()
        shown(Why.NO_CONNECTION.sentence)
        shown(Recovery.BY_ITSELF)
        assertEquals(1, pendingReads.get())
        pendingFails = null
        passNow()
        shown("Worker A")
        assertEquals(2, pendingReads.get())
    }

    /** A refusal is not asked for again and again; its "Try again" stays. */
    @Test
    fun aRefusedAccessListKeepsItsTryAgainAndIsNotReadByItself() {
        pendingFails = Reply.Answer(403, "Not permitted")
        show()
        shown(Why.NOT_ALLOWED.sentence)
        shown("Try again")
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(1, pendingReads.get())
    }

    /** On a tablet the list is read again by itself beside the open request: the half-typed reason stays, and is what is sent. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun theAccessListReadAgainByItselfKeepsWhatWasTyped() {
        show()
        tap("Worker A")
        pendingFails = Reply.NoConnection("no signal")
        tap("Read it again")
        shown(Why.NO_CONNECTION.sentence)
        tap("Refuse")
        compose.onNode(hasSetTextAction()).performTextInput("Not our employee")
        pendingFails = null
        passNow()
        waitFor("Worker B")
        shown("Refuse this request")
        shown("Not our employee")
        tap("Refuse with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        assertEquals("Not our employee", sent.single().args["reason"])
    }

    /** On a tablet the list beside an answered decision is asked to wait: "Didn't work." would be taken for the decision. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun anAccessListThatMustWaitNeverReadsAsAFailedDecision() {
        show()
        tap("Worker A")
        pendingFails = Reply.Answer(429)
        tap("Approve with fingerprint")
        shown("Approved. The person's phone makes its key the next time the app is open.")
        waitFor("Please try again later.")
        absent("Didn't work.")
    }

    /** While a decision is on its way no reading starts by itself; once it ended, the list is read once. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun theAccessListIsNotReadByItselfWhileADecisionIsOnItsWay() {
        val held = CountDownLatch(1)
        hold = held
        try {
            show()
            tap("Worker A")
            pendingFails = Reply.NoConnection("no signal")
            tap("Read it again")
            shown(Why.NO_CONNECTION.sentence)
            tap("Approve with fingerprint")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
            shown("Sending. Wait for the answer.")
            val before = pendingReads.get()
            pendingFails = null
            passNow()
            compose.waitForIdle()
            held.countDown()
            shown("Approved. The person's phone makes its key the next time the app is open.")
            waitFor("Worker B")
            assertEquals("only the reading after the decision", before + 1, pendingReads.get())
        } finally {
            held.countDown()
        }
    }

    @Test
    fun numberVerified_fromTheListWhenTheDetailSendsNone() {
        detailWithoutNumber = true
        show()
        tap("Worker A")
        shown("Their number is verified.")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        tap("Worker B")
        shown("Their number is not verified yet.")
    }

    @Test
    fun numberVerified_fromTheInboxWithNeither_noLine() {
        detailWithoutNumber = true
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                SignupCheckPage(server, WaitingItem("m-1", "verify", null, SignupChecks.DOCTYPE, "PSR-A", null, null), { _, done -> done(true, null) }, {}, {})
            }
        }
        shown("Mail and mobile matched one person on record.")
        absent("Their number is")
    }

    @Test
    fun theProjectManager_seesThePhoto_typesTheCode_choosesTheDocument_andConfirms() {
        me = "pm@example.com"
        photoInDetail = true
        items = listOf(workerB + ("actions" to listOf("confirm_identity", "refuse")))
        show()
        tap("Worker B")
        shown("Phone sign-up to check")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithContentDescription("The person's photo").fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(hasSetTextAction())).performTextInput("042517")
        tap("Passport")
        tap("Fingerprints and faces checked")
        tap("Confirm identity with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        val one = sent.single()
        assertEquals(SignupChecks.CONFIRM, one.method)
        assertEquals(
            mapOf("name" to "PSR-B", "check_code" to "042517", "id_document" to "Passport", "phone_list_seen" to "1", "version" to "v1", "request_id" to one.id),
            one.args,
        )
        assertTrue(signed.single().contains("Worker B"))
    }

    @Test
    fun aReasonPastedOverTheLimit_isSaidAndNotSent() {
        show()
        tap("Worker A")
        tap("Refuse")
        compose.onNode(hasSetTextAction()).performTextInput("a".repeat(300))
        shown("300 / 280")
        shown("Say it in at most 280 letters.")
        tap("Refuse with fingerprint")
        compose.waitForIdle()
        assertTrue(sent.isEmpty())
        assertTrue(signed.isEmpty())
    }

    @Test
    fun theRefusalSheetKeepsScreenshotsOff() {
        show()
        tap("Worker A")
        // The page's window not secure: a sheet that only inherited it would not be either (review of 2332a226).
        val page = (view!!.context as android.app.Activity).window
        compose.runOnUiThread { page.clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE) }
        compose.waitForIdle()
        assertTrue("the page's window is not secure now", page.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE == 0)
        tap("Refuse")
        shown("Refuse this request")
        val sheet = ShadowDialog.getLatestDialog()
        assertTrue("the sheet is its own window", sheet != null && sheet.isShowing)
        assertTrue(sheet.window!!.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0)
    }

    /** Review of 70338450: on a tablet the list stays beside the page; while its decision is on its way no other request opens, so the answer is shown where it was sent. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun onATablet_noOtherRequestOpensWhileADecisionIsOnItsWay() {
        val held = CountDownLatch(1)
        hold = held
        show()
        tap("Worker A")
        tap("Approve with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Sending. Wait for the answer.")
        val other = compose.onNode(hasText("Worker B", substring = true) and hasClickAction())
        other.assertIsNotEnabled()
        other.performClick()
        compose.waitForIdle()
        absent("Their number is not verified yet.")
        held.countDown()
        shown("Approved. The person's phone makes its key the next time the app is open.")
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Worker B", substring = true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasText("Worker B", substring = true) and hasClickAction()).assertIsEnabled()
        assertFalse(sent.size > 1)
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    /** R16, AD0: the Admin group by the server's facts: the admin (no computer note since b113), a project manager, HR (b104); nobody else. */
    @Test
    fun theAdminGroupInMore_forTheAdminAProjectManagerAndHr() {
        fun facts(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))
        val admin = facts("manager" to true)
        val pm = facts("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true)))
        val hrHead = facts("employee" to "E2", "hr" to true, "hr_head" to true)
        val staff = facts("employee" to "E3", "check_in_sites" to listOf(mapOf("name" to "S1")))
        var who by mutableStateOf(admin)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    sessionsAdmin = who?.manager == true, accessRequests = if (Access.accessRequests(who)) server else null,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        shown(Tool.ACCESS.title)
        assertEquals(1, compose.onAllNodesWithText(Group.ADMIN.title).fetchSemanticsNodes().size)
        // The count in words from the server's own list.
        shown("3 waiting")
        // b113 (R30): the note that pointed the admin to a computer is gone; the jobs are on the phone.
        absent("Done on a computer")
        who = pm
        compose.waitForIdle()
        shown(Tool.ACCESS.title)
        absent("Done on a computer")
        who = hrHead
        compose.waitForIdle()
        shown(Tool.ACCESS.title)
        absent("Done on a computer")
        who = staff
        compose.waitForIdle()
        absent(Tool.ACCESS.title)
        assertEquals(0, compose.onAllNodesWithText(Group.ADMIN.title).fetchSemanticsNodes().size)
        absent("Done on a computer")
    }

    /** b104 (R16): More wired as MainActivity wires it for [who]: the list's server for anyone signed in, always only by the facts. */
    private fun showMore(who: com.example.erp.core.Facts?) {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    accessRequests = if (who != null) server else null, accessAlways = Access.accessRequests(who),
                )
                AppFrame(state, { what, done -> signed += what; done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
    }

    private fun more(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))

    /** b104: an HR-only user with an Undo item sees Access requests and can undo. */
    @Test
    fun anHrUserWithAnUndoItem_seesAccessRequestsAndUndoes() {
        me = "hr@example.com"
        items = listOf(workerD)
        showMore(more("employee" to "E2", "hr" to true, "hr_head" to true))
        tap(Tool.ACCESS.title)
        tap("Worker D")
        undo()
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        assertEquals(SignupChecks.REKEY_UNDO, sent.single().method)
        shown("Undo sent.")
    }

    /** b104: a plain employee who is someone's line manager sees Access requests while `pending` lists them an Undo, and can undo. */
    @Test
    fun aLineManagerWithAnUndoItem_seesAccessRequestsAndUndoes() {
        me = "lm@example.com"
        items = listOf(workerD)
        showMore(more("employee" to "E4", "check_in_sites" to listOf(mapOf("name" to "S1"))))
        shown("1 waiting")
        tap(Tool.ACCESS.title)
        tap("Worker D")
        undo()
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        assertEquals(mapOf("name" to "PSR-D", "reason" to "Not his move, he called", "request_id" to sent.single().id), sent.single().args)
    }

    /** b104: a plain employee with nothing listed sees no Access requests (the list was asked). */
    @Test
    fun aPlainEmployeeWithNoItems_seesNoAccessRequests() {
        items = emptyList()
        showMore(more("employee" to "E5", "check_in_sites" to listOf(mapOf("name" to "S1"))))
        compose.waitUntil(WAIT_MS) { pendingAnswers.get() >= 1 }
        compose.waitForIdle()
        absent(Tool.ACCESS.title)
        assertEquals(0, compose.onAllNodesWithText(Group.ADMIN.title).fetchSemanticsNodes().size)
    }

    /** b105: a line manager (no accessAlways) whose `pending` read fails sees no Access requests, no count, no error, and nothing is logged. */
    private fun lineManagerWhenPendingFails() {
        items = listOf(workerD)
        org.robolectric.shadows.ShadowLog.clear()
        showMore(more("employee" to "E4", "check_in_sites" to listOf(mapOf("name" to "S1"))))
        compose.waitUntil(WAIT_MS) { pendingAnswers.get() >= 1 }
        compose.waitForIdle()
        shown("More")
        absent(Tool.ACCESS.title)
        absent("1 waiting")
        absent("Worker D")
        assertEquals(0, compose.onAllNodesWithText(Group.ADMIN.title).fetchSemanticsNodes().size)
        for (word in listOf(Why.UNREADABLE.sentence, Why.NO_CONNECTION.sentence, Why.NOT_ALLOWED.sentence)) absent(word)
        val printed = org.robolectric.shadows.ShadowLog.getLogs().map { "${it.tag} ${it.msg} ${it.throwable}" }
        assertTrue(printed.toString(), printed.none { line -> listOf(SignupChecks.PENDING, "PSR-D", "Worker D", "Access requests").any { it in line } })
    }

    @Test
    fun aLineManagerOffline_seesNoAccessRequests() {
        pendingFails = Reply.NoConnection("no signal")
        lineManagerWhenPendingFails()
    }

    @Test
    fun aLineManagerRefused_seesNoAccessRequests() {
        pendingFails = Reply.Answer(403, "Not permitted")
        lineManagerWhenPendingFails()
    }

    @Test
    fun aLineManagerWithADamagedList_seesNoAccessRequests() {
        listDamaged = true
        lineManagerWhenPendingFails()
    }

    /** Review of 2332a226: a resize (rotation, split screen) while a decision is on its way keeps the page, and its answer is shown. */
    @Test
    fun aResizeDuringASend_keepsThePageAndShowsItsAnswer() {
        val held = CountDownLatch(1)
        hold = held
        windowDp = 1100
        show()
        tap("Worker A")
        tap("Approve with fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Sending. Wait for the answer.")
        windowDp = 400
        compose.waitForIdle()
        held.countDown()
        shown("Approved. The person's phone makes its key the next time the app is open.")
        assertEquals(1, sent.size)
    }

    @Test
    fun shorteningAReasonOverTheLimit_takesAwayItsMessage() {
        show()
        tap("Worker A")
        tap("Refuse")
        compose.onNode(hasSetTextAction()).performTextInput("a".repeat(300))
        tap("Refuse with fingerprint")
        shown("Say it in at most 280 letters.")
        compose.onNode(hasSetTextAction()).performTextReplacement("a".repeat(200))
        compose.waitForIdle()
        absent("Say it in at most 280 letters.")
        assertTrue(sent.isEmpty())
    }

    @Test
    fun typingAReason_takesAwaySayWhy() {
        show()
        tap("Worker A")
        tap("Refuse")
        tap("Refuse with fingerprint")
        shown("Say why the request is refused.")
        compose.onNode(hasSetTextAction()).performTextInput("Not our employee")
        compose.waitForIdle()
        absent("Say why the request is refused.")
    }

    @Test
    fun typingAReason_keepsAFailedFingerprintsMessage() {
        fingerprintFails = true
        show()
        tap("Worker A")
        tap("Refuse")
        compose.onNode(hasSetTextAction()).performTextInput("Not our employee")
        tap("Refuse with fingerprint")
        shown("Not recognised.")
        compose.onNode(hasSetTextAction()).performTextInput(" at all")
        compose.waitForIdle()
        shown("Not recognised.")
        assertTrue(sent.isEmpty())
    }

    /** b80 (cleanup 3.44b a): a list read that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_aListReadThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            hang = java.util.concurrent.CountDownLatch(1)
            show()
            shown(Why.NO_CONNECTION.sentence)
            absent("Reading the requests.")
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** SD13 (cleanup 3.62 a): a request whose signed decision the outbox still keeps: said so, no decision offered. */
    @Test
    fun sd13_aRequestWhoseDecisionTheOutboxKeepsOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(SignupChecks.APPROVE, mapOf("name" to "PSR-A", "version" to "v1", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            show()
            tap("Worker A")
            shown(com.example.erp.core.SignedDecision.KEPT)
            absent("Approve with fingerprint")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** S10 (SC23 to SC27): a new phone accepted at once, which its recorded confirmer may undo until `undo_until`. */
    private val workerD = workerA + mapOf(
        "name" to "PSR-D", "state" to "Enrolled", "kind" to "Re-key", "person_name" to "Worker D", "employee_name" to "Worker D", "rekey_reason" to "new_phone",
        "face_passed_at" to "2026-12-06 09:00:00", "rekey_confirmer_role" to "auto", "rekey_confirmed_at" to "2026-12-06 09:01:00",
        "undo_until" to "2030-01-01 18:00:00", "actions" to listOf("undo"),
    )

    private fun undo(reason: String = "Not his move, he called") {
        tap("Undo new phone")
        shown("Undo the new phone")
        compose.onNode(hasSetTextAction()).performTextInput(reason)
        tap("Undo with fingerprint")
    }

    @Test
    fun aNewPhoneAcceptedAtOnce_isUndoneWithAReasonAndOneFingerprint() {
        me = "pm@example.com"
        photoInDetail = true
        items = listOf(workerD)
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "name" to "PSR-D", "state" to "Undone", "keys_removed" to "1", "signin_sessions_ended" to "true"))
        show()
        shown("Undo possible until 18:00, 01-Jan-30")
        tap("Worker D")
        shown("Moved to a new phone")
        shown("Worker D moved to a new phone. Their passkey sign-in and face check passed, so it was accepted at once.")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithContentDescription("The person's photo").fetchSemanticsNodes().isNotEmpty() }
        shown(SignupChecks.UNDO_WHAT)
        absent("Confirm new phone with fingerprint")
        checkLayout("the Undo page")
        undo()
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        val one = sent.single()
        assertEquals(SignupChecks.REKEY_UNDO, one.method)
        assertEquals(mapOf("name" to "PSR-D", "reason" to "Not his move, he called", "request_id" to one.id), one.args)
        assertEquals("Undo the new phone of Worker D. Its key is removed and they are signed out everywhere.", signed.single())
        shown("Undo sent. The new phone is stopped and the person is signed out. HR is told.")
    }

    @Test
    fun anUndoWithTooShortAReason_isSaidAndNothingIsSent() {
        items = listOf(workerD)
        show()
        tap("Worker D")
        undo("no")
        shown(com.example.erp.core.Presence.REASON_SHORT)
        assertTrue(sent.isEmpty())
        assertTrue(signed.isEmpty())
    }

    @Test
    fun anUndoWhoseAnswerIsLost_isKeptAndSendsByItself_noTryAgain() {
        items = listOf(workerD)
        answers += Reply.NoConnection("timeout", sent = true, kept = true)
        show()
        tap("Worker D")
        undo()
        shown(SignupChecks.UNDO_KEPT)
        absent("Try again")
        assertEquals(1, sent.size)
    }

    private fun refusedUndo(code: String, words: String) {
        items = listOf(workerD)
        answers += Reply.Answer(417, fields = mapOf("code" to code))
        show()
        tap("Worker D")
        undo()
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown(words)
    }

    @Test
    fun anUndoAfterItsTime_saysTheTimeIsOver() = refusedUndo("undo_window_over", "The time to undo this new phone is over. HR can still stop their key.")

    @Test
    fun anUndoFromAnotherPhone_saysUseTheKeyPhone() = refusedUndo("phone_only", "Do this in the app on your key phone. Nothing was decided.")

    @Test
    fun undoIsOfferedWhileTheServerListsIt_evenPastUndoUntilOnThisPhone() {
        items = listOf(workerD + ("undo_until" to "2026-01-01 10:00:00"))
        show()
        tap("Worker D")
        shown("Undo possible until 10:00, 01-Jan-26")
        shown("Undo new phone")
    }

    @Test
    fun anItemWithoutUndo_showsNoUndoButton() {
        items = listOf(workerD + mapOf("name" to "PSR-E", "person_name" to "Worker E", "employee_name" to "Worker E", "actions" to listOf("refuse")))
        show()
        tap("Worker E")
        shown("Refuse")
        absent("Undo new phone")
        absent(SignupChecks.UNDO_WHAT)
    }

    /** SD13: an Undo the outbox still keeps: its own sentence, no button. */
    @Test
    fun aKeptUndoInTheOutbox_saysSoAndOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(SignupChecks.REKEY_UNDO, mapOf("name" to "PSR-D", "reason" to "Not his move", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            items = listOf(workerD)
            show()
            tap("Worker D")
            shown(SignupChecks.UNDO_KEPT)
            absent("Undo new phone")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun theUndoPhotoIsNeverWrittenToThePhone() {
        photoInDetail = true
        items = listOf(workerD)
        show()
        tap("Worker D")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithContentDescription("The person's photo").fetchSemanticsNodes().isNotEmpty() }
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.content.Context>()
        val base64 = PHOTO.substringAfter(',')
        val bytes = android.util.Base64.decode(base64, android.util.Base64.NO_WRAP)
        val files = listOf(context.filesDir, context.cacheDir, context.noBackupFilesDir, context.dataDir).flatMap { it.walkTopDown().filter { f -> f.isFile }.toList() }
        for (file in files) {
            val data = file.readBytes()
            assertFalse(file.path, String(data, Charsets.ISO_8859_1).contains(base64) || String(data, Charsets.ISO_8859_1).contains(String(bytes, Charsets.ISO_8859_1)))
        }
    }

    @Test
    fun hasPhotoWithoutThePhotoInline_saysItCannotBeShown() {
        items = listOf(workerD + ("has_photo" to true))
        show()
        tap("Worker D")
        shown(PHOTO_NOT_SHOWN)
    }
}
