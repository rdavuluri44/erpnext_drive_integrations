// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.io.IOException
import java.net.URI
import java.net.URLEncoder

/** The app's OpenID Connect client at the sign-in service: public values, set when the app is built. */
class OAuthClient(val clientId: String, val redirectUri: String, val scope: String = "openid email profile") {
    init {
        require(clientId.isNotBlank()) { "the app's client ID" }
        val uri = URI(redirectUri)
        require(uri.scheme == "https" && uri.host != null && uri.rawQuery == null && uri.rawFragment == null) {
            "the return address is an https App Link without a query"
        }
    }
}

/** The token endpoint's answer (`access_token`, `token_type`, `expires_in`, `refresh_token`, `id_token`), as given. */
class TokenAnswer(val fields: Map<String, Any?>) {
    val accessToken: String get() = fields.text("access_token")!!

    override fun toString(): String = "TokenAnswer(" + fields.keys.joinToString() + ")" // never the values
}

/**
 * 3a: the app signs itself in, in its own HTTP session, without a browser (CONTRACT.md section 3a): authorize, the
 * sign-in flow through the flow API (identification, then the passkey with an odd counter), `xak-flow-redirect`,
 * the code, the token exchange with the PKCE verifier. Every address is on [service], the app's configured sign-in
 * service; a redirect anywhere else stops the sign-in.
 */
class OwnSignIn(
    private val http: Http,
    private val service: SignInService,
    private val client: OAuthClient,
    private val authenticator: Authenticator,
    private val records: KeyRecordStore,
    private val counter: SignCounter,
) {
    fun run(username: String, kind: KeyKind = KeyKind.PHONE): TokenAnswer {
        val record = records.read(kind) ?: throw FlowStop.Refused("no enrolled key on this phone: enrol first")
        if (record.rpId != service.rpId) throw FlowStop.Refused("the key was made for another sign-in service")
        val jar = CookieJar()
        val verifier = B64Url.encode(randomBytes(32))
        val state = B64Url.encode(randomBytes(16))

        // 1. Authorize, without following the redirect: it names the sign-in flow and its query.
        val authorize = service.url("/application/o/authorize/") + "?" + queryEncode(
            linkedMapOf(
                "client_id" to client.clientId,
                "response_type" to "code",
                "redirect_uri" to client.redirectUri,
                "scope" to client.scope,
                "state" to state,
                "code_challenge" to B64Url.encode(sha256(verifier.toByteArray(Charsets.US_ASCII))),
                "code_challenge_method" to "S256",
            ),
        )
        val toFlow = redirect(get(authorize, jar))
        val flowUri = URI(toFlow)
        val path = flowUri.rawPath.orEmpty()
        if (!path.startsWith("/if/flow/")) throw FlowStop.Unexpected("authorize did not lead to a sign-in flow")
        val slug = path.removePrefix("/if/flow/").trimEnd('/')
        val flow = FlowExecutor(http, service, slug, flowUri.rawQuery.orEmpty(), jar)

        // 2. Identification.
        val first = flow.get()
        if (first.text("component") != "ak-stage-identification") throw FlowStop.Unexpected(first.text("component"))
        val second = flow.post(linkedMapOf("component" to "ak-stage-identification", "uid_field" to username))
        if (second.text("component") != "ak-stage-authenticator-validate") throw FlowStop.Unexpected(second.text("component"))

        // 3. The passkey: an odd counter, signed after the strong biometric.
        val webauthn = second.list("device_challenges").mapNotNull { it as? Map<*, *> }
            .firstOrNull { it["device_class"] == "webauthn" }
            ?: throw FlowStop.Refused("the sign-in offers no passkey for this person: enrol again")
        @Suppress("UNCHECKED_CAST")
        val options = webauthn["challenge"] as? Map<String, Any?> ?: throw FlowStop.Unexpected("no passkey challenge")
        if (options.text("rpId") != service.rpId) throw FlowStop.Refused("the challenge names another relying party ID")
        val challenge = options.text("challenge")?.takeIf { B64Url.isBare(it) } ?: throw FlowStop.Unexpected("no challenge")
        val allowed = options.list("allowCredentials").mapNotNull { (it as? Map<*, *>)?.get("id") as? String }
        if (allowed.isNotEmpty() && record.credentialId !in allowed) throw FlowStop.Refused("this phone's key is not enrolled for this person: enrol again")

        val count = counter.reserve(kind, Route.OWN_SIGN_IN)
        val clientData = ClientData.get(challenge, service.origin)
        val authData = AuthData.assertion(service.rpId, count)
        val signature = authenticator.sign(record.alias, Assertion.toSign(authData, ClientData.hash(clientData)))
        val third = flow.post(Assertion.answer(record.credentialId, clientData, authData, signature, record.userHandle))
        when (third.text("component")) {
            "xak-flow-redirect" -> Unit
            "ak-stage-authenticator-validate" -> throw FlowStop.AskedAgain("ak-stage-authenticator-validate", FlowExecutor.errors(third))
            else -> throw FlowStop.Unexpected(third.text("component"))
        }

        // 4. Back to authorize in the same session: it redirects to the app's return address with the code.
        var next = third.text("to") ?: throw FlowStop.Unexpected("a redirect without an address")
        var code: String? = null
        for (hop in 0 until 3) {
            if (!service.owns(next)) throw FlowStop.Refused("the flow redirected away from the sign-in service")
            val location = redirect(get(absolute(next), jar))
            if (location.substringBefore('?') == client.redirectUri) {
                val query = queryOf(location)
                if (query["state"] != state) throw FlowStop.Refused("the return carries another state")
                query["error"]?.let { throw FlowStop.Refused("the sign-in service refused: $it") }
                code = query["code"] ?: throw FlowStop.Unexpected("a return without a code")
                break
            }
            if (URI(location).rawPath.orEmpty().startsWith("/if/flow/")) throw FlowStop.Unexpected("another flow after the sign-in (consent?)")
            next = location
        }
        code ?: throw FlowStop.Unexpected("no return to the app after the sign-in")

        // 5. The token exchange, as today, with the verifier.
        val form = formEncode(
            linkedMapOf(
                "grant_type" to "authorization_code",
                "code" to code,
                "redirect_uri" to client.redirectUri,
                "client_id" to client.clientId,
                "code_verifier" to verifier,
            ),
        )
        val answer = send(
            HttpRequest(
                "POST", service.url("/application/o/token/"),
                mapOf("Accept" to "application/json", "Content-Type" to "application/x-www-form-urlencoded"),
                form.toByteArray(Charsets.UTF_8),
            ),
            jar = null,
        )
        val tokens = runCatching { Json.obj(answer.text) }.getOrNull()
        if (answer.status != 200 || tokens == null || tokens.text("access_token").isNullOrEmpty() ||
            !tokens.text("token_type").equals("Bearer", ignoreCase = true)
        ) {
            throw FlowStop.Refused("the token exchange was refused (HTTP ${answer.status})")
        }
        return TokenAnswer(tokens)
    }

    private fun absolute(address: String) = if (address.startsWith("/")) service.url(address) else address

    private fun get(address: String, jar: CookieJar): HttpResponse =
        send(HttpRequest("GET", address, mapOf("Accept" to "application/json") + (jar.header()?.let { mapOf("Cookie" to it) } ?: emptyMap())), jar)

    private fun send(request: HttpRequest, jar: CookieJar?): HttpResponse {
        val response = try {
            http.send(request)
        } catch (e: IOException) {
            throw FlowStop.NoAnswer("no connection to the sign-in service")
        }
        jar?.take(response)
        if (response.status >= 500) throw FlowStop.NoAnswer("the sign-in service failed (HTTP ${response.status})")
        return response
    }

    /** The address of a redirect answer; a redirect elsewhere than the service or the app's return address stops. */
    private fun redirect(response: HttpResponse): String {
        if (response.status !in 300..399) throw FlowStop.Unexpected("no redirect (HTTP ${response.status})")
        val location = response.header("location") ?: throw FlowStop.Unexpected("a redirect without an address")
        if (location.substringBefore('?') == client.redirectUri) return location
        if (!service.owns(location)) throw FlowStop.Refused("a redirect away from the sign-in service")
        return if (location.startsWith("/")) service.url(location) else location
    }

    private fun queryEncode(fields: Map<String, String>): String =
        fields.entries.joinToString("&") { enc(it.key) + "=" + enc(it.value) }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}

/** What the app hands back when it signs for another device (3b). */
class OtherDeviceAssertion(val credentialId: String, val authData: ByteArray, val signature: ByteArray, val userHandle: String)

/**
 * 3b: the app signs for a request that did not come from its own sign-in: a computer by QR, or Android's passkey
 * provider route (also for a browser on this same phone). The requesting browser built the client data with its own
 * origin, the sign-in host; the app gets only its hash, signs with the same key and flags, and an **even** counter.
 * A tablet key never signs for another device.
 */
class OtherDeviceSigner(
    private val authenticator: Authenticator,
    private val records: KeyRecordStore,
    private val counter: SignCounter,
) {
    fun sign(rpId: String, clientDataHash: ByteArray, allowCredentials: List<String> = emptyList()): OtherDeviceAssertion {
        val record = records.read(KeyKind.PHONE) ?: throw FlowStop.Refused("no phone key on this device")
        if (rpId != record.rpId) throw FlowStop.Refused("a request for another relying party ID")
        if (allowCredentials.isNotEmpty() && record.credentialId !in allowCredentials) throw FlowStop.Refused("a request for another key")
        val count = counter.reserve(KeyKind.PHONE, Route.OTHER_DEVICE)
        val authData = AuthData.assertion(rpId, count)
        val signature = authenticator.sign(record.alias, Assertion.toSign(authData, clientDataHash))
        return OtherDeviceAssertion(record.credentialId, authData, signature, record.userHandle)
    }
}
