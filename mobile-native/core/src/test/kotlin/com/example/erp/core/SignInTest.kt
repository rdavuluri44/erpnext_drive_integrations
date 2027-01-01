package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The sign-in rules, one test per row of the path table in SignIn.kt (named by the row's number). */
class SignInTest {
    private fun address(scheme: String, rest: String) = "$scheme://$rest"
    private val config = SignInConfig(address("https", "erp.example.com"), "client-1", "erp.example.com", "/signed-in")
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
            "redirect_uri=https%3A%2F%2Ferp.example.com%2Fsigned-in", "response_type=code", "scope=all+openid", "state=$state",
            "code_challenge=E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "code_challenge_method=S256",
        )) assertTrue(part, "&$part" in address)
        assertFalse("the verifier never leaves in an address", verifier in address)
        // The good return, and what is then sent for the tokens: the verifier, the same return address, no secret.
        assertEquals(Returned.Code("code-1"), check(link("code=code-1&state=$state")))
        assertEquals("P392: never the code in a log", "Code(…)", check(link("code=code-1&state=$state")).toString())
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
            address("http", "erp.example.com/signed-in"), // not encrypted
            address("app", "erp.example.com/signed-in"), // a private scheme
            address("https", "other.example.com/signed-in"),
            address("https", "erp.example.com.other.example/signed-in"),
            address("https", "ERP.example.com/signed-in"),
            address("https", "erp.example.com:8443/signed-in"),
            address("https", "erp.example.com@other.example/signed-in"),
            address("https", "other.example@erp.example.com/signed-in"),
            address("https", "erp.example.com/signed-in/"),
            address("https", "erp.example.com/app/signed-in"), // the old return path, refused since 1dd261c8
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
        for (status in listOf(400, 401)) {
            assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(status, "error" to "invalid_grant", "access_token" to "never-used"), 0))
        }
        // b59, Opus S1: only 400 and 401 carry OAuth's clear no; another status is the server failing (nothing is kept either way).
        for (status in listOf(403, 417)) {
            assertEquals(TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(status, "error" to "invalid_grant", "access_token" to "never-used"), 0))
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
        for (status in listOf(400, 401)) for (error in listOf("invalid_grant", "invalid_client"))
            assertEquals("$status $error", TokenAnswer.Refused, SignIn.tokens(tokenReply(status, "error" to error), 0, before = Tokens("a", "r", 1)))
    }

    /** b59, Opus S1: a rate limit, a codeless refusal or another OAuth error is no clear "no": the sign-in stays. */
    @Test
    fun s14ARateLimitOrARefusalWithoutAClearNoKeepsTheSignIn() {
        val before = Tokens("a", "r", 1)
        for (reply in listOf(tokenReply(429), tokenReply(429, "error" to "invalid_grant"), tokenReply(400), tokenReply(401), tokenReply(403, "error" to "invalid_grant"),
            tokenReply(400, "error" to "invalid_request"), tokenReply(400, "error" to "temporarily_unavailable"), tokenReply(404)))
            assertEquals("$reply", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(reply, 0, before = before))
    }

    @Test
    fun s35UnauthorizedClientEndsTheSignInOnlyWithTheAdminsSwitch() {
        for (status in listOf(400, 401)) {
            val reply = tokenReply(status, "error" to "unauthorized_client")
            assertEquals("$status off (the default): kept, as no answer", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(reply, 0, before = Tokens("a", "r", 1)))
            assertEquals("$status on: signed out", TokenAnswer.Refused, SignIn.tokens(reply, 0, before = Tokens("a", "r", 1), unauthorizedClientEnds = true))
        }
        // The switch changes nothing else: another error is decided as before (S13, S14), a 403 with this word is no
        // clear "no" either way, and a codeless or another refusal stays no answer with the switch on.
        assertEquals(TokenAnswer.Refused, SignIn.tokens(tokenReply(400, "error" to "invalid_grant"), 0))
        for (on in listOf(false, true)) {
            assertEquals("403, switch $on", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(403, "error" to "unauthorized_client"), 0, unauthorizedClientEnds = on))
        }
        assertEquals(TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(400), 0, unauthorizedClientEnds = true))
        assertEquals(TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(400, "error" to "invalid_request"), 0, unauthorizedClientEnds = true))
        assertEquals(TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(503, "error" to "unauthorized_client"), 0, unauthorizedClientEnds = true))
        assertFalse(AppSettings.DEFAULTS.signoutOnUnauthorizedClient)
    }

    /** P216 (S9): the server's renewal codes on a 401 (`portal/mobile.py` `guard_refresh`, `token_created`). */
    @Test
    fun p216RenewalCodes() {
        val before = Tokens("a", "r", 1)
        // Ended on the server: signed out, each with its own plain sentence.
        assertEquals(TokenAnswer.Ended(SignInFailure.REUSED), SignIn.tokens(tokenReply(401, "code" to "refresh_reused"), 0, before = before))
        assertEquals(TokenAnswer.Ended(SignInFailure.ENDED), SignIn.tokens(tokenReply(401, "code" to "sign_in_ended"), 0, before = before))
        assertEquals(TokenAnswer.Ended(SignInFailure.TOO_OLD), SignIn.tokens(tokenReply(401, "code" to "sign_in_expired"), 0, before = before))
        assertEquals(SignInFailure.REUSED, SignIn.failure(TokenAnswer.Ended(SignInFailure.REUSED)))
        assertEquals("For safety, this sign-in on the phone has ended. Sign in again.", SignInFailure.REUSED.sentence)
        assertEquals(SignInFailure.REUSED, SignIn.endedBy("refresh_reused"))
        assertEquals(SignInFailure.ENDED, SignIn.endedBy(null))
        // Another renewal won: never a sign-out; the stored pair is read again.
        assertEquals(TokenAnswer.NoAnswer(failed = true, raced = true), SignIn.tokens(tokenReply(401, "code" to "refresh_raced"), 0, before = before))
        // A setting left out on the server: nothing was ended, kept and tried again later, with its own sentence.
        assertEquals(TokenAnswer.NoAnswer(failed = true, paused = true), SignIn.tokens(tokenReply(401, "code" to "client_revoked"), 0, before = before))
        // The codes count only on a 401, and a 500 is always "try again later".
        for (status in listOf(500, 502, 503)) assertEquals("$status", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(status, "code" to "refresh_reused"), 0, before = before))
    }

    @Test
    fun s14NoAnswerKeepsWhatThePhoneHas() {
        assertEquals(TokenAnswer.NoAnswer(failed = false), SignIn.tokens(Reply.NoConnection("timeout"), 0))
        // A server failure, the page of a hotspot (read as 502 by the connection), a redirect.
        for (status in listOf(500, 502, 503, 302, 307)) assertEquals("$status", TokenAnswer.NoAnswer(failed = true), SignIn.tokens(tokenReply(status), 0))
        assertEquals(SignInFailure.NO_CONNECTION, SignIn.failure(TokenAnswer.NoAnswer(false)))
        assertEquals(SignInFailure.SERVER_FAILED, SignIn.failure(TokenAnswer.NoAnswer(true)))
        // Refused as not safe: the sign-in is kept (no clear "no"), and the person never reads "no connection".
        val unsafe = SignIn.tokens(Reply.Unsafe("SSLHandshakeException"), 0)
        assertEquals(TokenAnswer.NoAnswer(failed = false, unsafe = Reply.Unsafe("SSLHandshakeException")), unsafe)
        assertEquals(SignInFailure.UNSAFE, SignIn.failure(unsafe))
        assertEquals(UNSAFE, SignInFailure.UNSAFE.sentence)
        assertEquals(SignInFailure.CLOCK_WRONG, SignIn.failure(SignIn.tokens(Reply.Unsafe("x", clock = true), 0)))
        assertEquals(CLOCK_WRONG, SignInFailure.CLOCK_WRONG.sentence)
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
        // b111: P238 (approval_document, approval_amend; with seq and zones) is known, so no "newer server" line.
        assertFalse((SignIn.start(answer + ("contract" to "b584ec7f6d4e"), "0.1.0", null) as Start.Go).newerServer)
        // #218 c27242c1 (no face switch, G1, G4, Q5), 1 Dec 2026.
        assertFalse((SignIn.start(answer + ("contract" to "296332beea50"), "0.1.0", null) as Start.Go).newerServer)
        // P159 (#218 39177a27): the owner's contract with teams by department and no manual face removal.
        assertFalse((SignIn.start(answer + ("contract" to "f146733e58b8"), "0.1.0", null) as Start.Go).newerServer)
        assertFalse((SignIn.start(answer + ("contract" to "a6edef44805b"), "0.1.0", null) as Start.Go).newerServer)
        // #218 1dd261c8 (P141-P143, P150, P157, the return path `/signed-in`), 1 Dec 2026.
        assertFalse((SignIn.start(answer + ("contract" to "64089e43b406"), "0.1.0", null) as Start.Go).newerServer)
        // cf8dc20 and ead47fb (the test site since 2 Dec 2026: Poor GPS sites, `captured_by_name`, HR once in `waiting`).
        // 3da0443 (S1-S6) and test/p82-signup (the P82 sign-up, and the joined test build the test site runs).
        for (known in listOf("812c91d84a95", "301c914b7eed", "3a83b2c49787", "27366772fbf6", "3fd8eddd9530", "4fc7b8f3ddfa", "92d4d1534890", "5ce39daadfb9", "defb6bc1b5de")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // Launch rounds 2, 3 to 6, and 8 (test/launch-round-8, the test site from 6 Dec 2026).
        for (known in listOf("62148e689e35", "f35a04c22c24", "9dcad2aef121", "cc5065183fe5")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // The owner's main before our server PRs, and with S3 (10 Dec 2026).
        for (known in listOf("4aec240c266b", "58bea1355f79")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // Our server PRs S4 alone, and S4 with S5 (10 Dec 2026).
        for (known in listOf("af4dd9747dd0", "3b1c4c8c58ca")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // S6 alone, S7 alone, S6 as PR #318, and S1 to S5 with S7 merged (10 Dec 2026, b85).
        for (known in listOf("99c825c543ce", "5222f136c096", "b68ab49e6a51", "ca5cbfaaff58")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // b86 (11 Dec 2026): S8 alone (P215, zones per site).
        assertFalse((SignIn.start(answer + ("contract" to "dc161e3d7a9a"), "0.1.0", null) as Start.Go).newerServer)
        // b86 review (11 Dec 2026): S8 as PR #319 after a9b7a3ca.
        assertFalse((SignIn.start(answer + ("contract" to "5e492f859333"), "0.1.0", null) as Start.Go).newerServer)
        // b87 (11 Dec 2026): S9 (P216, the renewal grace and its codes).
        assertFalse((SignIn.start(answer + ("contract" to "d9d9d8da3701"), "0.1.0", null) as Start.Go).newerServer)
        // b96 (11 Dec 2026): S10 before and after the owner's main; the S4-S9 joins.
        for (known in listOf("af73aa097477", "08feda27490c", "1e27474ad5a5", "d0428a2c64e4", "669353f820fe", "ec963aa6c1ef", "2fcbbe845df8", "11477f79132f")) assertFalse(known, (SignIn.start(answer + ("contract" to known), "0.1.0", null) as Start.Go).newerServer)
        // b118 (14 Dec 2026): the owner's main after merging #364, #360 and #362 is known, not "newer".
        for (main in listOf("3d64c8d6d057", "29d3a1b6e527", "215c6c8cbc7d", "a3beb9083b9d")) assertFalse(main, (SignIn.start(answer + ("contract" to main), "0.1.0", null) as Start.Go).newerServer)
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

    /** S19b (DA-1): a refusal of the start without `no_access` is no account refusal: "try again later", in plain words. */
    @Test
    fun s19b_aRefusalWithoutNoAccessSaysTryLater() {
        assertEquals(SignInFailure.TRY_LATER, SignIn.startTrouble(Outcome.NOT_ALLOWED, refused = true))
        assertEquals("a 429 or another 4xx", SignInFailure.TRY_LATER, SignIn.startTrouble(Outcome.REFUSED))
        assertEquals("This did not work just now. Please try again later.", SignInFailure.TRY_LATER.sentence)
    }

    private val download = address("https", "erp.example.com/app-download")

    /** `bootstrap` at #218 1dd261c8 as the app keeps it: every field as text, lists as lists (Account.startMap). */
    private val p142 = answer + mapOf(
        "full_name" to "User A", "employee_name" to "Worker A", "role_word" to "Supervisor", "role_words" to listOf("Engineer", "Supervisor"),
        "roles" to listOf("Employee", "Field Supervisor"), "latest_app_version" to "0.2.0", "app_download_url" to download,
        "has_mailbox" to true, "mailboxes" to listOf("office@example.com", "site-a@example.com"), "office_mailbox" to "office@example.com",
        "settings_version" to "7", "contract" to "64089e43b406",
        "settings" to mapOf("leave_apply" to "no", "chat_one_to_one" to "yes", "remind_hours" to 4, "auto_check_out_hours" to 12, "trace_visible_to" to "admin"),
    )

    @Test
    fun s31TheStartAnswerOfP141ToP143AndM3IsReadAsTheServerSendsIt() {
        val go = SignIn.start(p142, "0.1.0", null) as Start.Go
        val person = go.person
        assertEquals("Worker A", person.employeeName)
        assertEquals("Supervisor", person.roleWord)
        assertEquals(listOf("Engineer", "Supervisor"), person.roleWords)
        assertEquals("the role line, never the user ID", "Worker A (Supervisor)", person.label)
        assertEquals("0.2.0", person.latestAppVersion)
        assertEquals(download, person.appDownloadUrl)
        assertEquals(listOf("office@example.com", "site-a@example.com"), person.mailboxes)
        assertEquals("office@example.com", person.officeMailbox)
        assertEquals(7, person.settingsVersion)
        assertEquals(7, (SignIn.start(p142 + ("settings_version" to 7), "0.1.0", null) as Start.Go).person.settingsVersion)
        assertFalse(go.newerServer)
        // Yes/no settings arrive as "yes" and "no"; the server's own keys the app does not read are no problem.
        assertFalse(go.settings.settings.leaveApply)
        assertTrue(go.settings.settings.chatOneToOne)
        assertEquals(4, go.settings.settings.remindHours)
        assertEquals(emptyList<String>(), go.settings.problems)
        // No word applies (role_word null, role_words empty): the name alone; no Employee record: the full name.
        val plain = (SignIn.start(p142 + mapOf("role_word" to null, "role_words" to emptyList<String>(), "employee_name" to null), "0.1.0", null) as Start.Go).person
        assertEquals("User A", plain.label)
        // The server's last fallback is the user ID: never on screen (second review of 04187cb).
        val bare = (SignIn.start(p142 + mapOf("employee_name" to null, "full_name" to null), "0.1.0", null) as Start.Go).person
        assertEquals("Signed in (Supervisor)", bare.label)
        assertEquals("Signed in", bare.copy(roleWord = null, employeeName = "a@example.com").label)
        // The account button's letters: a user ID such as "EMP-0042" with no name is no name (the person glyph, "Your account" alone).
        assertNull(bare.copy(user = "EMP-0042", employeeName = "EMP-0042").shownName)
        assertEquals("Worker A", bare.copy(employeeName = "Worker A").shownName)
        assertNull(plain.roleWord)
        // An older answer without these fields: the defaults, nothing guessed.
        val older = (SignIn.start(answer, "0.1.0", null) as Start.Go).person
        assertEquals("Person A", older.label)
        assertEquals(emptyList<String>(), older.mailboxes)
        assertNull(older.latestAppVersion)
        assertNull(older.settingsVersion)
        // P383: the sign-in name as the server tells it; not told yet, blank or an older server: none, never the user ID.
        fun nameIn(told: Map<String, Any?>) = (SignIn.start(p142 + told, "0.1.0", null) as Start.Go).person.signinUser
        assertEquals("user.a", nameIn(mapOf("signin_user" to "user.a")))
        for (told in listOf<Map<String, Any?>>(emptyMap(), mapOf("signin_user" to null), mapOf("signin_user" to " "))) assertNull(nameIn(told))
    }

    private val server = address("https", "erp.example.com")

    @Test
    fun s32ANewerReleaseIsOneLineWithTheAddressAsText() {
        val person = (SignIn.start(p142, "0.1.0", null) as Start.Go).person
        fun updateNotice(have: String, who: SignedIn) = SignIn.updateNotice(have, who, server)
        // Only the app's own server's address (second review of 04187cb), and a version of at most 40 characters.
        val ask = "A newer version of the app is ready (0.2.0). Ask your admin where to download it."
        assertEquals(ask, updateNotice("0.1.0", person.copy(appDownloadUrl = address("https", "other.example.com/app-download"))))
        assertEquals(ask, updateNotice("0.1.0", person.copy(appDownloadUrl = address("https", "erp.example.com.other.example/app-download"))))
        assertEquals(ask, updateNotice("0.1.0", person.copy(appDownloadUrl = address("https", "x@erp.example.com/app-download"))))
        assertEquals(ask, SignIn.updateNotice("0.1.0", person, address("http", "erp.example.com")))
        assertNull(updateNotice("0.1.0", person.copy(latestAppVersion = "0.2.0+" + "a".repeat(40))))
        assertEquals("A newer version of the app is ready (0.2.0). Download it in the phone's browser from $download", updateNotice("0.1.0", person))
        // The same, an older or a build-marked release, or none: no line.
        for (have in listOf("0.2.0", "0.2.1", "1.0.0", "0.2.0+ab12cd")) assertNull(have, updateNotice(have, person))
        assertNull(updateNotice("0.1.0", person.copy(latestAppVersion = null)))
        assertNull("not a version", updateNotice("0.1.0", person.copy(latestAppVersion = "latest")))
        assertTrue(SignIn.newerRelease("0.1.9", "0.2.0+4f2a"))
        assertTrue(SignIn.newerRelease("0.1.0-debug", "0.1.1"))
        assertFalse("an app version that cannot be read nags nobody", SignIn.newerRelease("dev", "0.2.0"))
        // An address that is not https is never shown: the person is told to ask.
        assertEquals("A newer version of the app is ready (0.2.0). Ask your admin where to download it.", updateNotice("0.1.0", person.copy(appDownloadUrl = address("http", "erp.example.com/app-download"))))
        assertEquals("A newer version of the app is ready (0.2.0). Ask your admin where to download it.", updateNotice("0.1.0", person.copy(appDownloadUrl = null)))
    }

    /** S32b: test builds (`1.0.0-test.<erpVersionCode>`, owner 21 Dec 2026) are told apart by their number. */
    @Test
    fun s32bATestBuildSeesTheLineOnlyForAHigherTestNumber() {
        val person = (SignIn.start(p142, "0.1.0", null) as Start.Go).person.copy(latestAppVersion = "1.0.0-test.100000200")
        assertNull("the same test build: no line", SignIn.updateNotice("1.0.0-test.100000200", person, server))
        assertNull("a newer test build: no line", SignIn.updateNotice("1.0.0-test.100000300", person, server))
        assertEquals("A newer version of the app is ready (1.0.0-test.100000200). Download it in the phone's browser from $download", SignIn.updateNotice("1.0.0-test.100000100", person, server))
        assertTrue(SignIn.newerRelease("1.0.0-test.100000100+ab12", "1.0.0-test.100000200"))
        assertTrue("a higher release still wins", SignIn.newerRelease("1.0.0-test.900000000", "1.0.1"))
        assertFalse("an older release under a newer test number", SignIn.newerRelease("1.0.1-test.100000100", "1.0.0-test.100000200"))
        // A test build is never offered to a release, a release never to a test build of the same version.
        assertFalse(SignIn.newerRelease("1.0.0", "1.0.0-test.100000200"))
        assertFalse(SignIn.newerRelease("1.0.0-test.100000200", "1.0.0"))
        assertFalse("today's unnumbered test build", SignIn.newerRelease("1.0.0-test", "1.0.0-test.100000200"))
        assertFalse("not a test number", SignIn.newerRelease("1.0.0-test.1", "1.0.0-test.2x"))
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

    /** S34 (`key_unused_days`): the time since boot within one start; after a restart the server's own time, else the phone's clock. */
    @Test
    fun s34TheAppUnusedForTooLongSignsInAgain() {
        val day = 86_400_000L
        val t0 = 1_800_000_000_000L
        fun at(server: Long?, wall: Long, sinceBoot: Long, boot: Int) = UseMark(server, wall, sinceBoot, boot)
        assertFalse("never used yet", SignIn.unusedTooLong(null, at(t0, 0, 0, 1), 7))
        // One start of the phone: the time since boot decides, whatever the clock did.
        assertFalse("the clock corrected forward, 1 minute later", SignIn.unusedTooLong(at(t0, 0, 1000, 4), at(null, 10 * day, 1000 + 60_000, 4), 7))
        assertTrue("the clock set back, 8 days later", SignIn.unusedTooLong(at(t0, 10 * day, 1000, 4), at(null, 0, 1000 + 8 * day, 4), 7))
        assertFalse(SignIn.unusedTooLong(at(t0, 0, 0, 4), at(null, 0, 7 * day, 4), 7))
        assertTrue(SignIn.unusedTooLong(at(t0, 0, 0, 4), at(null, 0, 7 * day + 1, 4), 7))
        // A restart: the server's own time when both have it, whatever the phone's clock says (SF2, SF3).
        assertFalse("an honest restart with the clock corrected 5 days", SignIn.unusedTooLong(at(t0, 0, 9 * day, 4), at(t0 + 3_600_000, 5 * day, 1000, 5), 7))
        assertTrue("8 days on the server's clock, the phone's set back", SignIn.unusedTooLong(at(t0, 10 * day, 9 * day, 4), at(t0 + 8 * day, 0, 1000, 5), 7))
        // A restart without the server's time (offline): the phone's clock.
        assertTrue(SignIn.unusedTooLong(at(t0, 0, 9 * day, 4), at(null, 7 * day + 1, 1000, 5), 7))
        assertFalse(SignIn.unusedTooLong(at(t0, 0, 9 * day, 4), at(null, 2 * day, 1000, 5), 7))
        assertFalse("the boot count unknown: never the same start", SignIn.sameStart(at(t0, 0, 0, -1), at(null, 0, 10, -1)))
        assertTrue(SignInFailure.UNUSED.sentence.endsWith("Sign in again."))
    }

    /** S34: what is kept after a use; no ratchet (the server's own time, or moved on exactly by the time since boot). */
    @Test
    fun s34WhatIsKeptAfterAUse() {
        val t0 = 1_800_000_000_000L
        val last = UseMark(t0, 100, 1000, 4)
        assertEquals("a start answer: its own time", UseMark(t0 - 5_000, 50, 2000, 4), SignIn.afterUse(last, UseMark(t0 - 5_000, 50, 2000, 4)))
        assertEquals("one start: moved on by the time since boot", UseMark(t0 + 1000, 9_999, 2000, 4), SignIn.afterUse(last, UseMark(null, 9_999, 2000, 4)))
        assertEquals("after a restart, offline: only the phone's clock", UseMark(t0, 9_999, 1000, 4), SignIn.afterUse(last, UseMark(null, 9_999, 5, 5)))
        assertEquals(UseMark(null, 7, 7, 7), SignIn.afterUse(null, UseMark(null, 7, 7, 7)))
    }

    /** S34, S5: `server_now_utc` read as the server sends it (handshake.clock); unreadable or implausible: no time. */
    @Test
    fun s34TheServersOwnTime() {
        assertEquals(1_764_559_800_000L, SignIn.serverTimeMs("2025-12-01T03:30:00+00:00"))
        assertEquals(1_764_559_800_000L, SignIn.serverTimeMs("2025-12-01T09:00:00+05:30"))
        assertNull(SignIn.serverTimeMs("yesterday"))
        assertNull(SignIn.serverTimeMs(null))
        assertNull("implausible: before 2020", SignIn.serverTimeMs("1970-01-01T00:00:00+00:00"))
        assertNull("implausible: far ahead", SignIn.serverTimeMs("+999999999-12-31T23:59:59+00:00"))
    }
}
