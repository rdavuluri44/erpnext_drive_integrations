package com.example.erp.core

import java.time.LocalDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in AdminLists.kt, named by the row; rows shaped as the owner's `admin_tools` makes them. */
class AdminListsTest {
    private fun phoneRow(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "FFP-1", "user" to "sup@example.com", "full_name" to "Supervisor One", "state" to "Active", "face_granted" to true,
        "attested_at" to "2026-12-01 09:00:00.123456", "last_contact" to "2026-12-08 10:42:00", "revoked_at" to null, "revoked_by" to null,
        "revoked_reason" to null, "revoked_kind" to null, "lifted" to false, "lifted_by" to null, "lifted_at" to null, "lift_reason" to null,
    ) + more

    private fun phone(vararg more: Pair<String, Any?>) = AdminLists.phones(listOf(phoneRow(*more)))!!.single()

    private fun receiverRow(vararg more: Pair<String, Any?>) = mapOf(
        "name" to "NCR-1", "user" to "rec@example.com", "full_name" to "Receiver One", "number" to "+919000004321", "enabled" to true,
        "state" to "Confirmed", "battery_pct" to 45, "charging" to true, "last_heard" to "2026-12-08 10:40:00", "last_used_at" to null,
    ) + more

    private fun receiver(vararg more: Pair<String, Any?>) = AdminLists.receivers(listOf(receiverRow(*more)), "5")!!.items.single()

    @Test
    fun al1ThePhonesList() {
        val read = phone()
        assertEquals("FFP-1", read.name)
        assertEquals("Supervisor One", read.person)
        assertEquals(LocalDateTime.of(2026, 12, 8, 10, 42), read.lastContact)
        assertEquals(LocalDateTime.of(2026, 12, 1, 9, 0), read.attestedAt)
        assertTrue(read.faceGranted)
        assertEquals("Name not known", phone("full_name" to null).person)
        assertEquals(emptyList<FacePhoneRow>(), AdminLists.phones(emptyList<Any>()))
        for (key in listOf("name", "state")) assertNull(key, AdminLists.phones(listOf(phoneRow() - key)))
        assertNull(AdminLists.phones(listOf(phoneRow("face_granted" to 1))))
        assertNull(AdminLists.phones(listOf(phoneRow("lifted" to null))))
        assertNull(AdminLists.phones(listOf(phoneRow("last_contact" to "yesterday"))))
        assertNull(AdminLists.phones(listOf(phoneRow("revoked_reason" to 7))))
        assertNull(AdminLists.phones("not a list"))
        assertNull(AdminLists.phones(listOf("not a row")))
    }

    @Test
    fun al2APhonesState() {
        assertEquals(FacePhoneState.ACTIVE, phone().state)
        assertEquals(FacePhoneState.REFUSED, phone("state" to "Refused").state)
        assertEquals(FacePhoneState.REVOKED, phone("state" to "Revoked").state)
        assertEquals(FacePhoneState.LIFTED, phone("state" to "Revoked", "lifted" to true).state)
        assertEquals(FacePhoneState.UNKNOWN, phone("state" to "Pending").state)
        assertEquals("State not known. Read the list again.", FacePhoneState.UNKNOWN.word)
        assertEquals("Removed by HR or the admin", AdminLists.kindWords("manual"))
        assertEquals("Removed by itself: the phone failed its security check", AdminLists.kindWords("attestation"))
        assertNull(AdminLists.kindWords(null))
    }

    @Test
    fun al3PhoneButtons() {
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone()))
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone("state" to "Refused")))
        assertEquals(listOf(PhoneStep.LIFT), AdminLists.steps(phone("state" to "Revoked")))
        assertEquals(listOf(PhoneStep.REMOVE), AdminLists.steps(phone("state" to "Revoked", "lifted" to true)))
        assertEquals(emptyList<PhoneStep>(), AdminLists.steps(phone("state" to "Pending")))
    }

    @Test
    fun al4TheReason() {
        assertNull(AdminLists.reasonProblem(PhoneStep.REMOVE, "  abc  "))
        assertEquals("Give a reason of at least three characters.", AdminLists.reasonProblem(PhoneStep.REMOVE, "ab"))
        assertEquals("Give a reason of at least three characters.", AdminLists.reasonProblem(PhoneStep.REMOVE, "     "))
        assertNull(AdminLists.reasonProblem(PhoneStep.LIFT, "Found again"))
        assertEquals("Give a reason of at least ten characters.", AdminLists.reasonProblem(PhoneStep.LIFT, "Found it"))
        assertNull(AdminLists.reasonProblem(PhoneStep.LIFT, "a".repeat(300)))
        assertEquals("At most 300 characters.", AdminLists.reasonProblem(PhoneStep.LIFT, "a".repeat(301)))
        // An emoji is one character, as the server counts it.
        assertNull(AdminLists.reasonProblem(PhoneStep.REMOVE, "📱".repeat(300)))
        assertEquals(301, AdminLists.limit("📱".repeat(400)).let { it.codePointCount(0, it.length) })
    }

    @Test
    fun al5WhatIsSent() {
        assertEquals(mapOf("name" to "FFP-1", "reason" to "Phone lost", "request_id" to "R-1"), AdminLists.args(phone(), PhoneStep.REMOVE, "  Phone lost ", "R-1"))
        assertNull("Lift on a phone that is not removed", AdminLists.args(phone(), PhoneStep.LIFT, "Found it again", "R-1"))
        assertNull("too short", AdminLists.args(phone(), PhoneStep.REMOVE, "ab", "R-1"))
        assertEquals(AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone lost"), AdminLists.idKey(phone(), PhoneStep.REMOVE, " Phone lost "))
        assertFalse(AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone lost") == AdminLists.idKey(phone(), PhoneStep.REMOVE, "Phone stolen"))
    }

    @Test
    fun al6PhoneRefusals() {
        assertEquals("Only HR or the admin can do this.", AdminLists.refusal(PhoneStep.REMOVE, "not_allowed"))
        assertEquals("The reason was not taken. Write 3 to 300 characters.", AdminLists.refusal(PhoneStep.REMOVE, "refused"))
        assertEquals("This phone's face part is not removed now. Read the list again.", AdminLists.refusal(PhoneStep.LIFT, "refused"))
        assertEquals("Give a reason of at least ten characters.", AdminLists.refusal(PhoneStep.LIFT, "lift_reason"))
        for (code in listOf("phone_only", "no_check_in", "away_today", "key_suspended", "not_found")) assertNotNull(code, AdminLists.refusal(PhoneStep.LIFT, code))
        assertEquals("Your sign-in key is suspended. HR will contact you.", AdminLists.refusal(PhoneStep.REMOVE, "key_suspended"))
        assertEquals(Requests.sentence("request_id_used"), AdminLists.refusal(PhoneStep.REMOVE, "request_id_used"))
        assertEquals(Requests.sentence("in_progress"), AdminLists.refusal(PhoneStep.LIFT, "in_progress"))
        assertNull(AdminLists.refusal(PhoneStep.REMOVE, "something_new"))
        assertTrue(AdminLists.stale(PhoneStep.LIFT, "refused"))
        assertFalse(AdminLists.stale(PhoneStep.REMOVE, "refused"))
        assertTrue(AdminLists.stale(PhoneStep.REMOVE, "not_found"))
        // M1: a bare 404 is a phone no longer there.
        assertEquals("not_found", AdminLists.refusedCode(null, 404))
        assertEquals("refused", AdminLists.refusedCode("refused", 404))
        assertNull(AdminLists.refusedCode(null, 417))
    }

    @Test
    fun al7TheReceiversList() {
        val read = AdminLists.receivers(listOf(receiverRow(), receiverRow("name" to "NCR-2", "battery_pct" to null, "charging" to null)), "5")!!
        assertEquals(5, read.limit)
        assertEquals(2, read.items.size)
        assertEquals(45, read.items[0].batteryPct)
        assertEquals("Battery 45 %, charging", AdminLists.batteryWords(read.items[0]))
        assertNull(AdminLists.batteryWords(read.items[1]))
        assertEquals("Battery 45 %, not charging", AdminLists.batteryWords(receiver("charging" to false)))
        assertEquals(LocalDateTime.of(2026, 12, 8, 10, 40), read.items[0].lastHeard)
        assertNull(AdminLists.receivers(listOf(receiverRow()), null))
        for (key in listOf("name", "enabled")) assertNull(key, AdminLists.receivers(listOf(receiverRow() - key), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("battery_pct" to 101)), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("battery_pct" to "45")), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("charging" to 1)), "5"))
        assertNull(AdminLists.receivers(listOf(receiverRow("last_heard" to "soon")), "5"))
        assertNull(AdminLists.receivers("[]", "5"))
    }

    @Test
    fun al8AReceiversState() {
        assertEquals(ReceiverState.TESTING, AdminLists.receiverState("Waiting for its test message"))
        assertEquals(ReceiverState.TESTING, AdminLists.receiverState("testing"))
        assertEquals(ReceiverState.CONFIRMED, AdminLists.receiverState("Confirmed"))
        assertEquals(ReceiverState.CONFIRMED, AdminLists.receiverState("confirmed"))
        assertEquals(ReceiverState.UNKNOWN, AdminLists.receiverState("Silent"))
        assertEquals(Tone.GOOD to "In use", AdminLists.stateWords(receiver()))
        assertEquals(Tone.WAITING to "Testing: send the test message", AdminLists.stateWords(receiver("state" to "Waiting for its test message")))
        assertEquals(Tone.PLAIN to "Switched off", AdminLists.stateWords(receiver("enabled" to false)))
        assertEquals(Tone.CARE to "State not known. Read the list again.", AdminLists.stateWords(receiver("state" to null)))
    }

    @Test
    fun al9TheNumber() {
        assertEquals("Number ending 4321", AdminLists.numberEnding("+919000004321"))
        assertEquals("No number", AdminLists.numberEnding("+91"))
        assertEquals("No number", AdminLists.numberEnding(null))
        assertFalse(AdminLists.numberEnding("+919000004321").contains("90000"))
    }

    @Test
    fun al10TheTestButton() {
        assertTrue(AdminLists.canTest(receiver("state" to "Waiting for its test message")))
        assertFalse(AdminLists.canTest(receiver()))
        assertFalse(AdminLists.canTest(receiver("state" to "Waiting for its test message", "enabled" to false)))
        assertFalse(AdminLists.canTest(receiver("state" to "Silent")))
    }

    @Test
    fun al11TheHeader() {
        val two = AdminLists.receivers(listOf(receiverRow(), receiverRow("name" to "NCR-2"), receiverRow("name" to "NCR-3", "enabled" to false)), "5")!!
        assertEquals("2 of 5 receiver phones are in use.", AdminLists.header(two))
        assertEquals("1 of 5 receiver phone is in use.", AdminLists.header(AdminLists.receivers(listOf(receiverRow()), "5")!!))
        assertEquals("1 receiver phone is in use.", AdminLists.header(AdminLists.receivers(listOf(receiverRow()), "0")!!))
        assertEquals(AdminLists.NOBODY_CAN_VERIFY, AdminLists.header(AdminLists.receivers(listOf(receiverRow("state" to "testing")), "5")!!))
        assertEquals(AdminLists.NOBODY_CAN_VERIFY, AdminLists.header(AdminLists.receivers(emptyList<Any>(), "5")!!))
        assertEquals(2, AdminLists.inUse(two))
    }

    @Test
    fun al12TheTestMessage() {
        assertEquals(TestMessage("+919000004321", "VERIFY ab12 cd34"), AdminLists.testMessage(mapOf("to" to "+919000004321", "text" to "VERIFY ab12 cd34")))
        assertNull(AdminLists.testMessage(mapOf("text" to "VERIFY X")))
        assertNull(AdminLists.testMessage(mapOf("to" to "+91 90000 04321", "text" to "VERIFY X")))
        assertNull(AdminLists.testMessage(mapOf("to" to "+919000004321", "text" to " ")))
    }

    @Test
    fun al13ListRefusals() {
        fun refused(status: Int, code: String?) = AdminLists.listProblem(Reply.Answer(status, fields = mapOf("code" to code)))
        assertEquals("Number checks are not switched on.", refused(417, "not_available"))
        assertEquals("Open this on your key phone.", refused(417, "phone_only"))
        assertEquals("Only the admin sees this list.", refused(403, "not_allowed"))
        assertEquals(Why.SIGNED_OUT.sentence, refused(401, null))
        assertEquals(Why.NO_CONNECTION.sentence, AdminLists.listProblem(Reply.NoConnection("offline")))
        assertEquals(Why.SERVER_FAILED.sentence, refused(500, null))
        assertNull(AdminLists.listProblem(Reply.Answer(200)))
    }

    @Test
    fun al14ReceiverRefusals() {
        assertEquals("Only the admin sets up receivers.", AdminLists.testRefusal("not_allowed"))
        assertEquals("This receiver is gone or switched off. Read the list again.", AdminLists.testRefusal("not_found"))
        assertEquals("This receiver is already in use. Read the list again.", AdminLists.testRefusal("receiver_confirmed"))
        assertNull(AdminLists.testRefusal("something_new"))
    }

    @Test
    fun al15TheBlock() {
        assertEquals(mapOf("user" to "sup@example.com", "reason" to "Left the company today", "request_id" to "R-1"), AdminLists.args(phone(), PhoneStep.BLOCK, " Left the company today ", "R-1"))
        assertNull("no person named", AdminLists.args(phone("user" to null), PhoneStep.BLOCK, "Left the company today", "R-1"))
        assertNull("four visible characters", AdminLists.args(phone(), PhoneStep.BLOCK, "a b c d", "R-1"))
        assertEquals(Presence.REASON_SHORT, AdminLists.reasonProblem(PhoneStep.BLOCK, "abcd"))
        assertNull(AdminLists.reasonProblem(PhoneStep.BLOCK, "a".repeat(1000)))
        assertEquals("At most 1,000 characters.", AdminLists.reasonProblem(PhoneStep.BLOCK, "a".repeat(1001)))
        assertTrue(AdminLists.idKey(phone(), PhoneStep.BLOCK, "Left") != AdminLists.idKey(phone(), PhoneStep.REMOVE, "Left"))
        // Block is never one of a phone's own steps: it has its own button.
        for (state in listOf("Active", "Refused", "Revoked", "Pending")) assertFalse(PhoneStep.BLOCK in AdminLists.steps(phone("state" to state)))
    }

    @Test
    fun al16TheBlocksAnswer() {
        val all = mapOf("face_phones" to mapOf("outcome" to "done", "phones" to listOf("FFP-1")), "phone_key" to mapOf("outcome" to "done"), "sessions" to mapOf("outcome" to "done", "ended_here" to true))
        val done = AdminLists.blockResult("done", all)
        assertFalse(done.partly)
        assertEquals("Blocked. Each step is listed below.", done.headline(repeated = false))
        assertEquals(SAVED_BEFORE, done.headline(repeated = true))
        assertEquals(listOf("The face part is removed from their phones.", "Their phone key is stopped.", "They are signed out everywhere."), done.lines.map { it.words })
        assertEquals("None of their phones had the face part.", AdminLists.blockResult("done", all + ("face_phones" to mapOf("outcome" to "nothing_to_do"))).lines[0].words)
        val partly = AdminLists.blockResult("partly", all + ("phone_key" to mapOf("outcome" to "failed", "code" to "signin_service_error")) + ("sessions" to mapOf("outcome" to "failed", "code" to "signin_service_error", "ended_here" to true)))
        assertTrue(partly.partly)
        assertEquals("Partly done. See what failed below.", partly.headline(repeated = false))
        assertEquals("Partly done. It was sent only once. See what failed below.", partly.headline(repeated = true))
        assertEquals(listOf(true, false, false), partly.lines.map { it.ok })
        assertEquals("They are signed out of the company system, but the login service did not answer. Tell the technical team.", partly.lines[2].words)
        // A step that cannot be read is never "done", even when the top says done.
        val missing = AdminLists.blockResult("done", all - "phone_key")
        assertTrue(missing.partly)
        assertEquals("The result of one step could not be read. Read the list again.", missing.lines[1].words)
        assertTrue(AdminLists.blockResult("done", "not a map").lines.none { it.ok })
        assertTrue(AdminLists.blockResult("done", all + ("sessions" to mapOf("outcome" to "maybe"))).partly)
    }

    @Test
    fun al17BlockRefusals() {
        assertEquals("They are the last admin with the app. Add another admin first.", AdminLists.refusal(PhoneStep.BLOCK, "last_admin"))
        assertEquals("You cannot block yourself. Another admin must do it.", AdminLists.refusal(PhoneStep.BLOCK, "own_request"))
        assertEquals(Presence.REASON_SHORT, AdminLists.refusal(PhoneStep.BLOCK, "reason_needed"))
        assertEquals("The login service could not be checked, so nothing was changed. Try again later.", AdminLists.refusal(PhoneStep.BLOCK, "signin_service_error"))
        for (code in listOf("not_allowed", "not_found", "phone_only", "no_check_in", "away_today", "key_suspended")) assertNotNull(code, AdminLists.refusal(PhoneStep.BLOCK, code))
        assertEquals(Requests.sentence("in_progress"), AdminLists.refusal(PhoneStep.BLOCK, "in_progress"))
        assertEquals(Requests.sentence("request_id_mismatch"), AdminLists.refusal(PhoneStep.BLOCK, "request_id_mismatch"))
        assertNull(AdminLists.refusal(PhoneStep.BLOCK, "something_new"))
        assertTrue(AdminLists.stale(PhoneStep.BLOCK, "not_found"))
    }

    /** AL18 (S4, NM-1): the person, who removed and who lifted, "Name (Role)"; never the mail address. */
    @Test
    fun al18Names() {
        assertEquals("Supervisor One (Supervisor)", phone("user_role_word" to "Supervisor").person)
        assertEquals("`user_name` first", "Sam (Supervisor)", phone("user_name" to "Sam", "user_role_word" to "Supervisor").person)
        assertEquals("Supervisor One", phone().person)
        assertEquals("Name not known", phone("full_name" to null, "user_role_word" to "Supervisor").person)
        val removed = phone("state" to "Revoked", "revoked_by_name" to "Meena", "revoked_by_role_word" to "HR Head", "lifted_by_name" to "Asha", "lifted_by_role_word" to null)
        assertEquals("Meena (HR Head)", removed.revokedBy)
        assertEquals("Asha", removed.liftedBy)
        assertNull(phone().revokedBy)
        assertNull("not text: unreadable", AdminLists.phones(listOf(phoneRow("revoked_by_name" to 3))))
    }

    @Test
    fun al19TheSilentMark() {
        val list = AdminLists.receivers(listOf(receiverRow("silent" to true, "number" to "xxxxxxxx4321")), "5", "1800")!!
        val row = list.items.single()
        assertTrue(row.silent)
        assertEquals(1800L, list.silentAfterS)
        assertEquals("Silent: no check-in for over 30 minutes. Check that the phone is on, charged and has signal.", AdminLists.silentWords(row, list))
        assertEquals("Number ending 4321", AdminLists.numberEnding(row.number))
        assertNull("switched off: never silent", AdminLists.silentWords(row.copy(enabled = false), list))
        assertFalse("an older server sends none", receiver().silent)
        assertNull("not true/false: unreadable", AdminLists.receivers(listOf(receiverRow("silent" to "yes")), "5"))
        val old = AdminLists.receivers(listOf(receiverRow("silent" to true)), "5", null)!!
        assertEquals("Silent: it has not checked in lately. Check that the phone is on, charged and has signal.", AdminLists.silentWords(old.items.single(), old))
        assertNull("no whole seconds: not used", AdminLists.receivers(listOf(receiverRow()), "5", "half")!!.silentAfterS)
    }

    @Test
    fun al20ReceiverSteps() {
        assertEquals(listOf(ReceiverStep.REMOVE), AdminLists.receiverSteps(receiver()))
        assertEquals(listOf(ReceiverStep.REMOVE), AdminLists.receiverSteps(receiver("state" to "Something new")))
        assertEquals(listOf(ReceiverStep.ADD), AdminLists.receiverSteps(receiver("enabled" to false)))
        assertEquals(emptyList<ReceiverStep>(), AdminLists.receiverSteps(receiver("enabled" to false, "user" to null)))
    }

    @Test
    fun al21WhatIsSent() {
        val why = "A second receiver"
        assertEquals(
            mapOf("user" to "new@example.com", "number" to "+919000012345", "reason" to why, "request_id" to "r1"),
            AdminLists.receiverArgs(ReceiverStep.ADD, null, " new@example.com ", " +919000012345 ", " $why ", "r1"),
        )
        assertEquals("the row's own person", "rec@example.com", AdminLists.receiverArgs(ReceiverStep.ADD, receiver("enabled" to false), "", "+919000012345", why, "r1")!!["user"])
        assertEquals(mapOf("receiver" to "NCR-1", "reason" to why, "request_id" to "r1"), AdminLists.receiverArgs(ReceiverStep.REMOVE, receiver(), "", "", why, "r1"))
        assertEquals(AdminLists.USER_NEEDED, AdminLists.receiverProblem(ReceiverStep.ADD, null, " ", "+919000012345", why))
        assertEquals(AdminLists.NUMBER_NEEDED, AdminLists.receiverProblem(ReceiverStep.ADD, null, "a@example.com", " - ", why))
        assertEquals(Presence.REASON_SHORT, AdminLists.receiverProblem(ReceiverStep.REMOVE, receiver(), "", "", "abcd"))
        assertNull("a step the row does not allow", AdminLists.receiverArgs(ReceiverStep.REMOVE, receiver("enabled" to false), "", "", why, "r1"))
        assertNull(AdminLists.receiverArgs(ReceiverStep.ADD, receiver(), "", "+919000012345", why, "r1"))
        assertNull(AdminLists.receiverArgs(ReceiverStep.REMOVE, null, "", "", why, "r1"))
        assertEquals("the same request", AdminLists.receiverKey(ReceiverStep.REMOVE, receiver(), "", "", why), AdminLists.receiverKey(ReceiverStep.REMOVE, receiver(), "", "", " $why"))
    }

    @Test
    fun al22TheAnswer() {
        assertEquals(true to "Added. It waits for its test message: send it from the list. Number ending 2345.", AdminLists.receiverResult(ReceiverStep.ADD, mapOf("code" to "done", "number" to "xxxxxxxx2345")))
        assertEquals(true to ReceiverStep.REMOVE.done, AdminLists.receiverResult(ReceiverStep.REMOVE, mapOf("code" to "done")))
        assertEquals(true to "It was already switched off.", AdminLists.receiverResult(ReceiverStep.REMOVE, mapOf("code" to "nothing_to_do")))
        assertFalse(AdminLists.receiverResult(ReceiverStep.ADD, mapOf("code" to "partly")).first)
        assertEquals(true to "Switched on.", AdminLists.receiverResult(ReceiverStep.ADD, mapOf("code" to "done", "number" to "xxxxxxxx2345"), again = true))
    }

    @Test
    fun al23ReceiverStepRefusals() {
        for (code in listOf("not_available", "not_allowed", "reason_needed", "not_found", "receiver_user_invalid", "receiver_number_invalid", "receiver_no_phone", "receiver_not_android", "receiver_limit", "receiver_number_taken", "receiver_changed_meanwhile", "phone_only", "no_check_in", "away_today", "key_suspended")) {
            assertNotNull(code, AdminLists.receiverRefusal(code))
        }
        assertEquals(Requests.sentence("request_id_mismatch"), AdminLists.receiverRefusal("request_id_mismatch"))
        assertNull(AdminLists.receiverRefusal("something_new"))
    }
}
