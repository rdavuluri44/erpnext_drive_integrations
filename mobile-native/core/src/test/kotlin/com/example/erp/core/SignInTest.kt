package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The sign-in rules, one test per row of the path table in SignIn.kt (named by the row's number). */
class SignInTest {
    private fun address(scheme: String, rest: String) = "$scheme://$rest"
    private val config = SignInConfig(address("https", "erp.example.com"), "client-1", "erp.example.com", "/app/signed-in")
    private val verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    private val state = SignIn.secret(ByteArray(32) { 5 })
    private fun link(query: String, base: String = config.returnAddress) = "$base?$query"
    private fun check(link: String, expected: String? = state, startedAt: Long = 1_000, now: Long = 2_000) = SignIn.checkReturn(config, expected, startedAt, now, link)
    private val wrong = Returned.Refused(SignInFailure.WRONG_LINK)
    private fun tokenReply(status: Int = 200, vararg fields: Pair<String, String?>) = Reply.Answer(status, fields = mapOf(*fields))
    private val good = tokenReply(200, "access_token" to "access-1", "refresh_token" to "refresh-1", "token_type" to "Bearer", "expires_in" to "3600")
    private val answer = mapOf<String, Any?>(
        "user" to "a@example.com", "full_name" to "Person A", "manager" to false, "contract" to SignIn.KNOWN_CONTRACTS.first(),
        "minimum_app_version" to "0.0.0", "sites" to listOf(mapOf("name" to "SITE-1", "label" to "Site A")),
    )

    @Test
    fun s1TheAddressNamesClientChallengeStateScopesAndReturnAndNeverASecret() {
        // The published example of the standard (RFC 7636, appendix B).
        assertEquals("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", SignIn.challenge(verifier))
        assertEquals(43, state.length)
        assertTrue(state.all { it.isLetterOrDigit() || it == '-' || it == '_' })
        val address = SignIn.authorise(config, state, verifier)!!
        assertTrue(address, address.startsWith(config.server + "/api/method/frappe.integrations.oauth2.authorize?client_id=client-1&"))
        for (part in listOf(
            "redirect_uri=https%3A%2F%2Ferp.example.com%2Fapp%2Fsigned-in", "response_type=code", "scope=all+openid", "state=$state",
            "code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "code_challenge_method=S256",
        )) assertTrue(part, "&$part" in address)
        assertFalse("the verifier never leaves in an address", verifier in address)
        // The good return, and what is then sent for the tokens: the verifier, the same return address, no secret.
        assertEquals(Returned.Code("code-1"), check(link("code=code-1&state=$state")))
        assertEquals(
            mapOf("grant_type" to "authorization_code", "code" to "code-1", "redirect_uri" to config.returnAddress, "client_id" to "client-1", "code_verifier" to verifier),
            SignIn.exchangeForm(config, "code-1", verifier),
        )
        assertEquals("a=b+c&d=%26%3D", SignIn.form(linkedMapOf("a" to "b c", "d" to "&=")))
        assertEquals(TokenAnswer.Got(Tokens("access-1", "refresh-1", 5_000 + 3_600_000)), SignIn.tokens(good, now = 5_000))
    }

    @Test
    fun s3AWrongStateIsRefused() {
        assertEquals(wrong, check(link("code=code-1&state=" + SignIn.secret(ByteArray(32) { 6 }))))
        assertEquals(wrong, check(link("code=code-1&state=${state.dropLast(1)}")))
        assertEquals(wrong, check(link("code=code-1&state=${state}x")))
        assertEquals(wrong, check(link("code=code-1&state=")))
        assertEquals(wrong, check(link("code=code-1")))
        // Not even the link's own "error" is believed before the state is this phone's.
        assertEquals(wrong, check(link("error=access_denied&state=other")))
    }

    @Test
    fun s4AndS8AReturnWithNothingInProgressIsRefused() {
        // The state was used once and is gone (replay), or the app was killed while in the browser.
        assertEquals(Returned.Refused(SignInFailure.NOT_EXPECTED), check(link("code=code-1&state=$state"), expected = null))
    }

    @Test
    fun s5OnlyTheOneReturnAddressIsBelieved() {
        val query = "code=code-1&state=$state"
        assertEquals(Returned.Code("code-1"), check(link(query)))
        for (base in listOf(
            address("http", "erp.example.com/app/signed-in"), // not encrypted
            address("app", "erp.example.com/app/signed-in"), // a private scheme
            address("https", "other.example.com/app/signed-in"),
            address("https", "erp.example.com.other.example/app/signed-in"),
            address("https", "ERP.example.com/app/signed-in"),
            address("https", "erp.example.com:8443/app/signed-in"),
            address("https", "erp.example.com@other.example/app/signed-in"),
            address("https", "other.example@erp.example.com/app/signed-in"),
            address("https", "erp.example.com/app/signed-in/"),
            address("https", "erp.example.com/app/other"),
            address("https", "erp.example.com/app/%73igned-in"),
            address("https", "erp.example.com"),
        )) assertEquals(base, wrong, check(link(query, base)))
        assertEquals(wrong, check(link("$query#code=other")))
        assertEquals("two codes", wrong, check(link("code=code-1&code=code-2&state=$state")))
        assertEquals("two states", wrong, check(link("code=code-1&state=$state&state=$state")))
        assertEquals("no code", wrong, check(link("state=$state")))
        assertEquals("an empty code", wrong, check(link("code=&state=$state")))
        assertEquals("a code longer than any real one", wrong, check(link("code=${"c".repeat(513)}&state=$state")))
        assertEquals("not an address", wrong, check("not a link at all"))
        assertEquals("a broken escape", wrong, check(link("code=%zz&state=$state")))
        // Other fields the server adds are ignored, and an escaped value is read.
        assertEquals(Returned.Code("a/b"), check(link("iss=x&code=a%2Fb&state=$state")))
    }

    @Test
    fun s6ACodeTheServerRefusesGivesNothing() {
        // A code for another client, a used one, an old one: the server says no, whatever it adds.
        for (status in listOf(400, 401, 403, 417)) {
            assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(status, "error" to "invalid_grant", "access_token" to "never-used"), 0))
        }
        assertEquals(SignInFailure.REFUSED, SignIn.failure(TokenAnswer.Refused))
    }

    @Test
    fun s9AReturnAfterTenMinutesIsRefused() {
        val query = link("code=code-1&state=$state")
        assertEquals(Returned.Code("code-1"), check(query, startedAt = 0, now = SignIn.RETURN_WITHIN_MS))
        assertEquals(Returned.Refused(SignInFailure.TOO_LATE), check(query, startedAt = 0, now = SignIn.RETURN_WITHIN_MS + 1))
        // A clock that went backwards (the phone restarted): not believed either.
        assertEquals(Returned.Refused(SignInFailure.TOO_LATE), check(query, startedAt = 5_000, now = 1_000))
    }

    @Test
    fun s10TheSignInPagesOwnProblemIsTold() {
        assertEquals(Returned.Refused(SignInFailure.NOT_FINISHED), check(link("error=access_denied&state=$state")))
        assertEquals(Returned.Refused(SignInFailure.PAGE_PROBLEM), check(link("error=server_error&state=$state")))
        // An error wins over a code in the same link.
        assertEquals(Returned.Refused(SignInFailure.PAGE_PROBLEM), check(link("error=x&code=code-1&state=$state")))
    }

    @Test
    fun s11ATokenIsRenewedAMinuteBeforeItRunsOut() {
        val tokens = Tokens("access-1", "refresh-1", expiresAt = 1_000_000)
        assertFalse(SignIn.renewDue(tokens, 1_000_000 - SignIn.RENEW_BEFORE_MS - 1))
        assertTrue(SignIn.renewDue(tokens, 1_000_000 - SignIn.RENEW_BEFORE_MS))
        assertTrue(SignIn.renewDue(tokens, 2_000_000))
        assertFalse("nothing to renew with", SignIn.renewDue(tokens.copy(refresh = null), 2_000_000))
        assertFalse("the server did not say when: only its refusal tells", SignIn.renewDue(tokens.copy(expiresAt = 0), 2_000_000))
        assertEquals(mapOf("grant_type" to "refresh_token", "refresh_token" to "refresh-1", "client_id" to "client-1"), SignIn.renewForm(config, "refresh-1"))
        // The renewed pair replaces the old one; a server that sends no new renewal token means the old one stays.
        val renewed = tokenReply(200, "access_token" to "access-2", "token_type" to "bearer", "expires_in" to "3600.0")
        assertEquals(TokenAnswer.Got(Tokens("access-2", "refresh-1", 3_600_000)), SignIn.tokens(renewed, 0, before = tokens))
        // One text for one write, read back exactly; anything else is nothing.
        assertEquals(tokens, Tokens.parse(tokens.sealed()))
        assertEquals(tokens.copy(refresh = null), Tokens.parse(tokens.copy(refresh = null).sealed()))
        for (bad in listOf(null, "", "access-1", "access-1\nrefresh-1", "\nrefresh-1\n5", "access-1\nrefresh-1\nsoon", "a\nb\n5\nd")) assertNull(bad, Tokens.parse(bad))
    }

    @Test
    fun s13OnlyAClearNoFromTheServerEndsASignIn() {
        for (status in listOf(400, 401, 403)) assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(status), 0, before = Tokens("a", "r", 1)))
    }

    @Test
    fun s14NoAnswerKeepsWhatThePhoneHas() {
        assertEquals(TokenAnswer.NoAnswer(failed = false), SignIn.tokens(Reply.NoConnection("timeout"), 0))
        // A server failure, the page of a hotspot (read as 502 by the connection), a redirect.
        for (status in listOf(500, 502, 503, 302, 307)) assertEquals("$status", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(status), 0))
        assertEquals(SignInFailure.NO_CONNECTION, SignIn.failure(TokenAnswer.NoAnswer(false)))
        assertEquals(SignInFailure.SERVER_FAILED, SignIn.failure(TokenAnswer.NoAnswer(true)))
    }

    @Test
    fun s20AnAppOlderThanTheServerAcceptsMustUpdate() {
        assertTrue(SignIn.mustUpdate("0.1.0", "0.2.0"))
        assertTrue(SignIn.mustUpdate("0.9.9", "1.0.0"))
        assertTrue(SignIn.mustUpdate("1.2.3", "1.2.4"))
        assertTrue("numbers, not letters: 0.9.0 is older than 0.10.0", SignIn.mustUpdate("0.9.0", "0.10.0"))
        for (minimum in listOf("0.1.0", "0.0.9", "0.0.0", " 0.1.0 ")) assertFalse(minimum, SignIn.mustUpdate("0.1.0", minimum))
        assertFalse(SignIn.mustUpdate("0.1.0-test", "0.1.0"))
        // Not a version: no minimum, as on the server, so a mistyped setting locks nobody out.
        for (minimum in listOf(null, "", "1", "1.0", "1.0.0.0", "v1.0.0", "1.0.x", "99999.0.0", "-1.0.0")) assertFalse("$minimum", SignIn.mustUpdate("0.1.0", minimum))
        assertTrue("an app version that cannot be read is older than any minimum", SignIn.mustUpdate("test", "0.0.1"))
        assertEquals(Start.Update("0.1.0", "0.2.0"), SignIn.start(answer + ("minimum_app_version" to "0.2.0"), "0.1.0", null))
        assertTrue(SignIn.start(answer + ("minimum_app_version" to "0.1.0"), "0.1.0", null) is Start.Go)
        // The update screen comes before everything, locked or open, with or without a key.
        val update = Door.Update("0.1.0", "0.2.0")
        for (key in KeyState.entries) for (open in listOf(true, false)) for (standIn in listOf(true, false)) {
            assertEquals(Welcome.UpdateApp("0.1.0", "0.2.0"), SignIn.screen(key, null, open, update, waiting = true, standIn = standIn))
        }
    }

    @Test
    fun s21AnUnknownContractLetsThePersonInAndSaysTheServerIsNewer() {
        assertFalse((SignIn.start(answer, "0.1.0", null) as Start.Go).newerServer)
        assertTrue((SignIn.start(answer + ("contract" to "000000000000"), "0.1.0", null) as Start.Go).newerServer)
        assertTrue((SignIn.start(answer - "contract", "0.1.0", null) as Start.Go).newerServer)
        assertTrue((SignIn.start(answer + ("contract" to 7), "0.1.0", null) as Start.Go).newerServer)
    }

    @Test
    fun s22ABootstrapWithoutSettingsIsTheDefaultsAndTheKeptLockNumbersStillHold() {
        val go = SignIn.start(answer, "0.1.0", null) as Start.Go
        assertEquals(emptyList<String>(), go.settings.problems)
        assertEquals(LockNumbers.of(AppSettings.DEFAULTS), go.lock)
        assertEquals(AppSettings.DEFAULTS.modules, go.settings.settings.modules)
        assertEquals(SignedIn("a@example.com", "Person A", false, emptyList(), listOf("Site A")), go.person)
        val kept = SignIn.start(answer + ("settings" to null), "0.1.0", LockNumbers(2, 3, 4)) as Start.Go
        assertEquals(LockNumbers(2, 3, 4), kept.lock)
        assertEquals(2, kept.settings.settings.lockAwayMinutes)
        assertEquals(3, kept.settings.settings.lockMisses)
        assertEquals(4, kept.settings.settings.offlineLockHours)
        // Settings that are not an object: the defaults, and it is said.
        val odd = SignIn.start(answer + ("settings" to "[1, 2]"), "0.1.0", null) as Start.Go
        assertEquals(listOf("settings: not an object; the defaults are used."), odd.settings.problems)
        assertEquals(LockNumbers.of(AppSettings.DEFAULTS), odd.lock)
    }

    @Test
    fun s23EachLockNumberIsTheStricterOfTheKeptAndTheSentOne() {
        assertEquals(LockNumbers(2, 3, 4), LockNumbers(2, 5, 4).stricter(LockNumbers(5, 3, 8)))
        assertEquals(LockNumbers(2, 5, 4), LockNumbers(2, 5, 4).stricter(null))
        val sent = mapOf("lock_away_minutes" to 10, "lock_misses" to 4, "offline_lock_hours" to 2, "remind_hours" to 4, "chat_keep_days" to 99)
        // Nothing kept: the server's numbers.
        val first = SignIn.start(answer + ("settings" to sent), "0.1.0", null) as Start.Go
        assertEquals(LockNumbers(10, 4, 2), first.lock)
        assertEquals(4, first.settings.settings.remindHours)
        assertEquals("the wrong value is still reported", 1, first.settings.problems.size)
        // Kept numbers: the server may tighten each one, never loosen it.
        val second = SignIn.start(answer + ("settings" to sent), "0.1.0", LockNumbers(5, 3, 8)) as Start.Go
        assertEquals(LockNumbers(5, 3, 2), second.lock)
        assertEquals(LockNumbers(5, 3, 2), LockNumbers.of(second.settings.settings))
        // A lock number past the hard limits is the nearest limit before it is compared, and a wrong type the default.
        val wild = SignIn.start(answer + ("settings" to mapOf("lock_away_minutes" to 600, "lock_misses" to "many", "offline_lock_hours" to 0)), "0.1.0", null) as Start.Go
        assertEquals(LockNumbers(LockRules.MOST_AWAY_MINUTES, 5, LockRules.FEWEST_OFFLINE_HOURS), wild.lock)
        assertEquals(3, wild.settings.problems.size)
    }

    @Test
    fun s24AndS25WhoseDataThePhoneHolds() {
        assertEquals(Earlier.NOBODY, SignIn.earlier(null, "a@example.com"))
        assertEquals(Earlier.NOBODY, SignIn.earlier("", "a@example.com"))
        assertEquals(Earlier.SAME_PERSON, SignIn.earlier("a@example.com", "a@example.com"))
        assertEquals(Earlier.DIFFERENT_PERSON, SignIn.earlier("a@example.com", "b@example.com"))
        // An ID is compared exactly: a look-alike is a different person.
        assertEquals(Earlier.DIFFERENT_PERSON, SignIn.earlier("a@example.com", "A@example.com"))
        assertEquals(Earlier.DIFFERENT_PERSON, SignIn.earlier("a@example.com", "a@example.com "))
    }

    @Test
    fun s28ATokenAnswerThatIsNotOneGivesNothing() {
        assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(200), 0))
        assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(200, "access_token" to "", "token_type" to "Bearer"), 0))
        assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(200, "access_token" to "a"), 0))
        assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(200, "access_token" to "a", "token_type" to "mac"), 0))
        // No time, or a senseless one: the token is used until the server refuses it.
        for (time in listOf(null, "soon", "-5", "0", "1e12")) {
            assertEquals("$time", TokenAnswer.Got(Tokens("a", null, 0)), SignIn.tokens(tokenReply(200, "access_token" to "a", "token_type" to "Bearer", "expires_in" to time), 9))
        }
    }

    @Test
    fun s29ABuildWithoutAServerOrAClientSignsInNowhere() {
        for (bad in listOf(config.copy(server = ""), config.copy(clientId = ""), config.copy(linkHost = ""), config.copy(linkPath = "signed-in"))) {
            assertFalse(bad.ready)
            assertNull(SignIn.authorise(bad, state, verifier))
        }
        assertEquals("erp.example.com", config.host)
        // A real build then says that it cannot sign in; only a test build's stand-in goes on to "Make your key".
        assertEquals(Welcome.NeedsSignIn(SignInFailure.NOT_SET_UP.sentence), SignIn.screen(KeyState.NONE, null, false, Door.Out(SignInFailure.NOT_SET_UP.sentence), waiting = false, standIn = false))
        assertEquals(Welcome.MakeKey, SignIn.screen(KeyState.NONE, null, false, Door.Out(), waiting = false, standIn = true))
        assertNull(SignIn.screen(KeyState.PRESENT, null, true, Door.Out(), waiting = false, standIn = true))
    }

    @Test
    fun s30ABootstrapThatNamesNobodyIsUnreadable() {
        for (user in listOf(null, "", "  ", "Guest", "guest", 7)) assertEquals("$user", Start.Unreadable, SignIn.start(answer + ("user" to user), "0.1.0", null))
        assertEquals(Start.Unreadable, SignIn.start(emptyMap(), "0.1.0", null))
        // Unreadable before "update": an answer that names nobody is not believed about versions either.
        assertEquals(Start.Unreadable, SignIn.start(mapOf("minimum_app_version" to "9.0.0"), "0.1.0", null))
        assertEquals(SignInFailure.WHO_UNKNOWN, SignIn.startTrouble(Outcome.SERVER_FAILED))
        assertEquals(SignInFailure.WHO_UNKNOWN, SignIn.startTrouble(Outcome.NOT_SIGNED_IN))
        assertEquals(SignInFailure.NO_CONNECTION, SignIn.startTrouble(Outcome.NO_CONNECTION))
        assertEquals(SignInFailure.NOT_ALLOWED, SignIn.startTrouble(Outcome.NOT_ALLOWED))
    }

    @Test
    fun whatTheServerSaysAboutThePersonIsReadAndNothingIsGuessed() {
        val full = answer + mapOf("manager" to true, "roles" to listOf("Field Supervisor", 7, "HR User"), "sites" to listOf(mapOf("label" to "Site A"), mapOf("name" to "no label"), "odd"), "full_name" to " ")
        assertEquals(SignedIn("a@example.com", "a@example.com", true, listOf("Field Supervisor", "HR User"), listOf("Site A")), (SignIn.start(full, "0.1.0", null) as Start.Go).person)
        // "manager" only when the server says exactly yes.
        assertFalse((SignIn.start(answer + ("manager" to "true"), "0.1.0", null) as Start.Go).person.manager)
    }

    /** The one rule for what is in front of the app: every combination that matters. */
    @Test
    fun theScreenInFrontOfTheAppIsDecidedByOneRule() {
        val person = SignedIn("a@example.com", "Person A", false, emptyList(), emptyList())
        val signedIn = Door.In(person)
        fun screen(key: KeyState, open: Boolean, door: Door, waiting: Boolean = false, standIn: Boolean = false) = SignIn.screen(key, KeyLoss.MISSES, open, door, waiting, standIn)
        // At the door a key always wins, whatever the sign-in says.
        for (door in listOf(Door.Out(), Door.Out("why"), Door.Busy, signedIn, Door.Stuck("s", true))) assertEquals("$door", Welcome.Unlock, screen(KeyState.PRESENT, false, door))
        for (door in listOf(Door.Out(), Door.Busy, signedIn)) assertEquals(Welcome.KeyGone(KeyLoss.MISSES), screen(KeyState.LOST, false, door))
        // No key: sign in first; the key is made only once the server said who it is.
        assertEquals(Welcome.NeedsSignIn(), screen(KeyState.NONE, false, Door.Out()))
        assertEquals(Welcome.NeedsSignIn(started = true), screen(KeyState.NONE, false, Door.Out(started = true)))
        assertEquals(Welcome.NeedsSignIn("why"), screen(KeyState.NONE, false, Door.Out("why")))
        assertEquals(Welcome.Working, screen(KeyState.NONE, false, Door.Busy, waiting = true))
        assertEquals(Welcome.Stuck("s", true), screen(KeyState.NONE, false, Door.Stuck("s", true), waiting = true))
        assertEquals(Welcome.MakeKey, screen(KeyState.NONE, false, signedIn, waiting = true))
        assertEquals("tokens in memory are not a person: no key before the server said who", Welcome.NeedsSignIn(), screen(KeyState.NONE, false, Door.Out(), waiting = true))
        assertEquals("the key went while the app was open: sign in again", Welcome.NeedsSignIn(), screen(KeyState.NONE, false, signedIn))
        // Behind the fingerprint: only a signed-in person sees the app.
        assertNull(screen(KeyState.PRESENT, true, signedIn))
        assertEquals(Welcome.NeedsSignIn("ended"), screen(KeyState.PRESENT, true, Door.Out("ended")))
        assertEquals(Welcome.Working, screen(KeyState.PRESENT, true, Door.Busy))
        assertEquals(Welcome.Stuck("s", false), screen(KeyState.PRESENT, true, Door.Stuck("s", false)))
        // The stand-in (a test build without a server) is the only way past without a sign-in.
        assertNull(screen(KeyState.PRESENT, true, Door.Out(), standIn = true))
        assertEquals(Welcome.MakeKey, screen(KeyState.NONE, false, Door.Out(), standIn = true))
    }

    @Test
    fun everyFailureHasASentenceForThePersonAndNoCode() {
        for (failure in SignInFailure.entries) {
            assertTrue(failure.name, failure.sentence.length in 20..260 && failure.sentence.endsWith("."))
            assertFalse(failure.name, Regex("\\d{3}|state|token|OAuth|PKCE", RegexOption.IGNORE_CASE).containsMatchIn(failure.sentence))
        }
    }
}
