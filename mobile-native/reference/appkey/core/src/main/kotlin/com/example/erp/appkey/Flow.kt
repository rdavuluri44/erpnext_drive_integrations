// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.io.IOException
import java.net.URLEncoder

/** The refusal codes of the sign-in service's rule (CONTRACT.md section 4), with what the app does on each. */
enum class RefusalCode(val whatTheAppDoes: String) {
    APP_KEY_INVITATION_REFUSED("stop; the person asks their administrator for a new approval"),
    APP_KEY_REFUSED("delete the local key; the invitation is spent: a new approval is needed"),
    APP_KEY_SIGNIN_REFUSED("offer enrolment again"),
    APP_KEY_PROVIDER_REFUSED("none (not reached by the app)"),
    APP_KEY_SUSPENDED("tell the person to ask HR or the administrator; keep the key"),
    APP_KEY_SESSION_REFUSED("sign in again"),
    ;

    companion object {
        fun of(text: String): RefusalCode? = entries.firstOrNull { it.name == text }
    }
}

/** Why a flow stopped. The app shows [text] (the service's own sentence) and acts on [code]. */
sealed class FlowStop(message: String) : Exception(message) {
    /** `ak-stage-access-denied`. [code] is null for authentik's own refusals (for example an unknown or used invitation). */
    class Denied(val code: RefusalCode?, val text: String) : FlowStop("denied: " + (code?.name ?: "authentik") + ": " + text)

    /** authentik refused at its own step and asks again (`response_errors`): a bad signature, chain, origin or RP. */
    class AskedAgain(val component: String, val errors: List<String>) : FlowStop("$component again: " + errors.joinToString("; "))

    /** An answer this reference does not expect at this point (a stage the flow should not have). */
    class Unexpected(val component: String?) : FlowStop("unexpected answer: " + (component ?: "no component"))

    /** No usable answer: no connection, a server failure, or not JSON. Nothing was decided; try again later. */
    class NoAnswer(why: String) : FlowStop(why)

    /** Something the app checks itself and refuses before it signs (for example another relying party ID). */
    class Refused(why: String) : FlowStop(why)
}

/**
 * authentik's flow executor API, `/api/v3/flows/executor/<slug>/?query=<query>`, in the app's own HTTP session: the
 * cookies the service sets go back with every call, and the `authentik_csrf` cookie's value goes as the
 * `X-authentik-CSRF` header on every POST (CONTRACT.md section 2). The same `query` is sent with the GET and every POST.
 */
class FlowExecutor(
    private val http: Http,
    private val service: SignInService,
    slug: String,
    query: String,
    private val jar: CookieJar,
) {
    private val address: String

    init {
        require(SLUG.matches(slug)) { "a flow slug is lower-case letters, digits and dashes" }
        val base = service.url("/api/v3/flows/executor/$slug/")
        address = if (query.isEmpty()) base else base + "?query=" + URLEncoder.encode(query, "UTF-8")
    }

    fun get(): Map<String, Any?> = exchange(HttpRequest("GET", address, headers()))

    fun post(body: Map<String, Any?>): Map<String, Any?> {
        val headers = headers() + ("Content-Type" to "application/json") +
            (jar["authentik_csrf"]?.let { mapOf("X-authentik-CSRF" to it) } ?: emptyMap())
        return exchange(HttpRequest("POST", address, headers, Json.write(body).toByteArray(Charsets.UTF_8)))
    }

    private fun headers(): Map<String, String> =
        mapOf("Accept" to "application/json") + (jar.header()?.let { mapOf("Cookie" to it) } ?: emptyMap())

    private fun exchange(request: HttpRequest): Map<String, Any?> {
        val response = try {
            http.send(request)
        } catch (e: IOException) {
            throw FlowStop.NoAnswer("no connection to the sign-in service")
        }
        jar.take(response)
        if (response.status >= 500) throw FlowStop.NoAnswer("the sign-in service failed (HTTP ${response.status})")
        val answer = try {
            Json.obj(response.text)
        } catch (e: Json.Malformed) {
            throw FlowStop.NoAnswer("the sign-in service did not answer in JSON (HTTP ${response.status})")
        }
        if (answer.text("component") == "ak-stage-access-denied") throw denied(answer)
        return answer
    }

    companion object {
        private val SLUG = Regex("[a-z0-9][a-z0-9-]{0,99}")
        private val CODED = Regex("([A-Z_]+): (.*)", RegexOption.DOT_MATCHES_ALL)

        /** `{"component": "ak-stage-access-denied", "error_message": "<CODE>: <text>"}` read into a [FlowStop.Denied]. */
        fun denied(answer: Map<String, Any?>): FlowStop.Denied {
            val message = answer.text("error_message").orEmpty()
            val match = CODED.matchEntire(message)
            val code = match?.groupValues?.get(1)?.let { RefusalCode.of(it) }
            return FlowStop.Denied(code, if (code != null) match.groupValues[2] else message)
        }

        /** The texts of `response_errors` (authentik's `{"field": [{"string": ..., "code": ...}]}`). */
        fun errors(answer: Map<String, Any?>): List<String> {
            val all = answer.objOrNull("response_errors") ?: return emptyList()
            return all.values.flatMap { v ->
                (v as? List<*> ?: listOf(v)).map { e -> (e as? Map<*, *>)?.get("string")?.toString() ?: e.toString() }
            }
        }
    }
}
