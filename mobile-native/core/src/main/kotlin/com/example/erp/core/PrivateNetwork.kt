package com.example.erp.core

/*
 * The private network on the phone (b94, stage 1; plans native-app-private-network-feasibility-2026-12-07 and
 * native-app-tsnet-vetting-2026-12-08; our questions to the owner #225 3a-3g, not answered yet). The node itself is a
 * userspace node inside the app (no VPN, nothing changed for other apps); the app's own HTTPS goes through it to the
 * server's private address, with TLS and its certificate checks unchanged inside the tunnel.
 *
 * Path table (one test per row in PrivateNetworkTest):
 *
 * | #   | Way in                                                      | Result                                              |
 * |-----|-------------------------------------------------------------|-----------------------------------------------------|
 * | PN1 | the setting `private_network` is no (the default)           | OFF: nothing is asked, joined or routed; as before  |
 * | PN2 | yes, but this build carries no node library                 | NOT_IN_BUILD: as before, one quiet line on This phone |
 * | PN3 | yes, with the library, signed out or locked                 | OFF (a locked app holds no node: its key is sealed) |
 * | PN4 | yes, library, signed in and unlocked                        | JOIN                                                |
 * | PN5 | `pn_join` answered whole                                    | the join: key, control server, private address      |
 * | PN6 | the control server not https, or with a path, user or query | refused (null): never joined                        |
 * | PN7 | the private address outside 100.64.0.0/10, or no port       | refused                                             |
 * | PN8 | the key empty, too long, or with other characters           | refused                                             |
 * | PN9 | `expires_in` missing, 0, past an hour, or not a number      | refused                                             |
 * | PN10| an answer that is not a 200 (a refusal, no connection)      | null: not joined; the app works as before           |
 * | PN11| the server's own address                                    | the one target the tunnel allows: "host:443"        |
 * | PN12| the words shown                                             | fixed sentences, never the server's or the library's |
 */
object PrivateNetwork {
    enum class Want { OFF, NOT_IN_BUILD, JOIN }

    /** PN1-PN4. [library]: this build carries the node library. */
    fun want(on: Boolean, library: Boolean, signedIn: Boolean, unlocked: Boolean): Want = when {
        !on -> Want.OFF
        !library -> Want.NOT_IN_BUILD
        !signedIn || !unlocked -> Want.OFF
        else -> Want.JOIN
    }

    /** One `pn_join` answer: a single-use, short-lived join key (proposed to the owner, #225 3c). */
    data class Join(val key: String, val controlUrl: String, val serverAddress: String, val expiresInS: Int) {
        override fun toString() = "Join(key=<hidden>, controlUrl=$controlUrl, serverAddress=$serverAddress, expiresInS=$expiresInS)"
    }

    /** The call that gives the join key, as the signed-in person (our proposal; a test-only stand-in on our machine). */
    const val JOIN_CALL = "pn_join"

    private val KEY = Regex("[A-Za-z0-9_-]{16,200}")
    private val ADDRESS = Regex("(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3}):(\\d{1,5})")

    /** PN5-PN10: read strictly; anything else is null (not joined). */
    fun read(reply: Reply): Join? {
        if (reply !is Reply.Answer || reply.status != 200) return null
        val f = reply.fields
        val key = f["key"]?.takeIf { KEY.matches(it) } ?: return null
        val control = f["control_url"]?.takeIf(::controlOk) ?: return null
        val address = f["server_address"]?.takeIf(::privateAddress) ?: return null
        val expires = f["expires_in"]?.toIntOrNull()?.takeIf { it in 1..3600 } ?: return null
        return Join(key, control, address, expires)
    }

    private fun controlOk(url: String): Boolean {
        val uri = runCatching { java.net.URI(url) }.getOrNull() ?: return false
        return uri.scheme == "https" && !uri.host.isNullOrEmpty() && uri.rawUserInfo == null && uri.rawQuery == null &&
            uri.rawFragment == null && uri.rawPath.orEmpty().trim('/').isEmpty()
    }

    /** PN7: an IPv4 address in the private network's range (100.64.0.0/10) and a port. */
    fun privateAddress(text: String): Boolean {
        val m = ADDRESS.matchEntire(text) ?: return false
        val parts = m.groupValues.drop(1).map { it.toInt() }
        if (parts.take(4).any { it > 255 } || parts[4] !in 1..65535) return false
        return parts[0] == 100 && parts[1] in 64..127
    }

    /** PN11: what the app connects to through the tunnel (the server's own name, so TLS checks that name). */
    fun target(serverHost: String): String = "$serverHost:443"

    /** PN12. */
    const val CONNECTING = "Connecting securely…"
    const val CONNECTED = "Connected securely."
    const val NOT_IN_BUILD_LINE = "The secure connection is not in this version of the app yet. The app works as before."
    const val FAILED = "Could not connect securely. The app keeps working as before and tries again by itself."
}
