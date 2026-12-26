package com.example.erp.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in ChatConnect.kt (the rows the app's parts play are in ChatLinkTest and AccountTest). */
class ChatConnectTest {
    private val appHost = "app.example.com"
    private val signInHost = "chat-signin.example.com"
    private val chatHost = "chat.example.com"
    private val evilHost = "evil.example.com"
    private val otherHost = "other.example.com"
    private val config = ChatSignInConfig("https://$signInHost", "chat-app-client", "https://$appHost/chat-signed-in")
    private val facts = ChatFacts(
        modules = listOf("cockpit", "chat"), chatName = "@a:chat.example.com", abis = listOf("arm64-v8a", "armeabi-v7a"), open = true,
        offlineDue = false, trusted = true, hasSession = true, signInReady = true,
    )
    private val challenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    /** As the pinned library asks for them (`login_scopes`): the chat API and this phone's device ID. */
    private val scopes = "urn:matrix:client:api:* urn:matrix:client:device:AbCdEf1234"

    private fun address(vararg change: Pair<String, String?>, host: String = "chat-signin.example.com"): String {
        val fields = linkedMapOf(
            "response_type" to "code", "client_id" to config.clientId, "redirect_uri" to config.returnLink, "scope" to scopes,
            "state" to "state-1", "code_challenge" to challenge, "code_challenge_method" to "S256",
        )
        for ((name, value) in change) if (value == null) fields.remove(name) else fields[name] = value
        return "https://$host/authorize?" + SignIn.form(fields)
    }

    private fun back(link: String, state: String? = "state-1", startedAt: Long = 1_000, now: Long = 2_000) = ChatConnect.checkReturn(config, state, startedAt, now, link)

    private val wrong = ChatReturned.Refused(ChatSignInFailure.WRONG_LINK)

    @Test
    fun c01TheFourRoots() {
        assertEquals(listOf("chat_root_isrg_yr", "chat_root_isrg_x1", "chat_root_isrg_x2", "chat_root_isrg_ye"), ChatTrust.ROOTS.keys.toList())
        assertTrue(ChatTrust.ROOTS.values.all { it.matches(Regex("^[0-9a-f]{64}$")) })
        assertEquals(4, ChatTrust.ROOTS.values.toSet().size)
        assertTrue("the phone's own store is never used for chat", ChatTrust.BUILT_IN_ROOTS_OFF)
        // The rule on made-up bytes: a set whose hashes are the expected ones is held (the real files: ChatLinkTest.c01).
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", ChatTrust.sha256("abc".toByteArray()))
    }

    @Test
    fun c02ARootMissingChangedOrAdded() {
        val bytes = ChatTrust.ROOTS.keys.associateWith { it.toByteArray() } // not the certificates: their hashes differ
        assertFalse(ChatTrust.holds(bytes))
        assertFalse(ChatTrust.holds(emptyMap()))
        assertEquals(ChatGate.NOT_SAFE, ChatConnect.gate(facts.copy(trusted = false)))
        assertEquals("Chat cannot connect safely. Update the app.", ChatGate.NOT_SAFE.sentence)
    }

    @Test
    fun c03NotInModules() = assertEquals(ChatGate.NO_PLACE, ChatConnect.gate(facts.copy(modules = listOf("cockpit", "tasks"))))

    @Test
    fun c04NoChatName() {
        assertEquals(ChatGate.NO_CHAT_NAME, ChatConnect.gate(facts.copy(chatName = null)))
        assertEquals(ChatGate.NO_CHAT_NAME, ChatConnect.gate(facts.copy(chatName = " ")))
        assertEquals("Your chat name is not set yet. Ask the admin.", ChatGate.NO_CHAT_NAME.sentence)
    }

    @Test
    fun c05ThirtyTwoBitPhone() {
        assertEquals(ChatGate.OLD_PHONE, ChatConnect.gate(facts.copy(abis = listOf("armeabi-v7a", "armeabi"))))
        assertEquals("Chat needs a newer phone.", ChatGate.OLD_PHONE.sentence)
    }

    @Test
    fun c06Locked() {
        assertEquals(ChatGate.LOCKED, ChatConnect.gate(facts.copy(open = false)))
        assertNull(ChatGate.LOCKED.sentence)
    }

    @Test
    fun c07PastTheOfflineHours() {
        assertEquals(ChatGate.OFFLINE_TOO_LONG, ChatConnect.gate(facts.copy(offlineDue = true)))
        assertEquals(SignInFailure.OFFLINE_TOO_LONG.sentence, ChatGate.OFFLINE_TOO_LONG.sentence)
    }

    @Test
    fun c08NoSessionSignIn() = assertEquals(ChatGate.SIGN_IN, ChatConnect.gate(facts.copy(hasSession = false)))

    @Test
    fun c09NoSessionAndNoSignInValues() {
        assertFalse(ChatConnect.ready(config.copy(returnLink = "")))
        assertEquals(ChatGate.NOT_SET_UP, ChatConnect.gate(facts.copy(hasSession = false, signInReady = false)))
        assertEquals("Chat is not set up for this app. Tell the admin.", ChatGate.NOT_SET_UP.sentence)
    }

    @Test
    fun c10ChatSignInEnded() {
        assertEquals(ChatGate.ENDED, ChatConnect.gate(facts.copy(hasSession = false, ended = true)))
        assertEquals("Chat sign-in ended.", ChatGate.ENDED.sentence)
    }

    @Test
    fun c11StorageFull() {
        assertEquals(ChatGate.PAUSED, ChatConnect.gate(facts.copy(storageFull = true)))
        assertEquals("Phone storage is full. Chat is paused.", ChatGate.PAUSED.sentence)
    }

    @Test
    fun c12TheLibrarysAddress() {
        assertEquals("state-1", ChatConnect.checkAddress(config, address()))
        val refused = listOf(
            address(host = "other.example.com"), address(host = "chat-signin.example.com:8443"), address(host = "x@chat-signin.example.com"),
            address().replace("https://", "http://"), address("response_type" to "token"), address("client_id" to "another"),
            address("redirect_uri" to "https://$evilHost/chat-signed-in"), address("code_challenge_method" to "plain"),
            address("code_challenge" to "short"), address("code_challenge" to null), address("state" to null), address("state" to "s".repeat(513)),
            address("code_verifier" to "a-secret"), address("client_secret" to "a-secret"), address() + "&state=state-2", address() + "#x",
        )
        refused.forEach { assertNull(it, ChatConnect.checkAddress(config, it)) }
    }

    /** P392 (A5): the app agrees to the chat sign-in itself, so only the two scopes the pinned library asks for are believed. */
    @Test
    fun c12OnlyTheTwoScopesOfThePinnedLibrary() {
        assertEquals("the order says nothing", "state-1", ChatConnect.checkAddress(config, address("scope" to scopes.split(" ").reversed().joinToString(" "))))
        for (scope in listOf(
            null, "", "openid", "urn:matrix:client:api:*", scopes.substringAfter(" "), "$scopes openid", "$scopes urn:synapse:admin:*", "$scopes urn:mas:admin",
            "urn:synapse:admin:* " + scopes.substringAfter(" "), "$scopes urn:matrix:client:device:AbCdEf1235", "urn:matrix:client:api:* urn:matrix:client:api:*",
            "urn:matrix:client:device:AbCdEf1234 urn:matrix:client:device:AbCdEf1235", "urn:matrix:client:api:* urn:matrix:client:device:", scopes.replace(" ", "  "),
            "urn:matrix:client:api:* urn:matrix:client:device:AbCdEf1234\nurn:synapse:admin:*",
        )) assertNull(scope, ChatConnect.checkAddress(config, address("scope" to scope)))
    }

    /** P392: the chat sign-in service ends every return with an empty "#"; anything in the fragment is still refused. */
    @Test
    fun c13AnEmptyFragmentIsTheServicesOwnAndAnyOtherIsRefused() {
        val good = config.returnLink + "?code=code-1&state=state-1"
        assertEquals(ChatReturned.Use("$good#"), back("$good#"))
        for (fragment in listOf("x", "code=code-2", "%20", "/")) assertEquals(fragment, wrong, back("$good#$fragment"))
        assertEquals("the state is still asked for", wrong, back(config.returnLink + "?code=code-1&state=state-2#"))
        assertEquals("the address without its query", wrong, back(config.returnLink + "#"))
    }

    /** C28 (A4): only a `chat_name` that is there and empty; a missing key is "not known". */
    @Test
    fun c28OnlyAnEmptyChatNameThatIsThereIsTakenAway() {
        for (gone in listOf(null, "", "  ")) assertTrue("$gone", ChatConnect.nameTakenAway(mapOf("user" to "a@example.com", "chat_name" to gone)))
        for (kept in listOf(emptyMap(), mapOf("user" to "a@example.com"), mapOf("chat_name" to "site.e"), mapOf("chat_name" to 7), mapOf("chat_name" to false), mapOf("chat_name" to emptyList<String>()))) {
            assertFalse("$kept", ChatConnect.nameTakenAway(kept))
        }
    }

    @Test
    fun c29TheChatUserIsThePersonsOwnChatName() {
        assertTrue(ChatConnect.isChatUser("site.e", "@site.e:chat.example.com"))
        for (user in listOf("@site.e2:chat.example.com", "@other.e:chat.example.com", "site.e:chat.example.com", "@site.e", "", "@x:site.e:chat.example.com")) assertFalse(user, ChatConnect.isChatUser("site.e", user))
        assertFalse("no name is nobody's", ChatConnect.isChatUser("", "@:chat.example.com"))
        assertFalse("a name never brings its own server", ChatConnect.isChatUser("site.e:evil.example.com", "@site.e:evil.example.com:chat.example.com"))
    }

    /** C1 of P392: the code, the tokens and the person never come out through a generated text. */
    @Test
    fun theCodeAndTheTokensAreNeverInAText() {
        val session = ChatSession("@site.e:chat.example.com", "DEVICE1", "access-marker", "refresh-marker", "https://$chatHost", "oauth-marker")
        val texts = listOf(session, ChatReturned.Use(config.returnLink + "?code=code-marker&state=state-marker"), listOf(session)).joinToString()
        for (secret in listOf("marker", "site.e", "DEVICE1", "code=")) assertFalse(secret, secret in texts)
    }

    @Test
    fun noChatTextNamesABrowser() {
        assertEquals("Chat could not be opened. Tap Sign in to chat to try again.", ChatSignInFailure.NOT_OPENED.sentence)
        for (s in ChatSignInFailure.entries.map { it.sentence } + ChatGate.entries.mapNotNull { it.sentence }) assertFalse(s, s.contains("browser", ignoreCase = true))
    }

    @Test
    fun c13ReturnsThatAreNotOurs() {
        val good = config.returnLink + "?code=code-1&state=state-1"
        assertEquals(ChatReturned.Use(good), back(good))
        assertEquals(ChatReturned.Use("$good&iss=https%3A%2F%2Fchat-signin.example.com"), back("$good&iss=https%3A%2F%2Fchat-signin.example.com"))
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED), back(good, state = null))
        listOf(
            config.returnLink + "?code=code-1&state=state-2", "http://$appHost/chat-signed-in?code=code-1&state=state-1",
            "https://$otherHost/chat-signed-in?code=code-1&state=state-1", "https://$appHost/other?code=code-1&state=state-1",
            "https://$appHost:444/chat-signed-in?code=code-1&state=state-1", "$good&code=code-2", "$good#x", config.returnLink + "?state=state-1",
            "$good&iss=https%3A%2F%2Fevil.example.com", config.returnLink + "?code=" + "c".repeat(513) + "&state=state-1",
        ).forEach { assertEquals(it, wrong, back(it)) }
    }

    @Test
    fun c14TooLate() {
        val good = config.returnLink + "?code=code-1&state=state-1"
        assertEquals(ChatReturned.Use(good), back(good, startedAt = 0, now = ChatConnect.RETURN_WITHIN_MS))
        assertEquals(ChatReturned.Refused(ChatSignInFailure.TOO_LATE), back(good, startedAt = 0, now = ChatConnect.RETURN_WITHIN_MS + 1))
        assertEquals("a clock that went back", ChatReturned.Refused(ChatSignInFailure.TOO_LATE), back(good, startedAt = 5_000, now = 4_000))
    }

    @Test
    fun c15ThePageReportsAProblem() {
        assertEquals(ChatReturned.Refused(ChatSignInFailure.NOT_OPENED), back(config.returnLink + "?error=access_denied&state=state-1"))
        assertEquals(ChatReturned.Refused(ChatSignInFailure.PAGE_PROBLEM), back(config.returnLink + "?error=server_error&state=state-1"))
        assertEquals("an error is believed only with this phone's state", wrong, back(config.returnLink + "?error=access_denied&state=state-2"))
    }

    @Test
    fun c16TheSessionEveryPartOrNothing() {
        val session = ChatSession("@a:chat.example.com", "DEVICE1", "access.with.dots", "refresh-1", "https://$chatHost", """{"issuer":"x"}""")
        assertEquals(session, ChatSession.parse(session.sealed()))
        val noRefresh = session.copy(refresh = null, oauth = null)
        assertEquals(noRefresh, ChatSession.parse(noRefresh.sealed()))
        val parts = session.sealed().split(".")
        listOf(
            null, "", parts.dropLast(1).joinToString("."), (parts + "eA").joinToString("."), parts.toMutableList().also { it[0] = "" }.joinToString("."),
            parts.toMutableList().also { it[2] = "!!" }.joinToString("."), session.copy(homeserver = "http://$chatHost").sealed(),
        ).forEach { assertNull(it, ChatSession.parse(it)) }
    }

    @Test
    fun c22ACertificateTheLibraryRefusedIsNotSafeAndOnlyItsDatesAreTheClock() {
        val refused = "error sending request for url (https://$chatHost/_matrix/client/versions): client error (Connect): invalid peer certificate: "
        assertEquals("Chat cannot connect safely. Update the app.", ChatConnect.trouble(refused + "UnknownIssuer"))
        assertEquals(ChatGate.NOT_SAFE.sentence, ChatConnect.trouble(refused + "NotValidForName"))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused + "Expired"))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused + "ExpiredContext { time: UnixTime(1), not_after: UnixTime(0) }"))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused + "NotValidYet"))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused + "certificate expired: verification time 2 (UNIX), but certificate is not valid after 1 (1 seconds ago)"))
        assertEquals(CLOCK_WRONG, ChatConnect.trouble(refused + "certificate not valid yet: verification time 1 (UNIX), but certificate is not valid before 2 (1 seconds ago)"))
        assertEquals("not a date problem", ChatGate.NOT_SAFE.sentence, ChatConnect.trouble(refused + "ExpiredRevocationList"))
        // No signal, a server failure, nothing: never a safety problem.
        for (other in listOf(null, "", "error sending request: dns error: failed to lookup address", "the server returned 502", "certificate", "expired")) assertNull(other, ChatConnect.trouble(other))
    }

    @Test
    fun c17EverythingInPlace() = assertEquals(ChatGate.RUN, ChatConnect.gate(facts))

    @Test
    fun c18ReturnLinks() {
        assertTrue(ChatConnect.returnAllowed("https://$appHost/chat-signed-in"))
        listOf(
            "com.example.erp:/chat-signed-in", "http://$appHost/x", "https://$appHost:8443/x", "https://" + "u@$appHost/x", "https://$appHost/x?a=1",
            "https://$appHost/x#a", "erp:/x", "com.example.erp://x", "javascript:alert(1)", "",
        ).forEach { assertFalse(it, ChatConnect.returnAllowed(it)) }
        assertFalse("a private scheme in no build", ChatConnect.ready(config.copy(returnLink = "com.example.erp:/chat-signed-in")))
        assertFalse("no issuer", ChatConnect.ready(config.copy(issuer = "")))
        assertFalse("no client", ChatConnect.ready(config.copy(clientId = "")))
        assertTrue(ChatConnect.ready(config))
    }

    @Test
    fun c23TheStartAnswersChatNameIsThePersonsChatName() {
        assertEquals("site.engineer", ChatConnect.chatName(mapOf("user" to "a@example.com", "chat_name" to " site.engineer ")))
        for (none in listOf(mapOf("chat_name" to null), mapOf("chat_name" to " "), mapOf("user" to "a@example.com"), mapOf("chat_name" to 7))) assertNull(none.toString(), ChatConnect.chatName(none))
        assertNull(ChatConnect.chatName(null))
    }

    /** C24: removing a pusher is its `kind` as null, with the app's ID and the phone's address; nothing of the person in it. */
    @Test
    fun c24RemovingAPusherSaysNullAndNothingElse() {
        assertEquals(mapOf("app_id" to "com.example.app", "pushkey" to "address-1", "kind" to null), ChatConnect.pusherOff("com.example.app", "address-1"))
        assertEquals("/_matrix/client/v3/pushers/set", ChatConnect.PUSHERS)
    }
}
