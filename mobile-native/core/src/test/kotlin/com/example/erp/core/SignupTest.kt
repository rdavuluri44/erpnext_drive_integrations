package com.example.erp.core

import java.time.Instant
import java.util.Base64
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test


/** Addresses are written from parts, so no host stands in the source as a link (repository rule). */
private const val WEB = "https:" + "//"

/**
 * One test per row of the path table in Signup.kt (SU rows). Answers shaped from API.md "Phone sign-up" (06100d2) as
 * the connection hands them on: every field as text, `repeated` as "true".
 */
class SignupTest {
    private val id = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-AbCdEfGhIj"
    private val erp = "erp.example.com"
    private val token = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
    private val link = "https://$erp/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment"
    private val photo = "data:image/jpeg;base64," + Base64.getEncoder().encodeToString(ByteArray(3000) { 7 })
    private val form = SignupForm("name@example.com", "+91 90000 00000", "Ravi", "Kumar", photo)

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, null, mapOf("signup_id" to id, "check_code" to "042517", "state" to "pending_identity", "expires_at" to "2026-12-05T10:00:00Z") + fields)
    private fun refused(status: Int, code: String) = Reply.Answer(status, "The server's words.", mapOf("code" to code))

    @Test
    fun su1_theInstallIdIs43LettersAndOnlyItsOwnFormCounts() {
        val made = Signup.installId(ByteArray(32) { it.toByte() })
        assertEquals(43, made.length)
        assertTrue(Signup.installIdOk(made))
        assertTrue(Signup.installIdOk("a".repeat(32)) && Signup.installIdOk("Z_-9".repeat(32)))
        for (bad in listOf(null, "a".repeat(31), "a".repeat(129), "a".repeat(31) + "=", "a".repeat(31) + " ", "a".repeat(31) + "é")) assertFalse(bad, Signup.installIdOk(bad))
    }

    @Test
    fun su2_eachFieldIsCheckedAsTheServerChecksIt() {
        assertEquals(emptyMap<String, String>(), Signup.problems(form, 640, 480))
        assertEquals(emptyMap<String, String>(), Signup.problems(form.copy(surname = "", mobile = "9000000000", firstName = "Mary-Ann O'Neil Jr."), 640, 480))
        assertEquals(setOf("email"), Signup.problems(form.copy(email = "name@example"), 640, 480).keys)
        assertEquals(setOf("email"), Signup.problems(form.copy(email = "a@b@example.com"), 640, 480).keys)
        assertEquals(setOf("mobile"), Signup.problems(form.copy(mobile = "900000000"), 640, 480).keys) // 9 digits
        assertEquals(setOf("mobile"), Signup.problems(form.copy(mobile = "+91 9000000000 12345"), 640, 480).keys) // 17 digits
        assertEquals(setOf("mobile"), Signup.problems(form.copy(mobile = "90000x00000"), 640, 480).keys)
        assertTrue(Signup.mobileOk("+91 (900) 000-0000"))
        assertEquals(setOf("first_name"), Signup.problems(form.copy(firstName = ""), 640, 480).keys)
        assertEquals(setOf("first_name"), Signup.problems(form.copy(firstName = "R2D2"), 640, 480).keys)
        assertEquals(setOf("first_name"), Signup.problems(form.copy(firstName = ".Ravi"), 640, 480).keys)
        assertEquals(setOf("first_name"), Signup.problems(form.copy(firstName = "a".repeat(61)), 640, 480).keys)
        assertEquals(setOf("surname"), Signup.problems(form.copy(surname = "K9"), 640, 480).keys)
    }

    /** N20 (the owner's round 7, 6 Dec): English letters only, as the server's `name_invalid` decides. */
    @Test
    fun su2_n20_namesAreEnglishLettersOnly() {
        assertFalse("Telugu", Signup.nameOk("\u0C30\u0C35\u0C3F", required = true))
        assertFalse("accented", Signup.nameOk("José", required = true))
        assertFalse("accented later", Signup.nameOk("Mary Müller", required = false))
        assertFalse("a leading digit", Signup.nameOk("1Ravi", required = true))
        assertFalse("a leading mark", Signup.nameOk("-Ravi", required = true))
        // A leading space is not sent: the name goes trimmed (SU4), and the trimmed name is what is checked.
        assertTrue("a leading space, trimmed", Signup.nameOk(" Ravi", required = true))
        assertEquals("Ravi", Signup.requestArgs(form.copy(firstName = " Ravi"), "i".repeat(43), "req-0123456789abcdef")["first_name"])
        assertTrue("60", Signup.nameOk("A" + "b".repeat(59), required = true))
        assertFalse("61", Signup.nameOk("A" + "b".repeat(60), required = true))
        assertTrue(Signup.nameOk("O'Neil-Rao Jr.", required = true))
        assertFalse("a tab", Signup.nameOk("Ravi\tKumar", required = true))
        assertTrue("no surname", Signup.nameOk("", required = false))
        // N20 (the owner, 6 Dec): lower case is taken, first letter too.
        assertTrue("lower case first", Signup.nameOk("ravi kumar", required = true))
        assertFalse("a dot first, also in lower case", Signup.nameOk(".ravi", required = true))
        // N20: runs of spaces become one, before the check and before the send; 60 counts after that.
        assertEquals("Ravi Kumar Rao", Signup.name("  Ravi   Kumar  Rao "))
        assertEquals("Ravi Kumar", Signup.requestArgs(form.copy(firstName = "Ravi    Kumar"), "i".repeat(43), "req-0123456789abcdef")["first_name"])
        assertEquals("K Rao", Signup.requestArgs(form.copy(surname = " K  Rao"), "i".repeat(43), "req-0123456789abcdef")["surname"])
        assertTrue("60 after the spaces are made one", Signup.nameOk("A" + "b".repeat(29) + "     " + "c".repeat(29), required = true))
        assertFalse("61 after the spaces are made one", Signup.nameOk("A" + "b".repeat(30) + "  " + "c".repeat(29), required = true))
        assertEquals("Enter your first name as on your identity document, in English letters.", Signup.problems(form.copy(firstName = "José"), 640, 480)["first_name"])
        assertEquals("The company system could not use this name. Enter it as on your identity document, in English letters (A to Z).", Signup.refusal("name_invalid").sentence)
        assertEquals("As on your identity document, in English letters.", Signup.NAME_HINT)
    }

    @Test
    fun su3_thePhotoIsAJpegUnder3MbAndAtLeast100PxASide() {
        assertEquals(setOf("photo"), Signup.problems(form.copy(photo = null), 640, 480).keys)
        assertEquals("Take a photo of your face.", Signup.problems(form.copy(photo = null), 0, 0)["photo"])
        assertEquals(setOf("photo"), Signup.problems(form, 99, 480).keys)
        assertEquals(setOf("photo"), Signup.problems(form.copy(photo = photo.replace("jpeg", "png")), 640, 480).keys)
        val big = "data:image/jpeg;base64," + "A".repeat(4_000_000)
        assertFalse(Signup.photoOk(big, 640, 480))
        assertTrue(Signup.photoOk(photo, 100, 100))
    }

    @Test
    fun su4_requestSendsExactlyApiMdsFields() {
        val args = Signup.requestArgs(form.copy(email = " name@example.com "), "i".repeat(43), "req-0123456789abcdef")
        assertEquals(listOf("email", "mobile", "first_name", "surname", "photo", "install_id", "confirmation_version", "request_id"), args.keys.toList())
        assertEquals("name@example.com", args["email"])
        assertEquals(Signup.CONFIRMATION_VERSION, args["confirmation_version"])
        assertEquals("req-0123456789abcdef", args["request_id"])
        assertTrue(Signup.CONFIRMATION.startsWith("I confirm that the only fingerprints and face enrolled on this phone are my own"))
    }

    @Test
    fun su5_theRequestsAnswerIsKeptOnlyWhenEveryPartIsRight() {
        val got = Signup.answer(ok(), erp) as SignupAnswer.Got
        assertEquals(SignupRecord(id, "042517", SignupState.PENDING_IDENTITY, Instant.parse("2026-12-05T10:00:00Z")), got.record)
        assertNull(got.invitation)
        assertTrue((Signup.answer(ok("repeated" to "true"), erp) as SignupAnswer.Got).repeated)
        for (bad in listOf("signup_id" to "short", "check_code" to "42517", "check_code" to "04251a", "state" to "approved", "state" to "Pending identity",
            "expires_at" to "2026-12-05 10:00:00", "expires_at" to null, "signup_id" to null)) {
            assertEquals(bad.toString(), SignupAnswer.Unreadable, Signup.answer(ok(bad), erp))
        }
        assertEquals(SignupAnswer.Unreadable, Signup.answer(Reply.Answer(302), erp))
    }

    @Test
    fun su6_noAnswerKeepsTheRequestForTryAgain() {
        assertEquals(SignupAnswer.Lost(sent = true), Signup.answer(Reply.NoConnection("SocketTimeoutException", sent = true), erp))
        assertEquals(SignupAnswer.Lost(sent = false), Signup.answer(Reply.NoConnection("UnknownHostException"), erp))
        // Refused as not safe: said so; the request ID and the sign-up stay (no new ID, nothing forgotten).
        assertEquals(SignupAnswer.Refused(UNSAFE, newId = false, forget = false), Signup.answer(Reply.Unsafe("SSLHandshakeException"), erp))
        assertEquals(SignupAnswer.Refused(CLOCK_WRONG), Signup.answer(Reply.Unsafe("x", clock = true), erp))
    }

    @Test
    fun su7_everyRefusalCodeHasItsSentence() {
        val codes = listOf("not_available", "install_id_invalid", "request_id_needed", "request_id_invalid", "request_id_mismatch", "rate_limited",
            "email_invalid", "mobile_invalid", "name_invalid", "confirmation_needed", "photo_invalid", "not_found")
        val generic = Signup.refusal("something_new").sentence
        for (code in codes) {
            val refusal = Signup.answer(refused(417, code), erp) as SignupAnswer.Refused
            assertTrue(code, refusal.sentence.isNotBlank() && refusal.sentence != generic && !refusal.sentence.contains(code))
        }
        assertTrue(Signup.refusal("request_id_mismatch").newId)
        assertTrue(Signup.refusal("not_found").forget)
        assertFalse(Signup.refusal("rate_limited").newId)
        assertEquals(Signup.POLL_SLOW_MS, Signup.nextPollMs(Signup.refusal("rate_limited")))
        assertNull(Signup.nextPollMs(Signup.refusal("not_found")))
        assertEquals("a 403 without a code", generic, (Signup.answer(Reply.Answer(403), erp) as SignupAnswer.Refused).sentence)
    }

    @Test
    fun su8_statusSendsTheSignupIdAndTheInstallId() {
        val record = SignupRecord(id, "042517", SignupState.PENDING_IDENTITY, Instant.parse("2026-12-05T10:00:00Z"))
        assertEquals(linkedMapOf("signup_id" to id, "install_id" to "i".repeat(43)), Signup.statusArgs(record, "i".repeat(43)))
    }

    @Test
    fun su9_aStatusAnswerForAnotherSignupIsUnreadable() {
        assertEquals(SignupAnswer.Unreadable, Signup.answer(ok(), erp, asked = "b".repeat(48)))
        assertTrue(Signup.answer(ok("state" to "identity_confirmed"), erp, asked = id) is SignupAnswer.Got)
    }

    @Test
    fun su10_eachStateHasItsWords() {
        assertEquals(SignupState.entries.size, SignupState.entries.map { it.words }.toSet().size)
        assertEquals(listOf("pending_identity", "identity_confirmed", "face_needed", "face_matched", "approved", "enrolled", "refused", "expired"), SignupState.entries.map { it.wire })
        assertEquals(listOf(false, false, false, false, false, true, true, true), SignupState.entries.map { it.closed })
    }

    @Test
    fun su11_theInvitationsTokenComesFromTheFragmentOnly() {
        val got = Signup.answer(ok("state" to "approved", "invitation_url" to link), erp, asked = id) as SignupAnswer.Got
        assertEquals(token, got.invitation?.token)
        assertFalse("never printed", got.invitation.toString().contains(token))
        assertEquals(token, Signup.invitation("https://$erp/erp-mobile-invite#flow=erp-mobile-enrollment&itoken=$token", erp)?.token)
        // Only the approved state hands a link on.
        assertNull((Signup.answer(ok("state" to "identity_confirmed", "invitation_url" to link), erp, asked = id) as SignupAnswer.Got).invitation)
    }

    @Test
    fun su12_aLinkThatIsNotTheAppsOwnGivesNoToken() {
        for (bad in listOf(
            "${WEB}other.example.com/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "http://$erp/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp:8443/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite/#itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite?itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite?x=1#itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite#itoken=$token&flow=default-enrollment",
            "https://$erp/erp-mobile-invite#itoken=$token",
            "https://$erp/erp-mobile-invite#itoken=$token&itoken=$token&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment&next=${WEB}evil.example.com",
            "https://$erp/erp-mobile-invite#itoken=not+a+token!&flow=erp-mobile-enrollment",
            "https://$erp/erp-mobile-invite#itoken=%zz&flow=erp-mobile-enrollment",
            "${WEB}user@$erp/erp-mobile-invite#itoken=$token&flow=erp-mobile-enrollment",
            "not a link",
        )) assertNull(bad, Signup.invitation(bad, erp))
    }

    @Test
    fun su13_approvedWithoutALinkKeepsWaiting() {
        val got = Signup.answer(ok("state" to "approved"), erp, asked = id) as SignupAnswer.Got
        assertNull(got.invitation)
        assertFalse(got.linkLost)
        assertEquals(Signup.POLL_MS, Signup.nextPollMs(got))
        assertTrue(Signup.words(got.record, waitedForLink = true).contains("ask your admin to approve your request again"))
    }

    @Test
    fun su14_approvedWithADamagedLinkSaysItIsLost() {
        val got = Signup.answer(ok("state" to "approved", "invitation_url" to "${WEB}other.example.com/x"), erp, asked = id) as SignupAnswer.Got
        assertNull(got.invitation)
        assertTrue(got.linkLost)
        assertTrue(Signup.words(got.record, linkLost = true).startsWith("Approved, but the key's link could not be read"))
    }

    @Test
    fun su15_askAgainOnlyWhileSomethingCanChange() {
        assertEquals(Signup.POLL_MS, Signup.nextPollMs(Signup.answer(ok(), erp)))
        assertTrue(Signup.POLL_MS in 15_000L..60_000L && Signup.POLL_SLOW_MS in 15_000L..60_000L)
        assertEquals(Signup.POLL_SLOW_MS, Signup.nextPollMs(SignupAnswer.Lost(sent = false)))
        assertEquals(Signup.POLL_SLOW_MS, Signup.nextPollMs(SignupAnswer.Unreadable))
        for (closed in listOf("enrolled", "refused", "expired")) assertNull(closed, Signup.nextPollMs(Signup.answer(ok("state" to closed), erp, asked = id)))
    }

    @Test
    fun su16_theRecordKeepsOnlyTheIdTheCodeTheStateAndTheEnd() {
        val record = SignupRecord(id, "042517", SignupState.IDENTITY_CONFIRMED, Instant.parse("2026-12-05T10:00:00Z"))
        assertEquals("$id 042517 identity_confirmed 2026-12-05T10:00:00Z", record.kept())
        assertEquals(record, SignupRecord.parse(record.kept()))
        for (bad in listOf(null, "", "$id 042517 identity_confirmed", "$id 42517 identity_confirmed 2026-12-05T10:00:00Z", "$id 042517 nope 2026-12-05T10:00:00Z",
            "$id 042517 approved 2026-12-05T10:00:00Z $token")) assertNull(bad, SignupRecord.parse(bad))
    }

    @Test
    fun su17_aLostStatusIsAskedAgainWhileTheServerStillHandsTheLinkOnceMore() {
        val lost = Signup.answer(Reply.Answer(502), erp, asked = id)
        assertEquals(SignupAnswer.Lost(sent = true), lost)
        val again = Signup.nextPollMs(lost)!!
        assertTrue("inside the shortest link_refetch_minutes (1)", again <= 60_000L)
        assertEquals(SignupAnswer.Lost(sent = true), Signup.answer(Reply.NoConnection("SocketTimeoutException", sent = true), erp, asked = id))
    }

    // ---- The re-key (P172, round 8): rows RK3-RK23 of Signup.kt that are core's ----

    private val end = "2026-12-05T10:00:00Z"
    private val nonce = "n0nce_AbCdEfGhIjKlMn-123"
    private fun rekeyed(vararg fields: Pair<String, String?>) = Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "face_needed", "expires_at" to end) + fields)
    private fun rekeyRecord(state: SignupState) = SignupRecord(id, null, state, Instant.parse(end))
    private fun cue(vararg fields: Pair<String, String?>) = Reply.Answer(200, null, mapOf("nonce" to nonce, "action" to "turn_left", "expires_at" to end) + fields)

    @Test
    fun rekeyArgsAreTheContractsAndTheKeptLineHasNoCode() {
        val form = RekeyForm(" name@example.com ", "+91 90000 00000", RekeyReason.NEW_PHONE)
        assertEquals(listOf("email", "mobile", "install_id", "reason", "confirmation_version", "request_id"), Signup.rekeyArgs(form, "i".repeat(43), "r1").keys.toList())
        assertEquals("new_phone", Signup.rekeyArgs(form, "i".repeat(43), "r1")["reason"])
        assertEquals("name@example.com", Signup.rekeyArgs(form, "i".repeat(43), "r1")["email"])
        assertEquals(mapOf("reason" to Signup.REASON_NEEDED), Signup.rekeyProblems(form.copy(reason = null)))
        assertEquals(setOf("email", "mobile"), Signup.rekeyProblems(form.copy(email = "x", mobile = "1")).keys)
        val record = rekeyRecord(SignupState.FACE_MATCHED)
        assertEquals("$id - face_matched $end", record.kept())
        assertEquals(record, SignupRecord.parse(record.kept()))
        // An old sign-up line still parses as before.
        assertEquals("042517", SignupRecord.parse("$id 042517 pending_identity $end")?.checkCode)
        val c = RekeyCue(nonce, Cue.TURN_LEFT, Instant.parse(end))
        assertEquals(listOf("signup_id", "install_id", "nonce", "photo", "cue_photo", "request_id"), Signup.faceArgs(record, "i".repeat(43), c, photo, photo, "r2").keys.toList())
        assertFalse("the nonce is never in a log line", c.toString().contains(nonce))
        assertFalse(form.toString().contains("name@"))
        assertEquals(RekeyReason.FINGERPRINT_ADDED, RekeyReason.of(KeyLoss.NEW_FINGERPRINT))
        assertEquals("RK-S6 (the owner): wrong fingerprints", RekeyReason.LOST_KEY, RekeyReason.of(KeyLoss.MISSES))
        assertEquals(RekeyReason.LOST_KEY, RekeyReason.of(KeyLoss.REMOVED))
        assertEquals("P399: the person's own \"Set up again\"", RekeyReason.LOST_KEY, RekeyReason.of(KeyLoss.SET_UP_AGAIN))
        assertNull(RekeyReason.of(null))
    }

    /** RK-S1 (the owner, 6 Dec): turn_left is the person's own left, the nose toward the unmirrored picture's right (a higher turn). */
    @Test
    fun theTurnIsThePersonsOwnSide() {
        assertEquals(Cue.TURN_LEFT, Signup.rekeyCue("turn_left"))
        assertEquals(Cue.TURN_RIGHT, Signup.rekeyCue("turn_right"))
        assertEquals("the server's words for the cue", "turn_left", Signup.cueAnswer(cue()).cue!!.cue.server)
    }

    @Test
    fun rk3_anyoneGetsTheSameAnswerAndAWrongFaceSaysOnlyThatItDidNotMatch() {
        val got = Signup.answer(rekeyed(), erp, rekey = true) as SignupAnswer.Got
        assertEquals(rekeyRecord(SignupState.FACE_NEEDED), got.record)
        assertTrue(got.record.rekey)
        val refused = Signup.faceAnswer(Reply.Answer(403, null, mapOf("code" to "face_not_matched")), got.record) as SignupAnswer.Refused
        assertEquals(Signup.FACE_NOT_MATCHED, refused.sentence)
        assertFalse("nothing about the account", refused.sentence.contains("account"))
        assertNull(refused.next)
    }

    @Test
    fun rkS8_theFramesAreJudgedAbsolutely_asThePhotos() {
        val box = FaceBox(0.5, 0.6, 0.4, 0.15)
        for ((word, sign) in listOf("turn_left" to 1.0, "turn_right" to -1.0)) {
            for (held in listOf(0.1, -0.1)) {
                val judge = PairShot.judge(Signup.rekeyCue(word)!!)
                var ms = 0L
                fun next(turn: Double): Boolean {
                    ms += 33
                    return judge.frame(1, 0.0, turn, ms, box)
                }
                // Held at about 0.1 to one side: not straight, so no start, and no turn passes from there.
                repeat(CueJudge.START_FRAMES * 2) { assertFalse("$word from $held", next(held)) }
                assertFalse("$word from $held", next(sign * 0.3))
                // Straightened: the start is taken, and the turn passes where the photo would.
                repeat(CueJudge.START_FRAMES) { assertFalse(next(0.0)) }
                assertTrue("$word from $held", next(sign * 0.16))
                assertTrue(PairShot.turned(judge.cue, 1, sign * 0.16))
            }
            // A start just inside the window (0.07 the other way): the turn is still measured from 0, never from it.
            val judge = PairShot.judge(Signup.rekeyCue(word)!!)
            var ms = 0L
            fun next(turn: Double): Boolean {
                ms += 33
                return judge.frame(1, 0.0, turn, ms, box)
            }
            repeat(CueJudge.START_FRAMES) { assertFalse(next(-sign * 0.07)) }
            assertFalse("0.17 from the start, 0.10 absolutely", next(sign * 0.1))
            assertFalse(PairShot.turned(judge.cue, 1, sign * 0.1))
            assertTrue(next(sign * 0.15))
        }
    }

    @Test
    fun rk6_onlyTheTurnAskedIsSeenAndTheFirstPhotoMustBeStraight() {
        // RK-S8: the frames on the server's measure (0 straight, +0.15 own left).
        val judge = PairShot.judge(Signup.rekeyCue("turn_left")!!)
        var ms = 0L
        val box = FaceBox(0.5, 0.6, 0.4, 0.15)
        fun next(turn: Double): Boolean {
            ms += 33
            return judge.frame(1, 0.0, turn, ms, box)
        }
        repeat(CueJudge.START_FRAMES) { assertFalse(next(0.0)) }
        assertFalse("the other way", next(-0.2))
        assertFalse("not far enough", next(0.1))
        assertTrue(next(0.16))
        // The photos, absolutely, as the server judges them.
        assertTrue(PairShot.straight(1, 0.0))
        assertTrue(PairShot.straight(1, -0.07))
        assertFalse("past 0.075 is not straight", PairShot.straight(1, 0.08))
        assertFalse("two faces", PairShot.straight(2, 0.0))
        assertFalse("not measured", PairShot.straight(1, Double.NaN))
        assertTrue(PairShot.turned(Cue.TURN_LEFT, 1, 0.15))
        assertFalse("came back", PairShot.turned(Cue.TURN_LEFT, 1, 0.14))
        assertFalse("the other way", PairShot.turned(Cue.TURN_LEFT, 1, -0.3))
        assertTrue(PairShot.turned(Cue.TURN_RIGHT, 1, -0.15))
        assertFalse(PairShot.turned(Cue.TURN_RIGHT, 1, -0.14))
        assertFalse(PairShot.turned(Cue.TURN_RIGHT, 1, 0.3))
        assertFalse("two faces", PairShot.turned(Cue.TURN_LEFT, 2, 0.3))
        assertFalse(PairShot.turned(Cue.TURN_LEFT, 1, Double.NaN))
        // The words while the turn is not seen: never the check-in's "Check in again"; before a straight start the
        // straight start is asked, after one the turn's own words.
        val say = Cue.TURN_LEFT.say
        for (missed in listOf(false, true)) for (started in listOf(false, true)) {
            val words = PairShot.notSeen(say, missed, started)
            assertFalse(words, words.contains("Check in again"))
            assertEquals(missed, words.startsWith(PairShot.NOT_SEEN))
            assertEquals(if (started) say else "Look straight at the camera first.", words.lines().last())
        }
        assertEquals("Look straight at the camera first.", PairShot.notSeen(say, false, false))
        assertEquals("The turn was not seen. Nothing was sent.\n$say", PairShot.notSeen(say, true, true))
    }

    @Test
    fun rkS8_theTurnIsTheNoseAlongTheEyeLineInEyeDistances() {
        // The MD's sentences (8 Dec) for the cue's refusals, by their codes.
        assertEquals("Time is up. Tap Take the face check.", Signup.rekeyRefusal("cue_expired").sentence)
        assertEquals("This check was already used. Tap Take the face check.", Signup.rekeyRefusal("cue_invalid").sentence)
        assertEquals("We did not see your head turn. Turn your head as shown and try again.", Signup.rekeyRefusal("cue_not_followed").sentence)
        // Eyes at x 40 and 60 (distance 20), the middle at 50.
        assertEquals(0.0, PairShot.measure(40.0, 50.0, 60.0, 50.0, 50.0, 70.0), 1e-9)
        // Own left on the photo as taken: the nose towards the picture's right, positive.
        assertEquals(0.2, PairShot.measure(40.0, 50.0, 60.0, 50.0, 54.0, 70.0), 1e-9)
        assertEquals(-0.2, PairShot.measure(40.0, 50.0, 60.0, 50.0, 46.0, 70.0), 1e-9)
        // The eyes in either order are the same line.
        assertEquals(0.2, PairShot.measure(60.0, 50.0, 40.0, 50.0, 54.0, 70.0), 1e-9)
        // Along the eye line only: a tilted head measures the same turn.
        assertEquals(0.2, PairShot.measure(0.0, 0.0, 12.0, 16.0, 6.0 + 0.2 * 12.0 - 16.0, 8.0 + 0.2 * 16.0 + 12.0), 1e-9)
        // A mirrored photo flips the sign: the app never sends one, so a left turn stays positive.
        val width = 100.0
        val taken = PairShot.measure(40.0, 50.0, 60.0, 50.0, 54.0, 70.0)
        val mirrored = PairShot.measure(width - 40.0, 50.0, width - 60.0, 50.0, width - 54.0, 70.0)
        assertEquals(-taken, mirrored, 1e-9)
        assertTrue(PairShot.turned(Cue.TURN_LEFT, 1, taken))
        assertFalse(PairShot.turned(Cue.TURN_LEFT, 1, mirrored))
        assertTrue(PairShot.measure(50.0, 50.0, 50.0, 50.0, 50.0, 70.0).isNaN())
        // The check-in's judge keeps its own measure and goal.
        val checkIn = CueJudge(Cue.TURN_LEFT)
        val box = FaceBox(0.5, 0.6, 0.4, 0.15)
        var ms = 0L
        repeat(CueJudge.START_FRAMES) { checkIn.frame(1, 0.0, 0.5, ms++, box) }
        assertTrue(checkIn.frame(1, 0.0, 0.51 + CueJudge.TURN_GOAL, ms, box))
    }

    @Test
    fun rk7_noAutomaticPhotoWithoutAPassAndOnlyOnePerPass() {
        val shots = PairShot()
        assertFalse("no pass", shots.shoot(null))
        assertTrue(shots.shoot(1000L))
        assertFalse("the same pass is never taken twice", shots.shoot(1000L))
        assertFalse(shots.shoot(null))
        assertTrue("a new pass after the judge started again", shots.shoot(5000L))
    }

    @Test
    fun rk9_aWrongFaceMayTryAgainWithANewCue() {
        val r = Signup.rekeyRefusal("face_not_matched")
        assertEquals(Signup.FACE_NOT_MATCHED, r.sentence)
        assertFalse(r.forget || r.newId)
        assertNull(r.next)
    }

    @Test
    fun rk10_everyFaceRefusalHasItsOwnSentence() {
        val codes = listOf("cue_expired", "cue_invalid", "photo_invalid", "no_clear_face", "not_live", "cue_not_followed", "face_not_matched", "rekey_tries_exceeded", "engine_off", "rekey_not_available", "decided", "not_found", "rekey_reason_needed")
        val said = codes.map { Signup.rekeyRefusal(it).sentence }
        assertEquals("each its own words (two codes share one: engine_off, rekey_not_available)", codes.size - 1, said.toSet().size)
        for (s in said) assertFalse(s, s == Signup.refusal(null).sentence)
        assertEquals(Signup.refusal("rate_limited").sentence, Signup.rekeyRefusal("rate_limited").sentence)
        assertTrue(Signup.rekeyRefusal("request_id_mismatch").newId)
        // The code travels with the refusal: behaviour follows the code, never the words.
        for (code in codes) assertEquals(code, Signup.rekeyRefusal(code).code)
        assertTrue(Signup.rekeyRefusal("rekey_reason_needed").newId)
        assertTrue(Signup.rekeyRefusal("not_found").forget)
        assertEquals(RekeyNext.POLL, Signup.rekeyRefusal("decided").next)
        // Through the answer: a 4xx with the code; a gateway's 502 without one is no answer.
        assertEquals(Signup.rekeyRefusal("not_live"), Signup.faceAnswer(Reply.Answer(417, null, mapOf("code" to "not_live")), rekeyRecord(SignupState.FACE_NEEDED)))
        assertEquals(SignupAnswer.Lost(sent = true), Signup.faceAnswer(Reply.Answer(502), rekeyRecord(SignupState.FACE_NEEDED)))
        // The match: face_matched for the same request, the request's end kept; anything else is unreadable.
        val asked = rekeyRecord(SignupState.FACE_NEEDED)
        assertEquals(SignupAnswer.Got(rekeyRecord(SignupState.FACE_MATCHED), null), Signup.faceAnswer(Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "face_matched")), asked))
        assertEquals(SignupAnswer.Got(rekeyRecord(SignupState.FACE_MATCHED), null, repeated = true), Signup.faceAnswer(Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "face_matched", "repeated" to "true")), asked))
        for (bad in listOf(mapOf("signup_id" to id, "state" to "enrolled"), mapOf("signup_id" to id, "state" to "undone"), mapOf("signup_id" to "x", "state" to "face_matched"), mapOf("signup_id" to id, "state" to "face_matched", "check_code" to "042517"))) {
            assertEquals(bad.toString(), SignupAnswer.Unreadable, Signup.faceAnswer(Reply.Answer(200, null, bad), asked))
        }
    }

    @Test
    fun rk14_aMatchedFaceIsAskedAboutAndAFaceNeededWaitsForThePerson() {
        assertEquals(Signup.POLL_MS, Signup.nextPollMs(Signup.answer(rekeyed("state" to "face_matched"), erp, asked = id, rekey = true)))
        assertNull(Signup.nextPollMs(Signup.answer(rekeyed(), erp, asked = id, rekey = true)))
        assertEquals(Signup.POLL_SLOW_MS, Signup.nextPollMs(Signup.answer(Reply.Answer(503), erp, asked = id, rekey = true)))
    }

    @Test
    fun rk15_aRefusedReKeySaysToSpeakToTheProjectManager() {
        assertEquals(Signup.REKEY_REFUSED, Signup.words(rekeyRecord(SignupState.REFUSED)))
        assertEquals("a sign-up's own words stay", SignupState.REFUSED.words, Signup.words(SignupRecord(id, "042517", SignupState.REFUSED, Instant.parse(end))))
    }

    @Test
    fun rk16_theWaitingWordsSayTheManagerConfirms() {
        assertTrue(Signup.words(rekeyRecord(SignupState.FACE_MATCHED)).contains("Your manager must confirm this."))
    }

    @Test
    fun rk17_anotherPhonesConfirmedReKeyClosesThisOne() {
        val got = Signup.answer(rekeyed("state" to "expired"), erp, asked = id, rekey = true) as SignupAnswer.Got
        assertTrue(got.record.state.closed)
        assertNull(Signup.nextPollMs(got))
    }

    @Test
    fun rk22_aBlinkAnUnknownCueOrADamagedNonceIsNoCue() {
        val good = Signup.cueAnswer(cue())
        assertEquals(nonce, good.cue!!.nonce)
        assertEquals(Instant.parse(end), good.cue!!.expiresAt)
        assertEquals(Cue.TURN_RIGHT, Signup.cueAnswer(cue("action" to "turn_right")).cue!!.cue)
        for (bad in listOf("action" to "blink", "action" to "nod", "action" to null, "nonce" to "short", "nonce" to "a b".repeat(8), "nonce" to null, "nonce" to "n".repeat(23), "nonce" to "n".repeat(25), "nonce" to "n".repeat(23) + "=",
            "expires_at" to "2026-12-05 10:00", "expires_at" to null, "expires_at" to "2026-12-05T10:00:00.5Z", "expires_at" to "2026-12-05T10:00:00+00:00")) {
            assertEquals(bad.toString(), RekeyCueAnswer(null, SignupAnswer.Unreadable), Signup.cueAnswer(cue(bad)))
        }
        assertEquals(RekeyCueAnswer(null, Signup.rekeyRefusal("decided")), Signup.cueAnswer(Reply.Answer(409, null, mapOf("code" to "decided"))))
        assertEquals(RekeyCueAnswer(null, SignupAnswer.Lost(sent = false)), Signup.cueAnswer(Reply.NoConnection("UnknownHostException")))
        // RK5: the camera's time from the cue's end; a phone clock far off takes the contract's 120 s.
        val at = Instant.parse(end)
        assertEquals(90_000L, Signup.cueLifeMs(at, at.minusSeconds(90)))
        assertEquals(Signup.CUE_DEFAULT_MS, Signup.cueLifeMs(at, at.plusSeconds(5)))
        assertEquals("never past the contract's 120 s", Signup.CUE_DEFAULT_MS, Signup.cueLifeMs(at, at.minusSeconds(3600)))
        assertEquals(Signup.CUE_DEFAULT_MS, Signup.cueLifeMs(at, at.minusSeconds(200)))
    }

    @Test
    fun rk23_aCodeGoesWithTheSignUpsStatesOnly() {
        // A re-key's status with a code, or a sign-up's without one: unreadable.
        assertEquals(SignupAnswer.Unreadable, Signup.answer(rekeyed("state" to "face_matched", "check_code" to "042517"), erp, asked = id, rekey = true))
        assertEquals(SignupAnswer.Unreadable, Signup.answer(ok("check_code" to null, "state" to "approved"), erp, asked = id))
        // A re-key never answers the identity check's states, nor a sign-up the face check's.
        assertEquals(SignupAnswer.Unreadable, Signup.answer(rekeyed("state" to "pending_identity"), erp, asked = id, rekey = true))
        assertEquals(SignupAnswer.Unreadable, Signup.answer(ok("state" to "face_needed"), erp, asked = id))
        // rekey_request answers face_needed only.
        assertEquals(SignupAnswer.Unreadable, Signup.answer(rekeyed("state" to "face_matched"), erp, rekey = true))
        // A kept line of either with the other's states is no record.
        for (bad in listOf("$id - pending_identity $end", "$id - identity_confirmed $end", "$id 042517 face_needed $end", "$id 042517 face_matched $end", "$id -- face_needed $end")) assertNull(bad, SignupRecord.parse(bad))
        // The closing states and approved are both's.
        assertEquals(rekeyRecord(SignupState.APPROVED), SignupRecord.parse("$id - approved $end"))
    }

    /** RK25 (cleanup 2.47): no button; the camera's own shots. */
    @Test
    fun rk25_thePhotoIsTakenByItselfOncePerPassOrWhenTheFrameTurnsGood() {
        // With a step: once per pass, none while a photo is on its way, none without a pass.
        val step = PairShot()
        assertFalse(step.auto(ready = true, taking = false, step = true, passedAt = null, nowMs = 0))
        assertFalse(step.auto(ready = true, taking = true, step = true, passedAt = 5, nowMs = 0))
        assertTrue(step.auto(ready = true, taking = false, step = true, passedAt = 5, nowMs = 0))
        assertFalse("the same pass once", step.auto(ready = true, taking = false, step = true, passedAt = 5, nowMs = 10))
        assertTrue("a new pass is a new try", step.auto(ready = true, taking = false, step = true, passedAt = 9, nowMs = 20))
        // Without a step: only when the frame turns from not good to good.
        val plain = PairShot()
        assertFalse(plain.auto(ready = false, taking = false, step = false, passedAt = null, nowMs = 0))
        assertTrue(plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 10))
        assertFalse("still good: no second shot", plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 20))
        plain.auto(ready = false, taking = false, step = false, passedAt = null, nowMs = 30)
        assertFalse("none while one is taken", plain.auto(ready = true, taking = true, step = false, passedAt = null, nowMs = 40))
        assertTrue(plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 50))
        // A failed photo: the next good frame only after the pause, never in a tight loop.
        plain.failed(1_000)
        assertFalse(plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 1_000 + PairShot.RETRY_MS - 1))
        assertTrue(plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 1_000 + PairShot.RETRY_MS))
        assertFalse(plain.auto(ready = true, taking = false, step = false, passedAt = null, nowMs = 9_000))
    }

    /** RK26 (S10, P217): the new phone accepted at once: `approved`, said in plain words; the next `status` brings the link. */
    @Test
    fun rk26_aNewPhoneAcceptedAtOnceIsApprovedAndSaysSo() {
        val asked = rekeyRecord(SignupState.FACE_NEEDED)
        val got = Signup.faceAnswer(Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "approved")), asked) as SignupAnswer.Got
        assertEquals(rekeyRecord(SignupState.APPROVED), got.record)
        assertEquals("Your new phone is ready. The app makes your sign-in key now.", got.said)
        assertNull("never an invitation from the face check", got.invitation)
    }

    /** RK27 (S10): below the automatic line: the request waits for the project manager (`face_matched`), not a refusal. */
    @Test
    fun rk27_aFaceBelowTheAutomaticLineWaitsForTheProjectManager() {
        val asked = rekeyRecord(SignupState.FACE_NEEDED)
        val got = Signup.faceAnswer(Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "face_mismatch_review")), asked) as SignupAnswer.Got
        assertEquals(rekeyRecord(SignupState.FACE_MATCHED), got.record)
        assertEquals("Your project manager will confirm your new phone.", got.said)
        assertEquals(Signup.POLL_MS, Signup.nextPollMs(got))
        assertNull("face_matched says nothing more", (Signup.faceAnswer(Reply.Answer(200, null, mapOf("signup_id" to id, "state" to "face_matched")), asked) as SignupAnswer.Got).said)
    }
}
