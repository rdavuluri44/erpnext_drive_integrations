// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.io.IOException

/** The ERP the app is built for (its own configuration only). */
class ErpService(address: String) {
    private val checked = SignInService(address)
    val host: String get() = checked.rpId

    fun url(path: String): String = checked.url(path)
}

/** The sign-up states (custom_hr/API.md, "Phone sign-up", `status`). */
enum class SignupState(val wire: String) {
    PENDING_IDENTITY("pending_identity"),
    IDENTITY_CONFIRMED("identity_confirmed"),
    APPROVED("approved"),
    ENROLLED("enrolled"),
    REFUSED("refused"),
    EXPIRED("expired"),
    ;

    companion object {
        fun of(text: String?): SignupState? = entries.firstOrNull { it.wire == text }
    }
}

class SignupRequest(
    val email: String,
    val mobile: String,
    val firstName: String,
    val surname: String?,
    /** `data:image/jpeg;base64,...` (or png, webp), below 3 MB, at least 100 pixels a side. */
    val photo: String,
    /** The version of the confirmation text the person confirmed with their fingerprint. */
    val confirmationVersion: String,
)

class SignupStarted(val signupId: String, val checkCode: String, val state: SignupState, val expiresAt: String, val repeated: Boolean)

/** [invitation] is there once, in the first answer in state `approved`: run the enrolment at once, never store it. */
class SignupStatus(val signupId: String, val state: SignupState, val checkCode: String?, val expiresAt: String?, val invitation: Invitation?)

/** A refusal: [code] as listed in the API page (for example `rate_limited`, `not_found`), [status] the HTTP status. */
class SignupRefused(val code: String?, val status: Int) : Exception("sign-up refused: " + (code ?: "HTTP $status"))

class SignupNoAnswer(why: String) : Exception(why)

/**
 * The two open sign-up calls (`phone_app.mobile_signup.request` and `status`): plain POSTs with a JSON body, no
 * cookie, no CSRF token, no Bearer header.
 */
class SignupClient(private val http: Http, private val erp: ErpService) {
    fun request(form: SignupRequest, installId: String, requestId: String = newRequestId()): SignupStarted {
        require(INSTALL_ID.matches(installId)) { "an install ID is 32 to 128 of A-Z a-z 0-9 _ -" }
        require(REQUEST_ID.matches(requestId)) { "a request ID is 16 to 80 of A-Z a-z 0-9 _ -" }
        val body = linkedMapOf<String, Any?>(
            "email" to form.email,
            "mobile" to form.mobile,
            "first_name" to form.firstName,
            "photo" to form.photo,
            "install_id" to installId,
            "confirmation_version" to form.confirmationVersion,
            "request_id" to requestId,
        )
        form.surname?.let { body["surname"] = it }
        val answer = call("request", body)
        val state = SignupState.of(answer.text("state")) ?: throw SignupNoAnswer("an unknown state")
        return SignupStarted(
            answer.text("signup_id") ?: throw SignupNoAnswer("no signup_id"),
            answer.text("check_code") ?: throw SignupNoAnswer("no check_code"),
            state,
            answer.text("expires_at").orEmpty(),
            answer["repeated"] == true,
        )
    }

    fun status(signupId: String, installId: String): SignupStatus {
        val answer = call("status", linkedMapOf("signup_id" to signupId, "install_id" to installId))
        val state = SignupState.of(answer.text("state")) ?: throw SignupNoAnswer("an unknown state")
        // The link is taken apart here, against the app's own ERP host; a link of any other form is ignored.
        val invitation = answer.text("invitation_url")?.let { InviteLink.parse(it, erp.host) }
        return SignupStatus(answer.text("signup_id") ?: signupId, state, answer.text("check_code"), answer.text("expires_at"), invitation)
    }

    private fun call(name: String, body: Map<String, Any?>): Map<String, Any?> {
        val response = try {
            http.send(
                HttpRequest(
                    "POST", erp.url("/api/method/erpnext_drive_integrations.phone_app.mobile_signup.$name"),
                    mapOf("Accept" to "application/json", "Content-Type" to "application/json"),
                    Json.write(body).toByteArray(Charsets.UTF_8),
                ),
            )
        } catch (e: IOException) {
            throw SignupNoAnswer("no connection to the ERP")
        }
        val json = runCatching { Json.obj(response.text) }.getOrNull()
        if (response.status != 200) {
            if (json == null && response.status >= 500) throw SignupNoAnswer("the ERP failed (HTTP ${response.status})")
            throw SignupRefused(json?.text("code"), response.status)
        }
        return json?.objOrNull("message") ?: throw SignupNoAnswer("an answer without a message")
    }

    companion object {
        private val INSTALL_ID = Regex("[A-Za-z0-9_-]{32,128}")
        private val REQUEST_ID = Regex("[A-Za-z0-9_-]{16,80}")

        /** Made once, at the app's first start, kept in private storage, never shown (32 random bytes, base64url). */
        fun newInstallId(): String = B64Url.encode(randomBytes(32))

        fun newRequestId(): String = B64Url.encode(randomBytes(18))
    }
}
