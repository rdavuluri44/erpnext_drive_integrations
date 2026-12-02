// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.net.URI
import java.net.URLDecoder

/** A single-use invitation of the sign-in service: its token and the flow it is for. */
class Invitation(val token: String, val flow: EnrolmentFlow) {
    init {
        require(TOKEN.matches(token)) { "an invitation token is 8 to 128 of A-Z a-z 0-9 _ -" }
    }

    override fun toString(): String = "Invitation(${flow.slug})" // never the token: it is a one-time secret

    private companion object {
        val TOKEN = Regex("[A-Za-z0-9_-]{8,128}")
    }
}

/**
 * The App Link the ERP hands out once (CONTRACT.md 5.6; custom_hr/API.md "Phone sign-up", step 4):
 * `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment` (or `erp-tablet-enrollment`).
 * The app takes `itoken` and `flow` from the fragment and nothing else: no address from the link is ever used, the
 * enrolment runs against the app's configured sign-in service. Never stored, logged or shown.
 */
object InviteLink {
    const val PATH = "/erp-mobile-invite"

    /** The invitation, or null for any link that is not exactly this form for [erpHost] (the app's configured ERP host). */
    fun parse(link: String, erpHost: String): Invitation? {
        val uri = runCatching { URI(link) }.getOrNull() ?: return null
        if (uri.scheme != "https" || uri.rawUserInfo != null || uri.port != -1) return null
        if (uri.host == null || !uri.host.equals(erpHost, ignoreCase = true)) return null
        if (uri.rawPath != PATH || uri.rawQuery != null) return null
        val fragment = uri.rawFragment ?: return null
        val fields = LinkedHashMap<String, String>()
        for (part in fragment.split('&')) {
            val eq = part.indexOf('=')
            if (eq <= 0) return null
            val name = part.substring(0, eq)
            val value = runCatching { URLDecoder.decode(part.substring(eq + 1), "UTF-8") }.getOrNull() ?: return null
            if (name in fields) return null
            fields[name] = value
        }
        if (fields.keys != setOf("itoken", "flow")) return null
        val flow = EnrolmentFlow.of(fields.getValue("flow")) ?: return null
        return runCatching { Invitation(fields.getValue("itoken"), flow) }.getOrNull()
    }
}
