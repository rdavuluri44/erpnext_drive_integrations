package com.example.erp.core

import java.net.URI
import java.net.URISyntaxException
import java.net.URLEncoder
import java.util.Base64

/*
 * The sign-in service's flow API as the app uses it itself, with no browser (P82, the owner's contract d6097fb, sections 2
 * to 4): the enrolment flow that makes the app's key with an invitation, and the app's own sign-in (3a). The app is
 * its own WebAuthn client here: it writes the client data with the origin `https://<sign-in host>` and the relying
 * party is that host (core `WebAuthn`, `KeyScope`). These are the rules, free of Android: what each answer of the
 * flow API means, the exact bodies the app sends, where a redirect may lead, and the refusals in plain words. The app
 * runs them in its own session (`KeyFlow`, its own cookie jar, through `HttpTransport`).
 *
 * Path table (one test per row in AuthFlowTest; the whole flows against a pretend server in KeyFlowTest):
 *
 * | #    | Way in                                                    | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | FL1  | the executor's address                                    | `/api/v3/flows/executor/<slug>/?query=<the query, URL-encoded>`;|
 * |      |                                                           | enrolment: `query=itoken%3D<token>`; a slug that is not one: none|
 * | FL2  | `ak-stage-authenticator-webauthn` with `registration`     | rp.id, user.id (the user handle, 1 to 64 bytes), user.name, the |
 * |      |                                                           | challenge (base64url, padded or not; its text sent back as      |
 * |      |                                                           | received), the number algorithms (others ignored; at least one  |
 * |      |                                                           | if any were listed), excludeCredentials (extra fields ignored); |
 * |      |                                                           | user.id and the ids: base64url or base64, padded or not; any    |
 * |      |                                                           | part missing or of the wrong type: unreadable, with the field   |
 * |      |                                                           | and its shape only (never its value) in [Stage.Unreadable.why]  |
 * | FL3  | the key's answer                                          | id, rawId, type, clientDataJSON (the exact bytes), attestation- |
 * |      |                                                           | Object, transports ["internal"], authenticatorAttachment        |
 * |      |                                                           | "platform", clientExtensionResults {}                           |
 * | FL4  | `ak-stage-prompt` (naming the two fields, or none)        | the same attestation object and client data again; a prompt     |
 * |      |                                                           | naming other fields only: unreadable                            |
 * | FL5  | `xak-flow-redirect`                                       | its `to`; without one: unreadable                               |
 * | FL6  | `ak-stage-access-denied` with each refusal code (and      | the code's sentence and what the app does: stop and ask for a   |
 * |      | authentik's own texts)                                    | new approval; delete the key; offer the sign-up again           |
 * | FL7  | a stage answered again with `response_errors`             | authentik refused the answer: its words, nothing else assumed   |
 * | FL8  | `ak-stage-identification`                                 | the person's user name as `uid_field`                           |
 * | FL9  | `ak-stage-authenticator-validate` with a webauthn         | its challenge, rpId and allowCredentials; none: unreadable      |
 * |      | device challenge                                          |                                                                 |
 * | FL10 | the signature's answer                                    | webauthn {id, rawId, type, response {clientDataJSON,            |
 * |      |                                                           | authenticatorData, signature, userHandle}}                      |
 * | FL11 | a component the app does not know, or no answer object    | unknown: stop, nothing sent                                     |
 * | FL12 | a redirect to the app's return address                    | handed to the sign-in's own check (core `SignIn.checkReturn`),  |
 * |      |                                                           | never opened                                                    |
 * | FL13 | a redirect to `/if/flow/<slug>/` on the sign-in host      | that flow through the executor, with the page's query           |
 * | FL14 | a redirect to the ERP or the sign-in host                 | followed by the app itself, one step at a time                  |
 * | FL15 | a redirect elsewhere (another host, http, a name before   | stop, nothing sent there                                        |
 * |      | "@"), no Location, or a page instead of a redirect        |                                                                 |
 * | FL16 | more than [AuthFlow.MOST_HOPS] steps                      | stop                                                            |
 * | FL17 | `ak-stage-consent` in the provider's flow (the app never  | answered with its token, the flow run on to `xak-flow-redirect` |
 * |      | asks for consent; the owner, b1b67a5)                           | (only on the app's own sign-in, never in the enrolment)         |
 * | FL19 | a 3xx with no body from the executor (authentik's `stage_ok`    | followed with a GET only to the same executor path on the      |
 * |      | answers a passed stage with a plain 302 to the executor)  | sign-in host (same scheme and authority, no user info, no       |
 * |      |                                                           | fragment), within [AuthFlow.MOST_HOPS]; anywhere else: stop     |
 * | FL18 | the enrolment's connection lost after step 1 (the owner,        | the executor asked again in the same session: the prompt is     |
 * |      | b1b67a5)                                                  | resent with the same bytes; a new registration makes a new key  |
 * |      |                                                           | (the unsent one deleted); `xak-flow-redirect` after the key was |
 * |      |                                                           | sent is enrolled; without the session: a new approval, and the  |
 * |      |                                                           | key stays until the service asks for a new one (P395, SU18)     |
 * | FL20 | no answer after the key was sent (P395)                   | the executor read again by the app itself (a GET, nothing sent) |
 * |      |                                                           | three times, 2, 5 and 10 s apart: it goes on at the end, a      |
 * |      |                                                           | refusal or a step not sent yet; a step that was sent already,   |
 * |      |                                                           | or a new registration, waits for the person's tap (FL18)        |
 * | FL21 | the chat sign-in's consent page (P392)                    | its csrf value, only when every check of [AuthFlow.consentCsrf] |
 * |      |                                                           | holds; anything else: nothing is agreed to                      |
 */

/** One answer of the sign-in service, the ERP or chat (P392) to a step of the app's own sign-in: [body] when it was a JSON object, [html] when a 200 page. */
data class Page(val status: Int, val location: String?, val body: Map<String, Any?>?, val html: String? = null) {
    override fun toString(): String = "Page($status)" // a Location can hold a code: never printed
}

/** An invitation lasts at most 24 hours (the owner, 8804073): authentik's "Invalid invite" means a new approval. */
const val EXPIRED_APPROVAL = "The approval has expired. Ask your admin to approve again."

/** A refusal of the flow (contract section 4), with what the app does about it. */
enum class FlowRefusal(val sentence: String) {
    /** `APP_KEY_INVITATION_REFUSED`: stop; the person asks their admin for a new approval. */
    INVITATION("The sign-in service did not take this approval: it has run out, or your account already has a phone key (a new phone then needs the new-phone check, not a new sign-up). Ask your admin."),

    /** `APP_KEY_REFUSED`: the local key is deleted; the service deleted its copy; the invitation is spent. */
    KEY("The sign-in service did not accept this phone's key, so it was deleted. Ask your admin to approve your request again. If it happens again, this phone cannot hold the key."),

    /** `APP_KEY_SIGNIN_REFUSED`: the sign-up is offered again. */
    SIGN_IN("The sign-in service no longer accepts this phone's key. Ask for access again: your project manager and an admin approve a new key."),

    /** `APP_KEY_PROVIDER_REFUSED`: not reached by the app (a passkey made elsewhere); said plainly if it ever is. */
    PROVIDER("The sign-in service refused a key that was not made by this app. Ask your admin."),

    /** authentik's own "Invalid invite/invite not found": an unknown or used invitation. */
    INVITE_UNKNOWN(EXPIRED_APPROVAL),

    /** authentik's "No (allowed) MFA authenticator configured.": the person has no key the rule accepts. */
    NO_KEY("Your account has no key from this app yet. Ask for access again: your project manager and an admin approve a new key."),

    /** `APP_KEY_SUSPENDED` (P173, section 8): the key is kept; HR contacts the person. */
    SUSPENDED("Your sign-in is suspended for now. HR will contact you. Your key stays on this phone."), // the owner agreed, 8127023680; the MD's word is asked

    /** `APP_KEY_SESSION_REFUSED`: a second device's sign-in could not be limited and was ended: sign in again. */
    SESSION("The sign-in could not be finished and was ended. Sign in again."),

    /** Any other refusal: its own words follow. */
    OTHER("The sign-in service stopped the sign-in."),
    ;

    /** After these the person asks for access again from the start (the phone's key cannot sign in). */
    val signUpAgain: Boolean get() = this == SIGN_IN || this == NO_KEY
}

/** P392, FL21: whose consent the page must show: this attempt's own [state], and the signed-in person's [chatName] (without `@` and server). */
class ConsentFor(val state: String, val chatName: String) {
    override fun toString(): String = "ConsentFor(…)" // never printed
}

/** What one answer of the flow API asks the app to do. */
sealed interface Stage {
    /** FL8. */
    data object Identify : Stage

    /** FL2: make the key. [challengeText] is the challenge exactly as received, [challenge] its bytes. */
    class Register(
        val rpId: String,
        val userHandle: ByteArray,
        val userName: String,
        val challengeText: String,
        val challenge: ByteArray,
        val algorithms: List<Long>,
        val excluded: List<ByteArray>,
    ) : Stage

    /** FL4: send the attestation again. */
    data object Prompt : Stage

    /** FL9: sign. */
    class Validate(val rpId: String, val challenge: ByteArray, val allow: List<ByteArray>) : Stage

    /** FL17: a consent step of the provider's flow (the owner, b1b67a5: never ask for it; run the flow through). */
    data class Consent(val token: String?) : Stage

    /** FL5. */
    data class Redirect(val to: String) : Stage {
        override fun toString(): String = "Redirect(…)" // may hold a code: never printed
    }

    /** FL6: [text] is the service's own words (never a person's data). */
    data class Denied(val refusal: FlowRefusal, val text: String) : Stage

    /** FL7. */
    data class Rejected(val text: String) : Stage

    /** FL2, FL4, FL5, FL9, FL11: nothing the app can act on. [why]: the field that failed and its shape, never a value (FL2). */
    data class Unreadable(val component: String?, val why: String? = null) : Stage
}

/** Where one step of the app's own sign-in leads (FL12 to FL16). */
sealed interface Hop {
    data class Go(val address: String) : Hop {
        override fun toString(): String = "Go(…)" // may hold a code: never printed
    }

    data class Flow(val slug: String, val query: String) : Hop

    /** The return to the app, for `SignIn.checkReturn`. Never opened, never printed. */
    class Back(val link: String) : Hop {
        override fun toString(): String = "Back(…)"
    }

    data class Stop(val sentence: String) : Hop
}

object AuthFlow {
    const val IDENTIFY = "ak-stage-identification"
    const val WEBAUTHN = "ak-stage-authenticator-webauthn"
    const val PROMPT = "ak-stage-prompt"
    const val VALIDATE = "ak-stage-authenticator-validate"
    const val REDIRECT = "xak-flow-redirect"
    const val DENIED = "ak-stage-access-denied"
    const val CONSENT = "ak-stage-consent"

    /** The prompt step's two fields (contract section 2, step 3). */
    const val ATTESTATION_FIELD = "app_key_attestation_object"
    const val CLIENT_DATA_FIELD = "app_key_client_data"

    /** FL16: more steps than any real sign-in takes. */
    const val MOST_HOPS = 16

    const val NOT_BACK = "The sign-in did not come back to the app. Try again; if it stays, ask your admin."
    const val ELSEWHERE = "The sign-in tried to lead somewhere this app does not go, so it was stopped. Ask your admin."
    const val TOO_MANY = "The sign-in went round in circles, so it was stopped. Try again; if it stays, ask your admin."
    const val UNKNOWN_STEP = "The sign-in service asked for a step this app does not know, so it was stopped. Update the app, or ask your admin."

    /** FL1. Null for a slug that is not a plain flow name. */
    fun executor(signInBase: String, slug: String, query: String): String? {
        if (slug.length !in 1..100 || !slug.all { it in 'a'..'z' || it in '0'..'9' || it == '-' || it == '_' }) return null
        return signInBase + "/api/v3/flows/executor/" + slug + "/?query=" + URLEncoder.encode(query, "UTF-8")
    }

    /** FL1: the enrolment's query. */
    fun invitationQuery(invitation: Invitation): String = "itoken=" + invitation.token

    /** FL9's challenge: only the canonical form, as the app writes it back re-encoded there. */
    private fun bytes(value: Any?): ByteArray? {
        val text = value as? String ?: return null
        return decode(text, urlOnly = true)?.takeIf { WebAuthn.b64url(it) == text }
    }

    /** base64url, or standard base64 unless [urlOnly], with or without (correct) padding; never the two alphabets mixed. */
    private fun decode(text: String, urlOnly: Boolean = false): ByteArray? {
        val kind = alphabet(text)
        if (kind != "base64url" && (urlOnly || kind != "base64")) return null
        val body = text.trimEnd('=')
        val pad = text.length - body.length
        if (pad > 0 && (pad > 2 || text.length % 4 != 0)) return null
        return try {
            Base64.getUrlDecoder().decode(body.replace('+', '-').replace('/', '_'))
        } catch (e: IllegalArgumentException) {
            null
        }
    }

    private fun alphabet(text: String): String {
        val body = text.trimEnd('=')
        val url = body.any { it == '-' || it == '_' }
        val std = body.any { it == '+' || it == '/' }
        return when {
            body.any { !(it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it in "-_+/") } -> "other"
            url && std -> "mixed"
            std -> "base64"
            else -> "base64url"
        }
    }

    /** FL2: what a field looked like, for the one log line: its kind and length, never its value. */
    private fun shape(value: Any?): String = when (value) {
        null -> "missing"
        is String -> "${value.length} chars, padding ${if (value.endsWith('=')) "yes" else "no"}, alphabet ${alphabet(value)}"
        is List<*> -> "a list of ${value.size}"
        is Map<*, *> -> "an object"
        else -> "a ${value.javaClass.simpleName}"
    }

    /** The ids of excludeCredentials / allowCredentials (they only go to the key): any base64, extra fields ignored. */
    private fun ids(value: Any?): List<ByteArray>? {
        val list = (value ?: emptyList<Any>()) as? List<*> ?: return null
        return list.map { (it as? Map<*, *>)?.let { m -> (m["id"] as? String)?.let { decode(it) } } ?: return null }
    }

    private fun errors(body: Map<String, Any?>): String? {
        val all = body["response_errors"] as? Map<*, *> ?: return null
        val words = all.values.flatMap { v -> (v as? List<*> ?: listOf(v)).map { e -> ((e as? Map<*, *>)?.get("string") as? String) ?: e.toString() } }
        return words.joinToString("; ").take(300).ifEmpty { null }
    }

    /** FL6: the refusal behind an `error_message`. */
    fun refusal(message: String): FlowRefusal = when {
        message.startsWith("APP_KEY_INVITATION_REFUSED") -> FlowRefusal.INVITATION
        message.startsWith("APP_KEY_REFUSED") -> FlowRefusal.KEY
        message.startsWith("APP_KEY_SIGNIN_REFUSED") -> FlowRefusal.SIGN_IN
        message.startsWith("APP_KEY_PROVIDER_REFUSED") -> FlowRefusal.PROVIDER
        message.startsWith("APP_KEY_SUSPENDED") -> FlowRefusal.SUSPENDED
        message.startsWith("APP_KEY_SESSION_REFUSED") -> FlowRefusal.SESSION
        message.startsWith("Invalid invite") -> FlowRefusal.INVITE_UNKNOWN
        message.startsWith("No (allowed) MFA authenticator configured") -> FlowRefusal.NO_KEY
        else -> FlowRefusal.OTHER
    }

    /** FL2, FL4 to FL9, FL11: one answer of the flow API, as plain values (a JSON object as a Map, a list as a List). */
    fun stage(body: Map<String, Any?>?): Stage {
        if (body == null) return Stage.Unreadable(null)
        val component = body["component"] as? String
        errors(body)?.let { return Stage.Rejected(it) }
        return when (component) {
            IDENTIFY -> Stage.Identify
            WEBAUTHN -> register(body["registration"])
            PROMPT -> {
                val keys = (body["fields"] as? List<*>)?.mapNotNull { ((it as? Map<*, *>)?.get("field_key")) as? String }.orEmpty()
                // As the owner's reference: a prompt that lists its fields must list both; one that lists none is the step.
                if (keys.isEmpty() || (ATTESTATION_FIELD in keys && CLIENT_DATA_FIELD in keys)) Stage.Prompt else Stage.Unreadable(component)
            }
            VALIDATE -> validate(body["device_challenges"] as? List<*>) ?: Stage.Unreadable(component)
            CONSENT -> Stage.Consent((body["token"] as? String)?.takeIf { it.isNotEmpty() })
            REDIRECT -> (body["to"] as? String)?.takeIf { it.isNotEmpty() }?.let { Stage.Redirect(it) } ?: Stage.Unreadable(component)
            DENIED -> {
                val text = (body["error_message"] as? String).orEmpty().take(300)
                Stage.Denied(refusal(text), text)
            }
            else -> Stage.Unreadable(component)
        }
    }

    /**
     * FL2. authentik (2026.8, stages/authenticator_webauthn/stage.py) sends py_webauthn's `options_to_json_dict`:
     * unpadded base64url everywhere, user.id = the user's `uid` (a SHA-256 hex digest) as UTF-8, so exactly 64 bytes.
     * user.id stays at most 64 bytes: WebAuthn's limit (L3 5.4.3), which the platform enforces as well.
     */
    private fun register(registration: Any?): Stage {
        fun bad(field: String, value: Any?) = Stage.Unreadable(WEBAUTHN, "registration${if (field.isEmpty()) "" else "."}$field: ${shape(value)}")
        val options = registration as? Map<*, *> ?: return bad("", registration)
        val rpId = (options["rp"] as? Map<*, *>)?.get("id")
        val rp = rpId as? String ?: return bad("rp.id", rpId)
        val user = options["user"] as? Map<*, *> ?: return bad("user", options["user"])
        val handle = (user["id"] as? String)?.let { decode(it) }?.takeIf { it.size in 1..64 } ?: return bad("user.id", user["id"])
        val name = (user["name"] as? String)?.takeIf { it.isNotBlank() && it.length <= 254 } ?: return bad("user.name", user["name"])
        // The challenge goes back in the client data exactly as it came (contract: "as received"), so its text is kept.
        val challengeText = options["challenge"] as? String
        val challenge = challengeText?.let { decode(it, urlOnly = true) } ?: return bad("challenge", options["challenge"])
        // Whole numbers only (the contract's JSON): an algorithm sent as text is not one. An empty list is WebAuthn's
        // default (ES256 and RS256); a list with entries but no number among them is unreadable.
        val params = options["pubKeyCredParams"] as? List<*> ?: return bad("pubKeyCredParams", options["pubKeyCredParams"])
        val algorithms = params.mapNotNull { p -> when (val alg = (p as? Map<*, *>)?.get("alg")) { is Int -> alg.toLong(); is Long -> alg; else -> null } }
        if (params.isNotEmpty() && algorithms.isEmpty()) return bad("pubKeyCredParams", params)
        val excludedRaw = options["excludeCredentials"] ?: emptyList<Any>()
        val excludedList = excludedRaw as? List<*> ?: return bad("excludeCredentials", excludedRaw)
        val excluded = excludedList.mapIndexed { i, entry ->
            val id = (entry as? Map<*, *>)?.get("id")
            (id as? String)?.let { decode(it) }?.takeIf { it.isNotEmpty() } ?: return bad("excludeCredentials[$i].id", id)
        }
        return Stage.Register(rp, handle, name, challengeText, challenge, algorithms, excluded)
    }

    private fun validate(challenges: List<*>?): Stage.Validate? {
        val webauthn = challenges?.mapNotNull { it as? Map<*, *> }?.firstOrNull { it["device_class"] == "webauthn" } ?: return null
        val options = webauthn["challenge"] as? Map<*, *> ?: return null
        val rp = options["rpId"] as? String ?: return null
        val challenge = bytes(options["challenge"]) ?: return null
        val allow = ids(options["allowCredentials"]) ?: return null
        return Stage.Validate(rp, challenge, allow)
    }

    /** FL8. */
    fun identify(userName: String): Map<String, Any?> = mapOf("component" to IDENTIFY, "uid_field" to userName)

    /** FL17: the consent step answered with its own token, as authentik's page does. */
    fun consent(token: String?): Map<String, Any?> = if (token == null) mapOf("component" to CONSENT) else mapOf("component" to CONSENT, "token" to token)

    /** FL3. Null for a key whose client data the app did not write (never on this route). */
    fun registration(created: Created): Map<String, Any?>? {
        val clientData = created.clientDataJson ?: return null
        val id = WebAuthn.b64url(created.credentialId)
        return mapOf(
            "component" to WEBAUTHN,
            "response" to mapOf(
                "id" to id, "rawId" to id, "type" to "public-key",
                "response" to mapOf("clientDataJSON" to WebAuthn.b64url(clientData), "attestationObject" to WebAuthn.b64url(created.attestationObject), "transports" to listOf("internal")),
                "authenticatorAttachment" to "platform", "clientExtensionResults" to emptyMap<String, Any?>(),
            ),
        )
    }

    /** FL4: the very same bytes again. */
    fun prompt(created: Created): Map<String, Any?>? {
        val clientData = created.clientDataJson ?: return null
        return mapOf("component" to PROMPT, ATTESTATION_FIELD to WebAuthn.b64url(created.attestationObject), CLIENT_DATA_FIELD to WebAuthn.b64url(clientData))
    }

    /** FL10. K16c (the owner): the `userHandle` is always the enrolment's `user.id`; none is never sent. */
    fun signature(asserted: Asserted): Map<String, Any?>? {
        val clientData = asserted.clientDataJson ?: return null
        if (asserted.userHandle.isEmpty()) return null
        val id = WebAuthn.b64url(asserted.credentialId)
        return mapOf(
            "component" to VALIDATE,
            "webauthn" to mapOf(
                "id" to id, "rawId" to id, "type" to "public-key",
                "response" to mapOf(
                    "clientDataJSON" to WebAuthn.b64url(clientData), "authenticatorData" to WebAuthn.b64url(asserted.authenticatorData),
                    "signature" to WebAuthn.b64url(asserted.signature), "userHandle" to WebAuthn.b64url(asserted.userHandle),
                ),
            ),
        )
    }

    /**
     * FL12 to FL15: where an answer at [from] leads. [bases] are the two places the app goes itself (the ERP and the
     * sign-in service, each `scheme://host[:port]`); [signInBase] is the one whose `/if/flow/` pages are flows.
     */
    fun next(from: String, page: Page, returnAddress: String, bases: List<String>, signInBase: String): Hop {
        if (page.status !in 300..399 || page.location == null) return Hop.Stop(NOT_BACK)
        val to = try {
            URI(from).resolve(page.location.trim())
        } catch (e: URISyntaxException) {
            return Hop.Stop(ELSEWHERE)
        } catch (e: IllegalArgumentException) {
            return Hop.Stop(ELSEWHERE)
        }
        val address = to.toString()
        if (address.startsWith("$returnAddress?")) return Hop.Back(address)
        if (to.rawUserInfo != null || to.rawFragment != null || bases.none { same(to, it) }) return Hop.Stop(ELSEWHERE)
        val path = to.rawPath.orEmpty()
        if (same(to, signInBase) && path.startsWith("/if/flow/")) {
            val slug = path.removePrefix("/if/flow/").removeSuffix("/")
            if ('/' in slug || !path.endsWith("/")) return Hop.Stop(ELSEWHERE)
            return Hop.Flow(slug, to.rawQuery.orEmpty())
        }
        return Hop.Go(address)
    }

    /**
     * FL19: where a bodyless 3xx of the executor at [from] may lead: the same executor path on the sign-in host, or null.
     * authentik 2026.8 (flows/views/executor.py, `stage_ok`) answers a stage that passed, such as the invitation, with
     * `redirect_with_qs("authentik_api:flow-executor", ...)`, a plain 302 that a browser's fetch follows by itself.
     */
    fun executorRedirect(from: String, location: String?, signInBase: String): String? {
        if (location.isNullOrBlank()) return null
        val to = try {
            URI(from).resolve(location.trim())
        } catch (e: URISyntaxException) {
            return null
        } catch (e: IllegalArgumentException) {
            return null
        }
        val path = try {
            URI(from).rawPath
        } catch (e: URISyntaxException) {
            return null
        }
        if (to.rawUserInfo != null || to.rawFragment != null || !same(to, signInBase) || to.rawPath != path || !path.startsWith("/api/v3/flows/executor/")) return null
        return to.toString()
    }

    private val CONSENT_PATH = Regex("/consent/[0-9A-Za-z]{26}")
    private val STATE = Regex("[A-Za-z0-9._-]{16,512}")
    private val CSRF = Regex("[A-Za-z0-9_-]{1,256}")
    private val FORM = Regex("<form\\b[^>]*>", RegexOption.IGNORE_CASE)
    private val INPUT = Regex("<input\\b[^>]*>", RegexOption.IGNORE_CASE)
    private val ATTRIBUTE = Regex("([A-Za-z-]+)\\s*=\\s*\"([^\"]*)\"")

    private fun attributes(tag: String): Map<String, String> = ATTRIBUTE.findAll(tag).associate { it.groupValues[1].lowercase() to it.groupValues[2] }

    /**
     * FL21 (P392): the csrf value to post back to [at], or null: not the consent page of this very attempt, so nothing is
     * agreed to. Every check must hold: a 200 page at exactly [base] + `/consent/<its 26-letter id>`; this attempt's state
     * (the page's cancel link carries it) and this person's chat name on it; exactly one form `cloud-continue`, a POST with
     * no address of its own, holding one hidden `csrf` and no other field. The page's logout form carries a csrf too, and so
     * do the service's refusal pages at the same address: the value is read from inside that one form only.
     */
    fun consentCsrf(at: String, page: Page, base: String, whose: ConsentFor): String? {
        val html = page.html ?: return null
        val home = base.trimEnd('/')
        if (page.status != 200 || !at.startsWith(home) || !CONSENT_PATH.matches(at.substring(home.length))) return null
        if (!STATE.matches(whose.state) || whose.chatName.isBlank()) return null
        if (!Regex("[?;&]state=" + Regex.escape(whose.state) + "(?![A-Za-z0-9._%-])").containsMatchIn(html) || "@${whose.chatName}:" !in html) return null
        val form = FORM.findAll(html).filter { "cloud-continue" in it.value }.singleOrNull() ?: return null
        val of = attributes(form.value)
        if (of["id"] != "cloud-continue" || !of["method"].equals("POST", ignoreCase = true) || form.value.contains("action", ignoreCase = true)) return null
        val inside = html.substring(form.range.last + 1).let { rest -> rest.indexOf("</form>", ignoreCase = true).takeIf { it >= 0 }?.let { rest.substring(0, it) } } ?: return null
        if (FORM.containsMatchIn(inside)) return null
        val field = INPUT.findAll(inside).singleOrNull()?.let { attributes(it.value) } ?: return null
        if (field["type"] != "hidden" || field["name"] != "csrf") return null
        return field["value"]?.takeIf { CSRF.matches(it) }
    }

    private fun same(to: URI, base: String): Boolean = try {
        val b = URI(base)
        b.scheme == to.scheme && b.rawAuthority == to.rawAuthority
    } catch (e: URISyntaxException) {
        false
    }
}
