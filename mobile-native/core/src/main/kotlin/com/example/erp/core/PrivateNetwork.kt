package com.example.erp.core

/*
 * The private network on the phone (b94, stage 1; our questions to the owner #225 3a-3g, not answered yet). The node itself is a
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
 *
 * Stage 3 (b108; the owner's answers to #225 3e, 3f, 3g and B71 not in yet, so every new switch is off or as before):
 *
 * | #   | Way in                                                      | Result                                              |
 * |-----|-------------------------------------------------------------|-----------------------------------------------------|
 * | PN13| pins (B74) from the company system                          | used                                                |
 * | PN14| pins only from the default or changed on this phone (test)  | none: a pin is never taken from anywhere else       |
 * | PN15| a pin that is not a SHA-256 in base64 (44 characters)       | the whole list refused (the setting's default: none) |
 * | PN16| on, library, signed in, unlocked, but no pins               | NO_PINS: never joined (nothing to check the tunnel by) |
 * | PN17| a key of the VERIFIED chain (the one the phone's trust rules | passes: the current or the next one (rotation: both |
 * |     | built for the name, never the certificates as sent) matches | are listed while the certificate changes, no gap)   |
 * | PN18| no key in the chain matches, an empty chain, or no pins     | refused: the connection fails as unsafe (fail closed) |
 * | PN19| not joined, the fallback (B73) yes (the default)            | the normal route, and This phone says so           |
 * | PN20| not joined, the fallback no, signed in                      | the server's calls held (no connection; unsent work |
 * |     |                                                             | stays and goes by itself), except sign-in, start,   |
 * |     |                                                             | join, and the app's own update (PN25)               |
 * | PN21| signed out, or the setting off                              | never held: sign-in uses the public address (3f)    |
 * | PN22| This phone's row                                            | Off / Joining / On / Not joined, with a fixed line  |
 * | PN23| `pn_join` refused with one of the server's codes            | the app's own sentence for that code; else FAILED;  |
 * |     |                                                             | a phone's clock ahead (P311): the server's sentence |
 * | PN24| the join is a signed decision: no fingerprint yet, or one   | nothing sent / not sent again: This phone offers    |
 * |     | used, expired or too old                                    | "Join", one fingerprint, a new request ID           |
 * | PN25| not joined, the fallback no, signed in, the app's own update | not held: GET of [SelfUpdate.PATH], exactly that     |
 * |     | ([publicFile])                                              | method and address; every other one stays held       |
 */
object PrivateNetwork {
    enum class Want { OFF, NOT_IN_BUILD, NO_PINS, JOIN }

    /** PN1-PN4, PN16. [library]: this build carries the node library; [pinned]: the company system sent at least one pin. */
    fun want(on: Boolean, library: Boolean, signedIn: Boolean, unlocked: Boolean, pinned: Boolean): Want = when {
        !on -> Want.OFF
        !library -> Want.NOT_IN_BUILD
        !signedIn || !unlocked -> Want.OFF
        !pinned -> Want.NO_PINS
        else -> Want.JOIN
    }

    /**
     * PN13, PN14: the pins in use, only as the company system sent them in `bootstrap` → `settings`.
     * OWNER-AGENT: the setting's name `private_network_pins` and its form (base64 SHA-256 of a certificate's public key,
     * current and next) are our proposal; the owner's answer to #225 3e decides them and which certificate is pinned.
     */
    fun pins(settings: AppSettings): List<String> =
        if (settings.source(AppSettings.PRIVATE_NETWORK_PINS) == SettingSource.SERVER) settings.privateNetworkPins else emptyList()

    /** PN15: one pin, the base64 SHA-256 of a public key (SubjectPublicKeyInfo), as `network_security.xml` writes them. */
    fun pinOk(pin: String): Boolean =
        pin.length == 44 && try {
            java.util.Base64.getDecoder().decode(pin).size == 32
        } catch (e: IllegalArgumentException) {
            false
        }

    /**
     * PN17, PN18: true only when the public key of a certificate of [chain] (each the SubjectPublicKeyInfo bytes) hashes
     * to one of [pins]. [chain] must be the verified chain (the app's `PrivateLink.pinned` passes the one the phone's
     * trust rules built), never the certificates as sent: an extra certificate added to a sent chain proves nothing. Any match passes, so the next key listed beside the current one takes over without a gap.
     */
    fun pinned(pins: List<String>, chain: List<ByteArray>): Boolean {
        if (pins.isEmpty()) return false
        val sha = java.security.MessageDigest.getInstance("SHA-256")
        return chain.any { java.util.Base64.getEncoder().encodeToString(sha.digest(it)) in pins }
    }

    /**
     * The calls that may still use the public address while the node is not joined and the fallback is no (PN20): the
     * sign-in's own steps, the start answer (it carries these settings) and the join itself. Every other server call is held.
     * OWNER-AGENT: which calls stay on the public address until it is switched off (#225 3f).
     */
    fun publicAlways(method: String): Boolean = method in setOf(SignIn.AUTHORISE, SignIn.TOKEN, SignIn.REVOKE, SignIn.BOOTSTRAP, JOIN_CALL)

    /**
     * PN19-PN21: whether a call of [method] to the server is held because the node does not carry it. [method] null: an
     * address outside `/api/method/` (a page, a file): held too; the sign-in's own pages and the app's update file
     * ([publicFile]) are exempt by their caller.
     * OWNER-AGENT: this is enforced on the phone only; for the switch-on, the server or its gateway should also refuse
     * every call but the sign-in's from phones that must use the private network (#225 3f, rule 4).
     */
    fun held(on: Boolean, fallback: Boolean, signedIn: Boolean, joined: Boolean, method: String?): Boolean =
        on && !fallback && signedIn && !joined && (method == null || !publicAlways(method))

    /**
     * PN25 (the owner, 25 Dec 2026; the MD, 26 Dec 2026): the one file a phone that has not joined may load over the public
     * address, the app's own new release. [verb] exactly GET and the address exactly [SelfUpdate.PATH] as it is sent: compared
     * undecoded, with no query, so nothing that only looks like it passes. The file is public, the request carries no
     * sign-in token, and every check of the file stays. Null [verb]: the caller named none, held.
     */
    fun publicFile(verb: String?, address: java.net.URI): Boolean =
        verb == "GET" && address.rawPath == SelfUpdate.PATH && address.rawQuery == null && address.rawFragment == null && address.rawUserInfo == null

    /** PN22: the four states of This phone's row. */
    enum class Status(val words: String) { OFF("Off"), JOINING("Joining"), ON("On"), NOT_JOINED("Not joined") }

    /** PN22: the row's line. [why]: the last reason it is not joined (one of the fixed sentences), or null. */
    fun line(status: Status, why: String?, fallback: Boolean): String = when (status) {
        Status.OFF -> OFF_LINE
        Status.JOINING -> CONNECTING
        Status.ON -> CONNECTED
        Status.NOT_JOINED -> listOfNotNull(why, if (fallback) FALLBACK_LINE else HELD_LINE).joinToString(" ")
    }

    /** One `pn_join` answer: a single-use, short-lived join key (proposed to the owner, #225 3c). */
    data class Join(val key: String, val controlUrl: String, val serverAddress: String, val expiresInS: Int) {
        override fun toString() = "Join(key=<hidden>, controlUrl=$controlUrl, serverAddress=$serverAddress, expiresInS=$expiresInS)"
    }

    /**
     * The call that gives the join key, as the signed-in person: a signed decision (core [SignedDecision], never sent
     * again), POST `{"request_id": ...}`, the answer under `message` (`key`, `control_url`, `server_address`,
     * `expires_in`, never past the sign-in's end). Built on the server side ahead of the owner's merge (b108).
     */
    const val JOIN_CALL = "erpnext_drive_integrations.custom_hr.api.pn_join"

    /** PN24: the join's body, a new request ID every time (a signature counts once). */
    fun joinArgs(requestId: String): Map<String, String?> = mapOf("request_id" to requestId)

    /** PN24: the fingerprint question's words for a join. */
    const val JOIN_WHAT = "Allow this phone to join the company network"

    /** PN24: the app's own answer when no fingerprint was given for a join yet (nothing was sent). */
    const val ASK_CODE = "join_needs_fingerprint"

    /**
     * PN24: whether This phone offers "Join" after a join that did not succeed. A signature counts once, so every new try
     * needs a new fingerprint (the app never asks by itself and never resends); not offered where a new try cannot help
     * (switched off, not allowed, the key or the account stopped, the sign-in ended: those need the admin or a sign-in).
     */
    fun asks(reply: Reply): Boolean {
        val answer = reply as? Reply.Answer
        val code = answer?.fields?.get("code")
        return code !in NO_POINT && !(answer?.status == 401 && code == null)
    }

    private val NO_POINT = setOf(
        "private_network_off", "phone_only", "key_suspended", "private_network_not_allowed", "account_disabled", "signature_invalid",
        "signature_mismatch", "sign_in_ending", "too_many_joins",
    )

    /**
     * PN24: the join call only right after the person's fingerprint for it ([armedFor] is the armed question's words);
     * otherwise nothing is sent and the app's own [ASK_CODE] answers.
     */
    fun joinOrAsk(armedFor: String?, call: () -> Reply): Reply =
        if (armedFor == JOIN_WHAT) call() else Reply.Answer(428, fields = mapOf("code" to ASK_CODE))

    /**
     * PN23: a refused `pn_join`, in the app's own words for each of the server's codes; anything else (no answer, a code
     * the app does not know) is [FAILED]. The server's own sentence only for a phone's clock that is ahead (P311), as on
     * every page that signs: a new fingerprint alone does not help there.
     */
    fun refusal(reply: Reply): String {
        val refused = (reply as? Reply.Answer)?.takeIf { it.status >= 400 }
        if (refused != null && SignedDecision.clockAhead(refused.fields)) readable(refused.message)?.let { return it }
        val code = refused?.fields?.get("code")
        return when (code) {
            "private_network_off" -> REFUSED_OFF
            "phone_only" -> REFUSED_PHONE_ONLY
            "key_suspended" -> REFUSED_KEY_SUSPENDED
            "private_network_not_allowed" -> REFUSED_NOT_ALLOWED
            "too_many_joins" -> REFUSED_TOO_MANY
            "control_unavailable" -> REFUSED_CONTROL
            "send_only" -> REFUSED_SEND_ONLY
            "account_disabled" -> REFUSED_DISABLED
            ASK_CODE -> ASK_LINE
            "signature_needed", "signature_expired", "signature_used", "decision_too_old" -> REFUSED_SIGN_AGAIN
            "signature_invalid", "signature_mismatch", SignedDecision.NOT_SIGNED_CODE -> REFUSED_SIGNATURE
            "key_check_unavailable" -> REFUSED_KEY_CHECK
            "sign_in_ending" -> REFUSED_SIGN_IN_ENDING
            else -> if ((reply as? Reply.Answer)?.status == 401) REFUSED_SIGNED_OUT else FAILED
        }
    }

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
    const val NOT_IN_BUILD_LINE = "The secure connection is not in this version of the app yet."
    const val FAILED = "Could not connect securely."
    const val NO_PINS_LINE = "The company system has not sent this phone what it needs to check the company network yet."
    const val OFF_LINE = "The app connects the normal way."
    const val FALLBACK_LINE = "Until then the app uses the normal connection."
    const val REFUSED_OFF = "The company network is not switched on for phones yet."
    const val REFUSED_PHONE_ONLY = "Only your key phone can join the company network."
    const val REFUSED_KEY_SUSPENDED = "Your sign-in key is paused, so this phone cannot join the company network. HR will contact you." // the owner agreed, 8127023680; the MD's word is asked
    const val REFUSED_NOT_ALLOWED = "The company network is not open to your role. Ask your admin if you need it."
    const val REFUSED_TOO_MANY = "This phone asked to join the company network too often today. Try again tomorrow."
    const val REFUSED_CONTROL = "The company network is not answering right now. Tap Join below to try again later."
    const val REFUSED_SEND_ONLY = "The company network can be joined only while the app is open. Tap Join below."
    const val REFUSED_DISABLED = "Your account is switched off, so this phone cannot join the company network. Ask your admin."
    const val REFUSED_SIGNED_OUT = "Your sign-in has ended, so this phone cannot join the company network. Sign in again."
    const val ASK_LINE = "Tap Join below and confirm with your fingerprint to join the company network."
    const val REFUSED_SIGN_AGAIN = "Joining the company network needs your fingerprint again. Tap Join below."
    const val REFUSED_SIGNATURE = "This phone's key could not confirm the join. Ask your admin."
    const val REFUSED_KEY_CHECK = "The company system cannot check your key right now. Tap Join below to try again in a moment."
    const val REFUSED_SIGN_IN_ENDING = "Your sign-in is about to end, so this phone cannot join the company network now. Sign in again."
    const val HELD_LINE = "No connection through the company network yet. Unsent work stays on this phone and is sent by itself once connected."
}
