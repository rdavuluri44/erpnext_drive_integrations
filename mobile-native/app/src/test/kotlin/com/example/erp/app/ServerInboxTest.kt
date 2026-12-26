package com.example.erp.app

import android.content.Intent
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import com.example.erp.core.About
import com.example.erp.core.AlertAction
import com.example.erp.core.AlertState
import com.example.erp.core.Alerts
import com.example.erp.core.Approvals
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Slot
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import kotlinx.coroutines.launch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The real Inbox of a real build against a pretend server (plan `inbox-plan.md`; rows of the path table in core
 * `Approvals`): an alert's tap opens that item's detail, the decision is signed with the fingerprint and sent once
 * with one request ID, a lost answer is resent with the same ID, and every kind the server cannot open offers the web.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerInboxTest {
    private companion object {
        /** The longest wait for a real condition; each wait ends as soon as its condition holds (a full checkAll is busy). */
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val approve = "0123456789abcdef0123456789abcdef"
    private val verify = "11111111111111111111111111111111"
    private val payment = "22222222222222222222222222222222"
    private val fresh = "44444444444444444444444444444444"
    private val incident = "55555555555555555555555555555555"

    /** Set: an away-day incident waits too (P173). */
    @Volatile
    private var incidentWaits = false

    /** AD3: an attendance exception waits too. */
    @Volatile
    private var exceptionWaits = false
    private val exception = "abababababababababababababababab"
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true

    /** Set: the fingerprint question stays open until the test answers it. */
    private var holdFingerprint = false
    private var held: ((Boolean, String?) -> Unit)? = null
    private var webOpened = 0

    private val opened = mutableListOf<WaitingItem>()

    private class Call(val method: String, val args: Map<String, String?>)

    // The pretend server is called from the app's reading threads, two at once (the entry and the sites' names are
    // read side by side): its logs must take concurrent writes and be read safely from the test (a plain list lost a
    // read under load, and a4 waited for ever; review, 1 Dec).
    private val read = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val sent = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val answers = java.util.concurrent.ConcurrentLinkedQueue<Reply>()

    /** b137 (G5): `request_status`' answers in turn; none queued: the request never arrived. */
    private val statuses = java.util.concurrent.ConcurrentLinkedQueue<Reply>()

    /** Set: `request_status` answers only once this opens. */
    @Volatile
    private var statusHeld: java.util.concurrent.CountDownLatch? = null
    @Volatile
    private var listReply: Reply? = null

    /** The server has a new approval from the second reading of the list on (an alert just rang for it). */
    @Volatile
    private var newOneFromRead: Int? = null

    @Volatile
    private var revision: Int? = 3

    /** F5 (P316): the contract `bootstrap` names; null: none (the Why at Reject is not offered). */
    @Volatile
    private var bootContract: String? = null

    /** P184: a number check the project manager verifies in person waits in `waiting` (PNC-7). */
    @Volatile
    private var numberWaits = false
    private val numberCheck = "77777777777777777777777777777777"

    /** 4.5 (ead47fb): HR's days wait in `waiting` once each, with reason `hr_confirm` (FAE-8, FAE-9). */
    @Volatile
    private var hrWaiting = false

    /** Set: the answer to `hr_confirmations` (null: the two rows). */
    @Volatile
    private var hrReply: Reply? = null

    private fun row(mark: String, reason: String, doctype: String, name: String, about: String) =
        """{"mark": "$mark", "reason": "$reason", "about": "$about", "doctype": "$doctype", "docname": "$name", "waiting_since": "2026-12-01 08:00:00", "deadline": null}"""

    /** Set: a phone sign-up waits too (P82). */
    @Volatile
    private var signupWaits = false
    private val signup = "5".repeat(32)

    private fun items(withNew: Boolean) = "[" + listOfNotNull(
        row(approve, "approval", Approvals.ATTENDANCE, "FAE-2", "attendance"),
        row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance"),
        row(payment, "approval", "Payment Entry", "ACC-PAY-0001", "payment"),
        row(fresh, "approval", Approvals.ATTENDANCE, "FAE-4", "attendance").takeIf { withNew },
        row(incident, "approval", Approvals.PRESENCE, "PI-7", "presence").takeIf { incidentWaits },
        row(exception, "review", Approvals.EXCEPTION, "FAX-7", "attendance").takeIf { exceptionWaits },
        row(numberCheck, "verify", Approvals.NUMBER_CHECK, "PNC-7", "number").takeIf { numberWaits },
        row(signup, "approval", com.example.erp.core.SignupChecks.DOCTYPE, "PSR-1", "signup").takeIf { signupWaits },
        row("88888888888888888888888888888888", Approvals.HR_REASON, Approvals.ATTENDANCE, "FAE-8", "attendance").takeIf { hrWaiting },
        row("99999999999999999999999999999999", Approvals.HR_REASON, Approvals.ATTENDANCE, "FAE-9", "attendance").takeIf { hrWaiting },
    ).joinToString(",") + "]"

    private val sites = """[{"name": "SITE-A", "label": "Site A", "supervisor": false, "approver": true, "verifier": true, "shift_now": null, "assets": [],
        "shifts": [{"name": "SHIFT-DAY", "label": "Day", "start": "08:00", "end": "20:00", "attendance_date": "2026-12-01"}]}]"""

    private fun entry(name: String, worker: String, review: Boolean, verifies: Boolean, revision: Int?) = Reply.Answer(
        200,
        fields = mapOf(
            "name" to name, "employee_name" to worker, "site" to "SITE-A", "attendance_date" to "2026-12-01", "shift" to "SHIFT-DAY",
            "attendance_status" to "Present", "state" to if (verifies) "Pending Verification" else "Submitted", "revision" to revision?.toString(),
            "can_review" to "$review", "can_verify" to "$verifies", "check_in_time" to "2026-12-01 08:52:00",
        ),
    )

    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            Approvals.WAITING -> run { duringWaiting?.invoke(); listReply } ?: Reply.Answer(200, fields = mapOf("items" to items(newOneFromRead?.let { n -> read.count { it.method == Approvals.WAITING } >= n } == true), "count" to "3"))
            Approvals.ENTRY -> when (args["name"]) {
                "FAE-2" -> entry("FAE-2", "Worker Two", review = true, verifies = false, revision = revision)
                "FAE-3" -> entry("FAE-3", "Worker Three", review = false, verifies = true, revision = 5)
                "FAE-4" -> entry("FAE-4", "Worker Four", review = true, verifies = false, revision = 1)
                "FAE-5" -> entry("FAE-5", "Worker Five", review = true, verifies = false, revision = 1)
                "FAE-8" -> Reply.Answer(200, fields = entry("FAE-8", "PM Eight", review = false, verifies = false, revision = 6).fields +
                    mapOf("state" to "Approved", "checkout_outside_fence" to "1", "check_out_time" to "2026-12-01 18:00:00"))
                "FAE-9" -> Reply.Answer(200, fields = entry("FAE-9", "PM Nine", review = false, verifies = false, revision = 2).fields + mapOf("outside_fence" to "1"))
                else -> Reply.Answer(404)
            }
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("user" to "pm@example.com", "sites" to sites, "contract" to bootContract))
            // b72: the site's sheet as this repo's `approvals` sends it: some warning fields are missing.
            com.example.erp.core.SheetReview.APPROVALS -> Reply.Answer(200, fields = mapOf("value" to (sheetRows ?: """[{"name": "FAE-2", "employee_name": "Worker Two", "site": "SITE-A",
                "state": "Submitted", "attendance_date": "2026-12-01", "shift": "SHIFT-DAY", "attendance_status": "Present", "revision": 3, "can_review": true,
                "location_missing": 0, "face_chosen_by": null}]""")))
            com.example.erp.core.Exceptions.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            com.example.erp.core.Exceptions.DETAIL -> Reply.Answer(200, fields = mapOf(
                "name" to "FAX-7", "kind" to "Rejection", "opened_at" to "2026-12-02 09:00:00", "site" to "Site A", "entry" to "FAE-7", "employee_name" to "Worker Seven",
                "attendance_date" to "2026-12-01", "state" to "Open", "revision" to "1", "can_review" to "true", "days_open" to "1", "causes" to """["Supervisor", "Other"]""",
            ))
            com.example.erp.core.Presence.LIST -> Reply.Answer(200, fields = mapOf("value" to
                """[{"name": "PI-7", "user": "worker@example.com", "employee": "EMP-7", "site": "Site A", "day": "2026-12-01", "why": "absent", "state": "Open", "version": "v1"}]"""))
            // P118: the payment's details (ServerApprovalsTest covers them).
            com.example.erp.core.Requests.STATUS -> statuses.also { statusHeld?.await(60, java.util.concurrent.TimeUnit.SECONDS) }.poll() ?: Reply.Answer(200, fields = mapOf("request_id" to args["request_id"], "received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]"))
            com.example.erp.core.NumberCheck.STATUS -> Reply.Answer(200, fields = mapOf("state" to "none", "number_verified" to "false", "tries_left" to "5", "in_person" to "false"))
            com.example.erp.core.NumberCheck.PENDING -> Reply.Answer(200, fields = mapOf("items" to """[{"user": "worker@example.com", "employee": "EMP-7", "person_name": "Worker Seven", "number": "+919999999999", "check": "PNC-7"}]"""))
            com.example.erp.core.OtherApprovals.LIST -> Reply.Answer(200, fields = mapOf("items" to "[]", "more" to "false", "next" to null))
            // P183: what the person's computer sent to this phone (a server without the call answers 404: none).
            Approvals.PHONE_PENDING -> run { pendingHold?.await(20, java.util.concurrent.TimeUnit.SECONDS); pendingReply } ?: Reply.Answer(404)
            com.example.erp.core.SignupChecks.DETAIL -> Reply.Answer(200, fields = mapOf("name" to "PSR-1", "state" to "Waiting", "version" to "s1", "actions" to """["approve"]""", "person_name" to "New Person"))
            // P183: the payment's own page, when a test wants it to load.
            com.example.erp.core.OtherApprovals.ONE -> if (paymentOpens && args["name"] == "ACC-PAY-0001") Reply.Answer(200, fields = mapOf(
                "doctype" to "Payment Entry", "name" to "ACC-PAY-0001", "path" to "/desk/x/ACC-PAY-0001", "about" to "payment", "title" to "Title of the payment", "state" to "Pending",
                "version" to "2026-12-01 08:00:00.000001", "sent_by" to """{"user": "eng@example.com", "name": "A. Example"}""", "since" to "2026-12-02 08:00:00.000001",
                "amount" to "150000.00", "currency" to "INR", "actions" to """["Approve", "Reject"]""", "own" to "false", "others" to "[]",
            )) else Reply.Answer(404)
            Approvals.HR_CONFIRMATIONS -> hrReply ?: Reply.Answer(200, fields = mapOf("value" to
                """[{"name": "FAE-8", "employee": "E8", "employee_name": "PM Eight", "site": "SITE-A", "state": "Approved", "check_in_time": "2026-12-01 08:00:00",
                "check_out_time": "2026-12-01 18:00:00", "checkout_outside_fence": 1, "checkout_only": true, "can_confirm": true, "revision": 6},
                {"name": "FAE-9", "employee": "E9", "employee_name": "PM Nine", "site": "SITE-A", "state": "Submitted", "check_in_time": "2026-12-01 07:00:00",
                "outside_fence": 1, "checkout_only": false, "can_confirm": true, "revision": 2},
                {"name": "FAE-10", "employee": "E10", "employee_name": "My Own Day", "site": "SITE-A", "state": "Submitted", "check_in_time": "2026-12-01 07:30:00",
                "outside_fence": 1, "checkout_only": false, "can_confirm": false, "revision": 1}]"""))
            // R8: team requests (null: a server without the call, 404: none).
            com.example.erp.core.TeamDecisions.LIST -> teamReply ?: Reply.Answer(200, fields = mapOf("value" to "[]"))
            // P325: the notices that only inform (null: a server without them, 404).
            com.example.erp.core.Notices.ITEMS -> noticesReply ?: Reply.Answer(404)
            // P24: the worker's own cancelled day.
            com.example.erp.core.ApprovedDays.CANCELLED_DAY -> cancelledReply
            else -> Reply.Answer(404)
        }
    }

    /** The site's sheet with every warning field; null: the older server's one row. */
    @Volatile
    private var sheetRows: String? = null

    /** Worker Two, ready at [revision], and Worker Four, who has a warning; [five]: Worker Five too, with one, to open for another reading. */
    private fun readyAndWarned(revision: Int, without: String = "", five: Boolean = false) = listOfNotNull(Triple("FAE-2", "Worker Two", revision), Triple("FAE-4", "Worker Four", 1), Triple("FAE-5", "Worker Five", 1).takeIf { five }).filter { it.first != without }.joinToString(",", "[", "]") { (name, worker, rev) ->
        """{"name": "$name", "employee_name": "$worker", "site": "SITE-A", "state": "Submitted", "attendance_date": "2026-12-01", "shift": "SHIFT-DAY",
            "attendance_status": "Present", "revision": $rev, "can_review": true""" +
            com.example.erp.core.SheetReview.WARNING_FIELDS.joinToString("") { """, "$it": ${if (name != "FAE-2" && it == "location_missing") 1 else 0}""" }.replace(""""face_chosen_by": 0""", """"face_chosen_by": null""").replace(""""hand_photo_check": 0""", """"hand_photo_check": null""") + "}"
    }

    /** S22: the sheet's list scrolled to its end, so its button may be used. */
    private fun toEnd() {
        val lists = compose.onAllNodes(androidx.compose.ui.test.hasScrollAction())
        for (i in lists.fetchSemanticsNodes().indices) lists[i].performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.ScrollBy) { it(0f, 1_000_000f) }
        compose.waitForIdle()
    }

    /** The sheet open, Worker Two rejected, Worker Four's own page opened; [meanwhile]; then Back to the sheet. */
    private fun rejectThenOpenTheWarnedOne(meanwhile: () -> Unit = {}) {
        signedContract = "0d1b73eaf3e8"
        sheetRows = readyAndWarned(3)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Approve a site's attendance")
        tap("Approve a site's attendance")
        waitFor("Ready to approve")
        reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[1]).performClick() // the warned one comes first
        waitFor("Will be rejected")
        tap("Open Worker Four")
        waitFor("I have looked at everything above")
        absent("Will be rejected")
        meanwhile()
        val reads = read.count { it.method == com.example.erp.core.SheetReview.APPROVALS }
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitUntil(WAIT_MS) { read.count { it.method == com.example.erp.core.SheetReview.APPROVALS } > reads }
        waitFor("Look at these first")
    }

    /** S18: the sheet is off the screen while a worker's own page is open; the Reject chosen before is still there after it. */
    @Test
    fun s18_aRejectIsStillChosenAfterAnotherWorkersOwnPage() {
        rejectThenOpenTheWarnedOne()
        shown("Will be rejected")
        absent("Will be approved")
        toEnd()
        tap("Reject 1 with your fingerprint")
        waitSent(1)
        assertEquals("""[{"name":"FAE-2","revision":3,"decision":"Reject"}]""", sent.single().args["names"])
        assertEquals("Site A: reject 1 (Worker Two)", signed.single())
    }

    /** S18: the rejected entry changed meanwhile: said on its row, not approved in the step; rejected again it goes with its new revision. */
    @Test
    fun s18_aRejectedEntryThatChangedIsNeverApprovedInTheStep() {
        rejectThenOpenTheWarnedOne { sheetRows = readyAndWarned(4) }
        shown(Approvals.CHANGED)
        absent("Will be approved")
        absent("with your fingerprint")
        reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick()
        waitFor("Will be rejected")
        absent(Approvals.CHANGED)
        toEnd()
        tap("Reject 1 with your fingerprint")
        waitSent(1)
        assertEquals("""[{"name":"FAE-2","revision":4,"decision":"Reject"}]""", sent.single().args["names"])
    }

    /** S20: someone else decided the rejected worker meanwhile: named with the sentence; nothing is left to send. */
    @Test
    fun s20_aRejectedWorkerDecidedBySomeoneElseIsNamed() {
        rejectThenOpenTheWarnedOne { sheetRows = readyAndWarned(3, without = "FAE-2") }
        shown("Worker Two")
        shown(Approvals.CHANGED)
        absent("with your fingerprint")
    }

    /** Worker Four rejected in the sheet, then approved on the own page, answered with [answer]; back on the sheet with [then], where the entry is gone. */
    private fun rejectThenDecideOnTheOwnPage(answer: Reply, then: String = readyAndWarned(3, without = "FAE-4"), back: () -> Unit = ::backToTheList) {
        signedContract = "0d1b73eaf3e8"
        sheetRows = readyAndWarned(3, five = "FAE-5" in then)
        answers += answer
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Approve a site's attendance")
        tap("Approve a site's attendance")
        waitFor("Ready to approve")
        reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick() // the warned one
        waitFor("Will be rejected")
        tap("Open Worker Four")
        waitFor("I have looked at everything above")
        tap("I have looked at everything above")
        tap("Approve with your fingerprint")
        waitSent(1)
        sheetRows = then
        back()
        waitFor("Ready to approve")
    }

    /** Another reading of the sheet, now with [rows]: Worker Five's own page opened and left. */
    private fun readAgainWith(rows: String) {
        tap("Open Worker Five")
        waitFor("I have looked at everything above")
        sheetRows = rows
        val reads = read.count { it.method == com.example.erp.core.SheetReview.APPROVALS }
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitUntil(WAIT_MS) { read.count { it.method == com.example.erp.core.SheetReview.APPROVALS } > reads }
        waitFor("Ready to approve")
    }

    /**
     * S21 (the Opus review of f9a3780f): the approval kept on the phone, the worker still in the list: shown as kept, not
     * rejected by the step; sent by the outbox and gone at the next reading, it is not called someone else's work.
     */
    @Test
    fun s21_aWorkerWithAKeptDecisionStaysOutOfTheStep() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "pm@example.com" } }
        try {
            // Another decision kept already: its line at the bottom takes room on this small screen.
            assertTrue(box.keepDecision(Approvals.REVIEW, mapOf("name" to "FAE-9", "decision" to "Approve", "revision" to "1", "request_id" to "req-0"), "req-0", "eyJ1Ijoi.MEUCIQ"))
            onSent = { if (it.method == Approvals.REVIEW) box.keepDecision(it.method, it.args, it.args["request_id"]!!, "eyJ1Ijoi.MEUCIQ") }
            rejectThenDecideOnTheOwnPage(Reply.NoConnection("timeout", sent = true, kept = true), then = readyAndWarned(3, five = true))
            shown("Worker Four")
            shown(com.example.erp.core.SignedDecision.KEPT)
            absent("Will be rejected")
            absent("Open Worker Four")
            absent(Approvals.CHANGED)
            box.forget()
            readAgainWith(readyAndWarned(3, without = "FAE-4", five = true))
            absent("Worker Four")
            absent(Approvals.CHANGED)
            toEnd()
            tap("Approve 1 with your fingerprint")
            waitSent(2)
            assertEquals("""[{"name":"FAE-2","revision":3,"decision":"Approve"}]""", sent.last().args["names"])
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** S21: no clear answer and nothing kept, the worker still in the list: the Reject from before does not come back by itself. */
    @Test
    fun s21_aWorkerPerhapsDecidedIsNotRejectedByTheStep() {
        rejectThenDecideOnTheOwnPage(Reply.NoConnection("timeout", sent = true), then = readyAndWarned(3, five = true))
        shown("Open Worker Four")
        absent("Will be rejected")
        absent(Approvals.CHANGED)
        shown("Approve 1 with your fingerprint")
        readAgainWith(readyAndWarned(3, without = "FAE-4", five = true))
        absent("Worker Four")
        absent(Approvals.CHANGED)
    }

    /** S20: a lost answer that is not kept: perhaps done, so the worker is not named. */
    @Test
    fun s20_aLostAnswerOnTheOwnPageIsNotCalledSomeoneElses() {
        rejectThenDecideOnTheOwnPage(Reply.NoConnection("timeout", sent = true, kept = false))
        absent(Approvals.CHANGED)
        absent("Worker Four")
    }

    /** S20: Back while the page still checks a lost answer: the own decision is noted already, so it is not called someone else's. */
    @Test
    fun s20_backDuringTheCheckOfALostAnswerIsNotCalledSomeoneElses() {
        val held = java.util.concurrent.CountDownLatch(1)
        statusHeld = held
        try {
            rejectThenDecideOnTheOwnPage(Reply.NoConnection("timeout", sent = true, kept = false), back = {
                waitFor(com.example.erp.core.Recovery.ASKING)
                tap("Back to the list")
            })
            assertEquals("the check is still open", 1L, held.count)
            absent(Approvals.CHANGED)
            absent("Worker Four")
        } finally {
            held.countDown()
        }
    }

    /** S20, SD15: 0 hours: a lost answer comes as the phone's own `phone_not_kept`: perhaps done, so the worker is not named. */
    @Test
    fun s20_aDecisionThatMayNotBeKeptIsNotCalledSomeoneElses() {
        rejectThenDecideOnTheOwnPage(com.example.erp.core.SignedDecision.onlyWithSignal(Reply.NoConnection("timeout", sent = true), 0))
        absent(Approvals.CHANGED)
        absent("Worker Four")
    }

    /** S20: `signature_used` says the decision is still being carried out: perhaps done, so the worker is not named. */
    @Test
    fun s20_aDecisionStillBeingCarriedOutIsNotCalledSomeoneElses() {
        rejectThenDecideOnTheOwnPage(Reply.Answer(409, "Used", mapOf("code" to com.example.erp.core.SignedDecision.USED)))
        absent(Approvals.CHANGED)
        absent("Worker Four")
    }

    /** The sheet open and seen to its end; Worker Two, who has no warning, rejected on the page an alert opened, answered with [answer]; back on the sheet. */
    private fun rejectTheCleanOneFromAnAlert(answer: Reply) {
        signedContract = "0d1b73eaf3e8"
        sheetRows = readyAndWarned(3)
        answers += answer
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Approve a site's attendance")
        tap("Approve a site's attendance")
        waitFor("Will be approved")
        toEnd()
        tapAlert(approve)
        waitFor("I have looked at everything above")
        tap("I have looked at everything above")
        tap("Reject with your fingerprint")
        waitSent(1)
        backToTheList()
        waitFor("Look at these first")
        toEnd()
        // Still listed: decided alone again or rejected again; the step has nothing to approve.
        shown("Open Worker Two")
        absent("Will be approved")
        absent("with your fingerprint")
        reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick()
        waitFor("Will be rejected")
        // Undone, the worker is decided alone again, not approved.
        tap("Undo")
        compose.waitForIdle()
        absent("Will be rejected")
        absent("Will be approved")
        reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick()
        waitFor("Will be rejected")
        toEnd()
        tap("Reject 1 with your fingerprint")
        waitSent(2)
        assertEquals("""[{"name":"FAE-2","revision":3,"decision":"Reject"}]""", sent.last().args["names"])
    }

    /** S21: rejected on an alert's page, never in the sheet; no answer came: the step does not approve the worker. */
    @Test
    fun s21_aCleanWorkerPerhapsRejectedFromAnAlertIsNotApprovedByTheStep() = rejectTheCleanOneFromAnAlert(Reply.NoConnection("timeout", sent = true))

    /** S21, SD15: the same where the phone may not keep the decision. */
    @Test
    fun s21_aCleanWorkerRejectedFromAnAlertAndNotKeptIsNotApprovedByTheStep() =
        rejectTheCleanOneFromAnAlert(com.example.erp.core.SignedDecision.onlyWithSignal(Reply.NoConnection("timeout", sent = true), 0))

    /** Large text or a low screen, with the outbox's line at the bottom: a Reject can be undone, the end reached and the button used. */
    private fun rejectUndoAndSend() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "pm@example.com" } }
        try {
            assertTrue(box.keepDecision(Approvals.REVIEW, mapOf("name" to "FAE-9", "decision" to "Approve", "revision" to "1", "request_id" to "req-0"), "req-0", "eyJ1Ijoi.MEUCIQ"))
            signedContract = "0d1b73eaf3e8"
            sheetRows = readyAndWarned(3)
            show()
            goTo = Place.INBOX
            compose.waitForIdle()
            waitFor("Approve a site's attendance")
            tap("Approve a site's attendance")
            waitFor("Ready to approve")
            shown("Saved on this phone, 1 waiting to send.")
            reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick()
            waitFor(com.example.erp.core.SheetReview.REJECT_FINAL)
            reach(compose.onNode(hasText("Undo") and hasClickAction())).assertIsDisplayed().performClick()
            compose.waitForIdle()
            absent("Will be rejected")
            reach(compose.onAllNodes(hasText("Reject") and hasClickAction())[0]).performClick()
            waitFor("Will be rejected")
            compose.onNode(hasText("Approve 1, reject 1, with your fingerprint") and hasClickAction()).assertIsNotEnabled()
            toEnd()
            reach(compose.onNode(hasText("Approve 1, reject 1, with your fingerprint") and hasClickAction())).assertIsDisplayed().assertIsEnabled().performClick()
            waitSent(1)
            assertEquals("""[{"name":"FAE-2","revision":3,"decision":"Approve"},{"name":"FAE-4","revision":1,"decision":"Reject"}]""", sent.single().args["names"])
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test @Config(sdk = [35], qualifiers = "w360dp-h640dp", fontScale = 2.0f) fun s22_theStepWorksOnALowPhoneAtDoubleFontSize() = rejectUndoAndSend()

    @Test @Config(sdk = [35], qualifiers = "w360dp-h800dp", fontScale = 2.0f) fun s22_theStepWorksOnAPhoneAtDoubleFontSize() = rejectUndoAndSend()

    @Test @Config(sdk = [35], qualifiers = "w915dp-h412dp-land") fun s22_theStepWorksOnAPhoneHeldSideways() = rejectUndoAndSend()

    /** A normal phone keeps the designer's look: the headline and the bar stay in view, whatever the list shows. */
    @Test
    @Config(sdk = [35], qualifiers = "w360dp-h640dp")
    fun s16_onANormalPhoneTheHeadlineAndTheBarStayInView() {
        signedContract = "0d1b73eaf3e8"
        sheetRows = readyAndWarned(3, five = true)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Approve a site's attendance")
        tap("Approve a site's attendance")
        waitFor("Ready to approve")
        for (scrolled in listOf(false, true)) {
            if (scrolled) toEnd()
            compose.onNodeWithText("Approve a site's attendance").assertIsDisplayed()
            compose.onNode(hasText("Approve 1 with your fingerprint") and hasClickAction()).assertIsDisplayed()
        }
    }

    /** S20: the sign-in had ended, nothing was saved: gone, the worker is named. */
    @Test
    fun s20_aDecisionWithoutASignInStillNamesTheWorker() {
        rejectThenDecideOnTheOwnPage(Reply.Answer(401))
        shown("Worker Four")
        shown(Approvals.CHANGED)
    }

    /** S20: the person decided the rejected worker on the own page: the sheet does not call it someone else's. */
    @Test
    fun s20_aRejectedWorkerDecidedOnTheOwnPageIsNotNamed() {
        rejectThenDecideOnTheOwnPage(Reply.Answer(200, fields = mapOf("name" to "FAE-4", "state" to "Approved", "revision" to "2")))
        absent(Approvals.CHANGED)
        absent("Worker Four")
    }

    /** S20: kept on the phone, it goes by itself: gone from the list may be the person's own work. */
    @Test
    fun s20_aDecisionKeptOnThePhoneIsNotCalledSomeoneElses() {
        rejectThenDecideOnTheOwnPage(Reply.NoConnection("timeout", sent = true, kept = true))
        absent(Approvals.CHANGED)
        absent("Worker Four")
    }

    /** S20 (the owner's agent, 22 December 2026): the decision on the own page was refused, so it settled nothing: gone, the worker is named. */
    @Test
    fun s20_aRefusedDecisionOnTheOwnPageStillNamesTheWorker() {
        rejectThenDecideOnTheOwnPage(Reply.Answer(409, fields = mapOf("ok" to "false", "code" to "not_ready")))
        shown("Worker Four")
        shown(Approvals.CHANGED)
    }

    /** S20: refused as not safe, nothing left the phone: gone, the worker is named. */
    @Test
    fun s20_aDecisionThatNeverLeftThePhoneStillNamesTheWorker() {
        rejectThenDecideOnTheOwnPage(Reply.Unsafe("certificate"))
        shown("Worker Four")
        shown(Approvals.CHANGED)
    }

    @Volatile
    private var cancelledReply: Reply = Reply.NoConnection("timeout")

    /** P325: `team_tasks.inbox.items`' answer; null: 404. */
    @Volatile
    private var noticesReply: Reply? = null

    /** R8: `team_requests`' answer; null: none wait. */
    @Volatile
    private var teamReply: Reply? = null

    private fun teamRows(canDecide: Boolean) = Reply.Answer(200, fields = mapOf("value" to """[{"name": "FTR-1", "site": "SITE-A", "employee": "EMP-12", "employee_name": "Worker Twelve",
        "department": "Civil", "kind": "Change", "new_department": null, "current_supervisor": "old@example.com", "current_supervisor_name": "Old Lead",
        "new_supervisor": "new@example.com", "new_supervisor_name": "New Lead", "new_supervisor_role_word": "Supervisor", "machine_required": 0, "state": "Pending",
        "remarks": "", "requested_by": "hr@example.com", "requested_by_name": "Hema", "requested_at": "2026-12-01 07:00:00", "revision": 3, "version": 3, "can_decide": $canDecide},
        {"name": "FTR-2", "site": "SITE-A", "employee": "EMP-13", "employee_name": "Worker Thirteen", "kind": "Setup", "machine_required": 0, "state": "Pending",
        "requested_at": "2026-12-01 07:10:00", "version": 1, "can_decide": false}]"""))

    /** Set: the server's answer to a decision waits until the test opens it. */
    @Volatile
    private var gate: java.util.concurrent.CountDownLatch? = null

    /** Set: `phone_pending`'s answer (P183); null: a server without the call. */
    @Volatile
    private var pendingReply: Reply? = null

    /** Set: `phone_pending` answers only when the test opens this. */
    @Volatile
    private var pendingHold: java.util.concurrent.CountDownLatch? = null

    /** Set: the payment's own page loads (`approval`). */
    @Volatile
    private var paymentOpens = false

    private fun pendingItems(version: String, mark: String = payment, doctype: String = "Payment Entry", name: String = "ACC-PAY-0001", action: String = "pay", about: String = "payment", pressed: String? = null) =
        Reply.Answer(200, fields = mapOf("items" to """[{"mark": "$mark", "doctype": "$doctype", "name": "$name", "action": "$action", "about": "$about",
        "version": "$version", "pushed_at": "2026-12-05 10:01:00", "from": "qr"${pressed?.let { ", \"pressed_version\": \"$it\"" }.orEmpty()}}]""", "count" to "1"))

    /**
     * b129: [upper] is drawn above [lower] once it is scrolled into view: the decisions are in a bar at the foot of the
     * page, so a long page's text further down has a larger unscrolled position than the bar.
     */
    private fun assertAbove(upper: String, lower: String) {
        reach(compose.onNodeWithText(upper, substring = true))
        assertTrue("$upper above $lower", y(upper) < y(lower))
    }

    /** The top of the text [text] on the page. */
    private fun y(text: String) = compose.onNodeWithText(text, substring = true).fetchSemanticsNode().positionInRoot.y

    /** The top of the row that carries [text], so the order of the rows can be checked. */
    private fun top(text: String) = compose.onNode(hasText(text, substring = true) and hasClickAction()).fetchSemanticsNode().positionInRoot.y

    /** What the phone does as a decision is sent (the outbox keeping it). */
    @Volatile
    private var onSent: (Call) -> Unit = {}

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args).also { onSent(it) }
        gate?.await(10, java.util.concurrent.TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to args["name"], "state" to "Approved"))
    }

    private var goTo by mutableStateOf<Place?>(null)
    private var goTool by mutableStateOf<Tool?>(null)
    private var goItem by mutableStateOf<InboxJump?>(null)
    private var battery: com.example.erp.core.BatteryStep? = null

    /** The marks the phone has alerts for, as Inbox asks before each reading; and what it said no longer waits. */
    @Volatile
    private var alertMarks = emptySet<String>()
    private val gone = java.util.concurrent.CopyOnWriteArrayList<Set<String>>()

    @Volatile
    private var lastListed: Map<String, Long?>? = null

    /** Set: the phone shows the "Several approvals" alert under this mark (P183). */
    @Volatile
    private var severalShown: String? = null

    /** Runs while the server reads `waiting`: something that happens during the reading. */
    @Volatile
    private var duringWaiting: (() -> Unit)? = null

    /** Runs when Inbox asks for the phone's alert marks, just before its reading. */
    @Volatile
    private var marksAsked: (() -> Unit)? = null

    /** An alert's line while the app is open, and the count of arrivals (what MainActivity hands the frame). */
    private var line by mutableStateOf<String?>(null)
    private var changed by mutableStateOf(0)

    /** b129: the things reminded of on their own (mark to ring-again time), what was asked and dropped, and each whole list. */
    @Volatile
    private var snoozes = emptyMap<String, com.example.erp.core.Snooze>()
    private var remindOffered = true
    private val reminded = java.util.concurrent.CopyOnWriteArrayList<String>()
    private val dropped = java.util.concurrent.CopyOnWriteArrayList<String>()
    private val listedForReminders = java.util.concurrent.CopyOnWriteArrayList<Set<String>>()

    /** One arrival while the app is open, as MainActivity hands it (on the UI thread): the line and one more arrival. */
    private fun arrives(words: String) {
        compose.runOnUiThread {
            line = words
            changed += 1
        }
        // The frame must see the change before the clock is driven on: with the write alone, waitUntil's frames
        // passed without a recomposition and the frame's half-second wait never began (the merge of 5 Dec).
        compose.waitForIdle()
    }

    private fun waitingReads() = read.count { it.method == Approvals.WAITING }

    /** The bar's Inbox number as it is spoken ("Inbox: 3"); none when the bar shows none. */
    private fun badges() = compose.onAllNodes(
        androidx.compose.ui.test.SemanticsMatcher("an Inbox number") { it.config.getOrNull(androidx.compose.ui.semantics.SemanticsProperties.ContentDescription)?.any { d -> d.startsWith("Inbox:") } == true },
        useUnmergedTree = true,
    ).fetchSemanticsNodes().map { it.config[androidx.compose.ui.semantics.SemanticsProperties.ContentDescription].first() }

    private fun show(signedIn: Boolean = true, hr: Boolean = false, presence: Boolean = false, number: Boolean = false, exceptions: Boolean = false) {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer(), contract = { signedContract }) { null }
        compose.setContent {
            backs = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, inbox = if (signedIn) server else null, battery = battery,
                        presence = if (presence) ServerPresence(reader, writer, Tracer()) else null,
                        exceptions = if (exceptions) ServerExceptions(reader, writer, Tracer()) else null,
                        numberCheck = if (number) ServerNumberCheck(reader, writer, Tracer()) { _, _ -> true } else null),
                    { what, done ->
                        signed += what
                        if (holdFingerprint) held = done else done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. 4 tries left.")
                    },
                    AlertActions({}, {}, {}, {}, { false }, {}, waitingMarks = { KnownAlerts(alertMarks.also { marksAsked?.invoke() }, several = severalShown) }, noLongerWaiting = { lastListed = it.listed; gone += it.marks },
                        reminders = Reminders(
                            read = { snoozes },
                            add = if (remindOffered) ({ mark, _ -> reminded += mark; snoozes = snoozes + (mark to com.example.erp.core.Snooze(mark, System.currentTimeMillis() + 2 * 3_600_000L)) }) else null,
                            drop = { dropped += it },
                            notListed = { _, listed -> listedForReminders += listed },
                        )), {}, {}, {},
                    goTo = goTo, goTool = goTool, goItem = goItem, onWent = { goTo = null; goTool = null; goItem = null },
                    line = line, onLine = { line = null }, inboxChanged = changed,
                )
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    /** P315: the signed-in server's contract (none: not known). */
    @Volatile
    private var signedContract: String? = null

    /** b125 (R9): a row returned before 1 December carries its state word, never "Needs fix"; the calm foot says nothing else waits, and reads again. */
    @Test
    fun aReturnedRowSaysItsStateNotNeedsFixAndTheFootReadsAgain() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row("55555555555555555555555555555555", "returned", Approvals.ATTENDANCE, "FAE-5", "attendance") + "]"))
        show()
        waitFor(Approvals.RETURNED_HEADING)
        shown(Approvals.RETURNED_WORD)
        absent("Needs fix")
        shown("No other requests need you right now.")
        val again = compose.onNode(hasText("Read it again") and hasClickAction()).fetchSemanticsNode().boundsInRoot
        assertTrue("$again", again.height >= 48 * compose.density.density - 1 && again.width >= 180 * compose.density.density - 1)
    }

    /** The foot's sentence is said only over a list read just now: not over an empty list, and not over one that could not be read again. */
    @Test
    fun theFootSaysNothingElseWaitsOnlyOverAListReadJustNow() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[]"))
        show()
        waitFor("Nothing is waiting for you.")
        absent("No other requests")
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance") + "]"))
        tap("Read it again")
        waitFor("No other requests need you right now.")
        absent("Needs fix")
        listReply = Reply.NoConnection("no signal")
        tap("Read it again")
        waitFor("could not be read again")
        absent("No other requests")
    }

    /** R8: a team request this person decides is in Inbox, read again on its own page and decided with the fingerprint. */
    @Test
    fun r8_aTeamRequestIsDecidedInTheApp_signed_withItsVersion() {
        teamReply = teamRows(canDecide = true)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        absent("Worker Thirteen")
        tap(com.example.erp.core.TeamDecisions.HEADING)
        waitFor("Team change to decide")
        shown("Worker Twelve")
        shown("Now in the team of: Old Lead")
        shown("New team lead: New Lead (Supervisor)")
        waitFor("Site: Site A")
        absent("web")
        tap("I have looked at everything above")
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Approved. The worker's team is set now")
        assertEquals(com.example.erp.core.TeamDecisions.DECIDE, sent[0].method)
        assertEquals("FTR-1", sent[0].args["name"])
        assertEquals("Approve", sent[0].args["decision"])
        assertEquals("3", sent[0].args["version"])
        assertEquals("Approve team change: Worker Twelve, Site A, new team lead New Lead (Supervisor)", signed.last())
    }

    private val busy get() = Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))

    /** P319 (Opus review): a `busy` decision the phone could not keep goes again by itself from its page: the same request, no "Try again", no new fingerprint. */
    private fun sentAgainByThePage(done: String) {
        waitSent(1)
        waitFor(com.example.erp.core.SignedDecision.BUSY_AGAIN)
        absent("Try again")
        val asked = signed.size
        compose.waitForIdle()
        assertEquals("nothing before the app's pass", 1, sent.size)
        passNow()
        waitSent(2)
        waitFor(done)
        assertEquals(sent[0].method, sent[1].method)
        assertEquals("the same request", sent[0].args, sent[1].args)
        assertEquals("no new fingerprint", asked, signed.size)
        assertEquals("done: never again", 2, sent.size)
    }

    @Test
    fun p319_aBusyAttendanceDecisionIsSentAgainByThePageItself() {
        answers += busy
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        sentAgainByThePage("Approved.")
    }

    /** P320 with P319: that decision is in "Done today" once and ends its reminder once; not before the server did it. */
    @Test
    fun p320_aBusyAttendanceDecisionIsInDoneTodayOnceItIsDone() {
        answers += busy
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor(com.example.erp.core.SignedDecision.BUSY_AGAIN)
        assertEquals(0, InboxIds.doneToday(java.time.LocalDateTime.now()).size)
        assertFalse("no decision bar beside it", barShown())
        passNow()
        waitFor("Approved.")
        assertEquals("Approved", InboxIds.doneToday(java.time.LocalDateTime.now()).single().word)
        compose.waitUntil(WAIT_MS) { dropped.isNotEmpty() }
        assertEquals(listOf(approve), dropped.toList())
    }

    @Test
    fun p319_aBusyTeamRequestIsSentAgainByThePageItself() {
        answers += busy
        openTeamRequest()
        tap("Approve with your fingerprint")
        sentAgainByThePage("Approved. The worker's team is set now")
    }

    /** P319: still being carried out: the team request page checks by itself, as its sentence says; done: said so, no tap. */
    @Test
    fun p319_aTeamRequestStillBeingCarriedOutIsCheckedByItself() {
        answers += Reply.Answer(409, "This request is still being carried out.", mapOf("code" to "in_progress"))
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to "[]"))
        openTeamRequest()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor(Approvals.ARRIVED)
        absent("Try again")
        assertEquals("nothing sent again", 1, sent.size)
        assertTrue("its request ID is spent", InboxIds.under("").none { it.second == sent[0].args["request_id"] })
    }

    private val busyNotKept get() = Reply.Answer(409, com.example.erp.core.SignedDecision.BUSY_NOT_KEPT, mapOf("code" to com.example.erp.core.SignedDecision.BUSY_NOT_KEPT_CODE))

    /** P319 (Opus): a kind with 0 hours still busy: not kept, never sent again by the page; the person looks again and decides anew. */
    private fun lookedAtAgainNeverResent() {
        waitSent(1)
        waitFor(com.example.erp.core.SignedDecision.BUSY_NOT_KEPT)
        assertEquals("no such button", 0, compose.onAllNodesWithText("Try again").fetchSemanticsNodes().size)
        compose.waitForIdle()
        passNow()
        compose.waitForIdle()
        assertEquals("never sent again by itself", 1, sent.size)
        tap("Look at it again")
        compose.waitForIdle()
        waitFor("Site A")
        waitFor("I have looked at everything above")
        tap("I have looked at everything above")
        tap("Approve with your fingerprint")
        waitSent(2)
        assertTrue("a new request", sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    @Test
    fun p319_aBusyAttendanceDecisionOfAKindWithNoHoursIsDecidedAgainByThePerson() {
        answers += busyNotKept
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        lookedAtAgainNeverResent()
    }

    @Test
    fun p319_aBusyTeamRequestOfAKindWithNoHoursIsDecidedAgainByThePerson() {
        answers += busyNotKept
        openTeamRequest()
        tap("Approve with your fingerprint")
        lookedAtAgainNeverResent()
    }

    private fun openTeamRequest() {
        teamReply = teamRows(canDecide = true)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        waitFor("Team change to decide")
        waitFor("Site: Site A")
        tap("I have looked at everything above")
    }

    /** M1 (T9): only Frappe's own "no such call" means none; a bare 404 or a 403 is unreadable. */
    @Test
    fun t9_teamRequestsNoneOnlyForFrappesNoSuchCall() {
        val server = ServerInbox(reader, writer, Tracer(), contract = { signedContract }) { null }
        teamReply = Reply.Answer(417, "Failed to get method for command erpnext_drive_integrations.custom_hr.api.team_requests", frappe = true)
        assertEquals(emptyList<Any>(), server.teamRequests())
        teamReply = Reply.Answer(404, "Not found", frappe = true)
        assertEquals(emptyList<Any>(), server.teamRequests())
        teamReply = Reply.Answer(404)
        assertNull("a bare 404", server.teamRequests())
        teamReply = Reply.Answer(403, "Not permitted", frappe = true)
        assertNull("a 403", server.teamRequests())
    }

    /** S4: "more may wait" only after a full answer read now; an unreadable or absent list resets it. */
    @Test
    fun s4_moreMayWaitIsResetWhenTheListIsNotReadFull() {
        val server = ServerInbox(reader, writer, Tracer(), contract = { signedContract }) { null }
        teamReply = Reply.Answer(200, fields = mapOf("value" to (1..com.example.erp.core.TeamDecisions.MOST).joinToString(",", "[", "]") {
            """{"name": "FTR-$it", "employee": "EMP-$it", "employee_name": "Worker $it", "kind": "Setup", "machine_required": 0, "version": 1, "can_decide": false}"""
        }))
        assertEquals(com.example.erp.core.TeamDecisions.MOST, server.teamRequests()!!.size)
        assertTrue(server.teamsMayHaveMore)
        teamReply = Reply.Answer(404)
        assertNull(server.teamRequests())
        assertFalse("unreadable: reset", server.teamsMayHaveMore)
        teamReply = Reply.Answer(200, fields = mapOf("value" to (1..com.example.erp.core.TeamDecisions.MOST).joinToString(",", "[", "]") {
            """{"name": "FTR-$it", "employee": "EMP-$it", "employee_name": "Worker $it", "kind": "Setup", "machine_required": 0, "version": 1, "can_decide": false}"""
        }))
        server.teamRequests()
        teamReply = Reply.Answer(404, "Not found", frappe = true)
        assertEquals(emptyList<Any>(), server.teamRequests())
        assertFalse("no such call: reset", server.teamsMayHaveMore)
    }

    /** T11 on the page: approve, `changed`, read again (the same version), approve, `changed` again: the worker's team moved. */
    @Test
    fun t11_changedTwiceOnTheSameVersionSaysTheTeamMoved() {
        teamReply = teamRows(canDecide = true)
        answers += Reply.Answer(417, "This request changed after you opened it.", mapOf("code" to "changed"))
        answers += Reply.Answer(417, "This request changed after you opened it.", mapOf("code" to "changed"))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        waitFor("I have looked at everything above")
        tap("I have looked at everything above")
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("changed after you opened it")
        absent(com.example.erp.core.TeamDecisions.TEAM_MOVED)
        val reads = read.count { it.method == com.example.erp.core.TeamDecisions.LIST }
        tap("Look at it again")
        compose.waitUntil(WAIT_MS) { read.count { it.method == com.example.erp.core.TeamDecisions.LIST } > reads }
        waitFor("I have looked at everything above")
        tap("I have looked at everything above")
        tap("Approve with your fingerprint")
        waitSent(2)
        waitFor(com.example.erp.core.TeamDecisions.TEAM_MOVED)
        assertEquals("3", sent[1].args["version"])
        tap("Read it again")
        waitFor("I have looked at everything above")
    }

    /** R8: Approve and Reject only after "I have looked at everything above"; a lost answer is sent again with the same request ID. */
    @Test
    fun r8_buttonsAfterLooking_andARetryKeepsTheRequestId() {
        teamReply = teamRows(canDecide = true)
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        waitFor("I have looked at everything above")
        absent("Approve with your fingerprint")
        absent("Reject with your fingerprint")
        tap("I have looked at everything above")
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("Try again")
        tap("Try again")
        waitSent(2)
        waitFor("Rejected. Nothing changes for the worker")
        assertTrue(sent[0].args["request_id"] != null)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        assertEquals(sent[0].args, sent[1].args)
    }

    /** SD13 on the team page: the outbox still keeps its signed decision: said so, no buttons. */
    @Test
    fun r8_aKeptDecisionOnTheTeamPageOffersNoButtons() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "pm@example.com" } }
        try {
            assertTrue(box.keepDecision(com.example.erp.core.TeamDecisions.DECIDE, mapOf("name" to "FTR-1", "decision" to "Approve", "version" to "3", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            teamReply = teamRows(canDecide = true)
            show()
            goTo = Place.INBOX
            compose.waitForIdle()
            waitFor(com.example.erp.core.TeamDecisions.HEADING)
            tap(com.example.erp.core.TeamDecisions.HEADING)
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            absent("with your fingerprint")
            absent("I have looked at everything above")
            assertEquals(0, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** R8 (T4): read again on its page, the server gives no decision now: plain words and Read it again, never the web. */
    @Test
    fun r8_aTeamRequestNoLongerMineSaysSoAndReadsAgain() {
        teamReply = teamRows(canDecide = true)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        teamReply = teamRows(canDecide = false)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        waitFor(com.example.erp.core.TeamDecisions.NOTHING_FOR_YOU)
        absent("web")
        absent("with your fingerprint")
        val before = read.count { it.method == com.example.erp.core.TeamDecisions.LIST }
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { read.count { it.method == com.example.erp.core.TeamDecisions.LIST } > before }
        assertEquals(0, sent.size)
    }

    /** R8 (T2, W1): team requests that cannot be read make the list unreadable, never shorter. */
    @Test
    fun r8_unreadableTeamRequestsMakeTheListUnreadable() {
        teamReply = Reply.Answer(200, fields = mapOf("value" to "not a list"))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Nothing could be read")
        absent("Attendance to approve")
    }

    /** R10: an entry the server gives this person no decision on: plain words and Read it again (a fresh `entry`), never the web. */
    @Test
    fun r10_noButtonsMeansPlainWordsAndAFreshRead() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row(verify, "approval", Approvals.ATTENDANCE, "FAE-3", "attendance") + "]"))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to approve")
        tap("Attendance to approve")
        waitFor(Approvals.NOTHING_FOR_YOU)
        absent("on the web")
        val before = read.count { it.method == Approvals.ENTRY }
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.ENTRY } > before }
        waitFor(Approvals.NOTHING_FOR_YOU)
    }

    /** b72, MD option A: an entry whose warnings are not known is decided one by one, on the existing single page. */
    @Test
    fun b72_aWarnedEntryOfTheSheetOpensTheSingleReviewPage() {
        signedContract = "0d1b73eaf3e8"
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Approve a site's attendance")
        tap("Approve a site's attendance")
        waitFor("Approve these on their own page")
        absent("Approve all")
        tap("Open Worker Two")
        waitFor("I have looked at everything above")
        shown("Worker Two")
        assertTrue(read.any { it.method == Approvals.ENTRY && it.args["name"] == "FAE-2" })
        assertEquals(0, sent.size)
    }

    /** P315 (the owner's agent, 20 Dec 2026): a server before the one-step sheet, or one not read: each entry on its own page. */
    @Test
    fun p315_noOneStepSheetFromAnOlderServer() {
        signedContract = "020a21ee72f5"
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to approve")
        absent("Approve a site's attendance")
    }

    /** b80 (cleanup 3.52 e): no attendance sheet waits for approval (only one to verify): no "Approve a site's attendance". */
    @Test
    fun b80_noWholeSheetButtonWithoutAnAttendanceApproval() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance") + "]"))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        absent("Approve a site's attendance")
    }

    /** The server cuts the list at 50: a list that long may not be all of it, so the foot does not say that nothing else waits. */
    @Test
    fun theFootDoesNotSayNothingElseWaitsOverAListTheServerMayHaveCut() {
        listReply = Reply.Answer(200, fields = mapOf("items" to (1..Approvals.WAITING_LIMIT).joinToString(",", "[", "]") { row("%032x".format(it), "verify", Approvals.ATTENDANCE, "FAE-$it", "attendance") }))
        show()
        waitFor("Attendance to verify")
        assertEquals(Approvals.WAITING_LIMIT, compose.onAllNodesWithText("Attendance to verify", substring = true).fetchSemanticsNodes().size)
        absent("No other requests")
        reach(compose.onNode(hasText("Read it again") and hasClickAction())).assertIsDisplayed()
    }

    /** After a lost answer the page checks by itself and grows when that ends: a tap in between would miss the button, which moved down. */
    private fun backToTheList() {
        waitFor("Back to the list")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.Recovery.ASKING, substring = true).fetchSemanticsNodes().isEmpty() }
        tap("Back to the list")
    }

    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()

    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    /**
     * "I have looked at everything above": every decision waits for it. First the sites' names, which are read beside
     * the entry and fill in when they come, so the fingerprint question names the site.
     */
    private fun look() {
        waitFor("Site A")
        reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
    }

    /** The ring page's "Open" (and the banner and the list entry): the app opens on Inbox with the alert's mark. */
    private fun tapAlert(mark: String, about: About? = About.ATTENDANCE) {
        goTo = Place.INBOX
        goItem = InboxJump(mark, about = about)
        compose.waitForIdle()
    }

    /** P334: Inbox is the first page here (no Cockpit, no Tasks): the battery line never covers the approval an alert opened. */
    @Test
    fun theBatteryLineWaitsWhileAnAlertsApprovalIsOpen() {
        battery = com.example.erp.core.BatteryStep.ASK
        goTo = Place.INBOX
        goItem = InboxJump(approve, about = About.ATTENDANCE)
        show()
        waitFor("I have looked at everything above")
        compose.waitForIdle()
        absent(com.example.erp.core.BATTERY_ASK)
        compose.onNode(hasText(Place.INBOX.label) and androidx.compose.ui.test.isSelectable()).performClick()
        waitFor(com.example.erp.core.BATTERY_ASK)
    }

    private fun waitSent(n: Int) = compose.waitUntil(WAIT_MS) { sent.size >= n }

    @Test
    fun aRealBuildHasInboxOnlyWhenSignedIn() {
        show(signedIn = false)
        assertEquals(0, compose.onAllNodes(hasText("Inbox") and hasClickAction()).fetchSemanticsNodes().size)
        // A tapped alert without a sign-in says where to go, never a stand-in.
        tapAlert(approve)
        shown(NOT_IN_THIS_VERSION)
        absent("(stand-in)")
    }

    @Test
    fun w4_b1_b5_f1_f2_a1_anAlertOpensThatItemsDetailAndTheDecisionIsSignedAndSentOnce() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        shown("Attendance to approve")
        waitFor("01-Dec-26, Site A, Day shift")
        shown("In: 08:52")
        // Nothing is signed or sent by opening it; no decision is offered before the person says they looked.
        assertEquals(emptyList<String>(), signed)
        absent("with your fingerprint")
        absent("Verify")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Approved.")
        assertEquals(listOf("Approve attendance: Worker Two, Site A, 01-Dec-26, Day shift"), signed)
        val call = sent.single()
        assertEquals(Approvals.REVIEW, call.method)
        assertEquals("FAE-2", call.args["name"])
        assertEquals("Approve", call.args["decision"])
        assertEquals("3", call.args["revision"])
        assertTrue((call.args["request_id"]?.length ?: 0) in 16..80)
        assertNull(call.args["remarks"])
        // The list is read again: what was decided is no longer there once the server says so.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } >= 2 }
        tap("Back to the list")
        shown("Needs you now")
    }

    @Test
    fun j1_aNewAlertIsLookedUpInAListReadAfterItsTap() {
        show()
        // The person is in Inbox already; the list on screen is from before the new approval.
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        // Read by the list and once more for the bar's number (walk R2).
        compose.waitUntil(5_000) { read.count { it.method == Approvals.WAITING } == 2 }
        // Now an approval rings that only the next reading has.
        newOneFromRead = 3
        tapAlert(fresh)
        waitFor("Worker Four")
        absent("already decided")
        assertEquals(3, read.count { it.method == Approvals.WAITING })
    }

    @Test
    fun a10_aMissedFingerprintSendsNothing() {
        fingerprintMatches = false
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        compose.waitForIdle()
        shown("Not recognised. 4 tries left.")
        assertEquals(listOf("Reject attendance: Worker Two, Site A, 01-Dec-26, Day shift"), signed)
        assertEquals(0, sent.size)
    }

    /** b77: Back no longer waits for an open fingerprint question (one that never answers would hold the page); its late answer sends nothing. */
    @Test
    fun a11_backLeavesWhileTheFingerprintIsAskedAndItsLateAnswerSendsNothing() {
        holdFingerprint = true
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        compose.waitForIdle()
        assertEquals(1, signed.size)
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Reject with your fingerprint").fetchSemanticsNodes().isEmpty() }
        compose.runOnIdle { held!!(true, null) }
        compose.waitForIdle()
        assertEquals("no request is made for a page that went", emptyList<Pair<String, String>>(), InboxIds.under(""))
        assertEquals(0, sent.size)
    }

    @Test
    fun a11_aLateAnswerForAnItemNoLongerShownSendsNothing() {
        holdFingerprint = true
        newOneFromRead = 2
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        compose.waitForIdle()
        // A new alert is tapped while the question is open: the same view now shows the other item.
        tapAlert(fresh)
        waitFor("Worker Four")
        absent("Worker Two")
        // The fingerprint answers afterwards, for the item that is no longer shown.
        held!!(true, null)
        compose.waitForIdle()
        assertEquals("nothing is sent for an item that is no longer shown", 0, sent.size)
        shown("Worker Four")
    }

    @Test
    fun a12_whileADecisionIsSentNoButtonShowsBackWaitsAndANewAlertOpensOnlyAfterTheAnswer() {
        gate = java.util.concurrent.CountDownLatch(1)
        newOneFromRead = 2
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Sending your decision. Wait for the answer.")
        absent("with your fingerprint")
        compose.onNodeWithContentDescription("Back").performClick()
        compose.waitForIdle()
        shown("Sending your decision")
        // A new alert while the answer is on its way: it waits.
        tapAlert(fresh)
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } >= 2 }
        compose.waitForIdle()
        shown("Worker Two")
        absent("Worker Four")
        // The answer comes; then the waiting alert opens its item.
        gate!!.countDown()
        waitFor("Worker Four")
        assertEquals(1, sent.size)
    }

    @Test
    fun a2_a3_aLostAnswerAndStillInProgressAreSentAgainWithTheSameRequestId() {
        // The request went out whole; its answer was lost.
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(409, "This request is still being carried out.", mapOf("code" to "in_progress"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        // A rejection of attendance asks no reason (P155).
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor(Approvals.NO_ANSWER_CHECKED)
        absent("Tap Try again")
        absent("Nothing was sent")
        // b137 (G5): checked by itself; the server says not received, so Try again is offered.
        waitFor(com.example.erp.core.Recovery.NOT_RECEIVED)
        tap("Try again")
        waitSent(2)
        waitFor("still being carried out")
        waitFor(com.example.erp.core.Recovery.NOT_RECEIVED)
        tap("Try again")
        waitSent(3)
        waitFor("Rejected. The day is not counted")
        assertEquals(listOf("Reject", "Reject", "Reject"), sent.map { it.args["decision"] })
        assertEquals("one request for one decision", 1, sent.map { it.args["request_id"] }.toSet().size)
        assertTrue(sent.none { "remarks" in it.args })
    }

    /** b137 (G5): a lost answer to an attendance decision is checked by itself; done: said so and the list read again, no tap. */
    @Test
    fun a2_aLostAttendanceAnswerThatArrivedIsCheckedBySelf() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to "[]"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor(Approvals.ARRIVED)
        absent("Try again")
        assertEquals("sent once, never again", 1, sent.size)
        assertEquals("P320: what became of it is not known here, so \"Done today\" claims nothing", 0, InboxIds.doneToday(java.time.LocalDateTime.now()).size)
        // Opus P319: its request ID is forgotten, so deciding the same entry again is a new request, never the old answer.
        val first = sent.single().args["request_id"]!!
        assertTrue(InboxIds.under("").none { it.second == first })
    }

    @Test
    fun a4_aChangedEntryIsReadAgainAndDecidedAsANewRequest() {
        answers += Reply.Answer(417, "This record changed after you opened it.", mapOf("code" to "changed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("This changed after you opened it")
        revision = 4
        tap("Look at it again")
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.ENTRY } >= 2 }
        waitFor("I have looked at everything above")
        look()
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor("Rejected.")
        assertEquals("4", sent[1].args["revision"])
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    @Test
    fun a6_n26_aServerThatAsksAReasonForARejectionGetsItTypedHereAndSentInRemarks() {
        answers += Reply.Answer(417, "A reason is needed.", mapOf("code" to "reason_needed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        assertNull(sent[0].args["remarks"])
        waitFor(Approvals.REASON_ASKED)
        absent("on the web")
        // F4: fewer than five visible characters is not sent.
        reach(compose.onNode(hasSetTextAction())).performTextInput(" a b ")
        tap("Reject with your fingerprint")
        waitFor(com.example.erp.core.Presence.REASON_SHORT)
        assertEquals(1, sent.size)
        reach(compose.onNode(hasSetTextAction())).performTextReplacement("Not on site today")
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor("Rejected. The day is not counted")
        assertEquals(listOf(Approvals.REVIEW, "Reject", "Not on site today", "3"), listOf(sent[1].method, sent[1].args["decision"], sent[1].args["remarks"], sent[1].args["revision"]))
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
        assertEquals("Reject attendance: Worker Two, Site A, 01-Dec-26, Day shift. Reason: Not on site today", signed.last())
    }

    /** F5 (P316): to a server that takes it, Reject first shows the optional Why; the chosen cause goes with the rejection. */
    @Test
    fun f5_theOptionalWhyAtRejectGoesWithTheRejection() {
        bootContract = com.example.erp.core.Exceptions.CAUSE_CONTRACTS.first()
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject")
        waitFor(com.example.erp.core.Exceptions.WHY_OPTIONAL)
        assertTrue("nothing sent before the fingerprint", sent.isEmpty())
        tap("The supervisor's mistake")
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("Rejected. The problem is closed.")
        assertEquals(listOf(Approvals.REVIEW, "Reject", "Supervisor"), listOf(sent[0].method, sent[0].args["decision"], sent[0].args["cause"]))
        assertEquals("Reject attendance: Worker Two, Site A, 01-Dec-26, Day shift. Why: The supervisor's mistake", signed.last())
    }

    /** F5 (P316): an older server never gets a cause; Reject asks the fingerprint at once, as before. */
    @Test
    fun f5_anOlderServerGetsNoWhy() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        assertNull(sent[0].args["cause"])
        absent(com.example.erp.core.Exceptions.WHY_OPTIONAL)
    }

    /** A11 (N26): `review` is guarded like every approval; each refusal says the approval pages' own sentence. */
    @Test
    fun a11_n26_theKeyPhoneAndCheckInRefusalsSayTheirSentences() {
        answers += Reply.Answer(403, "Not this phone.", mapOf("code" to "phone_only"))
        answers += Reply.Answer(417, "Check in first.", mapOf("code" to "no_check_in"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor(com.example.erp.core.OtherApprovals.PHONE_ONLY)
        tap("Back to the list")
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        waitSent(2)
        waitFor(com.example.erp.core.OtherApprovals.CHECK_IN_FIRST)
        // The way on, as the approval pages offer it: My attendance, or (without it here) where to ask.
        compose.waitUntil(WAIT_MS) {
            compose.onAllNodes(hasText("Check in") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() ||
                compose.onAllNodesWithText(com.example.erp.core.OtherApprovals.CHECK_IN_WHERE).fetchSemanticsNodes().isNotEmpty()
        }
        // Each a new request: a refusal spends the ID.
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    /** Review of 29b6238e: a reason page left open is not carried over a new look; "I have looked" is asked again. */
    @Test
    fun a6_n26_afterAChangedAnswerTheNewLookAsksIHaveLookedAgain() {
        answers += Reply.Answer(417, "A reason is needed.", mapOf("code" to "reason_needed"))
        answers += Reply.Answer(417, "Changed.", mapOf("code" to "changed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor(Approvals.REASON_ASKED)
        reach(compose.onNode(hasSetTextAction())).performTextInput("Not on site today")
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor("Look at it again")
        tap("Look at it again")
        waitFor("I have looked at everything above")
        absent("Your reason (needed)")
        absent("with your fingerprint")
        look()
        // The ordinary decisions again; a rejection now asks no reason first.
        tap("Reject with your fingerprint")
        waitSent(3)
        waitFor("Rejected. The day is not counted")
        assertNull(sent[2].args["remarks"])
    }

    /** Review of 29b6238e: a reason typed and left ("Do not reject") does not go with the next rejection. */
    @Test
    fun a6_n26_aReasonLeftWithDoNotRejectIsNotSent() {
        answers += Reply.Answer(417, "A reason is needed.", mapOf("code" to "reason_needed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor(Approvals.REASON_ASKED)
        reach(compose.onNode(hasSetTextAction())).performTextInput("Not on site today")
        tap("Do not reject")
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor("Rejected. The day is not counted")
        assertNull(sent[1].args["remarks"])
    }

    /** Review of 29b6238e: a flag's remark typed and left ("Do not flag") does not go with Verify. */
    @Test
    fun b2_aFlagRemarkLeftWithDoNotFlagIsNotSent() {
        show()
        tapAlert(verify)
        waitFor("Worker Three")
        look()
        tap("Flag")
        reach(compose.onNode(hasSetTextAction())).performTextInput("Not on site at 09:00")
        tap("Do not flag")
        tap("Verify with your fingerprint")
        waitSent(1)
        assertEquals("Verify", sent[0].args["decision"])
        assertNull(sent[0].args["remarks"])
    }

    @Test
    fun b4_anEntryWithoutItsVersionOffersOnlyReadingAgain() {
        revision = null
        show()
        tapAlert(approve)
        waitFor(Approvals.NO_VERSION)
        absent("I have looked")
        absent("with your fingerprint")
        revision = 3
        tap("Read it again")
        waitFor("I have looked at everything above")
        assertEquals(0, sent.size)
    }

    @Test
    fun b2_f3_theEngineerVerifiesOrFlagsWithARemarkAndThereIsNoReturn() {
        show()
        tapAlert(verify)
        waitFor("Worker Three")
        shown("Attendance to verify")
        absent("Return")
        absent("Approve")
        look()
        tap("Flag")
        tap("Flag with your fingerprint")
        compose.waitForIdle()
        shown("A flag needs a remark")
        assertEquals(0, sent.size)
        assertEquals(emptyList<String>(), signed)
        reach(compose.onNode(hasSetTextAction())).performTextInput("Not on site at 09:00")
        tap("Flag with your fingerprint")
        waitSent(1)
        waitFor("Flagged.")
        assertEquals(Approvals.VERIFY, sent[0].method)
        assertEquals("Flag", sent[0].args["decision"])
        assertEquals("Not on site at 09:00", sent[0].args["remarks"])
        assertEquals("5", sent[0].args["revision"])
        assertEquals(listOf("Flag attendance: Worker Three, Site A, 01-Dec-26, Day shift. Remark: Not on site at 09:00"), signed)
    }

    /** S5 (P173): an away-day incident's alert or row opens the Away-day incidents tool on that incident, for who has the tool. */
    @Test
    fun s5_anAwayDayIncidentOpensItsToolOnThatIncident() {
        incidentWaits = true
        show(presence = true)
        tapAlert(incident, null)
        waitFor("Suspend the key with your fingerprint")
        shown("EMP-7")
        absent("Open it on the web")
        // Back leads to the tool's list, and the row in Inbox opens the incident as well.
        compose.onNodeWithContentDescription("Back").performClick()
        waitFor("Away-day incidents")
        goTo = Place.INBOX
        waitFor("Away-day incident to decide")
        tap("Away-day incident to decide")
        waitFor("Suspend the key with your fingerprint")
        assertTrue(opened.isEmpty())
    }

    /** AD3: an attendance exception's alert or row opens the Attendance exceptions tool on that exception, for who has the tool. */
    /** P325: a day closed as the supervisor's mistake is under "For my information", with its worked day; "Open the problem" opens it and marks it read. */
    @Test
    fun p325_aClosedDayShowsForMyInformationAndOpensItsProblem() {
        noticesReply = Reply.Answer(200, fields = mapOf("inform" to """[{"key": "log/N1", "kind": "notice", "subject": "A rejected day was closed as the supervisor's mistake. If the worker worked that day, record it before payroll.",
            "doctype": "Field Attendance Exception", "name": "FAX-7", "reason": "supervisor_mistake", "at": "2026-12-02T09:00:00", "unread": true},
            {"key": "alert/A1", "kind": "alert", "subject": "Disk full"}]"""))
        show(exceptions = true)
        goTo = Place.INBOX
        waitFor(com.example.erp.core.Notices.HEADING)
        waitFor("If the worker worked on 01-Dec, record it before payroll.")
        absent("Disk full")
        tap(com.example.erp.core.Notices.OPEN)
        waitFor("Worker Seven: the day of 01-Dec-26 was rejected.")
        compose.waitUntil(WAIT_MS) { sent.any { it.method == com.example.erp.core.Notices.READ && it.args["keys"].orEmpty().contains("N1") } }
    }

    /** P24: the worker's notice of a day HR cancelled opens that one day; read only once it was seen. Another notice of an entry opens nothing. */
    @Test
    fun p24_theCancelledDaysNoticeOpensThatDayWithoutPhotoOrPlace() {
        fun notice(key: String, name: String, reason: String?) = """{"key": "$key", "kind": "notice", "subject": "Sentence of $key", "doctype": "Field Attendance Entry",
            "name": "$name", "reason": ${reason?.let { "\"$it\"" }}, "at": "2026-12-02T09:00:00", "unread": true}"""
        noticesReply = Reply.Answer(200, fields = mapOf("inform" to "[${notice("log/N1", "FAE-1", "day_cancelled")}, ${notice("log/N2", "FAE-2", null)}]"))
        fun marked() = sent.filter { it.method == com.example.erp.core.Notices.READ }.map { it.args["keys"].orEmpty() }
        show()
        goTo = Place.INBOX
        waitFor("Sentence of log/N2")
        // One button only: the notice without the word (who marked the day, who approved it) opens nothing.
        tap(com.example.erp.core.Notices.OPEN_DAY)
        waitFor(com.example.erp.core.ExceptionKind.DAY_CANCELLED.word)
        waitFor("No connection")
        assertTrue("not read before it was seen", marked().isEmpty())
        cancelledReply = Reply.Answer(200, fields = mapOf("name" to "FAE-1", "revision" to "4", "employee" to "E1", "employee_name" to "Worker One", "site" to "s1", "site_label" to "Site A",
            "attendance_date" to "2026-11-30", "shift" to "Night Shift", "state" to "Cancelled"))
        phoneBack()
        tap(com.example.erp.core.Notices.OPEN_DAY)
        waitFor("Worker One")
        waitFor("Shift: Night Shift") // the owner, 24 December 2026: which of two days of one date it was
        // The notice's own sentence (the server says there whether it is now a Half Day), not the app's general one.
        waitFor("Sentence of log/N1")
        absent(com.example.erp.core.ApprovedDays.WORKER_LINE)
        waitFor("Cancelled")
        absent("photo")
        assertEquals("FAE-1", read.last { it.method == com.example.erp.core.ApprovedDays.CANCELLED_DAY }.args["name"])
        compose.waitUntil(WAIT_MS) { marked().any { "N1" in it } }
        assertTrue(marked().none { "N2" in it })
        phoneBack()
        waitFor("Sentence of log/N2")
        absent("Sentence of log/N1")
    }

    /** P325: the tap that opens the problem takes Inbox off the screen; the notice is marked read also when no IO thread was free until then. */
    @Test
    fun p325_aNoticeIsMarkedReadAlsoWhenInboxIsGoneBeforeTheCallBegins() {
        noticesReply = Reply.Answer(200, fields = mapOf("inform" to """[{"key": "log/N1", "kind": "notice", "subject": "A rejected day was closed as the supervisor's mistake. If the worker worked that day, record it before payroll.",
            "doctype": "Field Attendance Exception", "name": "FAX-7", "reason": "supervisor_mistake", "at": "2026-12-02T09:00:00", "unread": true}]"""))
        show(exceptions = true)
        goTo = Place.INBOX
        waitFor("If the worker worked on 01-Dec, record it before payroll.")
        val threads = maxOf(64, Runtime.getRuntime().availableProcessors()) // all that Dispatchers.IO has
        val busy = java.util.concurrent.CountDownLatch(threads)
        val free = java.util.concurrent.CountDownLatch(1)
        try {
            repeat(threads) {
                kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.Dispatchers.IO).launch { busy.countDown(); free.await(60, java.util.concurrent.TimeUnit.SECONDS) }
            }
            assertTrue("every IO thread is busy", busy.await(30, java.util.concurrent.TimeUnit.SECONDS))
            tap(com.example.erp.core.Notices.OPEN)
            waitFor("Reading the problem.") // the next page is there, and it cannot read yet either
            absent(com.example.erp.core.Notices.HEADING)
            assertTrue("not sent yet", sent.none { it.method == com.example.erp.core.Notices.READ })
        } finally {
            free.countDown()
        }
        waitFor("Worker Seven: the day of 01-Dec-26 was rejected.")
        compose.waitUntil(WAIT_MS) { sent.any { it.method == com.example.erp.core.Notices.READ && it.args["keys"].orEmpty().contains("N1") } }
    }

    @Test
    fun ad3_anAttendanceExceptionOpensItsToolOnThatException() {
        exceptionWaits = true
        show(exceptions = true)
        tapAlert(exception, null)
        waitFor("Worker Seven: the day of 01-Dec-26 was rejected.")
        shown(com.example.erp.core.Exceptions.CAUSE_NEEDED.removeSuffix("."))
        absent("Open it on the web")
        // Back leads to the tool's list, the top bar's and the phone's, and the row in Inbox opens the exception as well.
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        waitFor(com.example.erp.core.Exceptions.EMPTY)
        goTo = Place.INBOX
        waitFor("Attendance problem to answer")
        tap("Attendance problem to answer")
        waitFor("Worker Seven: the day of 01-Dec-26 was rejected.")
        phoneBack()
        waitFor(com.example.erp.core.Exceptions.EMPTY)
        assertTrue(opened.isEmpty())
    }

    /** AD3: without the tool it stays in Inbox and says so in plain words; never the web (MD, 13 Dec). */
    @Test
    fun ad3_withoutTheToolAnAttendanceExceptionStaysInInbox() {
        exceptionWaits = true
        show()
        goTo = Place.INBOX
        waitFor("Attendance problem to answer")
        tap("Attendance problem to answer")
        waitFor("An attendance problem cannot be decided in the app yet. It stays in your list")
        absent("web")
    }

    /** P184: a number check's alert or row opens the Verify my number tool, whose list has the person; never the browser. */
    @Test
    fun p184_aNumberCheckOpensTheVerifyMyNumberTool() {
        numberWaits = true
        show(number = true)
        tapAlert(numberCheck, null)
        waitFor("Number checks waiting")
        shown("Worker Seven")
        absent("Open it on the web")
        compose.onNodeWithContentDescription("Back").performClick()
        goTo = Place.INBOX
        waitFor("Number check to confirm")
        tap("Number check to confirm")
        waitFor("Number checks waiting")
        assertTrue(opened.isEmpty())
    }

    /** S5: without the tool it stays in Inbox, and the web is never offered for it. */
    @Test
    fun s5_withoutTheToolAnAwayDayIncidentIsNeverOfferedOnTheWeb() {
        incidentWaits = true
        show()
        tapAlert(incident, null)
        // The item's own sentence, not its heading, which the list's row has too: the item is open before anything is judged.
        waitFor("Only HR decides this, in the app.")
        waitFor("Away-day incident")
        // Nit 4: no decision is promised to someone without the tool.
        absent("to decide")
        absent("Open it on the web")
        absent("PI-7")
        absent("with your fingerprint")
    }

    @Test
    fun w3_aKindTheAppCannotOpenShowsWhatIsKnown_neverTheWeb() {
        // A task (a payment opens on the phone since P118: ServerApprovalsTest).
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row(payment, "approval", "Team Task", "TASK-0001", "task") + "]"))
        show()
        tapAlert(payment, About.TASK)
        // b78: the item's own sentence, not its heading, which the list's row has too: the item is open before anything is judged.
        waitFor("A task approval cannot be decided in the app yet. It stays in your list")
        compose.waitForIdle()
        // Walk R1: what it is in plain words; never the bare record name.
        shown("Task to approve")
        absent("TASK-0001")
        absent("with your fingerprint")
        // MD, 13 Dec: no web pointer; Back to the list.
        absent("web")
        assertTrue(opened.isEmpty())
        assertEquals(0, webOpened)
        // Nothing of it was read on the phone.
        assertTrue(read.none { it.method == Approvals.ENTRY || it.method == com.example.erp.core.OtherApprovals.ONE })
        tap("Back to the list")
        waitFor("Needs you now")
    }

    @Test
    fun h1_h3_hrConfirmsAPmsCheckOutAwayFromTheSite() {
        answers += Reply.Answer(200, fields = mapOf("name" to "FAE-8", "state" to "Approved", "revision" to "7", "checkout_confirmed" to "true"))
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-out to confirm")
        tap("Check-out to confirm")
        waitFor("PM Eight")
        shown("Checked out outside the site.")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Check-out confirmed.")
        assertEquals(Approvals.HR_CONFIRM, sent.single().method)
        assertEquals(listOf("FAE-8", "Approve", "6"), listOf(sent[0].args["name"], sent[0].args["decision"], sent[0].args["revision"]))
        assertTrue((sent[0].args["request_id"]?.length ?: 0) in 16..80)
        assertEquals(listOf("Approve check-out: PM Eight, Site A, 01-Dec-26, Day shift. Checked out outside the site"), signed)
    }

    @Test
    fun h1_h3_hrRejectsAPmsCheckInOutsideTheSite() {
        answers += Reply.Answer(200, fields = mapOf("name" to "FAE-9", "state" to "Rejected", "revision" to "3", "exception" to "FAX-1"))
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-in to confirm")
        tap("Check-in to confirm")
        waitFor("PM Nine")
        shown("Checked in outside the site.")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("Rejected. The day is not counted")
        assertEquals(listOf(Approvals.HR_CONFIRM, "FAE-9", "Reject", "2"), listOf(sent[0].method, sent[0].args["name"], sent[0].args["decision"], sent[0].args["revision"]))
        assertTrue((sent[0].args["request_id"]?.length ?: 0) in 16..80)
        assertEquals(listOf("Reject attendance: PM Nine, Site A, 01-Dec-26, Day shift. Checked in outside the site"), signed)
    }

    @Test
    fun h4_noLongerWaitingForHr_readsTheListAgainAndOffersOnlyBack() {
        answers += Reply.Answer(417, "Already decided.", mapOf("code" to "already_decided"))
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-in to confirm")
        tap("Check-in to confirm")
        waitFor("PM Nine")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("This no longer waits for your confirmation")
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } >= 2 }
        absent("with your fingerprint")
        absent("Look at it again")
        tap("Back to the list")
        shown("Needs you now")
    }

    @Test
    fun h5_hrsPartFailing_keepsTheWaitingRowsAndSaysSo() {
        hrReply = Reply.Answer(500, "Server error")
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-ins waiting for HR could not be read.")
        shown("Attendance to verify")
        // HR's part is not known: the foot does not say that nothing else waits. A row that did not come back has no "Needs fix".
        absent("No other requests")
        absent("Needs fix")
        absent("No connection, or no answer came")
        // Part of the list unread: the bar says no number rather than a short one (review of e1bcfd5), once both the
        // frame's reading and the screen's were made.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.HR_CONFIRMATIONS } >= 2 }
        compose.waitForIdle()
        assertEquals(emptyList<String>(), badges())
        hrReply = null
        passNow()
        waitFor("Check-out to confirm")
        absent("could not be read")
        // Three waiting rows and HR's two that this person may confirm (their own day is not counted).
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 5") }
    }

    /** P159: whom the approval screen does not name is refused (403 `not_allowed`): nothing waits, nothing failed. */
    @Test
    fun h6_notNamedByTheApprovalScreen_noConfirmationsAndNoFailure() {
        hrReply = Reply.Answer(403, "Not permitted", mapOf("code" to "not_allowed"))
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        absent("could not be read")
        absent("Check-out to confirm")
    }

    /** Second review, 4: the person's own day (`can_confirm` false) is never "waiting for me" (walk F6). */
    @Test
    fun h7_ownDayIsNotWaitingForMe() {
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-out to confirm")
        absent("My Own Day")
        // S1: exactly the one check-in of someone else to confirm.
        assertEquals(1, compose.onAllNodesWithText("Check-in to confirm", substring = true).fetchSemanticsNodes().size)
    }

    /** 4.5 (ead47fb): each HR day is listed once, from `waiting`; `hr_confirmations` never adds a second row. */
    @Test
    fun h1_anHrDayIsListedOnceFromWaiting() {
        hrWaiting = true
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-out to confirm")
        assertEquals(1, compose.onAllNodesWithText("Check-out to confirm", substring = true).fetchSemanticsNodes().size)
        assertEquals(1, compose.onAllNodesWithText("Check-in to confirm", substring = true).fetchSemanticsNodes().size)
    }

    /** 4.5: nothing waits for HR in `waiting`: `hr_confirmations` is not even asked, and nothing is listed from it. */
    @Test
    fun h1_noHrDayWaiting_noConfirmationsAreAsked() {
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        assertTrue(read.none { it.method == Approvals.HR_CONFIRMATIONS })
        absent("to confirm")
    }

    /** Q2 (second review): an `hr_confirm` item for a person the app did not take for HR is still opened from its row. */
    @Test
    fun q2_anHrItemIsOpenedForWhoeverTheServerGaveIt() {
        hrWaiting = true
        show(hr = false)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-out to confirm")
        assertTrue(read.any { it.method == Approvals.HR_CONFIRMATIONS })
    }

    @Test
    fun h1_notHrNoConfirmationsAreAsked() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        assertTrue(read.none { it.method == Approvals.HR_CONFIRMATIONS })
        absent("to confirm")
    }

    @Test
    fun w4_aMarkNoLongerListedIsSaid() {
        show()
        tapAlert("33333333333333333333333333333333", About.LEAVE)
        waitFor("That leave is already decided, or no longer waits for you.")
        shown("Attendance to verify")
    }

    @Test
    fun w1_noConnectionSaysSoAndTryAgainReadsAgainAndThenOpensTheAlertsItem() {
        listReply = Reply.NoConnection("no signal")
        show()
        tapAlert(approve)
        waitFor("Nothing could be read")
        listReply = null
        passNow()
        waitFor("Worker Two")
    }

    /** The ring page and the banner of a real build offer "Open" only; their tap carries the mark and its sort. */
    @Test
    fun anAlertsTapCarriesTheMarkAndItsSortOnlyWithTheAppsOwnWord() {
        val app = RuntimeEnvironment.getApplication()
        val own = AlertCenter.openApp(app, Slot.DECIDE, approve, about = About.ATTENDANCE)
        assertEquals(InboxJump(approve, about = About.ATTENDANCE), AlertCenter.asked(app, own))
        assertNull(AlertCenter.asked(app, Intent(own).apply { removeExtra("open-token") }))
        // An unknown sort is no sort.
        assertEquals(InboxJump(approve), AlertCenter.asked(app, Intent(own).putExtra("open-about", "Pay A. Example")))
    }

    /** The full page hands its alert's mark and sort on to the app, with the app's own word (review, 1 Dec). */
    @Test
    fun theRingPagePassesTheMarkAndItsSortOn() {
        val app = RuntimeEnvironment.getApplication()
        val page = Intent(app, RingActivity::class.java).putExtra(AlertCenter.ITEM, approve).putExtra(AlertCenter.ABOUT, "attendance")
            .putExtra(AlertCenter.SLOT, Slot.DECIDE.name).putExtra(AlertCenter.WORDS, "Attendance waiting")
        val ring = Robolectric.buildActivity(RingActivity::class.java, page).setup().get()
        assertEquals(InboxJump(approve, about = About.ATTENDANCE), AlertCenter.asked(app, ring.openIntent(InboxJump.Start.ITEM)))
        ring.finish()
    }

    /** b11: a tap on the phone's entry for this signal, as the app makes it: the rule's slot, its place, its one thing. */
    private fun tapSignal(data: Map<String, String>) {
        val show = Alerts.handle(data, AlertState()).second as AlertAction.Show
        val (place, tool) = alertPlace(show.slot.lead!!)
        goTo = place
        goTool = tool
        goItem = show.item?.let { InboxJump(it, about = show.about) }
        compose.waitForIdle()
    }

    /**
     * b11: every kind of the owner's signal shape `v: 2` lands somewhere real in a real build, signed in: a decision or what
     * came back opens that item in Inbox, a reminder the list, and work, mail and chat, which a real build has no
     * screen for yet, say "This is not in this version of the app yet. It comes with an app update." with the way there. A removal or a "read" opens nothing.
     */
    @Test
    fun everyKindOfAlertLandsOnItsItemTheListOrTheWebInARealBuild() {
        val back = "55555555555555555555555555555555"
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + listOf(
            row(approve, "approval", Approvals.ATTENDANCE, "FAE-2", "attendance"),
            row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance"),
            row(back, "returned", Approvals.ATTENDANCE, "FAE-5", "attendance"),
        ).joinToString(",") + "]"))
        show()
        fun signal(kind: String, mark: String? = null, vararg more: Pair<String, String>) = listOfNotNull("v" to "2", "kind" to kind, mark?.let { "mark" to it }).toMap() + more
        tapSignal(signal("approval", approve, "needs" to "decide", "about" to "attendance"))
        waitFor("Worker Two")
        shown("Attendance to approve")
        tapSignal(signal("verify", verify, "needs" to "decide", "about" to "attendance"))
        waitFor("Worker Three")
        shown("Attendance to verify")
        tapSignal(signal("returned", back, "needs" to "decide", "about" to "attendance"))
        waitFor(Approvals.RETURNED_HEADING)
        shown(Approvals.RETURNED_OLD)
        absent("web")
        phoneBack()
        tapSignal(signal("reminder", null, "count" to "3", "oldest_hours" to "8"))
        waitFor("Needs you now")
        absent(NOT_IN_THIS_VERSION)
        for (kind in listOf(signal("given", "66666666666666666666666666666666", "needs" to "work", "about" to "task"), signal("overdue", "66666666666666666666666666666666", "about" to "task"), signal("mail", null, "count" to "2"), signal("message", null, "room" to "!r1"))) {
            tapSignal(kind)
            shown(NOT_IN_THIS_VERSION)
            absent("Open the web")
            tap("OK")
            absent(NOT_IN_THIS_VERSION)
            shown("Needs you now") // Inbox stays where it was
        }
        for (quiet in listOf(signal("remove", approve), signal("read", null, "what" to "mail"), signal("remove", null), signal("pay-now", approve))) {
            assertTrue(quiet.toString(), Alerts.handle(quiet, AlertState()).second !is AlertAction.Show)
        }
    }

    /** b11, cleanup 2.33c: an alert for something the list no longer has goes; one that came during the reading stays. */
    @Test
    fun aReadingOfTheListTakesAwayTheAlertsOfWhatNoLongerWaits() {
        val stale = "77777777777777777777777777777777"
        alertMarks = setOf(approve, stale)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { gone.any { it.isNotEmpty() } }
        assertEquals(listOf(setOf(stale)), gone.filter { it.isNotEmpty() })
        // P321: each row's own `waiting_since` goes with its mark, so a late alert for it is quiet and its next step rings.
        assertEquals(Alerts.seqOf(java.time.LocalDateTime.of(2026, 12, 1, 8, 0)), lastListed!!.getValue(approve))
        // A list that could not be read takes nothing away.
        gone.clear()
        listReply = Reply.NoConnection("no signal")
        tap("Read it again")
        waitFor("could not be read again")
        absent("No other requests")
        assertEquals(emptyList<Set<String>>(), gone.toList())
    }

    // The phone's own Back, as the frame hears it.
    private var backs: androidx.activity.OnBackPressedDispatcher? = null

    private fun phoneBack() = compose.runOnUiThread { backs!!.onBackPressed() }

    /** Second review of b87ff11: an alert that arrives while the list is being read is kept, whatever the list says. */
    @Test
    fun anAlertThatArrivesDuringTheReadingIsKept() {
        val stale = "77777777777777777777777777777777"
        val arriving = "88888888888888888888888888888888"
        alertMarks = setOf(approve, stale)
        // The new alert lands after Inbox asked for the phone's marks, while the list is read: the list does not have it.
        // (The bar's own reading of the number asks for no marks: armed only by Inbox's question.)
        val armed = java.util.concurrent.atomic.AtomicBoolean(false)
        marksAsked = { armed.set(true) }
        duringWaiting = { if (armed.getAndSet(false)) alertMarks = alertMarks + arriving }
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { gone.any { it.isNotEmpty() } }
        assertTrue(gone.none { arriving in it })
        assertEquals(setOf(stale), gone.first { it.isNotEmpty() })
    }

    /** A removal told to the open app reads the bar's number and, with Inbox on screen, the list again. */
    @Test
    fun aRemovalWhileInboxIsOpenReadsTheNumberAndTheListAgain() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        // Read by the list and once for the bar's number (walk R2).
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } == 2 }
        // The approval was decided elsewhere: the server's list no longer has it.
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row(verify, "verify", Approvals.ATTENDANCE, "FAE-3", "attendance") + "]"))
        changed++
        compose.waitForIdle()
        // The bar's number and the list on screen are both read again.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } >= 4 }
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Attendance to approve", substring = true).fetchSemanticsNodes().isEmpty() }
        shown("Attendance to verify")
        compose.onNodeWithContentDescription("Inbox: 1", useUnmergedTree = true).assertExists()
    }

    /** Walk R2, review of e1bcfd5: the bar's number is the list's, and goes when a reading of the list fails. */
    @Test
    fun r2_theBarsNumberIsTheListsAndGoesWhenAReadingFails() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") }
        listReply = Reply.NoConnection("no signal")
        tap("Read it again")
        waitFor("could not be read again")
        compose.waitUntil(WAIT_MS) { badges().isEmpty() }
    }

    /** Review of e1bcfd5: something to decide that arrives while the app is open brings the bar's number up to date. */
    @Test
    fun r2_anAlertWhileTheAppIsOpenReadsTheNumberAgain() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") }
        // The server has a new one from the next reading on; an arrival reads the number again.
        val before = waitingReads()
        newOneFromRead = before + 1
        arrives("Attendance to approve")
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 4") }
        // With Inbox on screen each arrival reads the number and the list (b11: they agree).
        compose.waitUntil(WAIT_MS) { waitingReads() == before + 2 }
        // The same words again, by a second arrival (review of 460c9ba): each arrival reads, not each new text.
        arrives("Attendance to approve")
        compose.waitUntil(WAIT_MS) { waitingReads() == before + 4 }
        // As on the phone: the line goes by itself after its time, then the same words arrive once more.
        compose.waitUntil(WAIT_MS) { line == null }
        arrives("Attendance to approve")
        compose.waitUntil(WAIT_MS) { waitingReads() >= before + 6 }
        compose.waitForIdle()
        assertEquals("reads before=$before changed=$changed line=$line", before + 6, waitingReads())
    }

    /** Review of 460c9ba: a reading made for an arrival that fails takes the number away. */
    @Test
    fun r2_aFailedReadingAfterAnArrivalTakesTheNumberAway() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") }
        listReply = Reply.NoConnection("no signal")
        arrives("Attendance to approve")
        compose.waitUntil(WAIT_MS) { badges().isEmpty() }
        // The list on screen is read again too (b11), and stays as it was read: only the number, which could not be
        // checked, goes (poor signal must not take away a list the person is reading).
        waitFor("could not be read again")
        shown("Attendance to verify")
        absent("Nothing could be read")
    }

    /** Second review (5 Dec): a failed re-read keeps the list and says so; "Read it again" reads, and the notice goes. */
    @Test
    fun n1_aFailedReReadKeepsTheListWithANoticeAndReadItAgainReads() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        absent("could not be read again")
        listReply = Reply.NoConnection("no signal")
        tap("Read it again")
        waitFor("The list could not be read again: no connection, or no answer came. This is the list as it was last read.")
        shown("Attendance to verify")
        // An alert tapped now is not looked up in the older list: its item opens only from a list read after the tap.
        val reads = waitingReads()
        tapAlert(approve)
        compose.waitUntil(WAIT_MS) { waitingReads() > reads }
        settle()
        shown("could not be read again")
        absent("Worker Two")
        listReply = null
        tap("Read it again")
        waitFor("Worker Two")
        phoneBack()
        waitFor("Needs you now")
        absent("could not be read again")
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") }
    }

    /** Lets the frame's and Inbox's short waits pass and their readings begin, so a count of readings is final. */
    private fun settle() = repeat(4) {
        compose.mainClock.advanceTimeBy(INBOX_BURST_MS * 2)
        compose.waitForIdle()
        Thread.sleep(100)
    }

    /** Second review (5 Dec): a burst of signals with Inbox on screen is one reading of the list and one of the number. */
    @Test
    fun s1_aBurstOfSignalsWithInboxOpenIsOneReadingOfTheListAndOneOfTheNumber() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        compose.waitUntil(WAIT_MS) { waitingReads() == 2 }
        settle()
        val before = waitingReads()
        repeat(3) { arrives("Attendance to approve") }
        compose.waitUntil(WAIT_MS) { waitingReads() > before }
        settle()
        assertTrue("readings after three arrivals: ${waitingReads() - before}", waitingReads() - before <= 2)
    }

    /** Second review (5 Dec): Inbox opened after something had changed reads its list once, not twice. */
    @Test
    fun s1_openingInboxAfterAChangeReadsTheListOnce() {
        show()
        // Away from Inbox (the frame opens on it): only the bar's number is read for an arrival.
        waitFor("Attendance to verify")
        goTo = Place.MORE
        compose.waitForIdle()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Needs you now").fetchSemanticsNodes().isEmpty() }
        settle()
        val before = waitingReads()
        arrives("Attendance to approve")
        compose.waitUntil(WAIT_MS) { waitingReads() > before }
        settle()
        assertEquals(before + 1, waitingReads())
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Attendance to verify")
        settle()
        assertEquals(before + 2, waitingReads())
    }

    /** Review of 460c9ba: of two readings, an older answer never overwrites a newer one; a reading that never answers blocks nothing. */
    @Test
    fun r2_anOlderAnswerNeverOverwritesANewerOne() {
        val used = mutableListOf<Int?>()
        val order = ReadOrder<Int> { used += it }
        val first = order.start()
        val second = order.start()
        order.answer(second, 4)
        order.answer(first, 3)
        assertEquals(listOf<Int?>(4), used)
        // In order, both are used; a lost reading (never answered) leaves the next one free.
        val lost = order.start()
        val next = order.start()
        order.answer(next, null)
        assertEquals(listOf<Int?>(4, null), used)
        order.answer(lost, 9)
        assertEquals(listOf<Int?>(4, null), used)
        order.answer(order.start(), 6)
        assertEquals(listOf<Int?>(4, null, 6), used)
    }

    /** b120: an answer without a connection (a kept copy) goes to `offline`, never to `use`: the bar keeps its number. */
    @Test
    fun b120_anAnswerWithoutAConnectionKeepsTheNumber() {
        val used = mutableListOf<Int?>()
        var offline = 0
        val order = ReadOrder<Int>(offline = { offline++ }) { used += it }
        order.answer(order.start(), 2)
        order.answer(order.start(), null, noConnection = true)
        assertEquals(listOf<Int?>(2), used)
        assertEquals(1, offline)
        // Back online, a reading that could not be read whole still says no number.
        order.answer(order.start(), null)
        assertEquals(listOf<Int?>(2, null), used)
    }

    /** b13: the same alert tapped again after Back opens its item again (an equal jump and an equal list). */
    @Test
    fun theSameAlertTappedAgainAfterBackOpensItsItemAgain() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        phoneBack()
        waitFor("Needs you now")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Worker Two").fetchSemanticsNodes().isEmpty() }
        val before = waitingReads()
        tapAlert(approve)
        waitFor("Worker Two")
        // Looked up in a list read after this tap, as the first time.
        assertTrue(waitingReads() > before)
    }

    @Test
    fun pp1_pp4_anApprovalSentFromTheComputerComesFirstWithItsChip_andAChangedVersionAsksForAnotherLook() {
        paymentOpens = true
        pendingReply = pendingItems("v1")
        show()
        waitFor("From your computer")
        // PP2: the payment the computer sent is first, above the attendance entries that have waited longer.
        assertTrue(top("Payment to approve") < top("Attendance to approve"))
        absent(Approvals.CHANGED_SINCE)
        // Opened once (its page loaded: the version v1 is the one shown); back to the list: the same version, no notice.
        tap("Payment to approve")
        waitFor("Title of the payment")
        absent(Approvals.CHANGED_SINCE)
        phoneBack()
        waitFor("From your computer")
        absent(Approvals.CHANGED_SINCE)
        // PP3: the document moved on since: the notice, until it is opened again.
        pendingReply = pendingItems("v2")
        tap("Read it again")
        waitFor(Approvals.CHANGED_SINCE)
        shown("This item changed; review it again.")
        // On the item's own page too, above "I have looked" and so above every decision.
        tap("Payment to approve")
        waitFor("Title of the payment")
        shown(Approvals.CHANGED_SINCE)
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        absent("with your fingerprint")
        phoneBack()
        waitFor("From your computer")
        absent(Approvals.CHANGED_SINCE)
        // The alert of P183 opens the same row by its mark (W4).
        tapAlert(payment, About.PAYMENT)
        waitFor("Title of the payment")
        // A server without the call: no chip, nothing said.
        pendingReply = null
        phoneBack()
        waitFor("Read it again")
        val before = read.count { it.method == Approvals.PHONE_PENDING }
        tap("Read it again")
        // Waited for on the screen: a condition that only looks at the server's log never lets the screen run (build 7).
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("From your computer").fetchSemanticsNodes().isEmpty() }
        assertTrue(read.count { it.method == Approvals.PHONE_PENDING } > before)
        waitFor("Attendance to approve")
        absent("could not be read")
        // Unreadable (a damaged row): said once under the list; every row still waits and opens.
        pendingReply = Reply.Answer(200, fields = mapOf("items" to """[{"mark": "$payment"}]"""))
        tap("Read it again")
        waitFor("Which approvals were sent from your computer could not be read. Each one still waits here.")
        shown("Payment to approve")
    }

    @Test
    fun pp3_anAlertsTapSaysAChangedVersionOnTheItemsPage_andTheFirstTapRecordsTheVersion() {
        paymentOpens = true
        pendingReply = pendingItems("v1")
        show()
        // The first tap of the alert: the page loads, and v1 is the version shown (no row was tapped).
        tapAlert(payment, About.PAYMENT)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Title of the payment").fetchSemanticsNodes().isNotEmpty() && InboxIds.shownVersion(payment) == "v1" }
        absent(Approvals.CHANGED_SINCE)
        phoneBack()
        waitFor("Read it again")
        // The document moved on; the alert is tapped again: the notice is on the page, above every decision.
        pendingReply = pendingItems("v2")
        tapAlert(payment, About.PAYMENT)
        waitFor(Approvals.CHANGED_SINCE)
        shown("Title of the payment")
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        absent("with your fingerprint")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Title of the payment").fetchSemanticsNodes().isNotEmpty() && InboxIds.shownVersion(payment) == "v2" }
    }

    /** U1-a: the document changed after the press on the computer: said at the very first look, on the row and on the alert's page. */
    @Test
    fun pp3_u1a_aPressedVersionThatDiffersIsSaidAtTheFirstLook() {
        paymentOpens = true
        pendingReply = pendingItems("v2", pressed = "v1")
        show()
        waitFor("From your computer")
        waitFor(Approvals.CHANGED_SINCE)
        assertNull(InboxIds.shownVersion(payment))
        tapAlert(payment, About.PAYMENT)
        waitFor("Title of the payment")
        shown(Approvals.CHANGED_SINCE)
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        absent("with your fingerprint")
    }

    @Test
    fun pp3_aPageThatDidNotLoadIsNotAVersionShown() {
        // The payment's page cannot be read here: tapping its row records nothing.
        pendingReply = pendingItems("v1")
        show()
        waitFor("From your computer")
        tap("Payment to approve")
        waitFor("Back to the list")
        compose.waitForIdle()
        assertNull(InboxIds.shownVersion(payment))
    }

    @Test
    fun pp2_theListShowsBeforePhonePendingAnswers_thenTheComputersRowsMoveUp() {
        val hold = java.util.concurrent.CountDownLatch(1)
        pendingHold = hold
        pendingReply = pendingItems("v1")
        try {
            show()
            // `phone_pending` hangs: Inbox shows what waits all the same, in its own order.
            waitFor("Payment to approve")
            shown("Attendance to approve")
            absent("From your computer")
            absent("Reading what waits for you.")
            assertTrue(top("Attendance to approve") < top("Payment to approve"))
        } finally {
            hold.countDown()
        }
        waitFor("From your computer")
        assertTrue(top("Payment to approve") < top("Attendance to approve"))
    }

    @Test
    fun pp1_notTheKeyPhoneIsNoRowFromAComputer_andNothingIsSaid() {
        pendingReply = Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        show()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Payment to approve").fetchSemanticsNodes().isNotEmpty() && read.any { it.method == Approvals.PHONE_PENDING } }
        compose.waitForIdle()
        absent("From your computer")
        absent("could not be read")
    }

    @Test
    fun pp3_signOutForgetsTheVersionsShown() {
        InboxIds.noteShown(payment, "v1")
        assertEquals("v1", InboxIds.shownVersion(payment))
        InboxIds.clear()
        assertNull(InboxIds.shownVersion(payment))
    }

    /** P183 (5 Dec): an `approve_on_phone` alert while Inbox is open (the frame's signal): `phone_pending` is read again. */
    @Test
    fun pp1_anAlertWhileInboxIsOpenReadsPhonePendingAgain() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Payment to approve")
        absent("From your computer")
        pendingReply = pendingItems("v1")
        changed++
        waitFor("From your computer")
        assertTrue(top("Payment to approve") < top("Attendance to approve"))
    }

    /** Opens the row [heading] once on version v1, comes back, and opens it again on v2: the notice is on its page. */
    private fun changedOnThePageOf(mark: String, heading: String, loaded: String, item: (String) -> Reply) {
        pendingReply = item("v1")
        show()
        waitFor("From your computer")
        tap(heading)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(loaded, substring = true).fetchSemanticsNodes().isNotEmpty() && InboxIds.shownVersion(mark) == "v1" }
        absent(Approvals.CHANGED_SINCE)
        phoneBack()
        waitFor("Read it again")
        pendingReply = item("v2")
        tap("Read it again")
        waitFor(Approvals.CHANGED_SINCE)
        tap(heading)
        waitFor(loaded)
        waitFor(Approvals.CHANGED_SINCE)
    }

    /** Second review (5 Dec): the notice on an attendance entry's page, above "I have looked". */
    @Test
    fun pp3_theChangedNoticeIsAboveTheDecisionsOfAnAttendanceEntry() {
        changedOnThePageOf(approve, "Attendance to approve", "Worker Two") { pendingItems(it, approve, Approvals.ATTENDANCE, "FAE-2", "approve", "attendance") }
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        absent("with your fingerprint")
    }

    /** Second review (5 Dec): the notice on a phone sign-up's page, above its decision. */
    @Test
    fun pp3_theChangedNoticeIsAboveTheDecisionOfAPhoneSignUp() {
        signupWaits = true
        changedOnThePageOf(signup, "Phone sign-up waiting", "New Person") { pendingItems(it, signup, com.example.erp.core.SignupChecks.DOCTYPE, "PSR-1", "approve", "signup") }
        assertTrue(y(Approvals.CHANGED_SINCE) < y("Approve with fingerprint"))
    }

    /** P183: the Several alert goes only when `phone_pending` reads empty; with rows, or unreadable, it stays. */
    @Test
    fun pp1_theSeveralAlertGoesWhenPhonePendingReadsEmpty_andStaysOtherwise() {
        val several = "c".repeat(32)
        severalShown = several
        // Rows still wait from the computer: it stays (the list's own reading never names it).
        pendingReply = pendingItems("v1")
        show()
        waitFor("From your computer")
        stays(several)
        // Unreadable: it stays.
        pendingReply = Reply.Answer(200, fields = mapOf("items" to """[{"mark": "$payment"}]"""))
        tap("Read it again")
        waitFor("Which approvals were sent from your computer could not be read.")
        stays(several)
        // A bare 404 (a proxy's page during a redeploy) and a 403 without `phone_only` (a gateway): nothing is said, and it stays.
        for (reply in listOf(Reply.Answer(404), Reply.Answer(403), Reply.Answer(403, fields = mapOf("code" to "not_allowed")))) {
            pendingReply = reply
            val before = read.count { it.method == Approvals.PHONE_PENDING }
            tap("Read it again")
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Read it again").fetchSemanticsNodes().isNotEmpty() && read.count { it.method == Approvals.PHONE_PENDING } > before }
            stays(several)
            absent("From your computer")
        }
        // Read, and empty: it goes.
        pendingReply = Reply.Answer(200, fields = mapOf("items" to "[]", "count" to "0"))
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("could not be read", substring = true).fetchSemanticsNodes().isEmpty() && gone.any { it == setOf(several) } }
        // The server says this is not the key phone (403 `phone_only`): nothing waits here, so it goes too.
        gone.clear()
        pendingReply = Reply.Answer(403, fields = mapOf("code" to "phone_only"))
        tap("Read it again")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Read it again").fetchSemanticsNodes().isNotEmpty() && gone.any { it == setOf(several) } }
    }

    /** For half a second after `phone_pending` answered, nothing takes the Several alert away (the work is off the main thread). */
    private fun stays(several: String) {
        val end = System.currentTimeMillis() + 500
        while (System.currentTimeMillis() < end) {
            compose.waitForIdle()
            assertTrue(gone.none { several in it })
            Thread.sleep(25)
        }
    }

    /** A changed-version notice that comes while an attendance entry is open switches "I have looked" off again. */
    @Test
    fun pp3_aLateChangedNoticeOnAnAttendanceEntryAsksToLookAgain() {
        pendingReply = pendingItems("v1", approve, Approvals.ATTENDANCE, "FAE-2", "approve", "attendance")
        show()
        waitFor("From your computer")
        tap("Attendance to approve")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Worker Two").fetchSemanticsNodes().isNotEmpty() && InboxIds.shownVersion(approve) == "v1" }
        look()
        waitFor("Approve with your fingerprint")
        // The document moved on while the page is open; Inbox reads again (an alert, a return to the app).
        pendingReply = pendingItems("v2", approve, Approvals.ATTENDANCE, "FAE-2", "approve", "attendance")
        changed++
        waitFor(Approvals.CHANGED_SINCE)
        absent("with your fingerprint")
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        // Looked again; it moves on once more (v3; the notice is not repeated, v2 was shown): looked must be said again.
        look()
        waitFor("Approve with your fingerprint")
        pendingReply = pendingItems("v3", approve, Approvals.ATTENDANCE, "FAE-2", "approve", "attendance")
        changed++
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("with your fingerprint", substring = true).fetchSemanticsNodes().isEmpty() }
    }

    /** The same on a payment's page (the money path): each new version sent (v2, then v3) switches "I have looked" off again. */
    @Test
    fun pp3_aLateChangedNoticeOnAPaymentAsksToLookAgain_alsoOnTheNextVersion() {
        fun lookAtIt() = reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()
        fun noButtons() = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("with your fingerprint", substring = true).fetchSemanticsNodes().isEmpty() }
        paymentOpens = true
        pendingReply = pendingItems("v1")
        show()
        waitFor("From your computer")
        tap("Payment to approve")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Title of the payment").fetchSemanticsNodes().isNotEmpty() && InboxIds.shownVersion(payment) == "v1" }
        lookAtIt()
        waitFor("with your fingerprint")
        // The document moved on while the page is open: the notice, and looked must be said again.
        pendingReply = pendingItems("v2")
        changed++
        waitFor(Approvals.CHANGED_SINCE)
        noButtons()
        assertAbove(Approvals.CHANGED_SINCE, "I have looked at everything above")
        lookAtIt()
        waitFor("with your fingerprint")
        // And once more (v3; the notice is not repeated, v2 was shown): looked must be said again.
        pendingReply = pendingItems("v3")
        changed++
        noButtons()
        compose.waitUntil(WAIT_MS) { InboxIds.shownVersion(payment) == "v3" && compose.onAllNodesWithText("Title of the payment").fetchSemanticsNodes().isNotEmpty() }
        absent("with your fingerprint")
    }

    /** SD13 (cleanup 3.62 a): an entry whose signed decision the outbox still keeps: said so, no decision offered. */
    @Test
    fun sd13_anEntryWhoseDecisionTheOutboxKeepsOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(Approvals.VERIFY, mapOf("name" to "FAE-3", "decision" to "Verify", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            show()
            tapAlert(verify)
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            absent("I have looked at everything above")
            absent("Verify with your fingerprint")
            assertEquals(0, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    // b129: the Inbox's flow for a project manager.

    /** b129: a reminded thing waits under "Reminding later" with when it rings again; it still counts; "Decide now" opens it. */
    @Test
    fun b129_aRemindedThingWaitsUnderRemindingLater_stillCounts_andDecideNowOpensIt() {
        val at = java.time.LocalDateTime.now().plusMinutes(30)
        snoozes = mapOf(approve to com.example.erp.core.Snooze(approve, at.atZone(java.time.ZoneId.systemDefault()).toInstant().toEpochMilli()))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Reminding later")
        val rings = com.example.erp.core.Snoozes.ringsAgain(at, java.time.LocalDateTime.now())
        shown(rings)
        // Never hidden: the other rows first, then the reminded one under its heading; the bar's number counts all three.
        assertTrue(y("Attendance to verify") < y("Reminding later"))
        assertTrue(y("Reminding later") < y(rings))
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") }
        // The whole list was read: reminders of things not in it may go (AlertCenter decides which).
        compose.waitUntil(WAIT_MS) { listedForReminders.isNotEmpty() }
        assertEquals(setOf(approve, verify, payment), listedForReminders.first())
        tap("Decide now")
        waitFor("Worker Two")
        assertEquals(emptyList<String>(), signed)
    }

    /** b132: the three groups with their counts; a thing whose two reminders rang is overdue under "Needs you now", and its page offers no reminder. */
    @Test
    fun b132_threeGroupsWithCounts_andATwiceRemindedThingIsOverdueWithoutAReminder() {
        val now = System.currentTimeMillis()
        snoozes = mapOf(
            verify to com.example.erp.core.Snooze(verify, now + 1_800_000L),
            approve to com.example.erp.core.Snooze(approve, now - 60_000L, com.example.erp.core.About.ATTENDANCE, times = 2),
        )
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Reminding later")
        shown(com.example.erp.core.Snoozes.OVERDUE)
        // Overdue under "Needs you now", before the reminded one under its own heading; the counts beside the headings.
        assertTrue(y("Needs you now") < y(com.example.erp.core.Snoozes.OVERDUE))
        assertTrue(y(com.example.erp.core.Snoozes.OVERDUE) < y("Reminding later"))
        compose.onNode(hasContentDescription("2") and hasText("2")).assertExists() // Needs you now: the overdue one and the payment
        compose.onNode(hasContentDescription("1") and hasText("1")).assertExists() // Reminding later: one
        compose.waitUntil(WAIT_MS) { badges() == listOf("Inbox: 3") } // every one still counts
        // Its page: the look and the decisions, but no third reminder.
        tapAlert(approve)
        waitFor("Worker Two")
        waitFor("I have looked at everything above")
        absent(AlertCenter.remindLabel())
        assertEquals(emptyList<String>(), reminded.toList())
    }

    /** b129: a list that could not be read whole ends no reminder. */
    @Test
    fun b129_aListNotReadWholeEndsNoReminder() {
        listReply = Reply.NoConnection("no signal")
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Nothing could be read")
        assertEquals(emptyList<Set<String>>(), listedForReminders.toList())
    }

    /** b129: "Remind me later" on the item page reminds of that thing and goes back to the list, where it waits under "Reminding later". */
    @Test
    fun b129_remindMeLaterOnTheItemPageGoesBackToTheListUnderRemindingLater() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        // Offered before the look: it decides nothing.
        tap(AlertCenter.remindLabel())
        compose.waitUntil(WAIT_MS) { reminded.isNotEmpty() }
        assertEquals(listOf(approve), reminded.toList())
        waitFor("Reminding later")
        shown("Decide now")
        assertEquals(emptyList<String>(), signed)
        assertEquals(0, sent.size)
    }

    /** b129: where reminders are not offered, the item page has none. */
    @Test
    fun b129_whereRemindersAreNotOfferedTheItemPageHasNone() {
        remindOffered = false
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        waitFor("I have looked at everything above")
        absent(AlertCenter.remindLabel())
    }

    /** b129: the look and the decisions are at the foot of the page, on screen without scrolling, under the entry. */
    @Test
    fun b129_theDecisionBarIsOnScreenWithoutScrolling() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        waitFor("Site A")
        absent("with your fingerprint")
        compose.onNode(hasText("I have looked at everything above") and hasClickAction()).assertIsDisplayed().performClick()
        compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()).assertIsDisplayed()
        assertAbove("In: 08:52", "I have looked at everything above")
        compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()).performClick()
        waitSent(1)
        waitFor("Approved.")
    }

    /** b129: at double font the bar keeps at most half the page; its look is on screen, the entry above stays readable. */
    @Test @Config(fontScale = 2.0f)
    fun b129_theDecisionBarHoldsAtDoubleFontSize() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        waitFor("Site A")
        compose.onNode(hasText("I have looked at everything above") and hasClickAction()).assertIsDisplayed().performClick()
        // The bar keeps at most half the page: the page's heading is on screen beside it, without scrolling.
        compose.onNodeWithText("Attendance to approve").assertIsDisplayed()
        reach(compose.onNode(hasText("Approve with your fingerprint") and hasClickAction())).assertIsDisplayed()
        reach(compose.onNode(hasText(AlertCenter.remindLabel()) and hasClickAction())).assertIsDisplayed()
        shown("Worker Two")
        // The bar keeps at most half of the page (which is at most the whole screen).
        val screen = compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().first().size.height
        val barHeight = compose.onNodeWithTag(DECISION_BAR).fetchSemanticsNode().size.height
        assertTrue("bar $barHeight of $screen", barHeight <= screen / 2 + 1)
        // Its own size (the bar scrolls by itself, so what is in view of it may be cut).
        val approveButton = compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()).fetchSemanticsNode().size
        assertTrue("48 dp: $approveButton", approveButton.height >= 48 * compose.density.density - 1)
    }

    /** b129: a decision made here is in "Done today", read only, and its reminder goes; sign-out forgets it. */
    @Test
    fun b129_aDecisionDoneHereIsInDoneToday_readOnly_andItsReminderGoes() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Approved.")
        compose.waitUntil(WAIT_MS) { dropped.isNotEmpty() } // dropped beside the page, so it may come a moment later
        assertEquals(listOf(approve), dropped.toList())
        tap("Back to the list")
        waitFor("Done today")
        shown("Approved ")
        assertEquals(0, compose.onAllNodes(hasText("Approved ", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        InboxIds.clear() // sign-out
        assertEquals(emptyList<com.example.erp.core.DoneHere>(), InboxIds.doneToday(java.time.LocalDateTime.now()))
    }

    /** Review of #552: the list cannot be read again after a decision: the decided thing is in "Done today" only. */
    @Test
    fun p320_aDecidedThingIsInOneGroupOnly_whenTheListCannotBeReadAgain() {
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        listReply = Reply.NoConnection("no signal")
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Approved.")
        tap("Back to the list")
        waitFor("could not be read again")
        waitFor("Done today")
        compose.onNode(hasContentDescription("2") and hasText("2")).assertExists() // Needs you now: two of the three are left
    }

    private fun barShown() = compose.onAllNodes(androidx.compose.ui.test.hasTestTag(DECISION_BAR)).fetchSemanticsNodes().isNotEmpty()

    /** b129: the flag page has its own field and buttons in the page: no bar under it; "Do not flag" brings the bar back. */
    @Test
    fun b129_theBarIsHiddenOnTheFlagPage() {
        show()
        tapAlert(verify)
        waitFor("Worker Three")
        waitFor("Site A")
        compose.onNode(hasText("I have looked at everything above") and hasClickAction()).performClick()
        tap("Flag")
        waitFor("Flag with your fingerprint")
        assertFalse(barShown())
        tap("Do not flag")
        compose.waitUntil(WAIT_MS) { barShown() }
    }

    /** b129: the server asks a reason for a rejection: the reason page is in the page, with no bar under it. */
    @Test
    fun b129_theBarIsHiddenOnTheRejectReasonPage() {
        answers += Reply.Answer(417, "A reason is needed.", mapOf("code" to "reason_needed"))
        show()
        tapAlert(approve)
        waitFor("Worker Two")
        look()
        tap("Reject with your fingerprint")
        waitSent(1)
        waitFor("Why do you reject it?")
        assertFalse(barShown())
        tap("Do not reject")
        compose.waitUntil(WAIT_MS) { barShown() }
    }

    /** b129: "Remind me later" on a payment's page reaches the reminders, and the list shows it under "Reminding later". */
    @Test
    fun b129_thePaymentPagesRemindReachesTheReminders() {
        paymentOpens = true
        show()
        tapAlert(payment, About.PAYMENT)
        waitFor("Title of the payment")
        tap(AlertCenter.remindLabel())
        compose.waitUntil(WAIT_MS) { reminded.isNotEmpty() }
        assertEquals(listOf(payment), reminded.toList())
        waitFor("Reminding later")
        assertEquals(0, sent.size)
    }

    /** Review of 628e1cdd (6): no count beside "Needs you now" over a list that could not be read. */
    @Test
    fun b132_noCountOverAListNotRead() {
        listReply = Reply.NoConnection("no signal")
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("No connection, or no answer came")
        shown("Needs you now")
        assertEquals("no count over a list not read", 0, compose.onAllNodes(hasContentDescription("0")).fetchSemanticsNodes().size)
    }

    /** Review of 628e1cdd (5): "Nothing is waiting" is not said over an older empty copy once a reading failed (nor over HR's part unread). */
    @Test
    fun b132_noNothingWaitsOverAnOlderCopyOnceAReadingFailed() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[]"))
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Nothing is waiting for you.")
        listReply = Reply.NoConnection("no signal")
        tap("Read it again")
        waitFor("could not be read again")
        absent("Nothing is waiting for you right now.")
        absent("Nothing is waiting for you.")
    }

    /** Review of 760fd02f: HR's part failed over a list of HR rows only: the notice, no count beside the heading, and never "Nothing is waiting". */
    @Test
    fun b132_hrsPartFailing_hidesTheCountAndNeverSaysNothingWaits() {
        listReply = Reply.Answer(200, fields = mapOf("items" to "[" + row("88888888888888888888888888888888", Approvals.HR_REASON, Approvals.ATTENDANCE, "FAE-8", "attendance") + "]"))
        hrReply = Reply.Answer(500, "Server error")
        show(hr = true)
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Check-ins waiting for HR could not be read.")
        shown("Needs you now")
        assertEquals("no count over a list read in part", 0, (0..3).sumOf { compose.onAllNodes(hasContentDescription("$it")).fetchSemanticsNodes().size })
        absent("Nothing is waiting for you right now.")
        absent("Nothing is waiting for you.")
    }
}
