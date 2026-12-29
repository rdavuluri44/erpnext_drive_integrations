package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in SignupCheck.kt (SC rows), items shaped from API.md "Phone sign-up" (91d5286). */
class SignupCheckTest {
    private fun row(vararg change: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "name" to "PSR-0001", "state" to "Pending identity", "kind" to null, "employee" to "EMP-1", "employee_name" to "Ravi Kumar",
        "person_name" to "Ravi Kumar", "first_name" to "Ravi", "surname" to "Kumar", "email" to "name@example.com", "mobile" to "+91 90000 00000",
        "requested_at" to "2026-12-02 10:00:00", "expires_at" to "2026-12-05 10:00:00", "checker_role" to "project_manager", "identity_by" to null,
        "version" to "2026-12-02 10:00:00.123456", "actions" to listOf("confirm_identity", "refuse"), "photo" to "data:image/jpeg;base64,AAAA",
    ) + change

    private val item = SignupChecks.item(row())!!
    private val waiting = WaitingItem("m-1", "verify", null, "Phone Sign-up Request", "PSR-0001", null, null)

    @Test
    fun sc1_aSignupRowOpensItsOwnPageWithItsHeading() {
        assertTrue(SignupChecks.isSignup(waiting))
        assertFalse(SignupChecks.isSignup(waiting.copy(doctype = "Field Attendance Entry")))
        assertEquals("Phone sign-up to check", Approvals.heading(waiting))
    }

    @Test
    fun sc2_theDetailIsReadStrictly() {
        assertEquals("Ravi Kumar", item.personName)
        assertEquals(setOf("confirm_identity", "refuse"), item.actions)
        assertEquals("data:image/jpeg;base64,AAAA", item.photo)
        assertNull("a photo that is not a picture's data URL is not shown", SignupChecks.item(row("photo" to "data:text/html;base64,AAAA"))!!.photo)
        for (bad in listOf("name" to null, "state" to "", "version" to null, "actions" to "confirm_identity", "actions" to listOf(1))) {
            assertNull(bad.toString(), SignupChecks.item(row(bad)))
        }
        assertEquals("the name from its parts", "Ravi Kumar", SignupChecks.item(row("person_name" to null))!!.personName)
        assertFalse("never printed", item.toString().contains("Ravi"))
    }

    @Test
    fun sc3_theButtonsAreExactlyTheServersActions() {
        assertEquals(listOf(SignupDecision.CONFIRM, SignupDecision.REFUSE), SignupChecks.choices(item))
        assertEquals(listOf(SignupDecision.APPROVE), SignupChecks.choices(item.copy(actions = setOf("approve", "something_new"))))
        assertEquals(emptyList<SignupDecision>(), SignupChecks.choices(item.copy(actions = emptySet())))
    }

    @Test
    fun sc4_theConfirmationNeedsTheCodeTheDocumentAndTheList() {
        assertNull(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Aadhaar", true, ""))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "04251", "Aadhaar", true, "")!!.contains("6 digits"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "04251a", "Aadhaar", true, "")!!.contains("6 digits"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Ration card", true, "")!!.contains("document"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", null, true, "")!!.contains("document"))
        assertTrue(SignupChecks.problem(SignupDecision.CONFIRM, "042517", "Passport", false, "")!!.contains("tick"))
        assertEquals(listOf("Aadhaar", "PAN card", "Driving licence", "Voter ID", "Passport", "Company ID card"), SignupChecks.DOCUMENTS)
    }

    @Test
    fun sc5_eachCallSendsExactlyApiMdsFields() {
        assertEquals(
            linkedMapOf("name" to "PSR-0001", "check_code" to "042517", "id_document" to "PAN card", "phone_list_seen" to "1", "version" to item.version, "request_id" to "r-0123456789abcdef"),
            SignupChecks.args(SignupDecision.CONFIRM, item, " 042517 ", "PAN card", "", "r-0123456789abcdef"),
        )
        assertEquals(linkedMapOf("name" to "PSR-0001", "version" to item.version, "request_id" to "r-0123456789abcdef"), SignupChecks.args(SignupDecision.APPROVE, item, "", null, "", "r-0123456789abcdef"))
        assertTrue("SD11: the revision shown is in the signed body", "\"version\":\"${item.version}\"" in SignedDecision.body(SignupChecks.args(SignupDecision.APPROVE, item, "", null, "", "r-0123456789abcdef")))
        assertEquals(linkedMapOf("name" to "PSR-0001", "reason" to "Not our employee", "version" to item.version, "request_id" to "r-0123456789abcdef"),
            SignupChecks.args(SignupDecision.REFUSE, item, "", null, " Not our employee ", "r-0123456789abcdef"))
        // The same content is the same request; another code is another.
        assertEquals(SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517", "PAN card", ""), SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517 ", "PAN card", ""))
        assertTrue(SignupChecks.idKey(SignupDecision.CONFIRM, item, "042517", "PAN card", "") != SignupChecks.idKey(SignupDecision.CONFIRM, item, "042518", "PAN card", ""))
    }

    @Test
    fun sc6_theFingerprintQuestionNamesThePersonAndTheDecision() {
        assertTrue(SignupChecks.question(SignupDecision.CONFIRM, item, "Passport", AppName.DEFAULT).contains("Ravi Kumar") && SignupChecks.question(SignupDecision.CONFIRM, item, "Passport", AppName.DEFAULT).contains("Passport"))
        assertTrue(SignupChecks.question(SignupDecision.APPROVE, item, null, AppName.DEFAULT).startsWith("Approve"))
        assertTrue(SignupChecks.question(SignupDecision.REFUSE, item, null, AppName.DEFAULT).startsWith("Refuse"))
    }

    /** b63: the approval names the build's app name; not set, the neutral default. */
    @Test
    fun theApprovalNamesTheAppName_theDefaultWhenNotSet() {
        assertEquals("ERP", AppName.shown(null))
        assertEquals("ERP", AppName.shown("  "))
        assertEquals("Example Works", AppName.shown(" Example Works "))
        assertEquals("Approve ERP for Ravi Kumar on the phone they asked from.", SignupChecks.question(SignupDecision.APPROVE, item, null, AppName.shown("")))
        assertEquals("Approve Example Works for Ravi Kumar on the phone they asked from.", SignupChecks.question(SignupDecision.APPROVE, item, null, AppName.shown("Example Works")))
    }

    @Test
    fun sc7_doneSaysTheDecisionAndReadsTheListAgain() {
        for (decision in SignupDecision.entries) {
            val said = SignupChecks.said(decision, Outcome.SAVED, "done", "Saved.")
            assertTrue(said.done && said.reread && !said.keepId)
        }
        assertTrue(SignupChecks.said(SignupDecision.CONFIRM, Outcome.SAVED, "done", "x").sentence.startsWith("Identity confirmed"))
    }

    /** P395: approved again although the phone has its key; a server that does not say so is read as before. */
    @Test
    fun sc7b_approvingAPhoneThatHasItsKeySaysSo() {
        val words = "This person's phone is set up already. Nothing more to do."
        for ((code, state) in listOf("enrolled" to null, "done" to "Enrolled")) {
            val said = SignupChecks.said(SignupDecision.APPROVE, Outcome.SAVED, code, "x", state = state)
            assertEquals(words, said.sentence)
            assertTrue(said.done && said.reread && !said.keepId)
        }
        for (state in listOf(null, "Approved")) {
            assertEquals("Approved. The person's phone makes its key the next time the app is open.", SignupChecks.said(SignupDecision.APPROVE, Outcome.SAVED, "done", "x", state = state).sentence)
        }
        assertTrue("only for an approval", SignupChecks.said(SignupDecision.REFUSE, Outcome.SAVED, "done", "x", state = "Enrolled").sentence.startsWith("Refused"))
    }

    @Test
    fun sc20_aReKeyIsConfirmedWithItsThreeFieldsAndSaysWhoConfirms() {
        val rekey = item.copy(kind = SignupChecks.REKEY, actions = setOf("confirm_rekey", "refuse"))
        assertEquals(listOf(SignupDecision.CONFIRM_REKEY, SignupDecision.REFUSE), SignupChecks.choices(rekey))
        assertEquals("erpnext_drive_integrations.phone_app.mobile_signup.confirm_rekey", SignupDecision.CONFIRM_REKEY.method)
        assertEquals(linkedMapOf("name" to "PSR-0001", "version" to item.version, "request_id" to "r-1"), SignupChecks.args(SignupDecision.CONFIRM_REKEY, rekey, "", null, "", "r-1"))
        assertNull(SignupChecks.problem(SignupDecision.CONFIRM_REKEY, "", null, false, ""))
        assertTrue(SignupChecks.question(SignupDecision.CONFIRM_REKEY, rekey, null, AppName.DEFAULT).contains("Ravi Kumar"))
        assertTrue(SignupChecks.WHO_CONFIRMS in SignupChecks.checklist(rekey, null, now).map { it.words })
        val confirmed = rekey.copy(rekeyConfirmedAt = now, rekeyConfirmerRole = "line_manager")
        assertFalse(SignupChecks.WHO_CONFIRMS in SignupChecks.checklist(confirmed, null, now).map { it.words })
        // The straight photo is kept for the confirmer, never for the admin who can only refuse.
        val row = mapOf("name" to "PSR-9", "state" to "Face matched", "version" to "v", "person_name" to "P", "photo" to "data:image/jpeg;base64,AAAA")
        assertEquals("data:image/jpeg;base64,AAAA", SignupChecks.item(row + ("actions" to listOf("confirm_rekey", "refuse")))!!.photo)
        assertNull(SignupChecks.item(row + ("actions" to listOf("refuse")))!!.photo)
    }

    @Test
    fun sc21_aConfirmedReKeySaysTheRoleTheServerRecorded() {
        assertEquals("You confirmed the new phone as line manager.",
            SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.SAVED, "done", "x", "line_manager").sentence)
        assertEquals("You confirmed the new phone.", SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.SAVED, "done", "x").sentence)
        assertEquals("an unknown role: no \"as ...\"", "You confirmed the new phone.",
            SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.SAVED, "done", "x", "site_engineer").sentence)
        assertTrue(SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.REFUSED, "not_allowed", "x").sentence.contains(SignupChecks.WHO_CONFIRMS))
        assertTrue(SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.REFUSED, "changed", "x").reread)
    }

    @Test
    fun sc21_storedDifferentlyKeepsTheSaversWarning() {
        val warning = "Saved, but the company system stored something different from what you entered. Please check it."
        for (decision in SignupDecision.entries) {
            val said = SignupChecks.said(decision, Outcome.STORED_DIFFERENTLY, "done", warning, "project_manager")
            assertEquals(decision.name, warning, said.sentence)
            assertTrue(said.done && said.reread)
        }
    }

    @Test
    fun sc22_aSuspendedKeyIsSaidAndNothingIsDecided() {
        val said = SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.REFUSED, "key_suspended", "x")
        assertEquals(OtherApprovals.KEY_SUSPENDED, said.sentence)
        assertFalse(said.done || said.keepId)
        // At a new phone a 403 is the other person's key: whoever confirms is not told to sign out. A 401 is their own.
        val theirs = "This person's key is suspended. Only HR decides this."
        assertEquals(theirs, SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.NOT_ALLOWED, "key_suspended", theirs).sentence)
        val signedOut = "You are signed out. Sign in again; nothing was saved."
        assertEquals(OtherApprovals.KEY_SUSPENDED, SignupChecks.said(SignupDecision.CONFIRM_REKEY, Outcome.NOT_SIGNED_IN, "key_suspended", signedOut).sentence)
        assertEquals(OtherApprovals.KEY_SUSPENDED, SignupChecks.said(SignupDecision.APPROVE, Outcome.NOT_ALLOWED, "key_suspended", theirs).sentence)
    }

    @Test
    fun sc8_aWrongCodeIsTypedAgain() {
        val said = SignupChecks.said(SignupDecision.CONFIRM, Outcome.REFUSED, "check_code_wrong", "x")
        assertFalse(said.done || said.keepId)
        assertTrue(said.sentence.contains("not the code"))
    }

    @Test
    fun sc9_theLastWrongCodeRefusesTheRequest() {
        val said = SignupChecks.said(SignupDecision.CONFIRM, Outcome.SAVED, "check_code_wrong", "x")
        assertTrue(said.done && said.reread)
        assertTrue(said.sentence.contains("refused"))
    }

    @Test
    fun sc10_busyAndNoAnswerAreTriedAgainWithTheSameId() {
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "busy", "x").keepId)
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "in_progress", "x").keepId)
        assertTrue(SignupChecks.said(SignupDecision.APPROVE, Outcome.NO_CONNECTION, null, "No answer").keepId)
        assertEquals("No answer", SignupChecks.said(SignupDecision.APPROVE, Outcome.NO_CONNECTION, null, "No answer").sentence)
        assertFalse(SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "request_id_mismatch", "x").keepId)
    }

    @Test
    fun sc11_decidedChangedAndExpiredReadItAgain() {
        for (code in listOf("decided", "changed", "expired")) assertTrue(code, SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, code, "x").reread)
    }

    @Test
    fun sc12_everyOtherRefusalCodeHasItsSentence() {
        val generic = SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, "something_new", "x").sentence
        for (code in listOf("person_inactive", "own_request", "not_allowed", "not_found", "id_document_needed", "phone_list_needed", "reason_needed", "version_needed",
            "second_approver_needed", "no_erp_user", "account_changed", "no_signin_account", "signin_admin_account", "signin_service_not_configured", "signin_service_error",
            "not_available", "request_id_needed", "request_id_mismatch", "key_suspended")) {
            val sentence = SignupChecks.said(SignupDecision.APPROVE, Outcome.REFUSED, code, "x").sentence
            assertTrue(code, sentence != generic && !sentence.contains(code))
        }
    }

    @Test
    fun sc13_aRefusalNeedsAReasonOfAtMost280Letters() {
        assertTrue(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "  ")!!.contains("why"))
        assertTrue(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "a".repeat(281))!!.contains("280"))
        assertNull(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "Not our employee"))
        assertNull(SignupChecks.problem(SignupDecision.APPROVE, "", null, false, ""))
        // Counted as the server counts (signup_rules.reason): runs of spaces are one, the ends do not count.
        assertEquals(0, SignupChecks.reasonLength(" \n\t "))
        assertEquals(16, SignupChecks.reasonLength("  Not   our\nemployee "))
        assertNull(SignupChecks.problem(SignupDecision.REFUSE, "", null, false, "a".repeat(140) + "    " + "b".repeat(139)))
    }

    private val admin = row("state" to "Identity confirmed", "kind" to "First phone", "actions" to listOf("approve", "refuse"), "identity_by" to "pm@example.com",
        "identity_at" to "2026-12-06 11:20:00", "id_document" to "Driving licence", "number_verified" to true)
    private val now = java.time.LocalDateTime.of(2026, 12, 6, 12, 0)

    @Test
    fun sc14_thePendingListIsReadStrictly() {
        val list = SignupChecks.pending(listOf(row(), admin))!!
        assertEquals(listOf("PSR-0001", "PSR-0001"), list.map { it.name })
        assertEquals(true, list[1].numberVerified)
        assertNull("not sent: nothing is claimed", list[0].numberVerified)
        assertEquals(false, SignupChecks.item(row("number_verified" to "false"))!!.numberVerified)
        assertEquals(java.time.LocalDateTime.of(2026, 12, 6, 11, 20), list[1].identityAt)
        assertNull("one damaged item: the whole list is unreadable", SignupChecks.pending(listOf(row(), row("name" to null))))
        for (bad in listOf("number_verified" to "yes", "number_verified" to 1, "link_handed" to "no", "expires_at" to "tomorrow", "identity_at" to "6 Dec")) {
            assertNull(bad.toString(), SignupChecks.item(row(bad)))
        }
        assertNull("not a list", SignupChecks.pending(mapOf("items" to emptyList<Any>())))
        assertEquals(emptyList<SignupItem>(), SignupChecks.pending(emptyList<Any>()))
    }

    @Test
    fun sc15_theSectionsAreInTheDesignsOrderAndOnlyWhenNotEmpty() {
        val items = listOf(
            row("name" to "W", "state" to "Pending identity"), admin + ("name" to "A"), row("name" to "R", "kind" to "Re-key", "state" to "Face matched", "actions" to listOf("refuse")),
            row("name" to "P", "state" to "Approved", "actions" to listOf("approve", "refuse")), row("name" to "N", "state" to "Something new", "actions" to listOf("refuse")),
        ).map { SignupChecks.item(it)!! }
        assertEquals(
            listOf(RequestSection.TO_APPROVE to listOf("A"), RequestSection.APPROVED to listOf("P"), RequestSection.WAITING to listOf("W"), RequestSection.REKEYS to listOf("R"), RequestSection.OTHER to listOf("N")),
            SignupChecks.sections(items).map { (section, rows) -> section to rows.map { it.name } },
        )
        assertEquals(listOf(RequestSection.WAITING), SignupChecks.sections(items.take(1)).map { it.first })
        assertEquals(emptyList<Any>(), SignupChecks.sections(emptyList()))
    }

    @Test
    fun sc16_aRowSaysItsStateAndTimeInWords() {
        val waiting = SignupChecks.item(admin)!!
        assertEquals(Tone.GOOD to "Identity checked, waiting for you", SignupChecks.status(waiting))
        assertEquals(Tone.CARE to "Another admin approves", SignupChecks.status(waiting.copy(actions = setOf("refuse"))))
        assertEquals(Tone.WAITING to "Waiting", SignupChecks.status(item))
        // The admin's start page counts only what this admin must approve now.
        assertTrue(SignupChecks.toApproveNow(waiting))
        for (not in listOf(waiting.copy(actions = setOf("refuse")), waiting.copy(state = "Approved"), item, item.copy(state = "Enrolled", kind = "Re-key", actions = setOf("undo")))) assertFalse(SignupChecks.toApproveNow(not))
        assertEquals(Tone.CARE to "New phone check", SignupChecks.status(item.copy(kind = "Re-key")))
        assertEquals("the server's kind, as the person reads it", "New phone", SignupChecks.kindWords("Re-key"))
        assertEquals("First phone", SignupChecks.kindWords("First phone"))
        assertEquals(false to "Runs out 05-Dec, 10:00", SignupChecks.timeLeft(item, java.time.LocalDateTime.of(2026, 12, 4, 9, 0)))
        assertEquals(true to "Has run out", SignupChecks.timeLeft(item, java.time.LocalDateTime.of(2026, 12, 5, 10, 0)))
        assertNull(SignupChecks.timeLeft(item.copy(expiresAt = null), now))
        assertEquals(listOf("None", "1 waiting", "3 waiting"), listOf(0, 1, 3).map(SignupChecks::waitingWords))
    }

    @Test
    fun sc17_theChecksBeforeTheDecision() {
        val one = SignupChecks.item(admin)!!
        val words = SignupChecks.checklist(one, "admin@example.com", now).map { it.words }
        assertEquals(
            listOf("Identity checked by the project manager (today, 11:20). Document seen: Driving licence.", "Their number is verified.", "Mail and mobile matched one person on record."),
            words,
        )
        // Never the checker's user ID (a mail address).
        assertFalse(words.any { "@" in it })
        val mine = SignupChecks.checklist(one, "pm@example.com", now)
        assertTrue(mine.single { it.warning }.words.contains("another admin approves"))
        assertTrue("not known who reads: nothing is claimed", SignupChecks.checklist(one, null, now).none { it.warning })
        assertEquals("Their number is not verified yet.", SignupChecks.checklist(one.copy(numberVerified = false), null, now).single { it.tone == Tone.CARE }.words)
        assertTrue("not sent: no line", SignupChecks.checklist(one.copy(numberVerified = null), null, now).none { "number" in it.words })
        assertTrue(SignupChecks.checklist(one.copy(kind = "Replacement"), null, now).any { it.words.startsWith("Kind: Replacement.") })
        assertEquals("the HR Head checks a person with no project manager", true, SignupChecks.checklist(one.copy(checkerRole = "hr_head"), null, now).first().words.contains("by the HR Head"))
        val rekey = SignupChecks.item(row("kind" to "Re-key", "state" to "Face matched", "rekey_reason" to "new_phone", "face_passed_at" to "2026-12-06 09:00:00",
            "rekey_confirmer_role" to "project_manager", "rekey_confirmed_at" to "2026-12-06 10:00:00", "employee" to "EMP-1"))!!
        assertEquals(listOf("Reason: A new phone.", "Face check passed (today, 09:00).", "Confirmed by the project manager (today, 10:00)."), SignupChecks.checklist(rekey, "x", now).map { it.words })
        assertEquals(listOf("Requested at" to "02-Dec, 10:00", "Identity checked at" to "Today, 11:20"), SignupChecks.history(one, now))
        assertEquals("Yes", SignupChecks.history(one.copy(state = "Approved", linkHanded = true), now).toMap()["Link handed"])
    }

    @Test
    fun sc18_thePhotoIsNeverKeptForTheAdmin() {
        assertEquals("data:image/jpeg;base64,AAAA", item.photo)
        assertNull("the admin's answer carries one: dropped", SignupChecks.item(admin + ("photo" to "data:image/jpeg;base64,AAAA"))!!.photo)
        assertNull(SignupChecks.item(row("actions" to listOf("refuse")))!!.photo)
    }

    @Test
    fun sc19_aRequestFromTheListHasItsHeadingAndTheListsNumberCheck() {
        val one = SignupChecks.item(admin)!!
        assertEquals("Phone sign-up to check", SignupChecks.heading(item))
        assertEquals("Phone sign-up to approve", SignupChecks.heading(one))
        assertEquals("checked, but not this reader's to approve", "Phone sign-up waiting for the admin", SignupChecks.heading(one.copy(actions = setOf("refuse"))))
        assertEquals("Phone sign-up approved", SignupChecks.heading(one.copy(state = "Approved")))
        assertEquals("Phone sign-up waiting for the identity check", SignupChecks.heading(item.copy(actions = setOf("refuse"))))
        assertEquals("New phone request", SignupChecks.heading(one.copy(kind = "Re-key")))
        assertEquals("Phone sign-up waiting", SignupChecks.heading(one.copy(state = "Something new")))
        // number_verified: the detail's own when sent, otherwise the list's for the same request, otherwise none.
        val bare = one.copy(numberVerified = null)
        assertEquals(true, SignupChecks.withList(bare, one).numberVerified)
        assertEquals(false, SignupChecks.withList(one.copy(numberVerified = false), one).numberVerified)
        assertNull("another request's says nothing", SignupChecks.withList(bare, one.copy(name = "PSR-0002")).numberVerified)
        assertNull("from the Inbox: no list item", SignupChecks.withList(bare, null).numberVerified)
    }

    private val moved = row(
        "state" to "Enrolled", "kind" to "Re-key", "actions" to listOf("undo"), "rekey_confirmer_role" to "auto",
        "rekey_confirmed_at" to "2026-12-06 09:00:00", "undo_until" to "2026-12-09 09:00:00", "has_photo" to true,
    )

    @Test
    fun sc23_aNewPhoneAcceptedAtOnceIsReadWithItsUndoTimeAndPhoto() {
        val one = SignupChecks.item(moved)!!
        assertEquals(java.time.LocalDateTime.of(2026, 12, 9, 9, 0), one.undoUntil)
        assertEquals(true, one.hasPhoto)
        assertEquals("the photo is kept with undo", "data:image/jpeg;base64,AAAA", one.photo)
        assertNull("not without undo", SignupChecks.item(moved + ("actions" to listOf("refuse")))!!.photo)
        assertNull("has_photo not sent: not known", SignupChecks.item(row())!!.hasPhoto)
        assertNull("an undo time that is no server time: damaged", SignupChecks.item(moved + ("undo_until" to "soon")))
        assertNull("a has_photo that is neither yes nor no: damaged", SignupChecks.item(moved + ("has_photo" to "maybe")))
        assertEquals("Moved to a new phone", SignupChecks.heading(one))
        assertEquals(Tone.CARE to "Moved to a new phone", SignupChecks.status(one))
        val words = SignupChecks.checklist(one, null, now).map { it.words }
        assertTrue(words.toString(), "Ravi Kumar moved to a new phone. Their passkey sign-in and face check passed, so it was accepted at once." in words)
        assertTrue(words.toString(), words.any { it.startsWith("Accepted at once (") })
        assertFalse("never \"by the checker\"", words.any { "checker" in it })
        assertEquals(false to "Undo possible until 09:00, 09-Dec-26", SignupChecks.timeLeft(one, now))
        assertEquals("never judged by this phone's clock", false to "Undo possible until 09:00, 09-Dec-26", SignupChecks.timeLeft(one, now.plusDays(4)))
    }

    @Test
    fun sc24_undoWheneverTheServerListsIt() {
        val one = SignupChecks.item(moved)!!
        assertEquals(listOf(SignupDecision.UNDO), SignupChecks.choices(one))
        assertEquals("the server decides the window, not this phone's clock", listOf(SignupDecision.UNDO), SignupChecks.choices(one.copy(undoUntil = java.time.LocalDateTime.of(2020, 1, 1, 0, 0))))
        assertEquals("no undo_until: still offered", listOf(SignupDecision.UNDO), SignupChecks.choices(one.copy(undoUntil = null)))
        assertEquals("not in actions: not offered", emptyList<SignupDecision>(), SignupChecks.choices(one.copy(actions = emptySet())))
        assertEquals("the admin's refuse stays", listOf(SignupDecision.UNDO, SignupDecision.REFUSE), SignupChecks.choices(one.copy(actions = setOf("refuse", "undo"))))
    }

    @Test
    fun sc25_undosReasonIsCountedAsTheServerCountsItAndNeverCut() {
        assertEquals(Presence.REASON_SHORT, SignupChecks.problem(SignupDecision.UNDO, "", null, false, "a b c"))
        assertEquals(Presence.REASON_SHORT, SignupChecks.problem(SignupDecision.UNDO, "", null, false, "ab\u200Bcd"))
        assertNull(SignupChecks.problem(SignupDecision.UNDO, "", null, false, "Not his move"))
        assertNull(SignupChecks.problem(SignupDecision.UNDO, "", null, false, "x".repeat(1000)))
        assertTrue(SignupChecks.problem(SignupDecision.UNDO, "", null, false, "x".repeat(1001)) != null)
        val long = "y".repeat(1000)
        assertEquals("sent whole", long, SignupChecks.args(SignupDecision.UNDO, item, "", null, " $long ", "r-1")["reason"])
    }

    @Test
    fun sc26_undoSendsNameReasonAndRequestIdOnlySignedAndResentByItself() {
        val one = SignupChecks.item(moved)!!
        assertEquals("erpnext_drive_integrations.phone_app.mobile_signup.rekey_undo", SignupDecision.UNDO.method)
        val args = SignupChecks.args(SignupDecision.UNDO, one, "123456", "Aadhaar", "  Not his move ", "r-1")
        assertEquals(linkedMapOf("name" to "PSR-0001", "reason" to "Not his move", "request_id" to "r-1"), args)
        assertEquals("{\"name\":\"PSR-0001\",\"reason\":\"Not his move\",\"request_id\":\"r-1\"}", SignedDecision.body(args))
        assertTrue(SignedDecision.signs(SignupChecks.REKEY_UNDO))
        assertTrue("kept after a lost answer and sent again by itself", SignedDecision.resends(SignupChecks.REKEY_UNDO))
        assertTrue(SignedDecision.keeps(Reply.NoConnection("timeout", sent = true)))
        assertTrue(SignupChecks.question(SignupDecision.UNDO, one, null, AppName.DEFAULT).startsWith("Undo the new phone of Ravi Kumar."))
    }

    @Test
    fun sc27_undosAnswersInPlainWords() {
        val done = SignupChecks.said(SignupDecision.UNDO, Outcome.SAVED, "done", "x")
        assertEquals("Undo sent. The new phone is stopped and the person is signed out. HR is told.", done.sentence)
        assertTrue(done.done && done.reread)
        val over = SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "undo_window_over", "x")
        assertEquals("The time to undo this new phone is over. HR can still stop their key.", over.sentence)
        assertTrue(over.reread && !over.keepId)
        assertEquals("This new phone was undone already, or it moved on. Read it again.", SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "decided", "x").sentence)
        assertEquals("You cannot undo this new phone. Their project manager, line manager or the HR Head can.", SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "not_allowed", "x").sentence)
        assertEquals("Do this in the app on your key phone. Nothing was decided.", SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "phone_only", "x").sentence)
        assertEquals(Presence.REASON_SHORT, SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "reason_needed", "x").sentence)
        val service = SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "signin_service_error", "x")
        assertEquals("The login service did not answer, so the new phone was not undone yet. Open it again and undo once more.", service.sentence)
        assertTrue(service.reread && !service.keepId && !service.done)
        assertEquals(SignedDecision.sentence("signature_mismatch"), SignupChecks.said(SignupDecision.UNDO, Outcome.REFUSED, "signature_mismatch", "x").sentence)
        assertTrue("a lost answer: the same request again", SignupChecks.said(SignupDecision.UNDO, Outcome.NO_CONNECTION, null, "x").keepId)
    }

    @Test
    fun sc28_aMoveInTheInboxIsWordedAsItsPageWithoutAName() {
        val moved = waiting.copy(state = "Approved")
        assertEquals("Moved to a new phone", Approvals.heading(moved))
        assertTrue("still opens the sign-up check page (SC1)", SignupChecks.isSignup(moved))
        assertEquals("no state sent: as before", "Phone sign-up to check", Approvals.heading(waiting))
        for (state in listOf("Pending identity", "Identity confirmed", "Face matched", "approved")) {
            assertEquals(state, "Phone sign-up to check", Approvals.heading(waiting.copy(state = state)))
        }
        assertEquals("not a verify row", "Phone sign-up waiting", Approvals.heading(moved.copy(reason = "approval")))
        val read = Approvals.waiting(mapOf("items" to listOf(mapOf("mark" to "0123456789abcdef0123456789abcdef", "reason" to "verify",
            "doctype" to "Phone Sign-up Request", "docname" to "PSR-0001", "state" to "Approved"))))!!
        assertEquals("Moved to a new phone", Approvals.heading(read.single()))
    }
}
