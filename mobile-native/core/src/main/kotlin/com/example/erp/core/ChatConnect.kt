package com.example.erp.core

import java.net.URI
import java.net.URLDecoder
import java.security.MessageDigest
import java.util.Base64

/*
 * The real chat's connection, free of Android and of the chat library (plan of 6 Dec 2026): whom the chat connection
 * trusts (the owner's CH3 decision of 6 Dec), when chat may run on this phone, the rules of the chat sign-in (PKCE at
 * the chat sign-in service, through the library's own OAuth round) and the chat session kept in the safe. The library
 * (matrix-rust-sdk's Kotlin bindings) is touched only by the app's `MatrixChat.kt`; the tests here need neither.
 *
 * Path table: every way in and out, each with its test (ChatConnectTest unless it says ChatLinkTest or AccountTest,
 * which play the same row with the app's own parts: the safe, the store folder, the wipe).
 *
 * | #   | Case                                                               | What happens                                                    | Test |
 * |-----|--------------------------------------------------------------------|-----------------------------------------------------------------|------|
 * | C1  | The chat server's roots as bundled                                 | exactly ISRG Root YR, X1, X2, YE by SHA-256; the phone's own    | c01; ChatLinkTest.c01 |
 * |     |                                                                    | store is off for chat                                           | |
 * | C2  | A root missing, changed, or one more                               | "Chat cannot connect safely. Update the app."; nothing opened   | c02; ChatLinkTest.c02 |
 * | C3  | `chat` not in the person's `modules`                               | no Chat place                                                   | c03 |
 * | C4  | No chat name for the person yet (C5)                               | "Your chat name is not set yet. Ask the admin."                 | c04 |
 * | C5  | A phone without 64-bit ARM (chat left out there first)             | "Chat needs a newer phone."                                     | c05 |
 * | C6  | The app locked (also while chat is open)                           | nothing readable; the client is closed until the fingerprint    | c06; ChatLinkTest.c06 |
 * | C7  | Past the offline hours (B46)                                       | nothing shown, the client not started; what waits stays         | c07; ChatLinkTest.c07 |
 * | C8  | No chat session; a sign-in this build may do                       | "Sign in to chat"                                               | c08 |
 * | C9  | No chat session; a build without the chat sign-in's values         | NOT_SET_UP: "Chat is not set up for this app. Tell the admin." | c09 |
 * | C10 | The chat server ended the chat sign-in (renewal refused)           | "Chat sign-in ended." and "Sign in to chat again"; chat wiped,  | c10; ChatLinkTest.c10 |
 * |     |                                                                    | the rest of the app untouched                                   | |
 * | C11 | The safe could not keep a renewed chat session (storage full)      | "Phone storage is full. Chat is paused."; nothing in the clear  | c11; ChatLinkTest.c11 |
 * | C12 | The sign-in address the library made                               | believed only as https at the chat sign-in host, with `code`,   | c12 |
 * |     |                                                                    | S256 and a 43-letter challenge, a state, this app's client and  | |
 * |     |                                                                    | return, exactly the two chat scopes, and no secret in it        | |
 * | C13 | A return: wrong or replayed state, another scheme, host or path,   | refused; nothing is handed to the library                       | c13 |
 * |     | a name twice, a fragment with anything in it, no code, another     | (the chat sign-in service ends every return with an empty "#")  | |
 * |     | `iss`                                                              |                                                                 | |
 * | C14 | A return more than 10 minutes after the start                      | refused                                                         | c14 |
 * | C15 | The chat sign-in service reports a problem in the return           | "could not be opened" for a refusal, else "reported a problem"  | c15 |
 * | C16 | The chat session read back from the safe                           | every part or nothing: a damaged one is no session (sign in to  | c16 |
 * |     |                                                                    | chat again), never half of one                                  | |
 * | C17 | Everything in place                                                | chat runs                                                       | c17 |
 * | C18 | The return link                                                    | only https (an App Link on the ERP's host, the owner C2); never a     | c18 |
 * |     |                                                                    | private scheme, in no build (any app could claim one)           | |
 * | C19 | Sign-out, another person, the key erased, the server ending the   | the store folder deleted, the session and the store's key gone  | AccountTest.chat*; ChatLinkTest.c19 |
 * |     | ERP sign-in                                                        | from the safe; a clock-decided ending keeps chat (rule 7)       | |
 * | C20 | The store's key                                                    | 32 random bytes made once at the first chat sign-in, only in    | ChatLinkTest.c20 |
 * |     |                                                                    | the safe; a folder without its key is deleted first             | |
 * | C21 | The phone's alert address (new, or chat started)                   | registered with the chat server while chat runs                 | ChatLinkTest.c21; MatrixChatTest.c21 |
 * | C22 | The library refused the chat server's certificate                  | "Chat cannot connect safely. Update the app."; only for its     | c22 |
 * |     |                                                                    | dates: the wrong-clock sentence; any other failure: nothing     | |
 * | C23 | The start answer's `chat_name` (S3, CH-T2)                         | the person's chat name; null, blank or absent: none (C4)        | c23 |
 * | C24 | Chat wiped (C10, C19) with the safe open                           | the session read first; then, best effort and off the wipe's    | c24; ChatLinkTest.c24; AccountTest.chat* |
 * |     |                                                                    | thread, the pusher removed and the chat sign-in ended. Not at   | |
 * |     |                                                                    | the key's erasure (five misses, or a new fingerprint on the     | |
 * |     |                                                                    | phone): the safe is empty by then                               | |
 * | C25 | Chat wiped while the app is locked                                 | nothing sent (the session cannot be read); a push that still    | ChatLinkTest.c24; AlertCenterTest.c26 |
 * |     |                                                                    | comes is dropped (C26)                                          | |
 * | C26 | A chat push: signed out, a sign-out due, no key, chat not signed   | nothing shown, nothing kept                                     | AlertCenterTest.c26 |
 * |     | in here, or not exactly the chat sender's shape                    |                                                                 | AlertsTest |
 * | C27 | A build without the alert gateway's values                         | no pusher; chat works as before                                 | MatrixChatTest.c27 |
 * | C28 | The start answer says the person has no chat name any more         | chat is wiped; only when `chat_name` is there and empty: a      | c28 |
 * |     |                                                                    | missing key is "not known" and changes nothing                  | |
 * | C29 | A chat sign-in that ends after a wipe, or for another person or    | nothing kept, no other store touched; that session is ended at  | c29; ChatLinkTest.aLate* |
 * |     | another chat name                                                  | the chat server                                                 | |
 */

/** The chat connection trusts only these roots (owner, CH3, 6 Dec 2026), and never the phone's own store. */
object ChatTrust {
    /**
     * Raw resource name to the certificate's SHA-256, as Let's Encrypt publishes them (ISRG CP/CPS v6.3, section 1.3.1).
     * YR and X1 are used today, X2 and YE are the backups. The files come from letsencrypt.org/certificates.
     */
    val ROOTS: Map<String, String> = linkedMapOf(
        "chat_root_isrg_yr" to "e57b7e6f150c419102e8d5c055729ff967b9d1a829bf00cec89ca604ebf4a86f",
        "chat_root_isrg_x1" to "96bcec06264976f37460779acf28c5a7cfe8a3c0aae11a8ffcee05c0bddf08c6",
        "chat_root_isrg_x2" to "69729b8e15a86efc177a57afb7171dfc64add28c2fca8cf1507e34453ccb1470",
        "chat_root_isrg_ye" to "e14ffcad5b0025731006caa43a121a22d8e9700f4fb9cf852f02a708aa5d5666",
    )

    /** The library's `HttpSettings.disable_built_in_root_certificates`: always on for chat. */
    const val BUILT_IN_ROOTS_OFF = true

    fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    /** True only for exactly the four roots, each exactly as published: one missing, changed or added is false. */
    fun holds(files: Map<String, ByteArray>): Boolean = files.keys == ROOTS.keys && files.all { (name, bytes) -> sha256(bytes) == ROOTS[name] }
}

/** Where chat stands on this phone; [sentence] is what the Chat place says (null: nothing, or no place at all). */
enum class ChatGate(val sentence: String?) {
    NO_PLACE(null),
    NO_CHAT_NAME("Your chat name is not set yet. Ask the admin."),
    OLD_PHONE("Chat needs a newer phone."),
    LOCKED(null),
    OFFLINE_TOO_LONG(SignInFailure.OFFLINE_TOO_LONG.sentence),
    NOT_SAFE("Chat cannot connect safely. Update the app."),
    PAUSED("Phone storage is full. Chat is paused."),
    NOT_SET_UP("Chat is not set up for this app. Tell the admin."),
    ENDED("Chat sign-in ended."),
    SIGN_IN(null),
    RUN(null),
}

/** What decides [ChatConnect.gate], each the app's own fact or the server's word. */
data class ChatFacts(
    val modules: List<String>,
    /** The person's chat name (C5): `bootstrap.chat_name` (S3, CH-T2), read by [chatName]. */
    val chatName: String?,
    /** The phone's ABIs, best first (`Build.SUPPORTED_ABIS`). */
    val abis: List<String>,
    val open: Boolean,
    val offlineDue: Boolean,
    val trusted: Boolean,
    val hasSession: Boolean,
    val signInReady: Boolean,
    val ended: Boolean = false,
    val storageFull: Boolean = false,
)

/** The chat sign-in's public values, set privately when the app is built. [issuer] is the chat sign-in service. */
data class ChatSignInConfig(val issuer: String, val clientId: String, val returnLink: String)

/** Why a chat sign-in return was not used. [sentence] is what the person reads; the rest of the app is untouched. */
enum class ChatSignInFailure(val sentence: String) {
    BAD_ADDRESS("Chat sign-in could not be started safely. Update the app."),
    NOT_EXPECTED("No chat sign-in was in progress on this phone, so that link was not used."),
    WRONG_LINK("That link did not belong to the chat sign-in this phone started, so it was not used. Sign in to chat again."),
    TOO_LATE("Signing in to chat took longer than 10 minutes, so it was stopped. Sign in to chat again."),
    NOT_OPENED("Chat could not be opened. Tap Sign in to chat to try again."),
    PAGE_PROBLEM("The chat sign-in page reported a problem. Sign in to chat again."),
}

sealed interface ChatReturned {
    /** The return as it came: the library reads the code from it (`loginWithOauthCallback`). */
    data class Use(val link: String) : ChatReturned {
        override fun toString() = "Use" // never the code in a log
    }

    data class Refused(val why: ChatSignInFailure) : ChatReturned
}

/**
 * The chat session as the library hands it over (`saveSessionInKeychain`), kept only in the safe as one value. [oauth]
 * is the library's own text about the sign-in service, kept as it came.
 */
data class ChatSession(val user: String, val device: String, val access: String, val refresh: String?, val homeserver: String, val oauth: String?) {
    /** One text for one write into the safe, so a renewed session can never be half stored. */
    fun sealed(): String = listOf(user, device, access, refresh.orEmpty(), homeserver, oauth.orEmpty()).joinToString(".") { enc.encodeToString(it.toByteArray()) }

    /** Never the tokens or the person in a log or a crash report. */
    override fun toString() = "ChatSession"

    companion object {
        private val enc = Base64.getUrlEncoder().withoutPadding()

        /** Every part or nothing (C16). */
        fun parse(text: String?): ChatSession? {
            val parts = text?.split(".") ?: return null
            if (parts.size != 6) return null
            val values = try {
                parts.map { String(Base64.getUrlDecoder().decode(it), Charsets.UTF_8) }
            } catch (e: IllegalArgumentException) {
                return null
            }
            val (user, device, access, refresh, homeserver) = values
            if (user.isEmpty() || device.isEmpty() || access.isEmpty() || !homeserver.startsWith("https://")) return null
            return ChatSession(user, device, access, refresh.ifEmpty { null }, homeserver, values[5].ifEmpty { null })
        }
    }
}

object ChatConnect {
    /** The library's arm64 part only (about 49 MB); 32-bit phones are left out first (plan, Q4 for the MD). */
    const val ABI = "arm64-v8a"

    /** C23: the chat name in the start answer (S3, CH-T2); null when the server sends none (older servers: absent). */
    fun chatName(start: Map<String, Any?>?): String? = (start?.get("chat_name") as? String)?.trim()?.takeIf { it.isNotEmpty() }

    /**
     * C28: the server says the person has no chat name any more: `chat_name` is there and empty. A missing key (an older
     * server, or one being updated) or anything that is no name at all is "not known", never "taken away": a wipe of chat
     * takes messages that wait to be sent.
     */
    fun nameTakenAway(start: Map<String, Any?>): Boolean = "chat_name" in start && start["chat_name"].let { it == null || (it is String && it.isBlank()) }

    /** C29: [user] (`@name:server`) is the chat user of [chatName]. */
    fun isChatUser(chatName: String, user: String): Boolean = chatName.isNotEmpty() && ':' !in chatName && user.startsWith("@$chatName:")

    /**
     * The pusher (the owner, CF-3, 6 Dec): kind `http`, format `event_id_only` (no names, no text in an alert), the same
     * Firebase project and phone address as the ERP's alerts; the gateway's `unread` counts rooms.
     */
    const val PUSHER_KIND = "http"
    const val PUSH_FORMAT = "event_id_only"

    /** C24: the chat standard's call that sets and removes a pusher, on the chat server. */
    const val PUSHERS = "/_matrix/client/v3/pushers/set"

    /** C24: the chat sign-in service's own revoke (OAuth, RFC 7009). */
    const val REVOKE = "/oauth2/revoke"

    /** C24: the body that removes the pusher of [address]: its `kind` is null, as the standard asks; nothing else in it. */
    fun pusherOff(app: String, address: String): Map<String, Any?> = mapOf("app_id" to app, "pushkey" to address, "kind" to null)

    /** The sign-in service's code lives 10 minutes, as the ERP's. */
    const val RETURN_WITHIN_MS = SignIn.RETURN_WITHIN_MS

    /**
     * C22: the library's error text, read only for rustls' certificate refusal, the one thing the library says about
     * it. The text comes in two shapes (matrix-rust-sdk 26.11.17, `ClientError::from_err`: `msg` is the error's
     * display, `details` its debug form with the whole cause chain, and the Kotlin message is
     * "msg=<display>, details=<debug>"): "invalid peer certificate: <why>" in a display chain, "InvalidCertificate(<why>"
     * in the debug form. Only what follows that marker is read. Expired or not yet valid: the phone's clock
     * ([CLOCK_WRONG]); any other refusal: [ChatGate.NOT_SAFE]; anything else (no signal, a server failure): null, so
     * it is never shown as a safety problem.
     */
    fun trouble(error: String?): String? {
        val text = error.orEmpty().lowercase()
        val why = CERTIFICATE_REFUSED.firstNotNullOfOrNull { marker -> text.indexOf(marker).takeIf { it >= 0 }?.let { text.substring(it + marker.length) } } ?: return null
        val clock = !why.startsWith("expiredrevocation") && CLOCK_REASONS.any { why.startsWith(it) }
        return if (clock) CLOCK_WRONG else ChatGate.NOT_SAFE.sentence
    }

    /** rustls' certificate refusal: its display ("invalid peer certificate: UnknownIssuer") and its debug form. */
    private val CERTIFICATE_REFUSED = listOf("invalid peer certificate: ", "invalidcertificate(")

    /** rustls' `CertificateError` for dates, as debug names and as displayed ("certificate expired: verification time ..."). */
    private val CLOCK_REASONS = listOf("expired", "notvalidyet", "certificate expired", "certificate not valid yet")

    fun gate(facts: ChatFacts): ChatGate = when {
        "chat" !in facts.modules -> ChatGate.NO_PLACE
        facts.chatName.isNullOrBlank() -> ChatGate.NO_CHAT_NAME
        ABI !in facts.abis -> ChatGate.OLD_PHONE
        !facts.open -> ChatGate.LOCKED
        facts.offlineDue -> ChatGate.OFFLINE_TOO_LONG
        !facts.trusted -> ChatGate.NOT_SAFE
        facts.storageFull -> ChatGate.PAUSED
        facts.hasSession -> ChatGate.RUN
        !facts.signInReady -> ChatGate.NOT_SET_UP
        facts.ended -> ChatGate.ENDED
        else -> ChatGate.SIGN_IN
    }

    private fun httpsLink(link: String): Boolean = try {
        val uri = URI(link)
        uri.scheme == "https" && uri.rawUserInfo == null && uri.port == -1 && !uri.host.isNullOrEmpty() &&
            uri.rawPath.orEmpty().startsWith("/") && uri.rawQuery == null && uri.rawFragment == null
    } catch (e: java.net.URISyntaxException) {
        false
    }

    /** C18: the return is an https App Link only (the owner, C2: `/chat-signed-in` on the ERP's host), in every build. */
    fun returnAllowed(link: String): Boolean = httpsLink(link)

    fun ready(config: ChatSignInConfig): Boolean =
        httpsLink(config.issuer.trimEnd('/') + "/") && config.clientId.isNotEmpty() && returnAllowed(config.returnLink)

    /** `name=value&...` read strictly: a name twice or a broken escape is null. */
    private fun query(raw: String?): Map<String, String>? {
        val values = mutableMapOf<String, String>()
        for (part in raw.orEmpty().split("&")) {
            if (part.isEmpty()) continue
            val name: String
            val value: String
            try {
                name = URLDecoder.decode(part.substringBefore("="), "UTF-8")
                value = URLDecoder.decode(part.substringAfter("=", ""), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return null
            }
            if (values.put(name, value) != null) return null
        }
        return values
    }

    private val CHALLENGE = Regex("^[A-Za-z0-9_-]{43}$")

    /**
     * The two scopes the library asks for, and nothing else (matrix-rust-sdk 1278a0d7, the commit the release notes of
     * sdk-android 26.11.17 name: `crates/matrix-sdk/src/authentication/oauth/mod.rs`, `login_scopes`): the chat API and
     * this phone's device ID. The chat sign-in is agreed to by the app itself, so a library that asks for more is refused.
     */
    private const val API_SCOPE = "urn:matrix:client:api:*"
    private val DEVICE_SCOPE = Regex("^urn:matrix:client:device:[A-Za-z0-9._~-]{10,64}$")

    private fun scopesFit(scope: String): Boolean {
        val asked = scope.split(" ")
        return asked.size == 2 && API_SCOPE in asked && asked.count(DEVICE_SCOPE::matches) == 1
    }

    /**
     * C12: the sign-in address the library made, before the app walks to it. Its `state` when it is believed, else
     * null (BAD_ADDRESS): only https at the chat sign-in host, the code flow with S256, this app's client and return,
     * exactly the two scopes, and never a verifier or a secret in it.
     */
    fun checkAddress(config: ChatSignInConfig, address: String): String? {
        val uri = try {
            URI(address)
        } catch (e: java.net.URISyntaxException) {
            return null
        }
        val issuer = try {
            URI(config.issuer)
        } catch (e: java.net.URISyntaxException) {
            return null
        }
        if (uri.scheme != "https" || uri.rawUserInfo != null || uri.rawAuthority != issuer.rawAuthority || uri.rawFragment != null) return null
        val values = query(uri.rawQuery) ?: return null
        if ("code_verifier" in values || "client_secret" in values) return null
        val state = values["state"].orEmpty()
        val fits = values["response_type"] == "code" && values["client_id"] == config.clientId && values["redirect_uri"] == config.returnLink &&
            values["code_challenge_method"] == "S256" && CHALLENGE.matches(values["code_challenge"].orEmpty()) && state.isNotEmpty() && state.length <= 512 && scopesFit(values["scope"].orEmpty())
        return if (fits) state else null
    }

    private fun same(a: String, b: String): Boolean = MessageDigest.isEqual(a.toByteArray(), b.toByteArray())

    /**
     * C13-C15: whether a link is the return of the chat sign-in this phone started. The service always ends it with an
     * empty "#", which is accepted; a fragment with anything in it is not.
     * @param expectedState the state of [checkAddress] for the attempt in progress; null when there is none.
     * @param startedAt when that attempt began, by a clock the person cannot set.
     */
    fun checkReturn(config: ChatSignInConfig, expectedState: String?, startedAt: Long, now: Long, link: String): ChatReturned {
        if (expectedState == null) return ChatReturned.Refused(ChatSignInFailure.NOT_EXPECTED)
        val wrong = ChatReturned.Refused(ChatSignInFailure.WRONG_LINK)
        val (uri, expected) = try {
            URI(link) to URI(config.returnLink)
        } catch (e: java.net.URISyntaxException) {
            return wrong
        }
        if (uri.scheme != expected.scheme || uri.rawAuthority != expected.rawAuthority || uri.rawPath != expected.rawPath || !uri.rawFragment.isNullOrEmpty()) return wrong
        val values = query(uri.rawQuery) ?: return wrong
        // The state first: nothing else in a link is believed before it is this phone's own.
        if (!same(values["state"].orEmpty(), expectedState)) return wrong
        values["iss"]?.let { if (it.trimEnd('/') != config.issuer.trimEnd('/')) return wrong }
        if (now < startedAt || now - startedAt > RETURN_WITHIN_MS) return ChatReturned.Refused(ChatSignInFailure.TOO_LATE)
        values["error"]?.let { return ChatReturned.Refused(if (it == "access_denied") ChatSignInFailure.NOT_OPENED else ChatSignInFailure.PAGE_PROBLEM) }
        val code = values["code"].orEmpty()
        if (code.isEmpty() || code.length > 512) return wrong
        return ChatReturned.Use(link)
    }
}
