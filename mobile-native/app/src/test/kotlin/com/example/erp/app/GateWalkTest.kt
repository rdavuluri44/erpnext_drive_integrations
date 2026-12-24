package com.example.erp.app

import com.example.erp.core.Asserted
import com.example.erp.core.AuthFlow
import com.example.erp.core.KeyScope
import com.example.erp.core.Page
import com.example.erp.core.WebAuthn
import java.net.CookieManager
import java.net.URI
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog

/**
 * b124: the ERP host behind a forward-auth gate (authentik's proxy outpost), as on the owner's test site 16 Dec 2026: the
 * first ERP request is answered by the gate with a host-only `Secure; HttpOnly; SameSite=Lax; Max-Age` cookie, and its
 * callback on the ERP host refuses without that very cookie (the Rust outpost reads the value as sent, quotes included).
 * The whole walk to the app's return link, through the app's real cookie handling ([keepCookies], [cookieHeader]).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class GateWalkTest {
    private val web = "https:" + "//"
    private val erp = web + "erp.example.invalid"
    private val sso = web + "sso.example.invalid"
    private val back = "$erp/signed-in"
    private val gateCookie = "authentik_proxy_4babdc6c"
    private val gateValue = "MTczNDM0NTY3OHxEdi1CQkFFQ180SUFBUkFCRUFBQV9_aJx3abc="
    private val setCookie = "$gateCookie=$gateValue; HttpOnly; SameSite=Lax; Secure; Path=/; Max-Age=3601"
    private val authorize = "$erp/api/method/frappe.integrations.oauth2.authorize?client_id=app&state=s1"
    private val gateStart = "$sso/application/o/authorize/?client_id=gate&redirect_uri=x&state=g1"
    private val challenge = WebAuthn.b64url(ByteArray(32) { 7 })

    /** The value the gate reads, as cookie-rs does: split on ';', name up to the first '=', the rest as sent. */
    private fun gateReads(header: String?): String? = header.orEmpty().split(';').map { it.trim() }
        .firstOrNull { it.substringBefore('=') == gateCookie }?.substringAfter('=')

    private inner class Gate : HttpTransport(erp, "0.1.0", sso) {
        val asked = mutableListOf<String>()
        var gatePassed = false
        var signedIn = false
        var erpSession = false

        override fun hop(jar: CookieManager, address: String, json: Map<String, Any?>?, enrol: Boolean): Page? {
            val uri = URI(address)
            asked += uri.rawPath
            val cookie = cookieHeader(jar, uri)
            val (page, headers) = answer(uri, json, cookie)
            keepCookies(jar, uri, headers)
            return page
        }

        private fun go(to: String, vararg cookies: String) = Page(302, to, null) to mapOf<String, List<String>>("Location" to listOf(to), "Set-Cookie" to cookies.toList())
        private fun json(body: Map<String, Any?>) = Page(200, null, body) to emptyMap<String, List<String>>()

        private fun answer(uri: URI, body: Map<String, Any?>?, cookie: String?): Pair<Page, Map<String, List<String>>> {
            val path = uri.rawPath
            if (uri.host == "erp.example.invalid") {
                if (path == "/outpost.goauthentik.io/callback") {
                    // The outpost: no cookie, or not its own value exactly: 400, "auth callback without a valid session cookie".
                    if (gateReads(cookie) != gateValue) return Page(400, null, null) to emptyMap()
                    gatePassed = true
                    return go(authorize)
                }
                if (!gatePassed) return go(gateStart, setCookie)
                return when {
                    path.endsWith(".authorize") && !erpSession -> go("/login?redirect-to=%2Fapi%2Fmethod%2Ffrappe.integrations.oauth2.authorize")
                    path.endsWith(".authorize") -> go("$back?code=c1&state=s1")
                    path == "/login" -> go("$sso/application/o/authorize/?client_id=erp&state=e1")
                    path == "/api/method/social.callback" -> go(authorize).also { erpSession = true }
                    else -> Page(404, null, null) to emptyMap()
                }
            }
            return when {
                path == "/application/o/authorize/" && !signedIn -> go("/flows/-/default/authentication/?next=%2Fapplication%2Fo%2Fauthorize%2F")
                path == "/application/o/authorize/" && uri.rawQuery.orEmpty().startsWith("client_id=gate") -> go("$erp/outpost.goauthentik.io/callback?X-authentik-auth-callback=true&code=g2&state=g1")
                path == "/application/o/authorize/" -> go("$erp/api/method/social.callback?code=e2&state=e1")
                path == "/flows/-/default/authentication/" -> go("/if/flow/erp-sign-in/?next=%2Fapplication%2Fo%2Fauthorize%2F")
                path.startsWith("/api/v3/flows/executor/") -> when (body?.get("component")) {
                    null -> if (signedIn) json(mapOf("component" to AuthFlow.REDIRECT, "to" to gateStart)) else json(mapOf("component" to AuthFlow.IDENTIFY))
                    AuthFlow.IDENTIFY -> json(
                        mapOf(
                            "component" to AuthFlow.VALIDATE,
                            "device_challenges" to listOf(mapOf("device_class" to "webauthn", "challenge" to mapOf("rpId" to "sso.example.invalid", "challenge" to challenge, "allowCredentials" to emptyList<Any>()))),
                        ),
                    )
                    // authentik's stage_ok: a plain 302 to the same executor, which then answers the flow's end.
                    AuthFlow.VALIDATE -> go(uri.toString()).also { signedIn = true }
                    else -> Page(404, null, null) to emptyMap()
                }
                else -> Page(404, null, null) to emptyMap()
            }
        }
    }

    @Test
    fun theGateCookieIsSentBackAsTheGateSetItAndTheWalkComesBack() {
        val gate = Gate()
        val flow = KeyFlow(gate, KeyScope.of("sso.example.invalid")!!, erp, sso, back, keyChecks = false)
        val sign = flow.signIn(authorize, "name@example.invalid")
        assertTrue("the fingerprint is asked", sign is KeyFlow.Step.SignKey)
        val done = flow.sendSignature(Asserted(ByteArray(16) { 1 }, "{}".toByteArray(), ByteArray(37), ByteArray(64), ByteArray(32) { 6 }))
        assertTrue("back at the app's return link, not stopped: $done", done is KeyFlow.Step.Back)
        assertEquals("$back?code=c1&state=s1", (done as KeyFlow.Step.Back).link)
        assertTrue(gate.gatePassed)
        assertTrue("the gate's callback reached", "/outpost.goauthentik.io/callback" in gate.asked)
        // ERP authorize, gate start, default flow, executor, identify, (fingerprint) signature, follow, gate authorize, gate
        // callback, ERP authorize, login, ERP authorize at the sign-in, ERP callback, ERP authorize: within MOST_HOPS a call.
        assertEquals(14, gate.asked.size)
        // The walk's lines: fixed words only, the gate's callback among them; never an address, code or cookie.
        val lines = ShadowLog.getLogsForTag("KeyFlow").map { it.msg }
        assertTrue(lines.toString(), "walk: host=erp step=gate-callback status=302 next=go" in lines)
        assertTrue(lines.toString(), "walk: host=erp step=authorize status=302 next=back" in lines)
        assertFalse(lines.any { "example.invalid" in it || gateValue in it || "code=" in it || "state=" in it })
    }

    @Test
    fun javaNetAloneSendsTheGateCookieQuotedWhichTheGateRefuses() {
        // The cause (b124): Max-Age without Expires makes java.net read an RFC 2965 cookie and send it back quoted.
        val jar = KeyFlow.newJar()
        jar.put(URI(authorize), mapOf("Set-Cookie" to listOf(setCookie)))
        val old = jar.get(URI("$erp/outpost.goauthentik.io/callback"), emptyMap())["Cookie"]!!.joinToString("; ")
        assertEquals("\"$gateValue\"", gateReads(old))
        val kept = KeyFlow.newJar().also { keepCookies(it, URI(authorize), mapOf("Set-Cookie" to listOf(setCookie))) }
        assertEquals("$gateCookie=$gateValue", cookieHeader(kept, URI("$erp/outpost.goauthentik.io/callback")))
        assertEquals("host-only: not sent to the sign-in service", null, cookieHeader(kept, URI("$sso/application/o/authorize/")))
    }

    /**
     * The owner's review of 19 Dec 2026: a plain cookie goes to its exact host, or below its domain on a dot boundary,
     * never to a host whose name only ends with it (java.net alone sends it there). The CSRF lookup follows the same rule.
     */
    @Test
    fun aCookieNeverGoesToAHostWhoseNameOnlyEndsWithItsHost() {
        val longer = URI(web + "xerp.example.invalid/outpost.goauthentik.io/callback")
        val kept = KeyFlow.newJar().also { keepCookies(it, URI(authorize), mapOf("Set-Cookie" to listOf(setCookie, "authentik_csrf=c1; Path=/"))) }
        assertTrue("java.net alone matches the bare suffix", kept.get(longer, emptyMap())["Cookie"].orEmpty().isNotEmpty())
        assertEquals(null, cookieHeader(kept, longer))
        assertEquals(emptyList<Any>(), sessionCookies(kept, longer))
        assertEquals("$gateCookie=$gateValue; authentik_csrf=c1", cookieHeader(kept, URI("$erp/outpost.goauthentik.io/callback")))
        // A Domain cookie: below its domain on a dot boundary yes, a longer name no.
        val wide = KeyFlow.newJar().also { keepCookies(it, URI(authorize), mapOf("Set-Cookie" to listOf("d=1; Domain=erp.example.invalid; Path=/"))) }
        assertEquals("d=1", cookieHeader(wide, URI(web + "a.erp.example.invalid/")))
        assertEquals("d=1", cookieHeader(wide, URI("$erp/")))
        assertEquals(null, cookieHeader(wide, URI(web + "xerp.example.invalid/")))
    }
}
