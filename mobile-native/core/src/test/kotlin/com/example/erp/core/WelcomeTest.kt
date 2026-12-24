package com.example.erp.core

import java.time.Instant
import org.junit.Assert.assertEquals
import org.junit.Test

/** One test per row W1-W9 of `signedOut` in Welcome.kt. */
class WelcomeTest {
    private val signIn = Welcome.NeedsSignIn()
    private fun asked(state: SignupState) = SignupRecord("a".repeat(48), "123456", state, Instant.parse("2026-12-05T10:00:00Z"))

    @Test
    fun w1_anInvitationInMemoryMakesTheKeyWhateverElseIsTrue() {
        assertEquals(Welcome.MakeAppKey, signedOut(signIn, hasKey = true, signup = asked(SignupState.APPROVED), enrolling = true, form = true))
        assertEquals(Welcome.MakeAppKey, signedOut(signIn, hasKey = false, signup = null, enrolling = true, form = false))
    }

    @Test
    fun w2_anEnrolledKeySignsIn() {
        val why = Welcome.NeedsSignIn("The server ended your sign-in on this phone.")
        assertEquals(why, signedOut(why, hasKey = true, signup = asked(SignupState.PENDING_IDENTITY), enrolling = false, form = true))
    }

    @Test
    fun w3_requestAccessTappedShowsTheForm() {
        assertEquals(Welcome.SignUp, signedOut(signIn, hasKey = false, signup = null, enrolling = false, form = true))
    }

    @Test
    fun w4_nothingYetIsRequestAccess() {
        assertEquals(Welcome.RequestAccess, signedOut(signIn, hasKey = false, signup = null, enrolling = false, form = false))
    }

    @Test
    fun w5_aRequestShowsItsStateInPlainWords() {
        for (state in SignupState.entries - SignupState.ENROLLED - SignupState.FACE_NEEDED - SignupState.FACE_MATCHED) {
            assertEquals(Welcome.Asked(asked(state), state.words), signedOut(signIn, false, asked(state), enrolling = false, form = false))
        }
        val lost = Signup.words(asked(SignupState.APPROVED), linkLost = true)
        assertEquals(Welcome.Asked(asked(SignupState.APPROVED), lost), signedOut(signIn, false, asked(SignupState.APPROVED), false, false, lost))
    }

    @Test
    fun w6_enrolledButNoKeyHereIsClosed() {
        val shown = signedOut(signIn, false, asked(SignupState.ENROLLED), enrolling = false, form = false) as Welcome.Asked
        assertEquals(NOT_HERE, shown.words)
        assertEquals(true, shown.signup.state.closed)
    }

    private fun rekeyed(state: SignupState) = SignupRecord("a".repeat(48), null, state, Instant.parse("2026-12-05T10:00:00Z"))

    @Test
    fun w7_theReKeysFormWithItsReason() {
        val form = Welcome.ReKey(RekeyReason.LOST_KEY)
        assertEquals(form, signedOut(signIn, hasKey = false, signup = null, enrolling = false, form = false, rekey = form))
        // A closed request under it: the form, once opened, is shown.
        assertEquals(form, signedOut(signIn, hasKey = false, signup = rekeyed(SignupState.EXPIRED), enrolling = false, form = false, rekey = form))
        // An enrolled key or an invitation still come first.
        assertEquals(signIn, signedOut(signIn, hasKey = true, signup = null, enrolling = false, form = false, rekey = form))
    }

    @Test
    fun w8_aReKeyWaitingForItsFaceCheck() {
        val shown = signedOut(signIn, false, rekeyed(SignupState.FACE_NEEDED), enrolling = false, form = false) as Welcome.Asked
        assertEquals(SignupState.FACE_NEEDED.words, shown.words)
        assertEquals(null, shown.signup.checkCode)
    }

    @Test
    fun w9_aMatchedOrRefusedReKeyInItsOwnWords() {
        assertEquals(SignupState.FACE_MATCHED.words, (signedOut(signIn, false, rekeyed(SignupState.FACE_MATCHED), false, false) as Welcome.Asked).words)
        assertEquals(Signup.REKEY_REFUSED, (signedOut(signIn, false, rekeyed(SignupState.REFUSED), false, false) as Welcome.Asked).words)
    }

    /** b121: the invitation page stands in only for the signed-out Welcome screens of a test build, and never with a key. */
    @Test
    fun theInvitationPageStandsInOnlyForSignedOutWelcome() {
        val out = Welcome.NeedsSignIn()
        assertEquals(true, inviteInstead(out, invitations = true, ready = true, offered = true, enrolling = false, hasKey = false))
        for (other in listOf(Welcome.Unlock, Welcome.KeyGone(KeyLoss.REMOVED), Welcome.UpdateApp("1", "2"), Welcome.MakeKey, Welcome.Working, null)) {
            assertEquals("$other", false, inviteInstead(other, invitations = true, ready = true, offered = true, enrolling = false, hasKey = false))
        }
        assertEquals("a real build", false, inviteInstead(out, invitations = false, ready = true, offered = true, enrolling = false, hasKey = false))
        assertEquals("not ready", false, inviteInstead(out, invitations = true, ready = false, offered = true, enrolling = false, hasKey = false))
        assertEquals("no link", false, inviteInstead(out, invitations = true, ready = true, offered = false, enrolling = false, hasKey = false))
        assertEquals("while enrolling", false, inviteInstead(out, invitations = true, ready = true, offered = true, enrolling = true, hasKey = false))
        assertEquals("with a key", false, inviteInstead(out, invitations = true, ready = true, offered = true, enrolling = false, hasKey = true))
    }
}
