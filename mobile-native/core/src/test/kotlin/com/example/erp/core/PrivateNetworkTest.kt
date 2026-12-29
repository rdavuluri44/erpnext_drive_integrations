package com.example.erp.core

import com.example.erp.core.PrivateNetwork.Want
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in `PrivateNetwork.kt`. Made-up keys and addresses only. */
class PrivateNetworkTest {
    private val control = "control.example.com"
    private val good = mapOf("key" to "hskey-auth-ABCdef0123456789_x", "control_url" to "https://$control", "server_address" to "100.100.0.5:443", "expires_in" to "600")

    private fun answer(fields: Map<String, String?>, status: Int = 200) = Reply.Answer(status, fields = fields)

    @Test
    fun pn1SettingOffIsOffWhateverElse() {
        for (library in listOf(true, false)) for (signedIn in listOf(true, false)) for (open in listOf(true, false)) {
            assertEquals(Want.OFF, PrivateNetwork.want(on = false, library = library, signedIn = signedIn, unlocked = open, pinned = true))
        }
        assertFalse("off by default", AppSettings.DEFAULTS.privateNetwork)
    }

    @Test
    fun pn2NoLibraryInThisBuild() = assertEquals(Want.NOT_IN_BUILD, PrivateNetwork.want(on = true, library = false, signedIn = true, unlocked = true, pinned = true))

    @Test
    fun pn3SignedOutOrLockedHoldsNoNode() {
        assertEquals(Want.OFF, PrivateNetwork.want(on = true, library = true, signedIn = false, unlocked = true, pinned = true))
        assertEquals(Want.OFF, PrivateNetwork.want(on = true, library = true, signedIn = true, unlocked = false, pinned = true))
    }

    @Test
    fun pn4Join() = assertEquals(Want.JOIN, PrivateNetwork.want(on = true, library = true, signedIn = true, unlocked = true, pinned = true))

    @Test
    fun pn5WholeAnswer() {
        val join = PrivateNetwork.read(answer(good))!!
        assertEquals("100.100.0.5:443", join.serverAddress)
        assertEquals(600, join.expiresInS)
        assertFalse("the key never appears in a log line", join.key in join.toString())
    }

    @Test
    fun pn6ControlServerChecked() {
        for (bad in listOf("http://$control", "https://$control/path", "https://" + "u@$control", "https://$control?a=1", "https://", "control.example.com", "")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("control_url" to bad))))
        }
        assertNull(PrivateNetwork.read(answer(good - "control_url")))
    }

    @Test
    fun pn7PrivateAddressChecked() {
        for (bad in listOf("10.0.0.5:443", "100.63.255.1:443", "100.128.0.1:443", "100.100.0.5", "100.100.0.256:443", "100.100.0.5:0", "100.100.0.5:70000", "erp.example.com:443", "")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("server_address" to bad))))
        }
        assertTrue(PrivateNetwork.privateAddress("100.64.0.1:443"))
        assertTrue(PrivateNetwork.privateAddress("100.127.255.254:8443"))
    }

    @Test
    fun pn8KeyChecked() {
        for (bad in listOf("", "short", "a".repeat(201), "hskey auth with spaces", "hskey-auth-ABCdef0123456789/x")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("key" to bad))))
        }
        assertNull(PrivateNetwork.read(answer(good + ("key" to null))))
    }

    @Test
    fun pn9ExpiryChecked() {
        for (bad in listOf("0", "3601", "-5", "ten", "6.5", "")) assertNull(bad, PrivateNetwork.read(answer(good + ("expires_in" to bad))))
        assertNull(PrivateNetwork.read(answer(good - "expires_in")))
        assertNotNull(PrivateNetwork.read(answer(good + ("expires_in" to "3600"))))
    }

    @Test
    fun pn10NotAnAnswer() {
        assertNull(PrivateNetwork.read(answer(good, status = 403)))
        assertNull(PrivateNetwork.read(answer(good, status = 201)))
        assertNull(PrivateNetwork.read(Reply.NoConnection("no signal")))
        assertNull(PrivateNetwork.read(Reply.Unsafe("certificate")))
    }

    @Test
    fun pn11TheOneTarget() = assertEquals("erp.example.com:443", PrivateNetwork.target("erp.example.com"))

    @Test
    fun pn12FixedWords() {
        for (line in listOf(
            PrivateNetwork.CONNECTING, PrivateNetwork.CONNECTED, PrivateNetwork.NOT_IN_BUILD_LINE, PrivateNetwork.FAILED, PrivateNetwork.NO_PINS_LINE,
            PrivateNetwork.OFF_LINE, PrivateNetwork.FALLBACK_LINE, PrivateNetwork.HELD_LINE, PrivateNetwork.REFUSED_OFF, PrivateNetwork.REFUSED_PHONE_ONLY,
            PrivateNetwork.REFUSED_KEY_SUSPENDED, PrivateNetwork.REFUSED_NOT_ALLOWED, PrivateNetwork.REFUSED_TOO_MANY, PrivateNetwork.REFUSED_CONTROL,
            PrivateNetwork.REFUSED_SEND_ONLY, PrivateNetwork.REFUSED_DISABLED, PrivateNetwork.REFUSED_SIGNED_OUT, PrivateNetwork.ASK_LINE,
            PrivateNetwork.REFUSED_SIGN_AGAIN, PrivateNetwork.REFUSED_SIGNATURE, PrivateNetwork.REFUSED_KEY_CHECK, PrivateNetwork.REFUSED_SIGN_IN_ENDING,
        )) {
            assertTrue(line, line.isNotBlank() && !line.contains("tailnet", ignoreCase = true) && !line.contains("node", ignoreCase = true))
        }
    }

    private fun sha(bytes: ByteArray) = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256").digest(bytes))
    private val leafKey = "made-up leaf public key".toByteArray()
    private val rootKey = "made-up root public key".toByteArray()
    private val nextKey = "made-up next public key".toByteArray()

    @Test
    fun pn13PinsFromTheCompanySystem() {
        val pins = listOf(sha(leafKey), sha(nextKey))
        assertEquals(pins, PrivateNetwork.pins(AppSettings.parse(mapOf("private_network_pins" to pins)).settings))
    }

    @Test
    fun pn14NoPinFromAnywhereElse() {
        assertEquals(emptyList<String>(), PrivateNetwork.pins(AppSettings.DEFAULTS))
        val changedHere = AppSettings.DEFAULTS.with(AppSettings.PRIVATE_NETWORK_PINS, listOf(sha(leafKey)))!!
        assertEquals("a test build's change on the phone is not a pin", emptyList<String>(), PrivateNetwork.pins(changedHere))
    }

    @Test
    fun pn15PinForm() {
        assertTrue(PrivateNetwork.pinOk(sha(leafKey)))
        for (bad in listOf("", sha(leafKey).dropLast(1), "A".repeat(44), "@".repeat(43) + "=", "AAAA" + "=".repeat(40))) assertFalse(bad, PrivateNetwork.pinOk(bad))
        assertEquals(emptyList<String>(), PrivateNetwork.pins(AppSettings.parse(mapOf("private_network_pins" to listOf(sha(leafKey), "x"))).settings))
    }

    @Test
    fun pn16NoPinsNoJoin() {
        assertEquals(Want.NO_PINS, PrivateNetwork.want(on = true, library = true, signedIn = true, unlocked = true, pinned = false))
        assertEquals("off stays off", Want.OFF, PrivateNetwork.want(on = false, library = true, signedIn = true, unlocked = true, pinned = false))
    }

    @Test
    fun pn17AnyKeyOfTheChainMatchingOnePinPasses() {
        assertTrue("the current one", PrivateNetwork.pinned(listOf(sha(leafKey), sha(nextKey)), listOf(leafKey, rootKey)))
        assertTrue("the next one, after the change", PrivateNetwork.pinned(listOf(sha(leafKey), sha(nextKey)), listOf(nextKey, rootKey)))
        assertTrue("a key further up the chain", PrivateNetwork.pinned(listOf(sha(rootKey)), listOf(leafKey, rootKey)))
    }

    @Test
    fun pn18NoMatchIsRefused() {
        assertFalse(PrivateNetwork.pinned(listOf(sha(nextKey)), listOf(leafKey, rootKey)))
        assertFalse("an empty chain", PrivateNetwork.pinned(listOf(sha(leafKey)), emptyList()))
        assertFalse("no pins", PrivateNetwork.pinned(emptyList(), listOf(leafKey)))
    }

    @Test
    fun pn19FallbackYesNothingHeld() {
        assertFalse(PrivateNetwork.held(on = true, fallback = true, signedIn = true, joined = false, method = "erpnext_drive_integrations.custom_hr.api.anything"))
        assertTrue("yes by default", AppSettings.DEFAULTS.privateNetworkFallback)
        assertTrue(PrivateNetwork.line(PrivateNetwork.Status.NOT_JOINED, PrivateNetwork.FAILED, fallback = true).endsWith(PrivateNetwork.FALLBACK_LINE))
    }

    @Test
    fun pn20FallbackNoHoldsTheServersCallsButSignInStartAndJoin() {
        val work = "erpnext_drive_integrations.custom_hr.api.anything"
        assertTrue(PrivateNetwork.held(on = true, fallback = false, signedIn = true, joined = false, method = work))
        assertFalse("joined: through the node", PrivateNetwork.held(on = true, fallback = false, signedIn = true, joined = true, method = work))
        for (m in listOf(SignIn.AUTHORISE, SignIn.TOKEN, SignIn.REVOKE, SignIn.BOOTSTRAP, PrivateNetwork.JOIN_CALL)) {
            assertFalse(m, PrivateNetwork.held(on = true, fallback = false, signedIn = true, joined = false, method = m))
        }
        assertTrue("a page or file outside /api/method/ (the sign-in's pages are exempt by their caller)", PrivateNetwork.held(on = true, fallback = false, signedIn = true, joined = false, method = null))
    }

    @Test
    fun pn21SignedOutOrOffNeverHeld() {
        val work = "erpnext_drive_integrations.custom_hr.api.anything"
        assertFalse(PrivateNetwork.held(on = true, fallback = false, signedIn = false, joined = false, method = work))
        assertFalse(PrivateNetwork.held(on = false, fallback = false, signedIn = true, joined = false, method = work))
    }

    @Test
    fun pn22TheRow() {
        assertEquals(listOf("Off", "Joining", "On", "Not joined"), PrivateNetwork.Status.entries.map { it.words })
        assertEquals(PrivateNetwork.OFF_LINE, PrivateNetwork.line(PrivateNetwork.Status.OFF, PrivateNetwork.FAILED, fallback = false))
        assertEquals(PrivateNetwork.CONNECTED, PrivateNetwork.line(PrivateNetwork.Status.ON, null, fallback = false))
        assertEquals(PrivateNetwork.CONNECTING, PrivateNetwork.line(PrivateNetwork.Status.JOINING, null, fallback = true))
        assertEquals("${PrivateNetwork.NO_PINS_LINE} ${PrivateNetwork.HELD_LINE}", PrivateNetwork.line(PrivateNetwork.Status.NOT_JOINED, PrivateNetwork.NO_PINS_LINE, fallback = false))
        assertTrue(PrivateNetwork.HELD_LINE.startsWith("No connection through the company network yet"))
    }

    @Test
    fun pn23EachRefusalInTheAppsOwnWords() {
        assertEquals("Your sign-in key is paused, so this phone cannot join the company network. HR will contact you.", PrivateNetwork.REFUSED_KEY_SUSPENDED)
        val codes = mapOf(
            ("private_network_off" to 417) to PrivateNetwork.REFUSED_OFF, ("phone_only" to 403) to PrivateNetwork.REFUSED_PHONE_ONLY,
            ("key_suspended" to 401) to PrivateNetwork.REFUSED_KEY_SUSPENDED, ("private_network_not_allowed" to 403) to PrivateNetwork.REFUSED_NOT_ALLOWED,
            ("too_many_joins" to 417) to PrivateNetwork.REFUSED_TOO_MANY, ("control_unavailable" to 417) to PrivateNetwork.REFUSED_CONTROL,
            ("send_only" to 403) to PrivateNetwork.REFUSED_SEND_ONLY, ("account_disabled" to 401) to PrivateNetwork.REFUSED_DISABLED,
            ("signature_needed" to 401) to PrivateNetwork.REFUSED_SIGN_AGAIN, ("signature_expired" to 401) to PrivateNetwork.REFUSED_SIGN_AGAIN,
            ("signature_used" to 401) to PrivateNetwork.REFUSED_SIGN_AGAIN, ("decision_too_old" to 417) to PrivateNetwork.REFUSED_SIGN_AGAIN,
            ("signature_invalid" to 401) to PrivateNetwork.REFUSED_SIGNATURE, ("signature_mismatch" to 401) to PrivateNetwork.REFUSED_SIGNATURE,
            (SignedDecision.NOT_SIGNED_CODE to 428) to PrivateNetwork.REFUSED_SIGNATURE, ("key_check_unavailable" to 417) to PrivateNetwork.REFUSED_KEY_CHECK,
            ("sign_in_ending" to 401) to PrivateNetwork.REFUSED_SIGN_IN_ENDING, (PrivateNetwork.ASK_CODE to 428) to PrivateNetwork.ASK_LINE,
        )
        for ((refusal, words) in codes) {
            val reply = Reply.Answer(refusal.second, "the server's own sentence", fields = mapOf("code" to refusal.first))
            assertNull(PrivateNetwork.read(reply))
            assertEquals(refusal.first, words, PrivateNetwork.refusal(reply))
        }
        val ahead = Reply.Answer(417, "The phone's clock is ahead.", mapOf("code" to SignedDecision.EXPIRED_CODE, "reason" to SignedDecision.CLOCK_AHEAD))
        assertEquals("P311: the one sentence of the server's own", "The phone's clock is ahead.", PrivateNetwork.refusal(ahead))
        assertEquals("another refusal beside that reason", PrivateNetwork.REFUSED_KEY_SUSPENDED, PrivateNetwork.refusal(ahead.copy(fields = ahead.fields + ("code" to "key_suspended"))))
        assertEquals("not signed in", PrivateNetwork.REFUSED_SIGNED_OUT, PrivateNetwork.refusal(Reply.Answer(401)))
        assertEquals("a code the app does not know", PrivateNetwork.FAILED, PrivateNetwork.refusal(Reply.Answer(417, fields = mapOf("code" to "newer_code"))))
        assertEquals(PrivateNetwork.FAILED, PrivateNetwork.refusal(Reply.NoConnection("no signal")))
        assertEquals("the server's join call", "erpnext_drive_integrations.custom_hr.api.pn_join", PrivateNetwork.JOIN_CALL)
        assertTrue("the switch as the server sends it", AppSettings.parse(mapOf("private_network" to "yes")).settings.privateNetwork)
    }

    @Test
    fun pn24TheJoinIsASignedDecisionNeverSentAgain() {
        assertTrue(SignedDecision.signs(PrivateNetwork.JOIN_CALL))
        assertFalse("a signature counts once: never resent", SignedDecision.resends(PrivateNetwork.JOIN_CALL))
        assertEquals(mapOf("request_id" to "id-1"), PrivateNetwork.joinArgs("id-1"))
        assertEquals("{\"request_id\":\"id-1\"}", SignedDecision.body(PrivateNetwork.joinArgs("id-1")))
        fun refused(code: String?, status: Int = 417) = Reply.Answer(status, fields = listOfNotNull(code?.let { "code" to it }).toMap())
        for (again in listOf(PrivateNetwork.ASK_CODE, "signature_needed", "signature_expired", "signature_used", "decision_too_old", "key_check_unavailable", "control_unavailable", "send_only", SignedDecision.NOT_SIGNED_CODE)) {
            assertTrue(again, PrivateNetwork.asks(refused(again)))
        }
        assertTrue("a lost answer: the signature may be used", PrivateNetwork.asks(Reply.NoConnection("no signal")))
        for (no in listOf("private_network_off", "phone_only", "key_suspended", "private_network_not_allowed", "account_disabled", "signature_invalid", "signature_mismatch", "sign_in_ending", "too_many_joins")) {
            assertFalse(no, PrivateNetwork.asks(refused(no)))
        }
        assertFalse("signed out", PrivateNetwork.asks(refused(null, 401)))
        // Only a line that may say "Tap Join below" is one whose refusal offers Join.
        for (line in listOf(PrivateNetwork.REFUSED_TOO_MANY, PrivateNetwork.FAILED, PrivateNetwork.REFUSED_SIGNATURE, PrivateNetwork.REFUSED_SIGN_IN_ENDING)) assertFalse(line, "Join" in line)
    }

    @Test
    fun pn24TheJoinGoesOnlyRightAfterItsOwnFingerprint() {
        var sent = 0
        val call = { sent++; Reply.Answer(200) }
        for (armed in listOf(null, "Approve this leave request")) {
            val reply = PrivateNetwork.joinOrAsk(armed, call) as Reply.Answer
            assertEquals(armed, PrivateNetwork.ASK_CODE, reply.fields["code"])
            assertTrue(PrivateNetwork.asks(reply))
        }
        assertEquals("nothing sent without the join's own fingerprint", 0, sent)
        assertEquals(200, (PrivateNetwork.joinOrAsk(PrivateNetwork.JOIN_WHAT, call) as Reply.Answer).status)
        assertEquals(1, sent)
    }

    /** PN25: exactly GET, exactly that address, as it is sent; what only looks like it is not the public file. */
    @Test
    fun pn25OnlyGetOfExactlyTheUpdateFileIsPublic() {
        val server = "https" + "://erp.example.com"
        val file = "/app-download/app.apk"
        fun open(verb: String?, address: String) = PrivateNetwork.publicFile(verb, java.net.URI(address))
        assertTrue(open("GET", server + file))
        for (verb in listOf(null, "", "get", "GET ", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")) assertFalse("$verb", open(verb, server + file))
        for (near in listOf(
            "", "/", "/app-download", "/app-download/", "$file/", "$file/x", "$file/../../api/resource/Task", "/app-download/./app.apk", "/app-download//app.apk",
            "//app-download/app.apk", "/x$file", "/app-download/other.apk", "/app-download/app.apk.sig", "/app-download/app.ap", "/APP-DOWNLOAD/APP.APK",
            "/app-download/App.apk", "/app-download%2Fapp.apk", "/app-download/app%2Eapk", "$file%00", "$file%20", "$file;x=1", "$file?", "$file?x=1", "$file?cmd=frappe.ping", "$file#x",
        )) assertFalse(near, open("GET", server + near))
        assertFalse("a name in the address", open("GET", "https" + "://someone@erp.example.com" + file))
        // The rule of the calls is as before: a page or a file is held; only the caller of this one file asks [publicFile].
        assertTrue(PrivateNetwork.held(on = true, fallback = false, signedIn = true, joined = false, method = null))
    }
}
