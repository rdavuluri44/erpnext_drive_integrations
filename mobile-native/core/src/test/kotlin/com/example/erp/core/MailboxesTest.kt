package com.example.erp.core

import java.time.Instant
import java.time.ZoneId
import java.util.TimeZone
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in Mailboxes.kt (MA rows). */
class MailboxesTest {
    private val site = ZoneId.of("Asia/Kolkata")

    /** 28 December 2026, 10:15 at the site. */
    private val at = Instant.parse("2026-12-28T04:45:00Z").epochSecond

    private val shared: Map<String, Any?> = mapOf(
        "id" to "s1", "mailbox" to "accounts@example.com", "kind" to "shared", "whose" to "", "name" to "Meena", "until" to null,
        "may_decide" to true, "may_extend" to false, "ends_soon" to false,
    )
    private val left = shared + mapOf("id" to "l1", "mailbox" to "priya@example.com", "kind" to "left", "whose" to "Priya", "until" to at, "may_extend" to true)
    private val urgent = left + mapOf("id" to "e1", "kind" to "emergency", "may_extend" to false)
    private val found = shared + mapOf("id" to "f1", "kind" to "found", "name" to "ravi@example.com")

    private val accounts: Map<String, Any?> = mapOf("address" to "accounts@example.com", "kind" to "shared", "whose" to "", "left" to false, "owner_decides" to false, "may_decide" to true)
    private val priya = accounts + mapOf("address" to "priya@example.com", "kind" to "personal", "whose" to "Priya", "left" to true)
    private val ravi = accounts + mapOf("address" to "ravi@example.com", "kind" to "personal", "whose" to "Ravi")
    private val meena: Map<String, Any?> = mapOf("user" to "meena@example.com", "name" to "Meena", "shared" to true, "personal" to true, "owner_may" to false)

    private fun read(
        open: Any? = emptyList<Any>(), boxes: Any? = listOf(accounts, priya, ravi), readers: Any? = listOf(meena), decides: String? = "hr_head", hours: String? = "24", days: String? = "90",
    ) = Mailboxes.read(open, boxes, readers, decides, hours, days)

    private fun row(fields: Map<String, Any?>) = read(open = listOf(fields))!!.open.single()
    private fun box(fields: Map<String, Any?>) = read(boxes = listOf(fields))!!.boxes.single()
    private val who = read()!!.readers.single()

    /** Without the places where a long address may go on in the next line. */
    private fun String.plain() = replace("\u200B", "")
    private fun said(fields: Map<String, Any?>, zone: ZoneId? = site) = Mailboxes.rowText(row(fields), zone).plain()

    @Test
    fun ma1_theListIsReadStrictlyAndNothingGuessed() {
        val all = read(open = listOf(shared, left, urgent, found))!!
        assertEquals(listOf(MailboxKind.SHARED, MailboxKind.LEFT, MailboxKind.EMERGENCY, MailboxKind.FOUND), all.open.map { it.kind })
        assertFalse(all.unread)
        for (bad in listOf("id" to null, "id" to " ", "kind" to "other", "kind" to null, "mailbox" to "", "name" to null, "whose" to "")) {
            val list = read(open = listOf(left + bad))!!
            assertEquals("$bad", emptyList<OpenMailbox>(), list.open)
            assertTrue("$bad: said", list.unread)
        }
        for (bad in listOf("address" to null, "kind" to "archive", "whose" to "")) read(boxes = listOf(priya + bad))!!.let { assertTrue("$bad", it.boxes.isEmpty() && it.unread) }
        for (bad in listOf("user" to null, "name" to "")) read(readers = listOf(meena + bad))!!.let { assertTrue("$bad", it.readers.isEmpty() && it.unread) }
        assertTrue(read(open = listOf("x", null))!!.unread)
        assertNull(read(open = null))
        assertNull(read(boxes = "x"))
        assertNull(read(readers = null))
        // A yes is only the server's clear yes.
        for (no in listOf(null, "true", 1, false)) {
            assertFalse("$no", box(accounts + ("may_decide" to no)).mayDecide)
            assertFalse("$no", row(left + ("may_extend" to no)).mayExtend)
        }
        assertFalse("only a leaver's opening is made longer", row(urgent + ("may_extend" to true)).mayExtend)
    }

    @Test
    fun ma2_secondsAreShownInTheSitesZoneWhateverThePhonesIs() {
        val phone = TimeZone.getDefault()
        try {
            for (zone in listOf("America/New_York", "Asia/Tokyo")) {
                TimeZone.setDefault(TimeZone.getTimeZone(zone))
                assertEquals("28-Dec-26, 10:15", Mailboxes.time(at, site))
                // 19:00 UTC on the 27th is 00:30 on the 28th at the site.
                assertEquals("28-Dec-26, 00:30", Mailboxes.time(Instant.parse("2026-12-27T19:00:00Z").epochSecond, site))
            }
        } finally {
            TimeZone.setDefault(phone)
        }
        for (none in listOf(null, 0L, -1L, Long.MAX_VALUE)) assertNull("$none", Mailboxes.time(none, site))
        assertNull(Mailboxes.time(at, null))
        assertEquals("Meena reads Priya's mailbox (emergency). It closes by itself.", said(urgent, zone = null))
        assertEquals("Priya (left): Meena can read it. It closes by itself.", said(left + ("until" to null)))
    }

    @Test
    fun ma3_theAgreedSentenceOfEachRow() {
        assertEquals("Meena opens accounts@example.com", said(shared))
        assertEquals("ravi@example.com could already open accounts@example.com before.", said(found))
        assertEquals("Meena reads Priya's mailbox until 28-Dec-26, 10:15 (emergency)", said(urgent))
        assertEquals("Priya (left): Meena can read it until 28-Dec-26, 10:15.", said(left))
        val soon = left + ("ends_soon" to true)
        assertEquals("Meena can read the mailbox of Priya, who has left, until 28-Dec-26, 10:15. Extend it if Meena still needs it.", said(soon))
        assertEquals("not told to do what cannot be done", "Priya (left): Meena can read it until 28-Dec-26, 10:15.", said(soon + ("may_extend" to false)))
        assertEquals("Close accounts@example.com for Meena?", Mailboxes.closeQuestion(row(shared)).plain())
        assertEquals("Close Priya's mailbox for Meena?", Mailboxes.closeQuestion(row(left)))
        assertEquals("Why does Meena still need this mailbox?", Mailboxes.extendQuestion(row(left)))
        assertEquals("a name that would hide the line", "Priya Rao (left): Meena can read it until 28-Dec-26, 10:15.", said(left + ("whose" to "Priya\n\u202E\u0007Rao")))
    }

    @Test
    fun ma4_whichMailboxMayBeChosen() {
        val list = read(boxes = listOf(accounts, ravi + mapOf("may_decide" to false, "owner_decides" to true), priya + ("may_decide" to false)))!!
        assertEquals(listOf(true, false, false), list.boxes.map { Mailboxes.offered(list, it) })
        assertEquals("ravi@example.com\nOnly the owner decides about this mailbox.", Mailboxes.choiceText(list, list.boxes[1]).plain())
        assertEquals("priya@example.com\nPriya has left.\nThis mailbox cannot be opened.", Mailboxes.choiceText(list, list.boxes[2]).plain())
        assertEquals("Shared mailbox", Mailboxes.choiceTitle(list.boxes[0]))
        assertEquals("Ravi's mailbox", Mailboxes.choiceTitle(list.boxes[1]))
        // The owner decides about an HR Head's mailbox, and about any other one only for an HR Head who should read it.
        val head = meena + mapOf("user" to "anita@example.com", "name" to "Anita", "owner_may" to true)
        val owners = read(boxes = listOf(priya + ("may_decide" to false), ravi + ("owner_decides" to true)), readers = listOf(meena, head), decides = "owner")!!
        assertEquals(listOf(true, true), owners.boxes.map { Mailboxes.offered(owners, it) })
        assertEquals(listOf("Anita"), Mailboxes.readers(owners, owners.boxes[0]).map { it.name })
        assertEquals(listOf("Meena", "Anita"), Mailboxes.readers(owners, owners.boxes[1]).map { it.name })
        // Nobody decides about their own mailbox: it is not in the list, however its address is written.
        val mine = read(boxes = listOf(accounts, ravi + ("address" to "Ravi@Example.com")))!!
        assertEquals(listOf("accounts@example.com"), Mailboxes.withoutOwn(mine, "ravi@example.com").boxes.map { it.address })
        assertFalse("left out, not unreadable", Mailboxes.withoutOwn(mine, "ravi@example.com").unread)
        assertEquals("not known who: the server refuses it", mine, Mailboxes.withoutOwn(mine, null))
        assertFalse("nobody there whom the owner may choose", owners.copy(readers = listOf(who)).let { Mailboxes.offered(it, it.boxes[0]) })
    }

    @Test
    fun ma5_onlyReadersMarkedForThatKind() {
        val self = meena + mapOf("user" to "anita@example.com", "name" to "Anita", "shared" to false, "personal" to false)
        val admin = meena + mapOf("user" to "admin@example.com", "name" to "Asha", "personal" to false)
        val same = meena + mapOf("user" to "Priya@example.com", "name" to "Priya")
        val list = read(readers = listOf(meena, self, admin, same))!!
        assertEquals(listOf("Meena", "Asha", "Priya"), Mailboxes.readers(list, list.boxes[0]).map { it.name })
        assertEquals("not the caller, not an administrator, not the person themselves", listOf("Meena"), Mailboxes.readers(list, list.boxes[1]).map { it.name })
        assertEquals(listOf("Meena"), Mailboxes.findReader(list.readers, " mee ").map { it.name })
        assertEquals("by the address too", listOf("Priya"), Mailboxes.findReader(list.readers, "PRIYA@").map { it.name })
        assertEquals(listOf("Priya"), Mailboxes.findMailbox(list, "priya").map { it.whose })
        assertEquals("nothing typed: all", 3, Mailboxes.findMailbox(list, " ").size)
        assertEquals(emptyList<MailboxChoice>(), Mailboxes.findMailbox(list, "nobody"))
    }

    @Test
    fun ma6_theHoursAndDaysAreTheLists() {
        val list = read(hours = "6", days = "30")!!
        val (group, gone, here) = list.boxes
        val now = Instant.parse("2026-12-27T19:00:00Z").toEpochMilli() // the 28th at the site
        assertEquals("Ravi still works here. Open it only in an emergency. It closes by itself after 6 hours.", Mailboxes.emergency(here, list.hours))
        assertEquals("It closes by itself after 6 hours.", Mailboxes.closes(here, list, now, site))
        assertEquals("It closes by itself on 27-Jan-27.", Mailboxes.closes(gone, list, now, site))
        assertNull("a shared one stays open", Mailboxes.closes(group, list, now, site))
        assertEquals("It closes by itself.", Mailboxes.closes(gone, list, now, null))
        assertTrue(Mailboxes.emergency(here, 1).endsWith("after 1 hour."))
        for (bad in listOf(null, "", "0", "73", "24.5", "x")) read(hours = bad, days = bad)!!.let {
            assertEquals("$bad", "It closes by itself.", Mailboxes.closes(here, it, now, site))
            assertEquals("$bad", if (bad == "73") "It closes by itself on 11-Mar-27." else "It closes by itself.", Mailboxes.closes(gone, it, now, site))
        }
    }

    @Test
    fun ma7_whatIsSent() {
        val (group, gone, here) = read()!!.boxes
        val base = mapOf<String, String?>("reader" to "meena@example.com")
        assertEquals(base + mapOf("mailbox" to "accounts@example.com", "emergency" to "0", "successor" to "0"), Mailboxes.openArgs(group, who, "typed before", true))
        assertEquals(base + mapOf("mailbox" to "priya@example.com", "reason" to "Open orders", "emergency" to "0", "successor" to "1"), Mailboxes.openArgs(gone, who, " Open orders ", true))
        assertEquals("0", Mailboxes.openArgs(gone, who, "Open orders", false)["successor"])
        assertEquals(base + mapOf("mailbox" to "ravi@example.com", "reason" to "Open orders", "emergency" to "1", "successor" to "0"), Mailboxes.openArgs(here, who, "Open orders", true))
        assertEquals(mapOf("id" to "l1"), Mailboxes.closeArgs(row(left)))
        assertEquals(mapOf("id" to "l1", "reason" to "Still open orders"), Mailboxes.extendArgs(row(left), "Still open orders "))
        // One request ID for one decision.
        val keys = listOf(
            Mailboxes.openArgs(gone, who, "Open orders", true), Mailboxes.openArgs(gone, who, "Open orders", false), Mailboxes.openArgs(gone, who, "Another reason", true),
            Mailboxes.openArgs(gone, who.copy(user = "asha@example.com"), "Open orders", true), Mailboxes.openArgs(here, who, "Open orders", true),
        ).map { Mailboxes.key(Mailboxes.OPEN, it) }
        assertEquals(5, keys.toSet().size)
        assertEquals(keys[0], Mailboxes.key(Mailboxes.OPEN, Mailboxes.openArgs(gone, who, "Open orders", true)))
        // The words on the pages before it.
        assertEquals("Let Meena open accounts@example.com next to their own mailbox?", Mailboxes.question(group, who).plain())
        assertEquals("Let Meena read Priya's mailbox?", Mailboxes.question(gone, who))
        assertEquals("Priya has left. Why does Meena need this mailbox?", Mailboxes.why(gone, who))
        assertEquals("Why is it an emergency? Ravi will read this reason.", Mailboxes.why(here, who))
        assertEquals("Meena takes over from Priya. People who write to Priya are told Meena's address.", Mailboxes.takesOver(gone, who))
    }

    @Test
    fun ma7_whatIsSignedIsReadAtTheFingerprint() {
        val (group, gone, here) = read()!!.boxes
        assertEquals(
            "Let Meena read Priya's mailbox? Meena takes over from Priya. People who write to Priya are told Meena's address. Reason: Open orders",
            Mailboxes.openSigns(gone, who, "Open orders", true),
        )
        assertEquals("Let Meena read Priya's mailbox? Reason: Open orders", Mailboxes.openSigns(gone, who, "Open orders", false))
        // A tick left from before counts only for a leaver's mailbox.
        assertEquals("Let Meena read Ravi's mailbox? Reason: Open orders", Mailboxes.openSigns(here, who, "Open orders", true))
        assertEquals("Let Meena open accounts@example.com next to their own mailbox?", Mailboxes.openSigns(group, who, "typed before", true))
        for (box in listOf(group, gone, here)) for (tick in listOf(true, false)) {
            assertEquals("$box $tick", Mailboxes.openArgs(box, who, "Open orders", tick)["successor"] == "1", "takes over" in Mailboxes.openSigns(box, who, "Open orders", tick))
        }
        assertEquals("Priya's mailbox. Why does Meena still need this mailbox? Reason: Still open orders", Mailboxes.extendSigns(row(left), "Still open orders"))
        // Without a person's name: the server's address in its place, or the mailbox's own.
        assertEquals("priya@example.com's mailbox. Why does Meena still need this mailbox? Reason: Still open orders", Mailboxes.extendSigns(row(left + ("whose" to "priya@example.com")), "Still open orders"))
        assertEquals("Mailbox: priya@example.com. Why does Meena still need this mailbox? Reason: Still open orders", Mailboxes.extendSigns(row(left).copy(whose = null), "Still open orders"))
    }

    @Test
    fun ma8_everyRefusalIsAPlainSentence() {
        val words = mapOf(
            "mailbox_hr_head_only" to "Only the HR Head decides this. Nothing was changed.",
            "mailbox_no_hr_head" to "There is no HR Head yet. Ask the owner. Nothing was changed.",
            "mailbox_two_roles" to "You are HR Head and administrator. Ask the owner to change one of the two. Nothing was changed.",
            "mailbox_owner_decides" to "Only the owner decides about this mailbox. Nothing was changed.",
            "mailbox_not_for_yourself" to "You cannot decide this for yourself. Ask another HR Head or the owner. Nothing was changed.",
            "mailbox_reason" to "Please write why. Nothing was changed.",
            "mailbox_still_here" to "This person still works here. It opens only in an emergency. Nothing was changed.",
            "mailbox_open_already" to "This mailbox is already open for this person. Nothing was changed.",
            "mailbox_own_already" to "This is already the person's own mailbox. Nothing was changed.",
            "mailbox_reader_own" to "This person needs a mailbox of their own first. Nothing was changed.",
            "mailbox_reader_admin" to "An administrator cannot open somebody's personal mailbox. Nothing was changed.",
            "mailbox_of_the_owner" to "This mailbox cannot be opened. Nothing was changed.",
            "mailbox_not_one_person" to "This mailbox cannot be opened. Nothing was changed.",
            "mailbox_name_waits" to "A name or mail address was changed and the owner has not answered yet. Try again after that. Nothing was changed.",
            "mailbox_not_longer" to "Only the mailbox of somebody who has left can stay open longer. Nothing was changed.",
            "mailbox_not_ready" to "This does not work at the moment. Try again in a few minutes. Nothing was changed.",
            "mailbox_second_only" to "This could not be done. Nothing was changed.",
        )
        assertEquals("word for word", words, Mailboxes.REFUSALS)
        val codes = words.keys
        // The server sends the bare code as its sentence.
        for (code in codes) for (said in listOf(code, null)) for (running in listOf(true, false)) assertEquals(code, words[code], Mailboxes.refusal(code, said, running))
        for (code in listOf("strange_code", "signin_service_error", "key_suspended", "signature_needed", "request_id_used", "phone_only", "server_only", null)) for (running in listOf(true, false)) {
            val said = Mailboxes.refusal(code, code, running)
            assertTrue("$code: $said", ' ' in said && '_' !in said)
        }
        assertEquals("This could not be done. Nothing was changed.", Mailboxes.refusal("strange_code", "strange_code"))
        assertEquals("This mailbox or this person was not found. Nothing was changed.", Mailboxes.refusal("not_found", "This person was not found or cannot sign in. Nothing was changed."))
        assertEquals("This mailbox is not open any more.", Mailboxes.refusal("not_found", "This person was not found or cannot sign in. Nothing was changed.", running = true))
        val agreed = "This request is too old. Start again. Nothing was changed."
        assertEquals("the server's agreed sentence", agreed, Mailboxes.refusal("request_too_old", agreed))
        for (code in listOf("decision_too_old", "stale_decision", "signature_expired")) assertEquals("an earlier try may stand", Mailboxes.TOO_LATE, Mailboxes.refusal(code, "Nothing was decided. Late."))
        assertEquals(listOf("mailbox_not_ready", "signin_service_error"), (codes + "signin_service_error" + "not_found" + "strange_code").filter(Mailboxes::stays))
        assertFalse("after a lost answer nobody knows that", "Nothing" in Mailboxes.TOO_LATE)
        assertEquals("This could not be checked just now. Nothing was changed. Try again.", Mailboxes.refusal("signin_service_error", "signin_service_error"))
        // The list itself.
        for (code in codes) assertEquals(code, words[code]!!.removeSuffix(" Nothing was changed."), Mailboxes.listRefusal(code))
        assertEquals("This could not be checked just now. Try again.", Mailboxes.listRefusal("signin_service_error"))
        assertEquals("An administrator has to set this up first.", Mailboxes.listRefusal("server_only"))
        assertEquals("Open this on your key phone.", Mailboxes.listRefusal("phone_only"))
        for (code in listOf(null, "strange_code")) assertNull(Mailboxes.listRefusal(code))
    }

    @Test
    fun ma8_theAnswers() {
        val open = "Done. Meena sees it next to their own mailbox in about a minute."
        fun opened(vararg fields: Pair<String, String?>, zone: ZoneId? = site) = Mailboxes.opened(who, mapOf("code" to "done", "id" to "x", *fields), zone)
        assertEquals("a shared one has no end", true to open, opened("kind" to "shared", "until" to null))
        for (kind in listOf("left", "emergency")) {
            assertEquals("the end the server set", true to "$open Meena can read it until 28-Dec-26, 10:15.", opened("kind" to kind, "until" to "$at"))
            assertEquals(true to "$open It closes by itself.", opened("kind" to kind, "until" to null))
            assertEquals(true to "$open It closes by itself.", opened("kind" to kind, "until" to "$at", zone = null))
        }
        assertEquals("nothing given, nothing promised", true to open, opened())
        assertEquals(true to "Closed. Meena can no longer open it.", Mailboxes.closed(row(shared), mapOf("code" to "done")))
        assertEquals(true to "Meena can read it until 28-Dec-26, 10:15.", Mailboxes.extended(row(left), mapOf("code" to "done", "until" to "$at"), site))
        assertEquals(true to "Meena can read it. It closes by itself.", Mailboxes.extended(row(left), mapOf("code" to "done", "until" to null), site))
        for (answer in listOf(Mailboxes.opened(who, emptyMap(), site), Mailboxes.closed(row(shared), emptyMap()), Mailboxes.extended(row(left), emptyMap(), site))) assertFalse(answer.first)
    }

    @Test
    fun ma9_theSecondLook() {
        val was = read(open = listOf(left))!!
        val gone = was.boxes[1]
        fun moved(now: MailboxLists) = Mailboxes.openMoved(was, now, gone, who)
        assertNull(moved(was))
        assertEquals("back at work", Mailboxes.CHANGED, moved(read(boxes = listOf(priya + ("left" to false)))!!))
        assertEquals("cannot be chosen any more", Mailboxes.CHANGED, moved(read(readers = listOf(meena + ("personal" to false)))!!))
        assertEquals("another length", Mailboxes.CHANGED, moved(read(days = "30")!!))
        val row = was.open.single()
        assertNull(Mailboxes.closeMoved(read(open = listOf(left + ("until" to at + 60)))!!, row))
        assertEquals(Mailboxes.GONE, Mailboxes.closeMoved(read()!!, row))
        assertEquals(Mailboxes.CHANGED, Mailboxes.closeMoved(read(open = listOf(left + ("name" to "Asha")))!!, row))
        // Two people of the same name: their accounts differ.
        val mine = row(left + ("user" to "meena@example.com"))
        assertEquals("meena@example.com", mine.user)
        for (none in listOf(null, "", 1)) assertNull("$none", row(left + ("user" to none)).user)
        val other = read(open = listOf(left + ("user" to "meena.das@example.com")))!!
        assertEquals(Mailboxes.CHANGED, Mailboxes.closeMoved(other, mine))
        assertEquals(Mailboxes.CHANGED, Mailboxes.extendMoved(other, mine))
        assertNull("the last week began meanwhile", Mailboxes.extendMoved(read(open = listOf(left + ("ends_soon" to true)))!!, row))
        assertEquals("made longer by somebody else", Mailboxes.CHANGED, Mailboxes.extendMoved(read(open = listOf(left + ("until" to at + 60)))!!, row))
        assertEquals(Mailboxes.GONE, Mailboxes.extendMoved(read()!!, row))
    }

    @Test
    fun ma11_whoTakesOverAsAStepOfItsOwn() {
        val self = meena + mapOf("user" to "anita@example.com", "name" to "Anita", "shared" to false, "personal" to false)
        val admin = meena + mapOf("user" to "admin@example.com", "name" to "Asha", "personal" to false)
        val list = read(readers = listOf(meena, self, admin))!!
        val (group, gone, here) = list.boxes
        assertEquals("not the caller; an administrator reads nothing here", listOf("Meena", "Asha"), Mailboxes.successors(list, gone).map { it.name })
        for (box in listOf(group, here)) assertEquals("only for somebody who has left", emptyList<MailboxReader>(), Mailboxes.successors(list, box))
        val owners = read(boxes = listOf(priya + ("may_decide" to false)), readers = listOf(meena, meena + mapOf("user" to "head@example.com", "name" to "Head", "owner_may" to true)), decides = "owner")!!
        assertEquals("the owner names only an HR Head there", listOf("Head"), Mailboxes.successors(owners, owners.boxes.single()).map { it.name })

        assertEquals("Who takes over from Priya?", Mailboxes.whoTakesOver(gone))
        assertEquals("People who write to Priya will be told to write to Meena.", Mailboxes.successorLine(gone, who))
        assertEquals("Nobody takes over", Mailboxes.successorLine(gone, null))
        assertEquals("People who write to Priya will be told to write to Meena.", Mailboxes.successorSigns(gone, who))
        assertEquals("Who takes over from Priya? Nobody takes over", Mailboxes.successorSigns(gone, null))
        assertEquals(mapOf("mailbox" to "priya@example.com", "successor" to "meena@example.com"), Mailboxes.successorArgs(gone, who))
        assertEquals("nobody: no such field", mapOf("mailbox" to "priya@example.com"), Mailboxes.successorArgs(gone, null))
        assertEquals(true to "Done. People who write to Priya will be told to write to Meena.", Mailboxes.successorSet(gone, who, mapOf("code" to "done")))
        assertEquals(true to "Done. Nobody takes over.", Mailboxes.successorSet(gone, null, mapOf("code" to "done")))
        assertFalse(Mailboxes.successorSet(gone, who, emptyMap()).first)

        for (each in listOf(who, null)) {
            assertNull(Mailboxes.successorMoved(list, gone, each))
            assertEquals("back at work", Mailboxes.CHANGED, Mailboxes.successorMoved(read(boxes = listOf(priya + ("left" to false)))!!, gone, each))
        }
        assertEquals("cannot be named any more", Mailboxes.CHANGED, Mailboxes.successorMoved(read(readers = listOf(admin))!!, gone, who))
    }

    @Test
    fun ma10_signedAndNeverKept() {
        val steps = listOf(Mailboxes.OPEN, Mailboxes.CLOSE, Mailboxes.EXTEND, Mailboxes.SUCCESSOR)
        for (method in steps) {
            assertTrue(method, SignedDecision.signs(method))
            assertFalse("$method: only its open page sends it again", SignedDecision.resends(method))
        }
        assertFalse("the list only reads", SignedDecision.signs(Mailboxes.LIST))
        assertEquals(listOf("C73", "C74", "C75", "C76"), Outbox.ROUTES.filter { it.method in steps }.map { it.row })
        for (method in steps + Mailboxes.LIST) {
            assertFalse(method, Outbox.keeps(method))
            assertFalse(method, OfflineCopies.keeps(method, emptyMap()))
        }
    }
}
