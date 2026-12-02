// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests of the app-key reference (P82): the ERP's open sign-up calls. Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class SignupTest {
    private val erp = ErpService("${HTTPS}erp.example.test")
    private val install = SignupClient.newInstallId()
    private val path = "${HTTPS}erp.example.test/api/method/erpnext_drive_integrations.phone_app.mobile_signup."
    private var answer: HttpResponse = json(200, mapOf("message" to mapOf("signup_id" to "S".repeat(48), "check_code" to "123456", "state" to "pending_identity", "expires_at" to "2026-12-05T10:00:00Z")))
    private val http = FakeHttp { answer }
    private val form = SignupRequest("person@example.test", "+91 98765 43210", "Asha", null, "data:image/jpeg;base64,AAAA", "sop-3")

    @Test
    fun `request is a plain POST with a JSON body, no cookie, no Bearer`() {
        val started = SignupClient(http, erp).request(form, install, "req-0123456789abcdef")
        val r = http.requests.single()
        assertEquals("POST", r.method)
        assertEquals(path + "request", r.url)
        assertEquals(setOf("Accept", "Content-Type"), r.headers.keys)
        assertEquals(
            mapOf("email" to "person@example.test", "mobile" to "+91 98765 43210", "first_name" to "Asha", "photo" to "data:image/jpeg;base64,AAAA", "install_id" to install, "confirmation_version" to "sop-3", "request_id" to "req-0123456789abcdef"),
            r.jsonBody(),
        )
        assertEquals("123456", started.checkCode)
        assertEquals(SignupState.PENDING_IDENTITY, started.state)
        assertEquals(48, started.signupId.length)
    }

    @Test
    fun `the install ID and request ID are of the API's form`() {
        assertTrue(Regex("[A-Za-z0-9_-]{32,128}").matches(SignupClient.newInstallId()))
        assertTrue(Regex("[A-Za-z0-9_-]{16,80}").matches(SignupClient.newRequestId()))
        assertThrows(IllegalArgumentException::class.java) { SignupClient(http, erp).request(form, "short") }
        assertThrows(IllegalArgumentException::class.java) { SignupClient(http, erp).request(form, install, "bad id with spaces!") }
        assertTrue(http.requests.isEmpty())
    }

    @Test
    fun `a refusal carries its code`() {
        answer = json(417, mapOf("exc_type" to "ValidationError", "code" to "rate_limited", "_server_messages" to "[]"))
        val refused = assertThrows(SignupRefused::class.java) { SignupClient(http, erp).request(form, install) }
        assertEquals("rate_limited", refused.code)
        assertEquals(417, refused.status)
        answer = json(404, mapOf("code" to "not_found"))
        assertEquals("not_found", assertThrows(SignupRefused::class.java) { SignupClient(http, erp).status("S".repeat(48), install) }.code)
        answer = HttpResponse(502, emptyMap(), "<html>".toByteArray())
        assertThrows(SignupNoAnswer::class.java) { SignupClient(http, erp).status("S".repeat(48), install) }
    }

    @Test
    fun `status hands the invitation once, read against the app's own ERP host`() {
        answer = json(200, mapOf("message" to mapOf("signup_id" to "S".repeat(48), "state" to "approved", "check_code" to "123456", "expires_at" to "2026-12-03T10:00:00Z",
            "invitation_url" to "${HTTPS}erp.example.test/erp-mobile-invite#itoken=0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b&flow=erp-mobile-enrollment")))
        val status = SignupClient(http, erp).status("S".repeat(48), install)
        assertEquals(path + "status", http.requests.single().url)
        assertEquals(mapOf("signup_id" to "S".repeat(48), "install_id" to install), http.requests.single().jsonBody())
        assertEquals(SignupState.APPROVED, status.state)
        assertEquals("0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b", status.invitation!!.token)
        assertEquals(EnrolmentFlow.PHONE, status.invitation!!.flow)

        // A link for another host is not used.
        answer = json(200, mapOf("message" to mapOf("signup_id" to "S".repeat(48), "state" to "approved",
            "invitation_url" to "${HTTPS}evil.example.test/erp-mobile-invite#itoken=0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b&flow=erp-mobile-enrollment")))
        assertNull(SignupClient(http, erp).status("S".repeat(48), install).invitation)

        for ((wire, state) in listOf("identity_confirmed" to SignupState.IDENTITY_CONFIRMED, "enrolled" to SignupState.ENROLLED, "refused" to SignupState.REFUSED, "expired" to SignupState.EXPIRED)) {
            answer = json(200, mapOf("message" to mapOf("signup_id" to "S".repeat(48), "state" to wire)))
            assertEquals(state, SignupClient(http, erp).status("S".repeat(48), install).state)
        }
        answer = json(200, mapOf("message" to mapOf("signup_id" to "S".repeat(48), "state" to "something_new")))
        assertThrows(SignupNoAnswer::class.java) { SignupClient(http, erp).status("S".repeat(48), install) }
    }
}
