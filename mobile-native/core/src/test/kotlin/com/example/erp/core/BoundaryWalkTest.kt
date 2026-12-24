package com.example.erp.core

import com.example.erp.core.BoundaryWalk.Next
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in BoundaryWalk.kt; answers shaped as the owner's `site_boundary_service` with S5. */
class BoundaryWalkTest {
    private val p1 = BoundaryWalk.Point(12.9716, 77.5946, 4.5, "2026-12-10 09:00:01")
    private val p2 = BoundaryWalk.Point(12.9717, 77.5947, 5.0, "2026-12-10 09:00:11")

    /** As the connection hands a refusal on: 409 and the refusal's fields as text. */
    private fun refused(code: String, vararg more: Pair<String, String?>) = Reply.Answer(409, "x", mapOf("ok" to "false", "code" to code) + more)

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, null, mapOf("ok" to "true") + fields)

    @Test
    fun w1TheArguments() {
        val args = BoundaryWalk.addArgs("FSBS-1", listOf(p1, p2), 11, seq = true)
        assertEquals("FSBS-1", args["session"])
        assertEquals("11", args["seq"])
        assertEquals(
            "[{\"latitude\":12.9716,\"longitude\":77.5946,\"accuracy_m\":4.5,\"device_captured_at\":\"2026-12-10 09:00:01\"}," +
                "{\"latitude\":12.9717,\"longitude\":77.5947,\"accuracy_m\":5,\"device_captured_at\":\"2026-12-10 09:00:11\"}]",
            args["points"],
        )
        assertFalse("an older server: no seq", "seq" in BoundaryWalk.addArgs("FSBS-1", listOf(p1), 1, seq = false))
        assertThrows(IllegalArgumentException::class.java) { BoundaryWalk.addArgs("FSBS-1", listOf(p1), 0, seq = true) }
        assertThrows(IllegalArgumentException::class.java) { BoundaryWalk.addArgs("FSBS-1", listOf(p1.copy(capturedAt = "a\"b")), 1, seq = true) }
        assertTrue(BoundaryWalk.takesSeq("3b1c4c8c58ca"))
        assertFalse(BoundaryWalk.takesSeq("af4dd9747dd0"))
        assertFalse("S8 is built without S5 (3.54 c)", BoundaryWalk.takesSeq("dc161e3d7a9a"))
        // b92: S5 renewed takes `seq`; S8 after the owner's review still does not.
        for (s5 in listOf("0290a0959b72", "2f46d81a615b")) assertTrue(s5, BoundaryWalk.takesSeq(s5) && s5 in SignIn.KNOWN_CONTRACTS)
        assertFalse(BoundaryWalk.takesSeq("89bdaff6678a"))
        // b96: the S4-S9 joins and S10 with the owner's S4 and S5 take `seq`; S10 before S5 was merged in does not.
        for (join in listOf("d0428a2c64e4", "669353f820fe", "ec963aa6c1ef", "1e27474ad5a5", "2fcbbe845df8", "11477f79132f", "b584ec7f6d4e")) assertTrue(join, BoundaryWalk.takesSeq(join) && join in SignIn.KNOWN_CONTRACTS)
        for (s10 in listOf("af73aa097477", "08feda27490c")) assertFalse(s10, BoundaryWalk.takesSeq(s10))
        // b118 (14 Dec 2026): the owner's main after #364, #360 and #362 takes `seq`.
        for (main in listOf("3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "a3beb9083b9d")) assertTrue(main, BoundaryWalk.takesSeq(main) && main in SignIn.KNOWN_CONTRACTS)
        assertFalse(BoundaryWalk.takesSeq(null))
        assertEquals(mapOf("site" to "SITE-A"), BoundaryWalk.startArgs("SITE-A"))
        assertEquals(mapOf("site" to "SITE-A", "token" to "FSBT-1"), BoundaryWalk.startArgs("SITE-A", "FSBT-1"))
    }

    @Test
    fun w2PointsKept() {
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "10"), true, "S", 1, 10, 25))
        assertEquals("all kept: close", Next.Close("S"), BoundaryWalk.afterAdd(ok("count" to "25"), true, "S", 16, 10, 25))
        assertEquals("the server's count, not the batch", Next.Send("S", 8), BoundaryWalk.afterAdd(ok("count" to "7"), true, "S", 1, 10, 25))
        assertEquals("older server: the next batch", Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "7"), false, "S", 1, 10, 25))
        assertEquals(Next.Close("S"), BoundaryWalk.afterAdd(ok(), false, "S", 16, 10, 25))
    }

    @Test
    fun w3Repeated() {
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(ok("count" to "10", "repeated" to "true"), true, "S", 1, 10, 20))
        assertEquals(Next.Close("S"), BoundaryWalk.afterAdd(ok("count" to "20", "repeated" to "true"), true, "S", 11, 10, 20))
    }

    @Test
    fun w4SeqGap() {
        assertEquals("from count + 1 by itself", Next.Send("S", 6), BoundaryWalk.afterAdd(refused("seq_gap", "count" to "5"), true, "S", 11, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(refused("seq_gap"), true, "S", 11, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.REFUSED), BoundaryWalk.afterAdd(refused("seq_gap", "count" to "5"), false, "S", 11, 10, 20))
    }

    @Test
    fun w5SeqMismatch() {
        assertEquals(Next.Stop(BoundaryWalk.MISMATCH, "S"), BoundaryWalk.afterAdd(refused("seq_mismatch", "count" to "12"), true, "S", 11, 10, 20))
    }

    @Test
    fun w6SeqInvalid() {
        assertEquals(Next.Stop(BoundaryWalk.SEQ_INVALID, "S"), BoundaryWalk.afterAdd(refused("seq_invalid", "count" to "0"), true, "S", 1, 10, 20))
    }

    @Test
    fun w7Busy() {
        for (seq in listOf(true, false)) {
            assertEquals(Next.Again, BoundaryWalk.afterAdd(refused("busy"), seq, "S", 1, 10, 20))
            assertEquals(Next.Again, BoundaryWalk.afterStart(refused("busy"), seq, 0, null))
        }
        assertEquals(Next.Again, BoundaryWalk.afterClose(refused("busy"), "S"))
        assertEquals(Next.Again, BoundaryWalk.afterCancel(refused("busy")))
    }

    @Test
    fun w8LostAnswer() {
        val lost = Reply.NoConnection("timeout", sent = true)
        assertEquals("the same batch again, safe with seq", Next.Send("S", 11), BoundaryWalk.afterAdd(lost, true, "S", 11, 10, 20))
        assertEquals(Next.Send("S", 11), BoundaryWalk.afterAdd(Reply.Answer(502), true, "S", 11, 10, 20))
        assertEquals("a second start names the first", Next.Again, BoundaryWalk.afterStart(lost, true, 0, null))
        assertEquals(Next.Stop(BoundaryWalk.START_NOT_KNOWN), BoundaryWalk.afterStart(lost, false, 0, null))
        assertEquals("older server: told, with the walk to cancel", Next.Stop(BoundaryWalk.NOT_KNOWN, "S"), BoundaryWalk.afterAdd(lost, false, "S", 11, 10, 20))
        val unsafe = Reply.Unsafe("pin")
        assertEquals(Next.Stop(unsafe.sentence), BoundaryWalk.afterAdd(unsafe, true, "S", 11, 10, 20))
    }

    @Test
    fun w9OwnOpenSessionResumes() {
        val own = refused("session_open", "yours" to "true", "session" to "FSBS-7", "started_at" to "2026-12-10 08:50:00", "count" to "12", "may_cancel" to "true")
        assertEquals("from count + 1 by itself", Next.Send("FSBS-7", 13), BoundaryWalk.afterStart(own, true, 30, "FSBS-7"))
        assertEquals("all kept already: close", Next.Close("FSBS-7"), BoundaryWalk.afterStart(own, true, 12, "FSBS-7"))
        assertEquals("the phone holds fewer", Next.Stop(BoundaryWalk.POINTS_LOST, "FSBS-7"), BoundaryWalk.afterStart(own, true, 5, "FSBS-7"))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "FSBS-7"), BoundaryWalk.afterStart(refused("session_open", "yours" to "true", "session" to "FSBS-7"), true, 5, "FSBS-7"))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterStart(refused("session_open", "yours" to "true", "count" to "3"), true, 5, "FSBS-7"))
        assertEquals("older server: told", Next.Stop(BoundaryWalk.OWN_OPEN), BoundaryWalk.afterStart(own, false, 30, "FSBS-7"))
    }

    @Test
    fun w10AdminOrHrHeadMayCancel() {
        val other = refused("session_open", "yours" to "false", "session" to "FSBS-8", "count" to "40", "may_cancel" to "true")
        assertEquals(Next.AskCancel("FSBS-8"), BoundaryWalk.afterStart(other, true, 0, null))
        assertEquals("A walk is still open here. Cancel it?", BoundaryWalk.CANCEL_QUESTION)
        assertEquals(mapOf("session" to "FSBS-8"), BoundaryWalk.cancelArgs("FSBS-8"))
        assertEquals(Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(other, false, 0, null))
    }

    @Test
    fun w11SomeoneElsesWalk() {
        assertEquals(Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(refused("session_open", "yours" to "false", "count" to "40"), true, 0, null))
        assertEquals("no session: nothing to cancel", Next.Stop(BoundaryWalk.OTHER_OPEN), BoundaryWalk.afterStart(refused("session_open", "yours" to "false", "may_cancel" to "true"), true, 0, null))
    }

    @Test
    fun w12Refusals() {
        for (code in listOf("too_many_tries", "token_used", "token_cancelled", "session_closed", "idle", "point_inaccurate", "not_allowed", "boundary_locked", "site_unknown", "too_many_points")) {
            assertTrue(code, BoundaryWalk.sentence(code) != BoundaryWalk.REFUSED)
        }
        assertEquals(BoundaryWalk.REFUSED, BoundaryWalk.sentence("something_new"))
        assertEquals(Next.Stop(BoundaryWalk.sentence("too_many_tries")), BoundaryWalk.afterStart(refused("too_many_tries"), true, 0, null))
        assertEquals(Next.Stop(BoundaryWalk.sentence("token_used")), BoundaryWalk.afterClose(refused("token_used"), "S"))
        assertEquals(Next.Stop(BoundaryWalk.sentence("token_cancelled")), BoundaryWalk.afterClose(refused("token_cancelled"), "S"))
        assertEquals(Next.Stop(BoundaryWalk.sentence("session_closed")), BoundaryWalk.afterAdd(refused("session_closed"), true, "S", 1, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.sentence("point_inaccurate"), "S"), BoundaryWalk.afterAdd(refused("point_inaccurate", "count" to "3"), true, "S", 4, 10, 20))
    }

    @Test
    fun w13Started() {
        assertEquals(Next.Send("FSBS-9", 1), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), true, 3, null))
        assertEquals(Next.Send("FSBS-9", 1), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), false, 3, null))
    }

    @Test
    fun w14CloseAndCancel() {
        assertEquals(Next.Done(BoundaryWalk.CLOSED), BoundaryWalk.afterClose(ok("site" to "SITE-A", "points" to "20", "area_m2" to "1200.5"), "S"))
        assertEquals(Next.Done(BoundaryWalk.CANCELLED), BoundaryWalk.afterCancel(ok()))
        assertEquals("already ended", Next.Done(BoundaryWalk.CANCELLED), BoundaryWalk.afterCancel(refused("session_closed")))
        assertEquals("a lost cancel is asked again", Next.Again, BoundaryWalk.afterCancel(Reply.NoConnection("x")))
    }

    @Test
    fun w15Damaged() {
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED), BoundaryWalk.afterStart(ok(), true, 0, null))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(ok(), true, "S", 1, 10, 20))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(ok("count" to "-1"), true, "S", 1, 10, 20))
        // More kept than this phone ever sent (points 1 to 10): not this walk's answer, never a close.
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(ok("count" to "11"), true, "S", 1, 10, 10))
        assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "S"), BoundaryWalk.afterAdd(ok("count" to "30", "repeated" to "true"), true, "S", 11, 10, 20))
        assertEquals("exactly what was sent: close", Next.Close("S"), BoundaryWalk.afterAdd(ok("count" to "10"), true, "S", 1, 10, 10))
    }

    @Test
    fun w16AnotherWalkIsNeverMixed() {
        val own = refused("session_open", "yours" to "true", "session" to "FSBS-7", "count" to "4", "may_cancel" to "true")
        assertEquals("held points went to another walk", Next.Stop(BoundaryWalk.POINTS_LOST, "FSBS-7"), BoundaryWalk.afterStart(own, true, 30, "FSBS-6"))
        assertEquals("a fresh walk meets an old one with points", Next.Stop(BoundaryWalk.POINTS_LOST, "FSBS-7"), BoundaryWalk.afterStart(own, true, 30, null))
        val empty = refused("session_open", "yours" to "true", "session" to "FSBS-7", "count" to "0", "may_cancel" to "true")
        assertEquals("the first start's answer was lost: that walk keeps nothing", Next.Send("FSBS-7", 1), BoundaryWalk.afterStart(empty, true, 30, null))
        assertEquals(Next.Stop(BoundaryWalk.POINTS_LOST, "FSBS-7"), BoundaryWalk.afterStart(empty, true, 30, "FSBS-6"))
    }

    @Test
    fun w17NoPointHeldYet() {
        assertEquals(Next.WaitForPoints("FSBS-9"), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), true, 0, null))
        assertEquals(Next.WaitForPoints("FSBS-9"), BoundaryWalk.afterStart(ok("session" to "FSBS-9"), false, 0, null))
        val empty = refused("session_open", "yours" to "true", "session" to "FSBS-9", "count" to "0", "may_cancel" to "true")
        assertEquals(Next.WaitForPoints("FSBS-9"), BoundaryWalk.afterStart(empty, true, 0, null))
        assertEquals(Next.WaitForPoints("FSBS-9"), BoundaryWalk.afterStart(empty, true, 0, "FSBS-9"))
    }

    @Test
    fun w18ALostCloseIsSettledByItself() {
        val lost = Reply.NoConnection("timeout", sent = true)
        assertEquals(Next.CheckClose("S"), BoundaryWalk.afterClose(lost, "S"))
        assertEquals(Next.CheckClose("S"), BoundaryWalk.afterClose(Reply.Answer(502), "S", BoundaryWalk.CloseSend.NOT_ACCEPTED))
        assertEquals(mapOf("site" to "SITE-A"), BoundaryWalk.boundaryArgs("SITE-A"))
        val accepted = listOf(mapOf("name" to "S", "closed_at" to "2026-12-10 09:30:00"), mapOf("name" to "OLD"))
        assertEquals("accepted there: done", Next.Done(BoundaryWalk.CLOSED), BoundaryWalk.afterCheck(ok(), accepted, "S"))
        assertEquals("not there: the same signed close again", Next.CloseAgain("S", BoundaryWalk.CloseSend.NOT_ACCEPTED), BoundaryWalk.afterCheck(ok(), listOf(mapOf("name" to "OLD")), "S"))
        assertEquals(Next.CloseAgain("S", BoundaryWalk.CloseSend.NOT_ACCEPTED), BoundaryWalk.afterCheck(ok(), emptyList<Any>(), "S"))
        assertEquals("the reading lost: read again", Next.Again, BoundaryWalk.afterCheck(lost, null, "S"))
        assertEquals("not allowed to read: close again unread", Next.CloseAgain("S", BoundaryWalk.CloseSend.UNCHECKED), BoundaryWalk.afterCheck(Reply.Answer(403), null, "S"))
        assertEquals(Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterCheck(ok(), "x", "S"))
        assertEquals(Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterCheck(ok(), listOf(mapOf("name" to 3)), "S"))
        // The close sent again: saved, or refused as no longer open.
        assertEquals(Next.Done(BoundaryWalk.CLOSED), BoundaryWalk.afterClose(ok(), "S", BoundaryWalk.CloseSend.NOT_ACCEPTED))
        assertEquals("W19: sent again and no longer open: cannot tell", Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterClose(refused("session_closed"), "S", BoundaryWalk.CloseSend.NOT_ACCEPTED))
        assertEquals("unread: cannot tell, says whom to ask", Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterClose(refused("session_closed"), "S", BoundaryWalk.CloseSend.UNCHECKED))
        // Every "cannot tell" sentence says what happens next (cleanup 3.53 b: the exact words).
        assertEquals("No answer came, so the app cannot tell whether the points were kept. Cancel this walk and walk again.", BoundaryWalk.NOT_KNOWN)
        assertEquals("No answer came, so the app cannot tell whether the walk was started. Start it again; if it says your walk is still open, cancel that walk first.", BoundaryWalk.START_NOT_KNOWN)
        assertEquals("The app cannot tell whether the boundary was saved. The project managers are told when it is; ask one of them before walking again.", BoundaryWalk.CLOSE_NOT_KNOWN)
        assertEquals("The app cannot tell whether the zone was saved. Look at the site's zones before walking again.", BoundaryWalk.ZONE_CLOSE_NOT_KNOWN)
    }

    @Test
    fun w19ACloseSentAgainAndRefusedAsClosedCannotTell() {
        // 3.53 a: after a reading (not accepted then) or unread, `session_closed` may follow the first close's acceptance.
        for (how in listOf(BoundaryWalk.CloseSend.NOT_ACCEPTED, BoundaryWalk.CloseSend.UNCHECKED)) {
            assertEquals(how.name, Next.Stop(BoundaryWalk.CLOSE_NOT_KNOWN), BoundaryWalk.afterClose(refused("session_closed"), "S", how))
            assertEquals(how.name, Next.Stop(BoundaryWalk.ZONE_CLOSE_NOT_KNOWN), BoundaryWalk.afterClose(refused("session_closed"), "S", how, zoneWalk = true))
        }
        assertEquals("the first close: the walk ended", Next.Stop(BoundaryWalk.sentence("session_closed")), BoundaryWalk.afterClose(refused("session_closed"), "S"))
    }

    @Test
    fun w20AZoneWalkWhoseNameIsTakenIsKeptForANewName() {
        assertEquals(mapOf("site" to "SITE-A", "zone" to "Camp north"), BoundaryWalk.startArgs("SITE-A", zone = "  Camp   north "))
        assertEquals("a blank name: the boundary walk", mapOf("site" to "SITE-A"), BoundaryWalk.startArgs("SITE-A", zone = "  "))
        assertEquals(mapOf("session" to "S", "signed" to "eyJ1", "signature" to "AQID"), BoundaryWalk.closeArgs("S", "eyJ1", "AQID"))
        assertEquals("the same signed close with the new name", mapOf("session" to "S", "signed" to "eyJ1", "signature" to "AQID", "zone" to "Camp 2"), BoundaryWalk.closeArgs("S", "eyJ1", "AQID", "Camp 2"))
        // W26: a zone walk's reason beside its name, trimmed; blank: none; never on an edge walk.
        assertEquals(mapOf("session" to "S", "signed" to "eyJ1", "signature" to "AQID", "zone" to "Camp 2", "reason" to "New camp opened"), BoundaryWalk.closeArgs("S", "eyJ1", "AQID", "Camp 2", " New camp opened "))
        assertFalse(BoundaryWalk.closeArgs("S", "eyJ1", "AQID", "Camp 2", " ").containsKey("reason"))
        assertFalse(BoundaryWalk.closeArgs("S", "eyJ1", "AQID", null, "New camp opened").containsKey("reason"))
        for (code in listOf("zone_label_taken", "zone_limit_reached", "zone_label_invalid")) {
            assertEquals(code, Next.NewName("S", Zones.refusal(code)!!), BoundaryWalk.afterClose(refused(code, "walk_open" to "true"), "S", zoneWalk = true))
            assertEquals("without walk_open: told, nothing kept", Next.Stop(Zones.refusal(code)!!), BoundaryWalk.afterClose(refused(code), "S", zoneWalk = true))
            assertEquals("at start: told in the same words", Next.Stop(Zones.refusal(code)!!), BoundaryWalk.afterStart(refused(code), false, 0, null))
        }
        assertEquals("too far: the walk is refused", Next.Stop(Zones.refusal("zone_too_far")!!), BoundaryWalk.afterClose(refused("zone_too_far"), "S", zoneWalk = true))
        assertEquals(Next.Done(BoundaryWalk.ZONE_PROPOSED), BoundaryWalk.afterClose(ok("zone" to "FSZ-1", "zone_status" to "Proposed"), "S", zoneWalk = true))
        for (no in listOf("false", null)) assertEquals("$no", Next.Done(BoundaryWalk.ZONE_PROPOSED), BoundaryWalk.afterClose(ok("zone_status" to "Proposed", "may_decide" to no), "S", zoneWalk = true))
        assertEquals("may approve it: where to do it", Next.Done(Zones.APPROVE_IT), BoundaryWalk.afterClose(ok("zone_status" to "Proposed", "may_decide" to "true"), "S", zoneWalk = true))
        assertEquals(Next.Done(BoundaryWalk.ZONE_APPROVED), BoundaryWalk.afterClose(ok("zone_status" to "Approved", "may_decide" to "true"), "S", zoneWalk = true))
        assertEquals(Next.Done(BoundaryWalk.ZONE_APPROVED), BoundaryWalk.afterClose(ok("zone" to "FSZ-1", "zone_status" to "Approved"), "S", zoneWalk = true))
        assertEquals("a state not known: never claimed in use", Next.Done(BoundaryWalk.ZONE_SAVED), BoundaryWalk.afterClose(ok("zone" to "FSZ-1", "zone_status" to "Other"), "S", zoneWalk = true))
    }

    @Test
    fun w21AZoneWalksLostCloseIsSentAgainUnread() {
        val lost = Reply.NoConnection("timeout", sent = true)
        assertEquals(Next.CloseAgain("S", BoundaryWalk.CloseSend.UNCHECKED), BoundaryWalk.afterClose(lost, "S", zoneWalk = true))
        assertEquals(Next.Done(BoundaryWalk.ZONE_PROPOSED), BoundaryWalk.afterClose(ok("zone_status" to "Proposed"), "S", BoundaryWalk.CloseSend.UNCHECKED, zoneWalk = true))
    }

    /**
     * The rows together against a pretend S5 server: a lost answer and a stopped app resumed; what the phone sends is
     * counted against what the server keeps, and the server keeps exactly the walk's points in walking order.
     */
    @Test
    fun aWalkAgainstAPretendServer() {
        val walk = (1..23).map { p1.copy(latitude = 12.9 + it / 10_000.0, capturedAt = "2026-12-10 09:00:%02d".format(it)) }
        val objects = Regex("\\{[^}]*\\}")
        val expected = objects.findAll(BoundaryWalk.addArgs("S1", walk, 1, seq = true)["points"]!!).map { it.value }.toList()
        val kept = mutableListOf<String>()
        var sentPoints = 0
        var adds = 0
        var started = false
        val server = Transport { method, args, _ ->
            when (method) {
                BoundaryWalk.START -> if (!started) ok("session" to "S1").also { started = true }
                else refused("session_open", "yours" to "true", "session" to "S1", "count" to kept.size.toString(), "may_cancel" to "true")
                BoundaryWalk.ADD_POINTS -> {
                    val seq = args["seq"]!!.toInt()
                    val points = objects.findAll(args["points"]!!).map { it.value }.toList()
                    sentPoints += points.size
                    if (seq > kept.size + 1) return@Transport refused("seq_gap", "count" to kept.size.toString())
                    points.drop(kept.size - seq + 1).forEach { kept += it }
                    // The second batch is kept, but its answer is lost.
                    if (++adds == 2) Reply.NoConnection("lost", sent = true) else ok("count" to kept.size.toString())
                }
                else -> error(method)
            }
        }
        fun run(start: Next, held: List<BoundaryWalk.Point>): Next {
            var next = start
            while (next is Next.Send) {
                val batch = held.drop(next.from - 1).take(5)
                val args = BoundaryWalk.addArgs(next.session, batch, next.from, seq = true)
                next = BoundaryWalk.afterAdd(server.call(BoundaryWalk.ADD_POINTS, args, "t"), true, next.session, next.from, batch.size, held.size)
            }
            return next
        }
        fun start(held: List<BoundaryWalk.Point>, heldSession: String?) =
            BoundaryWalk.afterStart(server.call(BoundaryWalk.START, BoundaryWalk.startArgs("SITE-A"), "t"), true, held.size, heldSession)
        // 10 points walked: batches 1-5 and 6-10; the second's answer is lost, so 6-10 go again and add nothing.
        assertEquals(Next.Close("S1"), run(start(walk.take(10), null), walk.take(10)))
        assertEquals(expected.take(10), kept)
        assertEquals("15 sent for 10 kept: one batch went twice", 15, sentPoints)
        // The app stopped before the close; the walk went on. Started again, `start` names the same walk: from 11.
        assertEquals(Next.Close("S1"), run(start(walk, "S1"), walk))
        assertEquals(expected, kept)
        assertEquals("the resume sends only points 11 to 23", 15 + 13, sentPoints)
    }

    @Test
    fun w12TheSignatureRefusalsOfTheClose() {
        assertEquals(Next.Stop("The walk's signature was not accepted. Cancel this walk and walk again."), BoundaryWalk.afterClose(refused("signature_invalid"), "S1"))
        assertEquals(Next.Stop("The signed points differ from the ones the company system kept. Cancel this walk and walk again."), BoundaryWalk.afterClose(refused("signature_mismatch"), "S1"))
        assertEquals(Next.Stop("This phone's key is not set up on the company system for signing walks. Ask the admin."), BoundaryWalk.afterClose(refused("signature_unavailable"), "S1"))
    }

    @Test
    fun w22AFixWhileWalking() {
        val limits = BoundaryWalk.Limits(20.0, 500)
        val kept = BoundaryWalk.take(12.97160004, 77.59460006, 4.51, false, "2026-12-10 09:00:01", null, limits)
        assertEquals(BoundaryWalk.Heard.Kept(BoundaryWalk.Point(12.9716, 77.5946001, 4.6, "2026-12-10 09:00:01")), kept)
        assertEquals("exactly the limit is kept", 20.0, (BoundaryWalk.take(12.9716, 77.5946, 20.0, false, "t", null, limits) as BoundaryWalk.Heard.Kept).point.accuracyM, 0.0)
        val rough = BoundaryWalk.take(12.9716, 77.5946, 20.01, false, "t", null, limits)
        assertEquals(
            "rounded up, so 20.01 m is worse than 20 m",
            "This phone's place is known only within 21 m; a point must be within 20 m. It is not used. Keep to open sky and wait for a better signal.",
            (rough as BoundaryWalk.Heard.Left).sentence,
        )
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.MADE_UP), BoundaryWalk.take(12.9716, 77.5946, 3.0, true, "t", null, limits))
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.NO_ACCURACY), BoundaryWalk.take(12.9716, 77.5946, 0.0, false, "t", null, limits))
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.NO_ACCURACY), BoundaryWalk.take(Double.NaN, 77.5946, 3.0, false, "t", null, limits))
        // About 3.3 m north of p1: standing still; about 11 m: a new point.
        assertEquals(BoundaryWalk.Heard.Near, BoundaryWalk.take(12.97163, 77.5946, 3.0, false, "t", p1, limits))
        assertTrue(BoundaryWalk.take(12.9717, 77.5946, 3.0, false, "t", p1, limits) is BoundaryWalk.Heard.Kept)
    }

    @Test
    fun w23TheDistanceSoFar() {
        val a = BoundaryWalk.Point(12.0, 77.0, 3.0, "t")
        val b = a.copy(latitude = 12.001)
        assertEquals(111.2, BoundaryWalk.metres(a, b), 0.2)
        assertEquals("0 m", BoundaryWalk.distance(emptyList()))
        assertEquals("0 m", BoundaryWalk.distance(listOf(a)))
        assertEquals("222 m", BoundaryWalk.distance(listOf(a, b, a)))
        assertEquals("1.1 km", BoundaryWalk.distance(listOf(a, a.copy(latitude = 12.01))))
    }

    @Test
    fun w24TheStartsSettings() {
        assertEquals(BoundaryWalk.Limits(15.0, 300), BoundaryWalk.limits(mapOf("point_accuracy_m" to 15.0, "max_points" to 300, "min_area_m2" to 100.0)))
        assertEquals(BoundaryWalk.Limits(15.5, 300), BoundaryWalk.limits(mapOf("point_accuracy_m" to "15.5", "max_points" to "300")))
        assertEquals(null, BoundaryWalk.limits(mapOf("max_points" to 300)))
        assertEquals(null, BoundaryWalk.limits(mapOf("point_accuracy_m" to "x", "max_points" to 300)))
        assertEquals(null, BoundaryWalk.limits(mapOf("point_accuracy_m" to 0, "max_points" to 300)))
        assertEquals(null, BoundaryWalk.limits("damaged"))
        assertEquals(null, BoundaryWalk.limits(null))
    }

    @Test
    fun w25TheSignedWalk() {
        val signed = BoundaryWalk.signed("walker@example.com", "SITE-A", "FSBS-1", listOf(p1, p2), "2026-12-10 09:10:00")
        val json = String(java.util.Base64.getUrlDecoder().decode(signed), Charsets.UTF_8)
        assertEquals(
            "{\"user\":\"walker@example.com\",\"site\":\"SITE-A\",\"session\":\"FSBS-1\",\"points\":[[1,12.9716,77.5946,4.5,\"2026-12-10 09:00:01\"]," +
                "[2,12.9717,77.5947,5.0,\"2026-12-10 09:00:11\"]],\"closed_at\":\"2026-12-10 09:10:00\"}",
            json,
        )
        assertFalse("base64url without padding", '=' in signed || '+' in signed || '/' in signed)
        // What the key signs: the boundary prefix and these JSON bytes (AppKey's Purpose.BOUNDARY).
        assertEquals("unformat-boundary-v1\n$json", String(Attendance.signatureInput(signed, "unformat-boundary-v1\n")!!, Charsets.UTF_8))
        // One fingerprint for the walk of a new zone and its approval (#225): today's fields, then the approval's.
        val approval = ZoneApproval("Camp", "New camp opened", 1_798_087_500_000, java.time.ZoneId.of("Asia/Kolkata"), null)
        val both = String(java.util.Base64.getUrlDecoder().decode(BoundaryWalk.signed("walker@example.com", "SITE-A", "FSBS-1", listOf(p1, p2), "2026-12-10 09:10:00", approval)), Charsets.UTF_8)
        assertEquals(json.dropLast(1) + ",\"label\":\"Camp\",\"reason\":\"New camp opened\",\"signed_at\":\"2026-12-24T10:15:00+05:30\"}", both)
    }

    // ---- P302: corner points.

    @Test
    fun w27TheCornerWayIsOfferedOnlyWhereTheServerTakesIt() {
        val corners = BoundaryWalk.CORNER_CONTRACTS.first()
        assertEquals(BoundaryWalk.CornerLimits(50, 15), BoundaryWalk.cornerWay(corners, AppSettings.DEFAULTS))
        assertEquals(BoundaryWalk.CornerLimits(30, 20), BoundaryWalk.cornerWay(corners, AppSettings.parse(mapOf("boundary_corner_offset_max_m" to 30, "boundary_corner_offset_manual_max_m" to 20)).settings))
        assertEquals("never above the main limit", BoundaryWalk.CornerLimits(10, 10), BoundaryWalk.cornerWay(corners, AppSettings.parse(mapOf("boundary_corner_offset_max_m" to 10, "boundary_corner_offset_manual_max_m" to 20)).settings))
        assertEquals(null, BoundaryWalk.cornerWay(corners, AppSettings.parse(mapOf("boundary_corner_points" to "no")).settings))
        assertEquals("an older server drops `way` and the typed distance", null, BoundaryWalk.cornerWay("04853b047267", AppSettings.DEFAULTS))
        assertEquals(null, BoundaryWalk.cornerWay(null, AppSettings.DEFAULTS))
        assertTrue(BoundaryWalk.CORNER_CONTRACTS.all {
            it in SignIn.KNOWN_CONTRACTS && it in BoundaryWalk.SEQ_CONTRACTS && it in Zones.ZONE_CONTRACTS && it in AdminPhone.ADMIN_CONTRACTS &&
                it in LeaveSend.CONTRACTS && it in HrWrites.CONTRACTS
        })
        assertEquals("corners", BoundaryWalk.startArgs("SITE-A", corners = true)["way"])
        assertFalse("way" in BoundaryWalk.startArgs("SITE-A"))
    }

    @Test
    fun w28ACornerTap() {
        val limits = BoundaryWalk.DEFAULT_LIMITS
        val kept = BoundaryWalk.tapCorner(12.97160004, 77.5946, 4.51, false, "t1", null, limits) as BoundaryWalk.Heard.Kept
        assertEquals(BoundaryWalk.Point(12.9716, 77.5946, 4.6, "t1"), kept.point)
        assertEquals("Corner 1 recorded, within 5 m.", BoundaryWalk.cornerKept(1, kept.point))
        assertEquals(
            BoundaryWalk.Heard.Left("This phone's place is known only within 31 m; a corner needs 20 m. Not used. Step into the open, away from walls and trees, and tap again."),
            BoundaryWalk.tapCorner(12.9716, 77.5946, 30.01, false, "t", null, limits),
        )
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.MADE_UP), BoundaryWalk.tapCorner(12.9716, 77.5946, 4.0, true, "t", null, limits))
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.NO_ACCURACY), BoundaryWalk.tapCorner(12.9716, 77.5946, 0.0, false, "t", null, limits))
        // A double tap (about 2 m on) is said and left out; the next corner 11 m on is kept.
        assertEquals(BoundaryWalk.Heard.Left(BoundaryWalk.CORNER_NEAR), BoundaryWalk.tapCorner(12.97162, 77.5946, 4.0, false, "t", p1, limits))
        assertTrue(BoundaryWalk.tapCorner(12.9717, 77.5946, 4.0, false, "t", p1, limits) is BoundaryWalk.Heard.Kept)
    }

    @Test
    fun w29ATypedCorner() {
        val limits = BoundaryWalk.DEFAULT_LIMITS
        val kept = (BoundaryWalk.tapCorner(12.9716, 77.5946, 6.0, false, "t1", p1, limits, offsetM = 12.5, bearing = 225.0, by = BoundaryWalk.HAND) as BoundaryWalk.Heard.Kept).point
        assertEquals(BoundaryWalk.Point(12.9716, 77.5946, 6.0, "t1", 12.5, 225.0, "hand"), kept)
        assertEquals("Corner 4 recorded: about 12.5 m to the south-west of where you stood. Your place was known within 6 m.", BoundaryWalk.cornerKept(4, kept))
        assertEquals(
            "[{\"latitude\":12.9716,\"longitude\":77.5946,\"accuracy_m\":6,\"offset_m\":12.5,\"offset_bearing\":225,\"offset_by\":\"hand\",\"device_captured_at\":\"t1\"}]",
            BoundaryWalk.addArgs("FSBS-1", listOf(kept), 1, seq = true)["points"],
        )
        assertThrows(IllegalArgumentException::class.java) { BoundaryWalk.addArgs("FSBS-1", listOf(kept.copy(by = "map")), 1, seq = true) }
        val json = String(java.util.Base64.getUrlDecoder().decode(BoundaryWalk.signed("w", "S", "F", listOf(p1, kept), "c")), Charsets.UTF_8)
        assertTrue(json, "[[1,12.9716,77.5946,4.5,\"2026-12-10 09:00:01\"],[2,12.9716,77.5946,6.0,\"t1\",12.5,225.0,\"hand\"]]" in json)
        // The distance: a number from 1 to the admin's limit, to 0.1 m; by hand only to its own shorter limit.
        val corner = BoundaryWalk.CornerLimits(50, 15)
        assertEquals(12.3, BoundaryWalk.typedDistance(" 12,34 ", corner, byHand = false))
        assertEquals(50.0, BoundaryWalk.typedDistance("50", corner, byHand = false))
        assertEquals(15.0, BoundaryWalk.typedDistance("15", corner, byHand = true))
        assertEquals(null, BoundaryWalk.typedDistance("15.1", corner, byHand = true))
        for (bad in listOf("", "x", "0.5", "-3", "50.1")) assertEquals(bad, null, BoundaryWalk.typedDistance(bad, corner, byHand = false))
        assertEquals("Type a distance from 1 to 50 m.", BoundaryWalk.distanceProblem("", corner, byHand = false))
        assertEquals("Type a distance from 1 to 15 m.", BoundaryWalk.distanceProblem("0", corner, byHand = true))
        assertEquals("A corner may be at most 50 m from where you stand. Go nearer and try again.", BoundaryWalk.distanceProblem("60", corner, byHand = false))
        assertEquals("Without the compass, a corner may be at most 15 m away. Go nearer and try again.", BoundaryWalk.distanceProblem("20", corner, byHand = true))
        assertEquals(null, BoundaryWalk.distanceProblem("20", corner, byHand = false))
        assertEquals(null, BoundaryWalk.distanceProblem("12", corner, byHand = true))
    }

    @Test
    fun w30TheDirection() {
        assertEquals(0.0, BoundaryWalk.trueBearing(359.7, 0.0), 0.0)
        assertEquals(1.0, BoundaryWalk.trueBearing(359.7, 1.2), 0.0)
        assertEquals(359.0, BoundaryWalk.trueBearing(-1.2, 0.0), 0.0)
        assertEquals(90.0, BoundaryWalk.trueBearing(90.4, -0.4), 0.0)
        assertEquals(listOf("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"), BoundaryWalk.DIRECTIONS.map { BoundaryWalk.direction(it.second) })
        assertEquals("north", BoundaryWalk.direction(355.0))
        assertEquals("north-east", BoundaryWalk.direction(22.5))
        assertEquals("Direction: 245°, south-west, from the phone's compass.", BoundaryWalk.compassLine(245.0))
        assertEquals("Direction: north-east, chosen by you.", BoundaryWalk.chosenLine(45.0))
    }

    @Test
    fun w31TheCornerRefusals() {
        assertEquals(BoundaryWalk.CORNERS_OFF, BoundaryWalk.sentence("corner_points_off"))
        assertEquals(Next.Stop(BoundaryWalk.CORNERS_OFF), BoundaryWalk.afterStart(refused("corner_points_off"), true, 0, null))
        assertEquals(Next.Stop(BoundaryWalk.WAY_INVALID), BoundaryWalk.afterStart(refused("way_invalid"), true, 0, null))
        assertEquals(BoundaryWalk.WAY_INVALID, BoundaryWalk.sentence("way_invalid"))
    }

    @Test
    fun w32OnlyTheCornersTheServerNamesAreRecordedAgain() {
        assertEquals(
            Next.Redo("FSBS-1", 3, listOf(5 to "Corner 5 is now too far for the admin's limit. Record it again.", 7 to "Corner 7 is now too far for the admin's limit. Record it again.")),
            BoundaryWalk.afterAdd(refused("offset_too_far", "count" to "3", "bad" to "[7, 5]"), true, "FSBS-1", 4, 4, 8),
        )
        assertEquals(
            Next.Redo("FSBS-1", 3, listOf(4 to "Corner 4 could not be read. Record it again.")),
            BoundaryWalk.afterAdd(refused("offset_invalid", "count" to "3", "bad" to "[4]"), true, "FSBS-1", 4, 1, 4),
        )
        // Damaged: no `bad`, a kept corner named, one the phone does not hold, no count.
        for (more in listOf(arrayOf("count" to "3"), arrayOf("count" to "3", "bad" to "[3]"), arrayOf("count" to "3", "bad" to "[9]"), arrayOf("bad" to "[4]"), arrayOf("count" to "3", "bad" to "[x]"), arrayOf("count" to "3", "bad" to "[]"))) {
            assertEquals(Next.Stop(BoundaryWalk.DAMAGED, "FSBS-1"), BoundaryWalk.afterAdd(refused("offset_too_far", *more), true, "FSBS-1", 4, 4, 8))
        }
    }

    @Test
    fun w33TheOpenWalkGoesOnInTheServersWay() {
        assertEquals(true, BoundaryWalk.resumedWay(refused("session_open", "yours" to "true", "session" to "FSBS-1", "count" to "4", "way" to "corners")))
        assertEquals(false, BoundaryWalk.resumedWay(refused("session_open", "yours" to "true", "session" to "FSBS-1", "count" to "4", "way" to "walk")))
        assertEquals("an older server names no way", null, BoundaryWalk.resumedWay(refused("session_open", "yours" to "true", "session" to "FSBS-1", "count" to "4")))
        assertEquals("someone else's walk", null, BoundaryWalk.resumedWay(refused("session_open", "yours" to "false", "way" to "corners")))
        assertEquals(null, BoundaryWalk.resumedWay(ok("session" to "FSBS-1", "way" to "corners")))
        assertEquals(Next.Stop(BoundaryWalk.WAY_MISMATCH, "FSBS-1"), BoundaryWalk.afterAdd(refused("way_mismatch", "count" to "3"), true, "FSBS-1", 4, 1, 4))
    }

    @Test
    fun w34TypedCornersDoNotCountTowardsTheFewestStoodOn() {
        val stood = BoundaryWalk.Point(17.4, 78.4, 5.0, "2026-12-20 09:00:00")
        val typed = stood.copy(offsetM = 10.0, bearing = 90.0, by = "compass")
        val east = { m: Double -> stood.copy(longitude = stood.longitude + m / (111_195.0 * kotlin.math.cos(Math.toRadians(stood.latitude)))) }
        assertEquals(false, BoundaryWalk.enoughStood(listOf(stood, east(20.0), typed, typed), 3))
        assertEquals(true, BoundaryWalk.enoughStood(listOf(stood, east(20.0), east(40.0), typed), 3))
        assertEquals(false, BoundaryWalk.enoughStood(listOf(typed, typed, typed, typed), 3))
        // #430: tap at A, type, tap at A, type, tap at A counts once, as on the server; 5 m apart counts.
        assertEquals(1, BoundaryWalk.stoodCorners(listOf(stood, typed, stood, typed, stood)))
        assertEquals(2, BoundaryWalk.stoodCorners(listOf(stood, east(4.9), east(10.0))))
        assertEquals(3, BoundaryWalk.stoodCorners(listOf(stood, east(5.1), east(10.2))))
        assertEquals("Stand on at least 4 corners. Type a corner only when you cannot reach it.", BoundaryWalk.stoodTooFew(4))
        assertEquals(Next.MoreCorners("FSBS-1", 5), BoundaryWalk.afterClose(refused("too_few_stood", "least" to "5"), "FSBS-1"))
        assertEquals(4, BoundaryWalk.cornerWay(BoundaryWalk.CORNER_CONTRACTS.first(), AppSettings.parse(mapOf("boundary_corner_min_stood" to 4)).settings)?.minStood)
    }

    @Test
    fun `W35 a corner walk whose corners cross is told in its own words, an edge walk as before`() {
        assertEquals(Next.Stop("The corners cross over each other. Tap them in order around the site."),
            BoundaryWalk.afterClose(refused("boundary_crosses"), "FSBS-1", corners = true))
        assertEquals(Next.Stop(BoundaryWalk.sentence("boundary_crosses")), BoundaryWalk.afterClose(refused("boundary_crosses"), "FSBS-1"))
    }
}
