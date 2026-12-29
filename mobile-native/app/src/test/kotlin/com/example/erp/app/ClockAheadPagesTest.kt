package com.example.erp.app

import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.Amendment
import com.example.erp.core.ApprovalDocument
import com.example.erp.core.Approvals
import com.example.erp.core.ApprovedDays
import com.example.erp.core.Exceptions
import com.example.erp.core.FaceQueue
import com.example.erp.core.FaceRegistration
import com.example.erp.core.HrRequests
import com.example.erp.core.HrWrites
import com.example.erp.core.IncidentDecision
import com.example.erp.core.Installed
import com.example.erp.core.Mailboxes
import com.example.erp.core.NumberCheck
import com.example.erp.core.OtherApprovals
import com.example.erp.core.OtherDecision
import com.example.erp.core.Outbox
import com.example.erp.core.Pending
import com.example.erp.core.PersonalRecords
import com.example.erp.core.PhoneStep
import com.example.erp.core.Presence
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.ReceiverStep
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Reply
import com.example.erp.core.SaveResult
import com.example.erp.core.Saver
import com.example.erp.core.Sessions
import com.example.erp.core.Settled
import com.example.erp.core.SheetReview
import com.example.erp.core.SignedDecision
import com.example.erp.core.SignupDecision
import com.example.erp.core.TeamDecisions
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Verdict
import com.example.erp.core.Zones
import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * P372 (owner, 23 December 2026): `signature_expired` with the reason `clock_ahead` shows the server's own sentence on
 * every page that signs; any other `signature_expired` keeps the page's words. Each signed call goes through the page's
 * real server class and is worded as that page words it. A call added to [SignedDecision.METHODS] needs a line here.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ClockAheadPagesTest {
    private companion object {
        const val ID = "11111111-1111-4111-8111-111111111111"
        const val CLOCK = "The phone's clock is ahead. Check the date and time, then do it again."
        const val LATE = "The signature came too late."
        val AHEAD = Reply.Answer(417, CLOCK, mapOf("code" to "signature_expired", "reason" to "clock_ahead"), frappe = true)
        val EXPIRED = Reply.Answer(417, LATE, mapOf("code" to "signature_expired"), frappe = true)
    }

    /** What the page says of a refusal; [late]: today's words for a plain `signature_expired`; [after]: what the page adds to the server's sentence. */
    private class Page(val late: String = SignedDecision.EXPIRED, val after: String = "", val says: (Transport) -> String)

    private val none = Transport { _, _, _ -> error("nothing is read") }
    private val noArgs = emptyMap<String, String?>()

    private fun Pair<SaveResult, String?>.or(words: (String?) -> String?): String = words(second) ?: first.sentence

    private fun admin(send: Transport) = ServerAdminLists(none, send, Tracer(), openSms = { _, _ -> false })
    private fun inbox(send: Transport) = ServerInbox(none, send, Tracer()) { null }

    private fun change(method: String, late: String = SignedDecision.EXPIRED, words: (String?, String) -> String?) =
        method to Page(late) { send -> admin(send).change(ID, "a", method, noArgs).let { (result, code) -> words(code, result.sentence) ?: result.sentence } }

    private fun decision(verdict: Verdict) =
        verdict.method to Page { send -> inbox(send).decide(ID, verdict, noArgs).let { (result, code) -> Approvals.said(verdict, result, code).sentence } }

    private fun exception(method: String, words: (String?) -> String?) =
        method to Page { send -> ServerExceptions(none, send, Tracer()).review(ID, "a", method, noArgs).or(words) }

    private fun face(method: String, words: (String?, String?) -> String) =
        method to Page { send -> ServerFaceChecks(none, send, Tracer()).decide(ID, "a", method, noArgs).let { (result, code) -> words(code, result.sentence) } }

    private fun zone(method: String) =
        method to Page { send -> ServerZones(none, send, Tracer()) { true }.send("a", method, noArgs).let { Zones.refusal(it.code) ?: it.result.sentence } }

    private val pages: Map<String, Page> = mapOf(
        decision(Verdict.VERIFY), decision(Verdict.APPROVE), decision(Verdict.HR_APPROVE),
        SheetReview.METHOD to Page { send -> inbox(send).reviewMany(ID, noArgs).let { (result, code) -> SheetReview.whole(result, code).sentence } },
        TeamDecisions.DECIDE to Page { send -> inbox(send).teamDecide(ID, noArgs).let { (result, code) -> TeamDecisions.said(true, result, code).sentence } },
        exception(Exceptions.REVIEW, Exceptions::refusal), exception(Exceptions.RECORD_DAY, Exceptions::dayRefusal),
        OtherApprovals.DECIDE to Page(SignedDecision.EXPIRED + " Nothing was decided.", " Nothing was decided.") { send ->
            ServerApprovals(none, send, Tracer()).decide(ID, OtherDecision("Purchase Order", "PO-1", "v", null, "Approve"))
                .let { OtherApprovals.said("Approve", it.result, it.code, it.now, LocalDateTime.of(2026, 12, 23, 10, 0)).sentence }
        },
        ApprovalDocument.AMEND to Page(SignedDecision.EXPIRED + " Nothing was made.", " Nothing was made.") { send ->
            ServerApprovals(none, send, Tracer()).amend(ID, Amendment("Purchase Order", "PO-1", "v", "wrong item")).sentence
        },
        face(FaceRegistration.DECIDE, FaceRegistration::decideRefusal), face(FaceQueue.RESOLVE, FaceQueue::refusal), face(FaceQueue.REJECT, FaceQueue::refusal),
        Presence.DECIDE to Page { send -> ServerPresence(none, send, Tracer()).decide(ID, IncidentDecision.CLEAR, noArgs).or(Presence::refusal) },
        AdminLists.LIFT to Page { send -> admin(send).send(ID, PhoneStep.LIFT, noArgs).or { AdminLists.refusal(PhoneStep.LIFT, it) } },
        AdminLists.BLOCK to Page { send -> admin(send).send(ID, PhoneStep.BLOCK, noArgs).or { AdminLists.refusal(PhoneStep.BLOCK, it) } },
        AdminLists.RECEIVER_ADD to Page { send -> admin(send).send(ID, ReceiverStep.ADD, noArgs).or(AdminLists::receiverRefusal) },
        AdminLists.RECEIVER_REMOVE to Page { send -> admin(send).send(ID, ReceiverStep.REMOVE, noArgs).or(AdminLists::receiverRefusal) },
        Sessions.TABLET_ALLOW to Page(Sessions.REFUSED) { send -> ServerSessions(none, send, Tracer()).allowTablet(ID, noArgs).sentence },
        NumberCheck.IN_PERSON to Page { send -> ServerNumberCheck(none, send, Tracer()) { _, _ -> false }.inPerson(ID, noArgs).or(NumberCheck::inPersonRefusal) },
        zone(Zones.SETTINGS), zone(Zones.DECIDE), zone(Zones.RETIRE), zone(Zones.CIRCLE),
        PrivateNetwork.JOIN_CALL to Page(PrivateNetwork.REFUSED_SIGN_AGAIN) { send -> PrivateNetwork.refusal(send.call(PrivateNetwork.JOIN_CALL, noArgs, ID)) },
        change(PersonalRecords.DECIDE, PersonalRecords.TOO_LATE) { code, said -> PersonalRecords.refusal(code, said) },
        change(Mailboxes.OPEN, Mailboxes.TOO_LATE) { code, said -> Mailboxes.refusal(code, said) },
        change(Mailboxes.SUCCESSOR, Mailboxes.TOO_LATE) { code, said -> Mailboxes.refusal(code, said) },
        change(Mailboxes.CLOSE, Mailboxes.TOO_LATE) { code, said -> Mailboxes.refusal(code, said, running = true) },
        change(Mailboxes.EXTEND, Mailboxes.TOO_LATE) { code, said -> Mailboxes.refusal(code, said, running = true) },
        change(Installed.GIVE, Installed.TOO_LATE) { code, said -> Installed.refusal(code, said) },
        change(Installed.TAKE, Installed.TOO_LATE) { code, said -> Installed.refusal(code, said) },
        change(Installed.CONFIRM, Installed.TOO_LATE) { code, said -> Installed.refusal(code, said) },
        change(ApprovedDays.CANCEL, ApprovedDays.refusal(SignedDecision.EXPIRED_CODE)!!) { code, _ -> ApprovedDays.refusal(code) },
        change(AdminPhone.SETTING_SET, words = AdminPhone::settingRefusal), change(HrWrites.DECIDE_ALLOCATION) { code, _ -> HrWrites.decideRefusal(code) },
    ) + SignupDecision.entries.associate { d -> d.method to Page { send -> ServerSignups(none, send, Tracer()) { null }.decide(d, ID, noArgs).sentence } } +
        (AdminPhone.CHANGES - AdminPhone.SETTING_SET).associate { m -> change(m) { code, _ -> AdminPhone.refusal(code) } } +
        (HrWrites.CHANGES - HrWrites.DECIDE_ALLOCATION).associate { m -> change(m) { code, _ -> HrWrites.refusal(code) } } +
        HrRequests.CHANGES.associate { m -> change(m) { code, _ -> HrRequests.refusal(code) } }

    @Test
    fun everySignedCallHasItsLine() = assertEquals(SignedDecision.METHODS, pages.keys)

    @Test
    fun aClockAhead_isTheServersSentenceOnEveryPage() =
        assertEquals(pages.mapValues { CLOCK + it.value.after }, pages.mapValues { it.value.says(Transport { _, _, _ -> AHEAD }) })

    @Test
    fun anyOtherLateSignature_keepsThePagesWords() =
        assertEquals(pages.mapValues { it.value.late }, pages.mapValues { it.value.says(Transport { _, _, _ -> EXPIRED }) })

    /** The same for one the outbox kept and sent later: the change is named, then the server's sentence. */
    @Test
    fun aKeptOne_isToldTheSame() {
        for (method in SignedDecision.METHODS.filter(SignedDecision::resends)) {
            fun told(reply: Reply): String {
                val codes = RefusalCodes { _, _, _ -> reply }
                val result = Saver(Tracer(), codes).save(ID, "a", method, noArgs)
                val item = Pending(ID, method, noArgs, "Approval", "doc", "key", "worker@example.com", 0L, decision = "a.b", about = "The change")
                return (Outbox.settle(item, result, codes.take(ID)) as Settled.Done).told.sentence
            }
            assertTrue("$method: ${told(AHEAD)}", told(AHEAD) in setOf("Your change was not made: The change. $CLOCK", "Not accepted: The change. $CLOCK"))
            assertFalse(method, told(EXPIRED).contains(LATE))
        }
    }
}
