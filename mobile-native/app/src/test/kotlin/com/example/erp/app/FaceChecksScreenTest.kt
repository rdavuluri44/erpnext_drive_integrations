package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.Access
import com.example.erp.core.AppSettings
import com.example.erp.core.FaceQueue
import com.example.erp.core.FaceRegistration
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Faces to check (piece 2) against a pretend server, with synthetic rows only (no photo is ever sent or shown): both
 * lists, a registration confirmed or rejected and a team photo approved or rejected, each signed with the fingerprint
 * and sent once with its request ID; "Try again" after a lost answer; a refusal back to the list read again; never a
 * user ID or mail address on screen; every look, double font, a tablet; the More row for a project manager only.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class FaceChecksScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val reads = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    @Volatile
    private var fingerprint = true

    @Volatile
    private var registrations = """[{"employee": "EMP-1", "employee_name": "Worker One", "site": "S1", "registered_by": "sup@example.com", "registered_at": "2026-12-03 08:15:00",
        "registered_by_name": "Hema", "registered_by_role_word": "HR Exec", "requested_by_name": "Eve Engineer", "requested_by_role_word": "Engineer",
        "look_alike": false, "replaces_a_face": true, "may_decide": true, "kind": "reregistration", "requested_by": "eng@example.com", "request_reason": "The face changed after an injury.",
        "failed_photos_score": 0.71, "version": "2026-12-03 08:15:00"},
        {"employee": "EMP-4", "employee_name": "Worker Four", "site": "S1", "registered_by": "pm@example.com", "registered_at": "2026-12-03 09:00:00",
        "look_alike": false, "replaces_a_face": false, "may_decide": false, "kind": "first", "requested_by": null, "request_reason": null, "failed_photos_score": null, "version": "2026-12-03 09:00:00"}]"""

    @Volatile
    private var queue = """[{"name": "FFC-1", "state": "Needs review", "site": "S1", "shift": "Morning", "attendance_date": "2026-12-03", "captured_by": "sup@example.com",
        "captured_by_name": "Sam Supervisor", "captured_by_role_word": "Supervisor", "captured_at": "2026-12-03 08:20:00", "captured_offline": 1, "accuracy_m": 12.4, "photo": "/private/files/face-FFC-1.jpg",
        "decision": "uncertain", "candidates": [], "note": "Two faces in the photo.", "employee": null, "entry": null, "remarks": "",
        "suggested_employee": "EMP-2", "suggested_employee_name": "Worker Two", "can_approve": true},
        {"name": "FFC-2", "state": "Needs review", "site": "S1", "shift": "Morning", "attendance_date": "2026-12-03", "captured_by": "eng@example.com",
        "captured_by_name": "Eve Engineer", "captured_at": "2026-12-03 08:40:00", "captured_offline": 0, "accuracy_m": null, "photo": null,
        "decision": "none", "candidates": [], "note": null, "employee": null, "entry": null, "remarks": "",
        "suggested_employee": null, "suggested_employee_name": null, "can_approve": false},
        {"name": "FFC-3", "state": "Needs review", "site": "S1", "shift": "Morning", "attendance_date": "2026-12-03", "captured_by": "pm@example.com",
        "captured_by_name": "Pat Manager", "captured_at": "2026-12-03 09:10:00", "captured_offline": 0, "accuracy_m": 8, "photo": null,
        "decision": "uncertain", "candidates": [], "note": null, "employee": null, "entry": null, "remarks": "",
        "suggested_employee": "EMP-3", "suggested_employee_name": "Worker Three", "can_approve": true}]"""

    @Volatile
    private var offline = false

    /** Set: the server asks every reading to wait. */
    @Volatile
    private var mustWait = false

    /** Set: the server does not answer a reading until the test lets it go. */
    @Volatile
    private var hang: CountDownLatch? = null

    private val reader = Transport { method, args, _ ->
        reads += method to args
        hang?.await(20, TimeUnit.SECONDS)
        if (offline) return@Transport Reply.NoConnection("no signal")
        if (mustWait) return@Transport Reply.Answer(429)
        when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "pm@example.com",
                "sites" to """[{"name": "S1", "label": "Site A", "approver": true}, {"name": "S2", "label": "Site B", "supervisor": true}]"""))
            FaceRegistration.PENDING -> Reply.Answer(200, fields = mapOf("registrations" to registrations))
            FaceQueue.PENDING -> Reply.Answer(200, fields = mapOf("value" to queue))
            else -> Reply.Answer(404)
        }
    }
    /** What the outbox does with a send before the page gets its answer ([BusyFirst]). */
    @Volatile
    private var beforeAnswer: (String, Map<String, String?>) -> Unit = { _, _ -> }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        beforeAnswer(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("employee" to "EMP-1", "name" to "FFC-1", "state" to "Resolved"))
    }
    /** Q9: what `face_queue_photo` answers (bytes), or its refusal; every ask is counted. */
    private val photoAsks = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    @Volatile
    private var photoAnswer: Pair<ByteArray?, Reply.Answer?> = png() to null
    private val server = ServerFaceChecks(reader, writer, Tracer()) { method, args, refused ->
        photoAsks += method to args
        photoAnswer.second?.let(refused)
        photoAnswer.first
    }

    private fun png(): ByteArray = java.io.ByteArrayOutputStream().also {
        android.graphics.Bitmap.createBitmap(8, 8, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it)
    }.toByteArray()

    /** S10 (P217): the first row as an S10 server sends it: `has_photo`, no file address. */
    private fun streamedQueue() {
        queue = queue.replaceFirst("\"photo\": \"/private/files/face-FFC-1.jpg\"", "\"has_photo\": true")
    }

    @Before
    fun forget() = FaceCheckIds.clear()

    private val stale = AtomicInteger()

    private fun show(palette: Palette = Palettes.LIGHT, approveOnPhone: Boolean = false) = compose.setContent {
        ErpTheme(palette) {
            FaceChecksScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}, approveOnPhone = approveOnPhone,
                onSwitchedOff = { stale.incrementAndGet() })
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun reason(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)

    private fun walk(palette: Palette) {
        show(palette)
        shown("Registrations to confirm")
        shown("Worker One")
        shown("Site A, Registered again")
        shown("Team photos to check")
        // S4 (NM-1): another person with the role word; Eve Engineer's row has none, so her name alone.
        shown("Taken by Sam Supervisor (Supervisor)")
        shown("Taken by Eve Engineer,")
        shown("No face match")
        // Never a user ID or mail address, never the photo's address.
        absent("@example.com")
        absent("/private/")
        tap("Worker One")
        shown("Registered again.")
        shown("Reason given: The face changed after an injury.")
        shown("Registered by Hema (HR Exec),")
        shown("New photo asked for by Eve Engineer (Engineer).")
        shown(FaceRegistration.REPLACES)
        shown("Confirm with your fingerprint")
        shown("Reject with your fingerprint")
        absent("@example.com")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp")
    fun atTabletWidth_theListStaysBesideTheOpenOne() {
        walk(Palettes.LIGHT)
        // 40/60: the list is still there beside the open registration.
        shown("Team photos to check")
    }

    @Test
    fun onlyTheProjectManagersSitesAreAsked_eachWithItsSite() {
        show()
        shown("Worker One")
        assertEquals(listOf(mapOf("site" to "S1")), reads.filter { it.first == FaceQueue.PENDING }.map { it.second })
        assertEquals(emptyMap<String, String?>(), reads.single { it.first == FaceRegistration.PENDING }.second)
    }

    @Test
    fun aRegistrationIsConfirmedOnce_signed_withItsVersionAndRequestId() {
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown(FaceRegistration.CONFIRMED)
        val one = sent.single()
        assertEquals(FaceRegistration.DECIDE, one.method)
        assertEquals(mapOf("employee" to "EMP-1", "decision" to "Confirm", "version" to "2026-12-03 08:15:00", "request_id" to one.id), one.args)
        assertEquals("Confirm the face of Worker One", signed.single())
        tap("Back to the list")
        shown("Registrations to confirm")
    }

    @Test
    fun aRejectNeedsAReason_andSaysWhatHappens() {
        show()
        tap("Worker One")
        tap("Reject with your fingerprint")
        shown("Write why you reject it.")
        assertTrue(signed.isEmpty())
        reason("Not the same person.")
        tap("Reject with your fingerprint")
        shown(FaceRegistration.REJECTED)
        assertEquals("Not the same person.", sent.single().args["reason"])
        assertEquals("Reject", sent.single().args["decision"])
    }

    @Test
    fun aRegistrationThePersonMayNotDecide_hasNoButtons() {
        show()
        tap("Worker Four")
        shown(FaceRegistration.OWN_REGISTRATION)  // P290: the person registered it themself
        absent("with your fingerprint")
    }

    @Test
    fun aPhotoWithAFaceMatch_withTheSwitchOff_isOnlyRejected_andThePhotoIsNotAsked() {
        // B69 off (the default): approving stays off on the phone.
        show()
        tap("Taken by Sam Supervisor")
        shown("Taken without signal.")
        shown("Place measured to within about 12 m.")
        shown("Note: Two faces in the photo.")
        absent(FaceQueue.SEE_PHOTO)
        absent("web")
        shown("Face match: Worker Two.")
        shown(FaceQueue.APPROVE_OFF)
        absent("Yes, it is")
        // Reject stays on the phone.
        reason("Not our worker.")
        tap("Reject")
        shown(FaceQueue.REJECTED)
        assertEquals(FaceQueue.REJECT, sent.single().method)
        // Nothing but the lists was read: never the photo.
        assertTrue(reads.none { it.second.values.any { v -> v?.contains("/private/") == true } })
    }

    @Test
    fun withTheAdminsSwitchOn_anOlderRowsPhotoIsStreamed_thenTheFaceMatchIsApprovedOnThePhone() {
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.PHOTO_FIRST)
        absent(FaceQueue.APPROVE_OFF)
        absent("web")
        tap(FaceQueue.SEE_PHOTO)
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this team photo")).fetchSemanticsNodes().isNotEmpty() }
        tap("Yes, it is Worker Two")
        shown("Saved. Worker Two is marked present for this shift.")
        val one = sent.single()
        assertEquals(FaceQueue.RESOLVE, one.method)
        assertEquals(mapOf("name" to "FFC-1", "employee" to "EMP-2", "request_id" to one.id), one.args)
    }

    @Test
    fun theSettingOff_noRefusal_saysApprovingIsSwitchedOff() {
        show(approveOnPhone = false)
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.APPROVE_OFF)
        absent("Yes, it is")
        absent(FaceQueue.SEE_PHOTO)
        shown("Reject")
        assertEquals(0, sent.size)
    }

    @Test
    fun theServerSaysApprovingIsSwitchedOff_plainWords_neverSentAgain_settingsReadAgain_approveHidden() {
        answers += Reply.Answer(403, fields = mapOf("code" to FaceQueue.APPROVE_OFF_CODE))
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        tap(FaceQueue.SEE_PHOTO)
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this team photo")).fetchSemanticsNodes().isNotEmpty() }
        tap("Yes, it is Worker Two")
        shown(FaceQueue.APPROVE_OFF)
        assertEquals("sent once, never again", 1, sent.size)
        assertEquals("the settings are read again", 1, stale.get())
        absent("Try again")
        // Back on the list: the photo opened again says why and offers Reject only, until the settings say on again.
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.APPROVE_OFF)
        absent("Yes, it is")
        shown("Reject")
        assertEquals(1, sent.size)
    }

    @Test
    fun withTheSwitchOn_aMatchThisPersonMayNotApprove_saysAnotherApproverDecides() {
        queue = queue.replaceFirst("\"can_approve\": true}", "\"can_approve\": false}")
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.ANOTHER_DECIDES)
        absent("Yes, it is")
        absent(FaceQueue.APPROVE_OFF)
        shown("Reject")
    }

    @Test
    fun aPhotoWithoutAFaceMatch_canOnlyBeRejected() {
        show()
        tap("Taken by Eve Engineer")
        shown(FaceQueue.NO_MATCH)
        absent("Yes, it is")
        absent("web")
        reason("Nobody of ours.")
        tap("Reject")
        shown(FaceQueue.REJECTED)
        assertEquals(mapOf("name" to "FFC-2", "reason" to "Nobody of ours.", "request_id" to sent.single().id), sent.single().args)
    }

    @Test
    fun aPhotoThePersonTook_isDecidedBySomeoneElse() {
        show()
        tap("Taken by Pat Manager")
        shown(FaceQueue.OWN)
        absent("Yes, it is")
    }

    @Test
    fun aLostAnswerOffersTryAgain_theSameFieldsAndId() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        tap("Try again")
        shown(FaceRegistration.CONFIRMED)
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
        // Try again asks the fingerprint again, for the same words.
        assertEquals(2, signed.size)
        assertEquals(signed[0], signed[1])
    }

    @Test
    fun stillBeingCarriedOut_isSentAgainUnderTheSameId() {
        answers += Reply.Answer(409, fields = mapOf("code" to "in_progress"))
        show()
        tap("Taken by Eve Engineer")
        reason("Nobody of ours.")
        tap("Reject")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        tap("Try again")
        shown(FaceQueue.REJECTED)
        assertEquals(sent[0].id, sent[1].args["request_id"])
        assertEquals(sent[0].args, sent[1].args)
    }

    @Test
    fun aPhotoDecidedMeanwhile_withoutACode_saysTheServersWords_andReadsTheListAgain() {
        answers += Reply.Answer(417, message = "This capture has already been decided.")
        show()
        tap("Taken by Eve Engineer")
        reason("Nobody of ours.")
        tap("Reject")
        shown("This capture has already been decided.")
        shown("Team photos to check")
        compose.waitUntil(WAIT_MS) { reads.count { it.first == FaceQueue.PENDING } >= 2 }
    }

    @Test
    fun awayTodayOrAKeySuspended_cameAs401_saysSoNotSignedOut() {
        answers += Reply.Answer(401, fields = mapOf("code" to "away_today"))
        answers += Reply.Answer(401, fields = mapOf("code" to "key_suspended"))
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown("You are absent or on leave today, so you cannot decide this.")
        absent("signed out")
        tap("Taken by Eve Engineer")
        reason("Nobody of ours.")
        tap("Reject")
        shown("Your own key is suspended. Ask HR or the admin.")
        absent("signed out")
    }

    @Test
    fun aRepeatSaysItWasDoneOnce() {
        answers += Reply.Answer(200, fields = mapOf("employee" to "EMP-1", "decision" to "Confirm", "repeated" to "true"))
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown(SAVED_BEFORE)
    }

    @Test
    fun aRefusalLeadsBackToTheListReadAgain_withItsSentence() {
        answers += Reply.Answer(417, fields = mapOf("code" to "changed"))
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown(FaceRegistration.CHANGED)
        shown("Registrations to confirm")
        compose.waitUntil(WAIT_MS) { reads.count { it.first == FaceRegistration.PENDING } >= 2 }
        // A new decision is a new request.
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown(FaceRegistration.CONFIRMED)
        assertNotEquals(sent[0].id, sent[1].id)
    }

    @Test
    fun theKeyPhonesRefusalSaysWhereToDecide() {
        answers += Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        show()
        tap("Taken by Eve Engineer")
        reason("Nobody of ours.")
        tap("Reject")
        shown("Decide this on your key phone.")
    }

    @Test
    fun aMissedFingerprintSendsNothing_andLeavesNoRequestId() {
        fingerprint = false
        show()
        tap("Worker One")
        tap("Confirm with your fingerprint")
        shown("Not recognised.")
        assertTrue(sent.isEmpty())
        assertTrue(FaceCheckIds.isEmpty())
    }

    @Test
    fun noConnectionAndADamagedList() {
        offline = true
        show()
        shown(Why.NO_CONNECTION.sentence)
        offline = false
        queue = """[{"state": "Needs review"}]"""
        passNow()
        shown(Why.UNREADABLE.sentence)
        absent("Worker One")
    }

    /** How often the list was read: every reading starts with one `bootstrap`. */
    private fun listReads() = reads.count { it.first == ServerAttendance.BOOTSTRAP }

    /** Fault 15: the list that could not be read is read again by itself, without a tap. */
    @Test
    fun theFaceListIsReadAgainWhenTheConnectionReturns() {
        offline = true
        show()
        shown(Why.NO_CONNECTION.sentence)
        shown(Recovery.BY_ITSELF)
        assertEquals(1, listReads())
        offline = false
        passNow()
        shown("Worker One")
        assertEquals(2, listReads())
    }

    /** An answer that reading again cannot repair is not asked for again and again; its "Try again" stays and reads. */
    @Test
    fun anUnreadableFaceListKeepsItsTryAgainAndIsNotReadByItself() {
        val good = queue
        queue = """[{"state": "Needs review"}]"""
        show()
        shown(Why.UNREADABLE.sentence)
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(1, listReads())
        queue = good
        tap("Try again")
        shown("Worker One")
        assertEquals(2, listReads())
    }

    /** Fault 62: a reading that hangs ends after the usual limit with the no-connection words. */
    @Test
    fun aFaceListThatHangsEnds() {
        OfflineReads.limitMs = 500
        val held = CountDownLatch(1)
        hang = held
        try {
            show()
            shown(Why.NO_CONNECTION.sentence)
            absent("Reading what waits for you.")
        } finally {
            hang = null
            held.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** On a tablet the list is read again by itself beside the open registration: the half-typed reason stays, and is what is sent. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun theFaceListReadAgainByItselfKeepsWhatWasTyped() {
        show()
        tap("Worker One")
        reason("Not the same person.")
        offline = true
        tap("Read it again")
        shown(Why.NO_CONNECTION.sentence)
        offline = false
        passNow()
        shown("Registrations to confirm")
        shown("Not the same person.")
        tap("Reject with your fingerprint")
        shown(FaceRegistration.REJECTED)
        assertEquals("Not the same person.", sent.single().args["reason"])
    }

    /** On a tablet the list beside an answered decision is asked to wait: "Didn't work." would be taken for the decision. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun aFaceListThatMustWaitNeverReadsAsAFailedDecision() {
        // Held until the screen saw it on its way: only then is the list read again after it.
        val held = CountDownLatch(1)
        beforeAnswer = { _, _ -> held.await(WAIT_MS, TimeUnit.MILLISECONDS) }
        try {
            show()
            tap("Worker One")
            mustWait = true
            tap("Confirm with your fingerprint")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
            compose.waitForIdle()
            held.countDown()
            shown(FaceRegistration.CONFIRMED)
            shown("Please try again later.")
            absent("Didn't work.")
        } finally {
            held.countDown()
        }
    }

    /** While a decision is on its way no reading starts by itself; once it ended, the list is read once. */
    @Test
    @Config(qualifiers = "w1100dp-h800dp")
    fun theFaceListIsNotReadByItselfWhileADecisionIsOnItsWay() {
        val held = CountDownLatch(1)
        beforeAnswer = { _, _ -> held.await(WAIT_MS, TimeUnit.MILLISECONDS) }
        try {
            show()
            tap("Worker One")
            offline = true
            tap("Read it again")
            shown(Why.NO_CONNECTION.sentence)
            tap("Confirm with your fingerprint")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
            compose.waitForIdle()
            val before = listReads()
            offline = false
            passNow()
            compose.waitForIdle()
            held.countDown()
            shown(FaceRegistration.CONFIRMED)
            shown("Registrations to confirm")
            assertEquals("only the reading after the decision", before + 1, listReads())
        } finally {
            held.countDown()
        }
    }

    /** These lists keep no copy: nothing of a reading is written on the phone, and without a connection nothing of it is shown. */
    @Test
    fun nothingOfTheFaceListIsKeptOnThePhone() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        try {
            val copies = KeptCopies(app, { "pm@example.com" }, { 1 }, { true }, { false }, { System.currentTimeMillis() })
            val kept = ServerFaceChecks(copies.around(reader), writer, Tracer())
            compose.setContent { ErpTheme(Palettes.LIGHT) { FaceChecksScreen(kept, { _, done -> done(true, null) }, onLeave = {}) } }
            shown("Worker One")
            assertEquals(emptySet<String>(), Safe(app, Safe.COPIES).names())
            offline = true
            tap("Read it again")
            shown(Why.NO_CONNECTION.sentence)
            absent("Worker One")
            absent("Shown as of")
        } finally {
            Session.lock()
            Safe.wipe(app)
            APP_LANES.clear()
        }
    }

    @Test
    fun theRequestIdsGoAtSignOut() {
        val id = FaceCheckIds.of("x")
        forgetAttendanceDrafts()
        assertNotEquals(id, FaceCheckIds.of("x"))
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    /** Access R19: "Faces to check" under More for a project manager; not the admin, HR or a supervisor as such. */
    @Test
    fun theMoreRow_forAProjectManagerOnly() {
        fun facts(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))
        val pm = facts("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true)))
        var who by mutableStateOf(pm)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    faceChecks = if (Access.faceChecks(who)) server else null,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        shown(Tool.FACE_CHECKS.title)
        for (other in listOf(facts("manager" to true), facts("employee" to "E2", "hr" to true), facts("employee" to "E3", "sites" to listOf(mapOf("name" to "S1", "supervisor" to true))))) {
            who = other
            compose.waitForIdle()
            absent(Tool.FACE_CHECKS.title)
        }
        who = pm
        compose.waitForIdle()
        tap(Tool.FACE_CHECKS.title)
        shown("Registrations to confirm")
        compose.onNodeWithContentDescription("Back").performClick()
    }

    /** B69 through the frame: AppFrame hands the server's `face_approve_on_phone` to Faces to check. */
    private fun throughTheFrame(settings: AppSettings) {
        val pm = Access.facts(mapOf("user" to "a@example.com", "employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true))))
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    settings = settings, faceChecks = if (Access.faceChecks(pm)) server else null,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        tap(Tool.FACE_CHECKS.title)
        tap("Taken by Sam Supervisor")
    }

    @Test
    fun theFramePassesTheAdminsApproveSwitch_off() {
        throughTheFrame(AppSettings.DEFAULTS)
        shown(FaceQueue.APPROVE_OFF)
        absent(FaceQueue.SEE_PHOTO)
        absent("Yes, it is")
    }

    @Test
    fun theFramePassesTheAdminsApproveSwitch_on() {
        throughTheFrame(AppSettings.DEFAULTS.with(AppSettings.FACE_APPROVE_ON_PHONE, true)!!)
        shown(FaceQueue.PHOTO_FIRST)
        absent(FaceQueue.APPROVE_OFF)
        shown("Yes, it is Worker Two")
    }

    /** Q9, Q10 (S10): Approve waits for the photo; "See photo" asks `face_queue_photo`, shows it in memory, then Approve goes. */
    @Test
    fun q10_approveWaitsForThePhotoOpenedOnThisPage() {
        streamedQueue()
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.PHOTO_FIRST)
        absent("web")
        tap("Yes, it is Worker Two")
        compose.waitForIdle()
        assertEquals("not enabled before the photo: nothing sent", 0, sent.size)
        assertEquals(0, signed.size)
        tap(FaceQueue.SEE_PHOTO)
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this team photo")).fetchSemanticsNodes().isNotEmpty() }
        assertEquals(listOf(FaceQueue.PHOTO to mapOf<String, String?>("name" to "FFC-1")), photoAsks.toList())
        absent(FaceQueue.PHOTO_FIRST)
        tap("Yes, it is Worker Two")
        shown("Saved. Worker Two is marked present for this shift.")
        assertEquals(FaceQueue.RESOLVE, sent.single().method)
    }

    /** Q9: the photo goes with the page: opened again, it must be opened again before approving. */
    @Test
    fun q9_thePhotoIsGoneWhenThePageGoes() {
        streamedQueue()
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        tap(FaceQueue.SEE_PHOTO)
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this team photo")).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription("Back").performClick()
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.SEE_PHOTO)
        shown(FaceQueue.PHOTO_FIRST)
        assertEquals(0, compose.onAllNodes(androidx.compose.ui.test.hasContentDescription("The photo of this team photo")).fetchSemanticsNodes().size)
    }

    /** Q11: a refused photo is said in plain words, and Approve stays waiting. */
    @Test
    fun q11_aLimitedPhotoIsSaidAndApproveStillWaits() {
        streamedQueue()
        photoAnswer = null to Reply.Answer(429, "Too many requests", mapOf("code" to "limit_reached"))
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        tap(FaceQueue.SEE_PHOTO)
        shown(FaceQueue.PHOTO_LIMIT)
        shown(FaceQueue.PHOTO_FIRST)
        tap("Yes, it is Worker Two")
        compose.waitForIdle()
        assertEquals(0, sent.size)
    }

    /** Q9: with approving switched off the photo is not offered (the server would refuse `approve_off`). */
    @Test
    fun q9_theSwitchOffOffersNoPhoto() {
        streamedQueue()
        show(approveOnPhone = false)
        tap("Taken by Sam Supervisor")
        shown(FaceQueue.APPROVE_OFF)
        absent(FaceQueue.SEE_PHOTO)
        assertEquals(0, photoAsks.size)
    }

    /** SD13 (cleanup 3.62 a): opened again while the outbox keeps its signed decision: said so, no button. */
    @Test
    fun sd13_aCaptureWhoseDecisionTheOutboxKeepsOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "pm@example.com" } }
        try {
            assertTrue(box.keepDecision(FaceQueue.REJECT, mapOf("name" to "FFC-1", "reason" to "Not him.", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            show(approveOnPhone = true)
            tap("Taken by Sam Supervisor")
            shown(com.example.erp.core.SignedDecision.KEPT)
            absent("Yes, it is")
            absent("Reject")
            assertEquals(0, sent.size)
            // Opus review 4: the outbox finished it while the page is open: back to the list, read again.
            val before = reads.count { it.first == FaceQueue.PENDING }
            box.forget()
            waitFor("Team photos to check")
            compose.waitUntil(WAIT_MS) { reads.count { it.first == FaceQueue.PENDING } > before }
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
            absent("Yes, it is")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Q9 (Opus review 3): the photo is decoded in memory only, and a picture made to fill the memory is refused unread. */
    @Test
    fun q9_aDecompressionBombOrGarbageIsNoPicture() {
        assertTrue("a real small picture decodes", ServerAttendance.decoded(png()) != null)
        assertEquals("garbage", null, ServerAttendance.decoded("not a picture at all".toByteArray()))
        assertEquals("nothing", null, ServerAttendance.decoded(ByteArray(0)))
        // A PNG whose header claims 100,000 x 100,000 pixels (10 gigapixels): refused from its bounds, never decoded.
        assertEquals("a decompression bomb", null, ServerAttendance.decoded(bombPng(100_000, 100_000)))
    }

    /** A PNG signature and a valid IHDR chunk claiming [w] x [h], then an empty IDAT and IEND: only the header is real. */
    private fun bombPng(w: Int, h: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val data = java.io.DataOutputStream(out)
        out.write(byteArrayOf(0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte(), 0x0D, 0x0A, 0x1A, 0x0A))
        fun chunk(type: String, body: ByteArray) {
            data.writeInt(body.size)
            val typed = type.toByteArray(Charsets.US_ASCII) + body
            data.write(typed)
            data.writeInt(java.util.zip.CRC32().apply { update(typed) }.value.toInt())
        }
        val ihdr = java.nio.ByteBuffer.allocate(13).putInt(w).putInt(h).put(8).put(6).put(0).put(0).put(0).array()
        chunk("IHDR", ihdr)
        chunk("IDAT", java.util.zip.Deflater().run { setInput(ByteArray(64)); finish(); ByteArray(128).let { it.copyOf(deflate(it)) } })
        chunk("IEND", ByteArray(0))
        return out.toByteArray()
    }

    /** Q11 (Opus review 5): the photo refused `approve_off`: as a refused approval, the settings are read again and Approve goes. */
    @Test
    fun q11_aPhotoRefusedApproveOffSwitchesApprovingOff() {
        streamedQueue()
        photoAnswer = null to Reply.Answer(403, "Switched off", mapOf("code" to "approve_off"))
        show(approveOnPhone = true)
        tap("Taken by Sam Supervisor")
        tap(FaceQueue.SEE_PHOTO)
        shown(FaceQueue.APPROVE_OFF)
        compose.waitUntil(WAIT_MS) { stale.get() == 1 }
        absent("Yes, it is")
        absent(FaceQueue.SEE_PHOTO)
        shown("Reject")
    }

    /** Opus recheck 3: this page sent it, the outbox kept it, the outbox finished it while the page is open: the list, read again. */
    @Test
    fun sd13_aDecisionThisPageSentAndTheOutboxFinishedLeadsBackToAFreshList() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            beforeAnswer = { method, args -> assertTrue(box.keepDecision(method, args, args["request_id"]!!, "eyJ1Ijoi.MEUCIQ")) } // in the outbox before the page has its answer, as Account does
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            show()
            tap("Taken by Sam Supervisor")
            reason("Not this worker.")
            tap("Reject")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().size == 1 }
            val before = reads.count { it.first == FaceQueue.PENDING }
            box.forget()
            waitFor("Team photos to check")
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Team").fetchSemanticsNodes(); reads.count { it.first == FaceQueue.PENDING } > before }
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
            assertEquals("never sent again from the page", 1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** The page's own decision, held by the outbox for a moment after a `busy`: its result stays on the page until Back. */
    @Test
    fun aDecisionAnsweredBusyFirstStillSaysItsResult() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        show()
        tap("Taken by Sam Supervisor")
        reason("Not this worker.")
        tap("Reject")
        busy.finish()
        shown(FaceQueue.REJECTED)
        shown("Back to the list")
        assertEquals(1, sent.size)
        // A later hold that ends still leads back to the list, read again.
        val before = reads.count { it.first == FaceQueue.PENDING }
        busy.laterHold(sent[0].method, sent[0].args)
        waitFor("Team photos to check")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Team").fetchSemanticsNodes(); reads.count { it.first == FaceQueue.PENDING } > before }
        absent(FaceQueue.REJECTED)
    }

    /** The page's own answer is "kept", but the outbox finished it before the page was drawn with the hold: the list, read again. */
    @Test
    fun aKeptDecisionTheOutboxFinishedUnseenLeadsBackToAFreshList() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        answers += Reply.NoConnection("timeout", sent = true, kept = true)
        show()
        tap("Taken by Sam Supervisor")
        reason("Not this worker.")
        tap("Reject")
        val before = reads.count { it.first == FaceQueue.PENDING }
        busy.finish()
        waitFor("Team photos to check")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Team").fetchSemanticsNodes(); reads.count { it.first == FaceQueue.PENDING } > before }
        absent(com.example.erp.core.SignedDecision.KEPT)
        assertEquals(1, sent.size)
    }
}
