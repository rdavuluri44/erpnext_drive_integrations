package com.example.erp.app

import com.example.erp.core.Asserted
import com.example.erp.core.AuthFlow
import com.example.erp.core.ConsentFor
import com.example.erp.core.KeyScope
import com.example.erp.core.Page
import com.example.erp.core.WebAuthn
import java.net.CookieManager
import java.net.URI
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog

/**
 * P392: a chat or mail sign-in after the ERP's, walked inside the app against stand-ins for the sign-in service and the
 * chat sign-in service, which answer as their pinned versions do (the same steps, statuses, cookies and consent page). The
 * cookies go through the app's real round rules; the two hosts of the real connection are in HttpTransportTest.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class RoundWalkTest {
    private val web = "https:" + "//"
    private val erp = web + "erp.example.invalid"
    private val sso = web + "sso.example.invalid"
    private val chat = web + "chat-auth.example.invalid"
    private val chatBack = "$erp/chat-signed-in"
    private val mailBack = "$erp/mail-signed-in"
    private val state = "c3RhdGUtb2YtdGhpcy1vbmU"
    private val code = "marker-code"
    private val chatStart = "$chat/authorize?client_id=app&state=$state"
    private val mailStart = "$sso/application/o/authorize/?client_id=mail&state=$state"
    private val sample = java.io.File("../core/src/test/resources/consent-page.html").readText(Charsets.UTF_8)
    private val csrf = "Zm9ybS12YWx1ZS1vZi10aGUtY29uc2VudC1wYWdlLTE"
    private val consentPath = "/consent/01KBCONSENT0000000000000AA"

    /** The two services. What a test changes is a field. */
    private inner class Services(first: String) : HttpTransport(first, "0.1.0", sso) {
        private val other = URI(first)
        val asked = mutableListOf<String>()
        val forms = mutableListOf<Pair<String, String>>()
        val formCookies = mutableListOf<String?>()
        var signatures = 0
        var html = sample
        var consentAt = consentPath
        /** Null: the POST's answer is lost. */
        var consented: Page? = Page(303, "$chatBack?state=$state&code=$code#", null)
        var mailAnswer = Page(302, "$mailBack?code=$code&state=$state", null)
        var secondSignature = false
        var before: (path: String) -> Unit = {}

        override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): Page = throw AssertionError("a round uses roundHop")

        override fun roundHop(jar: CookieManager, address: String, json: Map<String, Any?>?, form: String?, go: () -> Boolean): Page? {
            val uri = URI(address)
            asked += uri.host.substringBefore('.') + uri.rawPath
            before(uri.rawPath)
            val cookie = roundCookies(jar, uri, other, URI(sso)).joinToString("; ") { "${it.name}=${it.value}" }
            if (form != null) {
                forms += address to form
                formCookies += cookie
                return consented
            }
            val (page, set) = answer(uri, json, cookie)
            keepRoundCookies(jar, uri, mapOf("Set-Cookie" to set), URI(sso))
            return page
        }

        private fun go(status: Int, to: String, vararg set: String) = Page(status, to, null) to set.toList()

        private fun answer(uri: URI, json: Map<String, Any?>?, cookie: String): Pair<Page, List<String>> {
            val path = uri.rawPath
            if (uri.host.startsWith("chat-auth")) return when {
                path == "/authorize" -> go(303, "/login?kind=continue_authorization_grant&id=g1", "session=m1; HttpOnly; Secure; SameSite=Lax; Path=/")
                path == "/login" -> go(303, "/upstream/authorize/p1")
                path == "/upstream/authorize/p1" -> go(307, "$sso/application/o/authorize/?client_id=chat&state=u1", "upstream-oauth2-sessions=u1; HttpOnly; Secure; SameSite=Lax; Path=/")
                path == "/upstream/callback/p1" && "upstream-oauth2-sessions=u1" in cookie -> go(303, "/upstream/link/l1")
                path == "/upstream/link/l1" -> go(303, consentAt)
                path == consentAt -> Page(200, null, null, html) to listOf("csrf=marker-cookie; HttpOnly; Secure; SameSite=Lax; Path=/")
                else -> Page(400, null, null) to emptyList()
            }
            val signedIn = "authentik_session=s1" in cookie
            return when {
                path == "/application/o/authorize/" && !signedIn -> go(302, "/if/flow/erp-sign-in/?next=%2Fx")
                path == "/application/o/authorize/" && "client_id=mail" in uri.rawQuery -> mailAnswer to emptyList()
                path == "/application/o/authorize/" -> go(302, "$chat/upstream/callback/p1?code=u2&state=u1")
                path.startsWith("/api/v3/flows/executor/") -> when (json?.get("component")) {
                    null -> Page(200, null, if (signedIn) mapOf("component" to AuthFlow.REDIRECT, "to" to if (other == URI(sso)) mailStart else "$sso/application/o/authorize/?client_id=chat&state=u1") else mapOf("component" to AuthFlow.IDENTIFY)) to emptyList()
                    AuthFlow.IDENTIFY -> validate()
                    AuthFlow.VALIDATE -> {
                        signatures++
                        if (secondSignature) validate() else go(302, uri.toString(), "authentik_session=s1; HttpOnly; Secure; SameSite=None; Path=/")
                    }
                    else -> Page(404, null, null) to emptyList()
                }
                else -> Page(404, null, null) to emptyList()
            }
        }

        private fun validate() = Page(
            200, null,
            mapOf(
                "component" to AuthFlow.VALIDATE,
                "device_challenges" to listOf(mapOf("device_class" to "webauthn", "challenge" to mapOf("rpId" to "sso.example.invalid", "challenge" to WebAuthn.b64url(ByteArray(32) { 7 }), "allowCredentials" to emptyList<Any>()))),
            ),
        ) to emptyList<String>()
    }

    private val chatService = Services(chat)
    private val mailService = Services(sso)
    private val scope = KeyScope.of("sso.example.invalid")!!
    private val signature = Asserted(ByteArray(16) { 1 }, "{}".toByteArray(), ByteArray(37), ByteArray(64), ByteArray(32) { 6 })
    private var over = false

    /** The jar as the ERP's own sign-in leaves it: the sign-in service's session, and cookies of the ERP and its gate. */
    private fun kept() = KeyFlow.newJar().also {
        keepCookies(it, URI("$sso/"), mapOf("Set-Cookie" to listOf("authentik_session=s1; HttpOnly; Secure; SameSite=None; Path=/")))
        keepCookies(it, URI("$erp/"), mapOf("Set-Cookie" to listOf("sid=marker-sid; Secure; Path=/")))
    }

    private fun chatRound(jar: CookieManager = kept(), tapped: Boolean = false, name: String = "name") =
        KeyFlow(chatService, scope, chat, sso, chatBack, jar, keyChecks = false, round = KeyFlow.Round(tapped, ConsentFor(state, name)) { !over })

    private fun mailRound(jar: CookieManager = kept(), tapped: Boolean = false) =
        KeyFlow(mailService, scope, sso, sso, mailBack, jar, keyChecks = false, round = KeyFlow.Round(tapped) { !over })

    private fun KeyFlow.chat() = signIn(chatStart, "name@example.invalid")
    private fun KeyFlow.mail() = signIn(mailStart, "name@example.invalid")
    private fun link(step: KeyFlow.Step) = (step as? KeyFlow.Step.Back)?.link

    @Test
    fun theConsentFormIsPostedOnceToTheSameAddressWithItsCookies() {
        assertEquals("handed over as it came, the empty # with it", "$chatBack?state=$state&code=$code#", link(chatRound().chat()))
        assertEquals(listOf("$chat$consentPath" to "csrf=$csrf"), chatService.forms)
        assertEquals(setOf("session=m1", "upstream-oauth2-sessions=u1", "csrf=marker-cookie"), chatService.formCookies.single()!!.split("; ").toSet())
        assertEquals("one signature was made, and it was the ERP's", 0, chatService.signatures)
        assertEquals("seven steps and the consent, as the service's source says", 8, chatService.asked.size)
    }

    @Test
    fun theReturnIsReadFromLocationAndNeverRequested() {
        assertEquals("$mailBack?code=$code&state=$state", link(mailRound().mail()))
        assertEquals(listOf("sso/application/o/authorize/"), mailService.asked)
        chatRound().chat()
        assertFalse(chatService.asked.toString(), chatService.asked.any { it.startsWith("erp") })
    }

    /** B1: near the return address, or with something behind it: no request, so no code ever reaches the ERP. */
    @Test
    fun aNearMissOfTheReturnStopsWithoutARequest() {
        for (near in listOf("$mailBack/?code=$code&state=$state", "$chatBack?code=$code&state=$state", "$erp/signed-in?code=$code", "$mailBack#code=$code", mailBack, "${mailBack}x?code=$code",
            "$mailBack?code=$code&state=$state#x", web + "erp.example.invalid:444/mail-signed-in?code=$code", "http" + "://erp.example.invalid/mail-signed-in?code=$code")) {
            mailService.asked.clear()
            mailService.mailAnswer = Page(302, near, null)
            assertTrue(near, mailRound().mail() is KeyFlow.Step.Stop)
            assertEquals(near, listOf("sso/application/o/authorize/"), mailService.asked)
        }
        mailService.mailAnswer = Page(302, "$mailBack?code=$code&state=$state#", null)
        assertEquals("an empty fragment is none", "$mailBack?code=$code&state=$state#", link(mailRound().mail()))
    }

    @Test
    fun theErpIsNotReachableInTheChatRound() {
        for (to in listOf("$erp/chat-signed-in/?code=$code", "$erp/api/method/x", web + "elsewhere.example.invalid/")) {
            chatService.asked.clear()
            chatService.consentAt = to
            assertTrue(to, chatRound().chat() is KeyFlow.Step.Stop)
            assertFalse(to, chatService.asked.any { !it.startsWith("chat-auth") && !it.startsWith("sso") })
        }
        assertEquals(0, chatService.forms.size)
    }

    @Test
    fun aSecondConsentPageOrAnyOtherPageEndsTheRound() {
        for (after in listOf(
            Page(200, null, null, sample), Page(303, consentPath, null), Page(303, "/login", null), Page(409, null, null), Page(500, null, null),
            Page(302, "$chatBack?state=$state&code=$code#", null), Page(303, "$chatBack/?state=$state&code=$code#", null), Page(303, "$chatBack?state=$state&code=$code#x", null),
        )) {
            chatService.forms.clear()
            chatService.consented = after
            val round = chatRound()
            assertTrue("$after ${after.location}", round.chat() is KeyFlow.Step.Stop)
            assertEquals("posted once", 1, chatService.forms.size)
            round.chat()
            assertEquals("never a second time in the same round", 1, chatService.forms.size)
        }
    }

    @Test
    fun aLostConsentAnswerIsNotSentAgain() {
        chatService.consented = null
        val stop = chatRound().chat() as KeyFlow.Step.Stop
        assertFalse(stop.again)
        assertEquals(1, chatService.forms.size)
        assertEquals("the consent was the last thing asked", "chat-auth$consentPath", chatService.asked.last())
        assertEquals(8, chatService.asked.size)
    }

    @Test
    fun aConsentPageOfAnotherAttemptPersonHostOrPathIsNotPosted() {
        chatService.html = sample.replace(state, "c3RhdGUtb2YtdGhlLW90aGVy")
        assertTrue("another attempt", chatRound().chat() is KeyFlow.Step.Stop)
        chatService.html = sample
        assertTrue("another person", chatRound(name = "other").chat() is KeyFlow.Step.Stop)
        chatService.consentAt = "/device/01KBCONSENT0000000000000AA"
        assertTrue("another path", chatRound().chat() is KeyFlow.Step.Stop)
        // The very page, at the right path, but from the sign-in service: in the mail round and in the chat round.
        mailService.mailAnswer = Page(200, null, null, sample)
        assertTrue("mail knows no consent page", mailRound().mail() is KeyFlow.Step.Stop)
        assertEquals(0, chatService.forms.size + mailService.forms.size)
    }

    /** B5 and the brief's 12: the session is gone: an automatic round ends there, before the login flow and any question. */
    @Test
    fun aSignatureNeverComesByItselfInAnAutomaticRound() {
        assertTrue(chatRound(KeyFlow.newJar()).chat() is KeyFlow.Step.Stop)
        assertTrue(mailRound(KeyFlow.newJar()).mail() is KeyFlow.Step.Stop)
        assertFalse((chatService.asked + mailService.asked).any { "/if/flow/" in it || "executor" in it })
    }

    @Test
    fun aTappedRoundAsksForOneSignatureOnly() {
        for ((service, round) in listOf(chatService to chatRound(KeyFlow.newJar(), tapped = true), mailService to mailRound(KeyFlow.newJar(), tapped = true))) {
            val first = if (service === chatService) round.chat() else round.mail()
            assertTrue("the fingerprint is asked", first is KeyFlow.Step.SignKey)
            assertTrue("back with one", round.sendSignature(signature) is KeyFlow.Step.Back)
            assertEquals(1, service.signatures)
        }
        chatService.secondSignature = true
        val again = chatRound(KeyFlow.newJar(), tapped = true)
        assertTrue(again.chat() is KeyFlow.Step.SignKey)
        assertTrue("a second question ends the round", again.sendSignature(signature) is KeyFlow.Step.Stop)
    }

    /** B6, the coordinator's rule: each host its own cookies, also when one is set for the domain they share. */
    @Test
    fun cookiesNeverCrossBetweenTheChatHostAndTheOthers() {
        val shared = "; Domain=.example.invalid; Path=/"
        val jar = kept()
        keepCookies(jar, URI("$erp/"), mapOf("Set-Cookie" to listOf("gate=g1$shared")))
        keepRoundCookies(jar, URI("$sso/"), mapOf("Set-Cookie" to listOf("wide=w1$shared")), URI(sso))
        keepRoundCookies(jar, URI("$chat/"), mapOf("Set-Cookie" to listOf("planted=p1$shared", "authentik_session=stolen$shared", "wide=changed$shared", "own=o1; Path=/", "named=n1; Domain=chat-auth.example.invalid; Path=/")), URI(sso))
        fun sent(to: String, first: String) = roundCookies(jar, URI("$to/x"), URI(first), URI(sso)).map { "${it.name}=${it.value}" }.toSet()
        assertEquals("chat gets its own only", setOf("own=o1", "named=n1"), sent(chat, chat))
        assertEquals("the sign-in service gets nothing that chat set", setOf("authentik_session=s1", "gate=g1", "wide=w1"), sent(sso, chat))
        assertEquals("in the mail round too", setOf("authentik_session=s1", "gate=g1", "wide=w1"), sent(sso, sso))
        // A cookie the chat service takes back goes.
        keepRoundCookies(jar, URI("$chat/"), mapOf("Set-Cookie" to listOf("own=; Path=/; Max-Age=0")), URI(sso))
        assertEquals(setOf("named=n1"), sent(chat, chat))
    }

    /** B4: over between any two steps: nothing more is asked, nothing comes back, and the emptied jar stays empty. */
    @Test
    fun aRoundThatIsOverAsksNothingMore() {
        chatRound().chat()
        val steps = chatService.asked.size
        for (at in 1..steps) {
            over = false
            chatService.asked.clear()
            chatService.before = { if (chatService.asked.size == at) over = true }
            assertTrue("over at step $at", chatRound().chat() is KeyFlow.Step.Stop)
            assertEquals(at, chatService.asked.size)
        }
        val jar = kept()
        KeyFlow.emptyJar(jar)
        assertEquals(emptyList<Any>(), jar.cookieStore.cookies)
        over = true
        chatService.asked.clear()
        assertTrue(chatRound().chat() is KeyFlow.Step.Stop)
        assertEquals(emptyList<String>(), chatService.asked)
    }

    /** Each round counts its own steps: a round that goes in circles stops, and the next one has its full count. */
    @Test
    fun aRoundHasItsOwnStepLimit() {
        mailService.mailAnswer = Page(302, mailStart, null)
        assertEquals(AuthFlow.TOO_MANY, (mailRound().mail() as KeyFlow.Step.Stop).sentence)
        assertEquals(AuthFlow.MOST_HOPS, mailService.asked.size)
        assertTrue(chatRound().chat() is KeyFlow.Step.Back)
    }

    /** C1: fixed words only; the chat host has its own word. */
    @Test
    fun theLogOfARoundHoldsNoValue() {
        chatRound().chat()
        mailRound().mail()
        chatRound(KeyFlow.newJar()).chat()
        val lines = ShadowLog.getLogs().filter { it.tag == "KeyFlow" }.map { it.msg }
        assertTrue(lines.toString(), "walk: host=chat step=consent status=303 next=back" in lines)
        assertTrue(lines.toString(), "walk: host=sign-in step=authorize status=302 next=back" in lines)
        assertFalse(lines.toString(), lines.any { "host=erp" in it })
        val all = ShadowLog.getLogs().joinToString("\n") { "${it.tag} ${it.msg} ${it.throwable}" }
        for (value in listOf(code, state, csrf, "marker-cookie", "marker-sid", "authentik_session", "example.invalid", "@name")) assertFalse(value, value in all)
        assertNull("no page is kept in a line", lines.firstOrNull { "<" in it })
    }
}
