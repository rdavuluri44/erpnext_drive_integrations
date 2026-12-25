package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ApplicationProvider
import com.example.erp.core.About
import com.example.erp.core.FaceQueue
import com.example.erp.core.FaceRegistration
import com.example.erp.core.FaceWork
import com.example.erp.core.Palettes
import com.example.erp.core.Part
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * b128: what waits in Faces to check reaches the bar's Inbox number, Cockpit's green card and Inbox (counts only, each
 * leading to Faces to check); an alert about a face opens Faces to check; an approver sees an entry's photo on request.
 * Synthetic rows only.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class FacesInInboxTest {
    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    // One registration the person may decide, one they may not; two team photos by others, one by the person: 1 + 2.
    private val registrations = """[{"employee": "EMP-1", "employee_name": "Worker One", "site": "S1", "registered_by": "sup@example.com", "may_decide": true, "kind": "first", "version": "v1"},
        {"employee": "EMP-4", "employee_name": "Worker Four", "site": "S1", "registered_by": "pm@example.com", "may_decide": false, "kind": "first", "version": "v2"}]"""
    private fun capture(name: String, by: String) = """{"name": "$name", "state": "Needs review", "site": "S1", "shift": "Morning", "attendance_date": "2026-12-03", "captured_by": "$by",
        "captured_at": "2026-12-03 08:20:00", "captured_offline": 0, "photo": null, "suggested_employee": null, "can_approve": false}"""
    private val queue = "[${capture("FFC-1", "sup@example.com")}, ${capture("FFC-2", "eng@example.com")}, ${capture("FFC-3", "pm@example.com")}]"

    private val reader = Transport { method, _, _ ->
        when (method) {
            FaceRegistration.PENDING -> Reply.Answer(200, fields = mapOf("registrations" to registrations))
            FaceQueue.PENDING -> Reply.Answer(200, fields = mapOf("value" to queue))
            else -> when (method.substringAfterLast('.')) {
                "bootstrap" -> Reply.Answer(200, fields = mapOf("user" to "pm@example.com", "employee" to "ME", "check_in_sites" to "[]",
                    "sites" to """[{"name": "S1", "label": "Site One", "approver": true, "shifts": [], "assets": []}]"""))
                "my_attendance", "my_records", "team_requests" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
                // One attendance approval and the server's row of the first face registration (P290): counted once.
                "waiting" -> Reply.Answer(200, fields = mapOf("items" to
                    """[{"mark": "0123456789abcdef0123456789abcdef", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "E1", "waiting_since": "2026-12-03 08:00:00"},
                    {"mark": "fedcba9876543210fedcba9876543210", "reason": "approval", "about": "face", "doctype": "Field Face Enrolment", "docname": "FE-1", "waiting_since": "2026-12-03 08:10:00"}]"""))
                else -> Reply.NoConnection("test")
            }
        }
    }
    private val none = Transport { _, _, _ -> Reply.NoConnection("test") }

    /** b120 with b128: the connection, and the arrivals the frame is told of. */
    @Volatile
    private var connected = true
    private var changed by mutableStateOf(0)

    /** Set: without a connection Inbox's `waiting` answers only once Faces to check has answered (the faces first). */
    @Volatile
    private var facesFirst: java.util.concurrent.CountDownLatch? = null

    /** b120: past the offline hours (the kept copies' and the frame's own check). */
    @Volatile
    private var hiddenNow = false
    /** Set: Faces to check alone has no connection (Inbox still reads live). */
    @Volatile
    private var facesDown = false

    /** Set: Faces to check answers only after Inbox's live answer (its last call) and a moment for the frame to take it. */
    @Volatile
    private var inboxFirst: java.util.concurrent.CountDownLatch? = null
    private val online = Transport { method, args, id ->
        if (connected) return@Transport reader.call(method, args, id).also { if (method.endsWith(".team_requests")) inboxFirst?.countDown() }
        if (method.endsWith(".waiting")) facesFirst?.await(10, java.util.concurrent.TimeUnit.SECONDS)
        Reply.NoConnection("test")
    }
    private val facesOnline = Transport { method, args, id ->
        if (facesDown) return@Transport Reply.NoConnection("test")
        inboxFirst?.let { it.await(10, java.util.concurrent.TimeUnit.SECONDS); Thread.sleep(500) }
        online.call(method, args, id).also { if (!connected) facesFirst?.countDown() }
    }

    private fun frame(goTo: Place? = null, goItem: InboxJump? = null) {
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        attendance = ServerAttendance(reader, none, Tracer()), inbox = ServerInbox(reader, none, Tracer()) { null }, faceChecks = ServerFaceChecks(reader, none, Tracer())),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, goTo = goTo, goItem = goItem,
                )
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(10_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun place(place: Place) = compose.onNode(hasText(place.label) and isSelectable())
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    @Test
    fun theSameListAsFacesToCheckCountsOnlyWhatThePersonCanActOn() {
        val read = ServerFaceChecks(reader, none, Tracer()).read() as Part.Shown
        assertEquals(FaceWork(1, 2), FaceWork.of(read.value.registrations, read.value.captures, read.value.me))
    }

    @Test
    fun facesReachTheBarTheGreenCardAndInboxAndEachLeadsToFacesToCheck() {
        frame()
        // The bar: 1 attendance approval + 1 face to confirm + 2 team photos; the list's face row is not counted again.
        compose.waitUntil(10_000) { compose.onAllNodesWithContentDescription("Inbox: 4", useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
        // Cockpit's green card: the same number, the kinds in words, a chip to Faces to check.
        waitFor("4 waiting")
        compose.onNodeWithText("1 face to confirm", substring = true).assertIsDisplayed()
        compose.onNodeWithText("2 team photos to check", substring = true).assertIsDisplayed()
        compose.onNode(hasText("Faces to check") and hasClickAction()).performScrollTo().performClick()
        waitFor("Registrations to confirm")
        // Inbox: one row per kind, with icon and words, each opening Faces to check; the server's face row is not shown twice.
        place(Place.INBOX).performClick()
        waitFor("$FACES_TO_CONFIRM: 1")
        compose.onNodeWithText("$PHOTOS_TO_CHECK: 2").assertIsDisplayed()
        absent("New face to confirm")
        val row = compose.onNode(hasText("$FACES_TO_CONFIRM: 1") and hasClickAction())
        assertTrue("48 dp", row.fetchSemanticsNode().size.height >= with(row.fetchSemanticsNode().layoutInfo.density) { 48.dp.toPx() } - 1)
        row.performClick()
        waitFor("Registrations to confirm")
    }

    /**
     * The owner's b120 joined with b128 (merge of main into P290): the bar's Inbox number counts the faces to check;
     * without a connection that number stays, said "as last read", also when Faces to check answers before Inbox. The
     * faces kept for it are never shown as live (Inbox has no face rows then), and past the offline hours the number
     * goes. With the connection back it is live again.
     */
    @Test
    fun offlineWithFacesWaitingTheBarKeepsTheNumberWithTheFacesAsLastRead() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        OfflineReads.hiddenRule = { hiddenNow }
        Recover.reset()
        Recover.known(true)
        try {
            // As the app: Inbox reads through the kept copies, Faces to check reads live (MainActivity).
            val kept = KeptCopies(app, { "pm@example.com" }, { 1 }, { true }, { hiddenNow }, { System.currentTimeMillis() }).around(online)
            // Made once, outside the content: an arrival recomposes it, and a new server would be another sign-in's.
            val attendance = ServerAttendance(kept, none, Tracer())
            val inboxServer = ServerInbox(kept, none, Tracer()) { null }
            val faceChecks = ServerFaceChecks(facesOnline, none, Tracer())
            compose.setContent {
                ErpTheme(Palettes.LIGHT) {
                    AppFrame(
                        FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                            attendance = attendance, inbox = inboxServer, faceChecks = faceChecks),
                        { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, inboxChanged = changed,
                    )
                }
            }
            fun inbox(says: String) = compose.waitUntil(10_000) { compose.onAllNodesWithContentDescription(says, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
            // Live: 1 attendance approval + 1 face to confirm + 2 team photos.
            inbox("Inbox: 4")
            facesFirst = java.util.concurrent.CountDownLatch(1)
            connected = false
            compose.runOnUiThread { changed += 1 }
            inbox("Inbox: 4, as last read")
            // Cockpit: no faces shown as live.
            absent("face to confirm")
            // Inbox from its kept copy: no face rows, which would look live.
            place(Place.INBOX).performClick()
            waitFor("No connection.")
            absent("$FACES_TO_CONFIRM:")
            absent("$PHOTOS_TO_CHECK:")
            // Past the offline hours: no number, no face rows.
            hiddenNow = true
            compose.mainClock.advanceTimeBy(31_000)
            compose.waitUntil(10_000) { compose.onAllNodesWithContentDescription("Inbox:", substring = true, useUnmergedTree = true).fetchSemanticsNodes().isEmpty() }
            absent("$FACES_TO_CONFIRM:")
            // The connection back, found by the recovery pass alone (no arrival): live again.
            hiddenNow = false
            connected = true
            compose.runOnUiThread { passNow() }
            inbox("Inbox: 4")
        } finally {
            connected = true
            hiddenNow = false
            facesFirst = null
            OfflineReads.hiddenRule = { false }
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
            Session.lock()
            Safe.wipe(app)
            APP_LANES.clear()
        }
    }

    /**
     * Inbox live while Faces to check has no connection: the number keeps the faces last read, drawn "as last read", and
     * Cockpit shows no face chip; when the faces answer again (after Inbox's live answer) the number is live again.
     */
    @Test
    fun aLiveInboxWithTheFacesOfflineIsAsLastReadUntilTheFacesAnswer() {
        val attendance = ServerAttendance(online, none, Tracer())
        val inboxServer = ServerInbox(online, none, Tracer()) { null }
        val faceChecks = ServerFaceChecks(facesOnline, none, Tracer())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        attendance = attendance, inbox = inboxServer, faceChecks = faceChecks),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, inboxChanged = changed,
                )
            }
        }
        fun inbox(says: String) = compose.waitUntil(10_000) { compose.onAllNodesWithContentDescription(says, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty() }
        try {
            inbox("Inbox: 4")
            waitFor("1 face to confirm")
            facesDown = true
            compose.runOnUiThread { changed += 1 }
            inbox("Inbox: 4, as last read")
            absent("face to confirm")
            // The faces answer again, after Inbox's live answer: the mark goes.
            inboxFirst = java.util.concurrent.CountDownLatch(1)
            facesDown = false
            compose.runOnUiThread { changed += 1 }
            inbox("Inbox: 4")
            waitFor("1 face to confirm")
        } finally {
            facesDown = false
            inboxFirst = null
        }
    }

    @Test
    fun anAlertAboutAFaceOpensFacesToCheck() {
        frame(goTo = Place.INBOX, goItem = InboxJump("fedcba9876543210fedcba9876543210", about = About.FACE))
        waitFor("Registrations to confirm")
        // Faces to check itself, not Inbox's list.
        assertTrue(compose.onAllNodesWithText("No team photos wait for you.").fetchSemanticsNodes().isEmpty())
        absent("Attendance to approve")
    }

    /** P290: the HR Head (no site of their own) gets Faces to check for a site's only project manager's first face, and the alert's jump. */
    @Test
    fun anHrHeadGetsTheToolAndTheJumpForASoleProjectManagersFace() {
        val head = com.example.erp.core.Access.facts(mapOf("user" to "head@example.com", "employee" to "E9", "hr" to true, "hr_head" to true))
        assertTrue(com.example.erp.core.Access.faceChecks(head))
        val headReader = Transport { method, _, _ ->
            when (method) {
                FaceRegistration.PENDING -> Reply.Answer(200, fields = mapOf("registrations" to
                    """[{"employee": "EMP-PM", "employee_name": "Only Manager", "site": "qndsirq6it", "site_label": "Site One", "registered_by": "hrexec@example.com", "may_decide": true, "kind": "first", "version": "v1"}]"""))
                FaceQueue.PENDING -> throw AssertionError("an HR Head has no team photo queue")
                else -> when (method.substringAfterLast('.')) {
                    "bootstrap" -> Reply.Answer(200, fields = mapOf("user" to "head@example.com", "employee" to "E9", "hr" to "true", "hr_head" to "true", "check_in_sites" to "[]", "sites" to "[]"))
                    "waiting" -> Reply.Answer(200, fields = mapOf("items" to
                        """[{"mark": "fedcba9876543210fedcba9876543210", "reason": "approval", "about": "face", "doctype": "Field Face Enrolment", "docname": "EMP-PM", "waiting_since": "2026-12-03 08:10:00"}]"""))
                    else -> Reply.Answer(200, fields = mapOf("value" to "[]"))
                }
            }
        }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = true, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        attendance = ServerAttendance(headReader, none, Tracer()), inbox = ServerInbox(headReader, none, Tracer()) { null },
                        faceChecks = if (com.example.erp.core.Access.faceChecks(head)) ServerFaceChecks(headReader, none, Tracer()) else null),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = Place.INBOX, goItem = InboxJump("fedcba9876543210fedcba9876543210", about = About.FACE),
                )
            }
        }
        waitFor("Registrations to confirm")
        waitFor("Only Manager")
        // The site by its name, never its ID; no team photos part for someone who has none (Opus recheck).
        waitFor("Site One")
        absent("qndsirq6it")
        absent("Team photos to check")
        absent("team photos")
        waitFor("Confirm new face registrations. Each decision needs your fingerprint.")
    }

    @Test
    fun zeroHidesTheRowsAndSomeShowsOnlyThoseWithSomething() {
        var opened = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.foundation.layout.Column { FaceRows(FaceWork(0, 0)) { opened++ }; FaceRows(FaceWork(0, 3)) { opened++ } } } }
        absent(FACES_TO_CONFIRM)
        compose.onNodeWithText("$PHOTOS_TO_CHECK: 3").assertIsDisplayed()
        compose.onNodeWithText("Waiting", substring = true).assertIsDisplayed()
        compose.onNode(hasText("$PHOTOS_TO_CHECK: 3") and hasClickAction()).performClick()
        assertEquals(1, opened)
    }

    @Test
    fun anEntrysPhotoLoadsOnlyOnRequestAndAFailureSaysSoInWords() {
        val asked = CopyOnWriteArrayList<String>()
        var answer: ImageBitmap? = null
        val context = ApplicationProvider.getApplicationContext<android.content.Context>()
        fun files() = listOf(context.filesDir, context.cacheDir).flatMap { it.walkTopDown().filter(File::isFile).map { f -> f.path }.toList() }.toSet()
        val before = files()
        compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.foundation.layout.Column { EntryPhoto("E1", hasPhoto = true) { name, done -> asked += name; done(answer) } } } }
        assertTrue("nothing asked before the tap", asked.isEmpty())
        compose.onNode(hasText("Show the photo") and hasClickAction()).performClick()
        compose.onNodeWithText("The photo could not be loaded.").assertIsDisplayed()
        answer = ImageBitmap(4, 4)
        compose.onNode(hasText("Show the photo") and hasClickAction()).performClick()
        compose.onNodeWithContentDescription("The photo of this entry").assertIsDisplayed()
        assertEquals(listOf("E1", "E1"), asked.toList())
        assertEquals("no file written", before, files())
    }

    @Test
    fun anEntryWithoutAPhotoSaysSoAndAsksNothing() {
        val asked = CopyOnWriteArrayList<String>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.foundation.layout.Column { EntryPhoto("E1", hasPhoto = false) { name, done -> asked += name; done(null) } } } }
        compose.onNodeWithText("No photo was kept.").assertIsDisplayed()
        absent("Show the photo")
        assertTrue(asked.isEmpty())
    }

    @Test
    fun theApproverSeesTheEntrysPhotoOnRequestBeforeDeciding() {
        val pictures = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
        val entryReader = Transport { method, args, _ ->
            when (method) {
                com.example.erp.core.Approvals.WAITING -> Reply.Answer(200, fields = mapOf("items" to
                    """[{"mark": "0123456789abcdef0123456789abcdef", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "FAE-2", "waiting_since": "2026-12-01 08:00:00"}]"""))
                com.example.erp.core.Approvals.ENTRY -> Reply.Answer(200, fields = mapOf("name" to "FAE-2", "employee_name" to "Worker Two", "site" to "SITE-A", "attendance_date" to "2026-12-01",
                    "shift" to "SHIFT-DAY", "attendance_status" to "Present", "state" to "Submitted", "revision" to "3", "can_review" to "true", "can_verify" to "false",
                    "check_in_time" to "2026-12-01 08:52:00", "photo" to "/private/files/entry-FAE-2.jpg"))
                ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "pm@example.com", "sites" to "[]"))
                else -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            }
        }
        // The server refuses the picture here (null): the page says so in words; the photo is never kept.
        val server = ServerInbox(entryReader, none, Tracer(), picture = { method, args -> pictures += method to args; null }) { null }
        compose.setContent { ErpTheme(Palettes.LIGHT) { ServerInboxScreen(server, { _, done -> done(true, null) }) } }
        waitFor("Attendance to approve")
        compose.onNode(hasText("Attendance to approve") and hasClickAction()).performClick()
        waitFor("Worker Two")
        assertTrue("nothing asked before the tap", pictures.isEmpty())
        compose.onNode(hasText("Show the photo") and hasClickAction()).performScrollTo().performClick()
        waitFor("The photo could not be loaded.")
        assertEquals(listOf(ServerAttendance.ENTRY_PHOTO to mapOf<String, String?>("name" to "FAE-2")), pictures.toList())
        // Before the decision: the photo's place comes above "I have looked".
        val photoY = compose.onNodeWithText("Show the photo").fetchSemanticsNode().positionInRoot.y
        val lookedY = compose.onNodeWithText("I have looked at everything above").fetchSemanticsNode().positionInRoot.y
        assertTrue(photoY < lookedY)
    }

    /** b129: a face row the person asked to be reminded of waits under "Reminding later" and opens Faces to check. */
    @Test
    fun aRemindedFaceRowOpensFacesToCheck() {
        var opened = 0
        val face = "fedcba9876543210fedcba9876543210"
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                ServerInboxScreen(ServerInbox(reader, none, Tracer()) { null }, { _, done -> done(true, null) }, onFaceChecks = { opened++ },
                    reminders = Reminders(read = { mapOf(face to com.example.erp.core.Snooze(face, System.currentTimeMillis() + 3_600_000L)) }))
            }
        }
        waitFor("Reminding later")
        waitFor("New face to confirm")
        compose.onNode(hasText("Decide now") and hasClickAction()).performScrollTo().performClick()
        assertEquals(1, opened)
    }
}
