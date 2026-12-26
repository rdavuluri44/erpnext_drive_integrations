package com.example.erp.app

import com.example.erp.core.AccessWatch
import com.example.erp.core.CallLimits
import com.example.erp.core.CallTimes
import com.example.erp.core.FaceAddon
import com.example.erp.core.FilePiece
import com.example.erp.core.MailReply
import com.example.erp.core.Page
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import com.example.erp.core.SelfUpdate
import com.example.erp.core.SignedDecision
import com.example.erp.core.SlowDown
import com.example.erp.core.SpeedRecord
import com.example.erp.core.Transport
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.CookieManager
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.ExecutionException
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import org.json.JSONArray
import org.json.JSONObject

/**
 * The one real connection to the server. Every call of the app goes through here, so these hold for all of them:
 * - it talks to the one configured server and to nothing else (and, for the app's own sign-in and key enrolment
 *   only, the sign-in service: [hop]): a redirect is never followed, it is handed back (the saving layer reads it as
 *   "signed out");
 * - encrypted only (https). The single exception is the device's own loopback address, which the tests' pretend
 *   server uses; nothing sent there leaves the device;
 * - the tracking number travels with every call (`X-Request-ID`): each caller passes the write's own request ID as
 *   the tracking number, so the header and the argument never differ (API.md "Every write, once", P157);
 * - the app's version travels with every call (`X-App-Version`, P158): from here only, the app's own API client, never
 *   from a web page the app shows (the app shows none: sign-in and web pages open in the phone's browser);
 * - the sign-in token, when there is one, goes only into the Authorization header, never into an address;
 * - every call has a total time limit (core [CallLimits]), name lookup and request body included: past it the
 *   connection is ended and the call answers as "no answer", nothing more of it leaves the phone; a file streamed to the
 *   phone ([fetch], [picture], [mailFile]) by its expected size (b83); its part file is kept as after any lost
 *   connection (the next try resumes), and nothing more is written to it once the limit has passed.
 * It must be called off the main thread.
 */
/** b56: the app's one record of what the server asked to wait for, on the steady clock that counts deep sleep. */
internal val APP_HOLDS = SlowDown(android.os.SystemClock::elapsedRealtime)

open class HttpTransport(
    base: String,
    private val appVersion: String = BuildConfig.VERSION_NAME,
    /** The sign-in service's https address (scheme and host), the one other place [hop] goes (P82); empty: none. */
    signIn: String = "",
    /** b56 (core `SlowDown`): what the server asked to wait for, per call; one record for the app, a test its own. */
    private val slowDown: SlowDown = APP_HOLDS,
    /** The total time limit of a call (core [CallLimits]); a test sets a short one. */
    private val limit: (method: String, save: Boolean) -> Long? = CallLimits::totalMs,
    /** b83 (core [CallLimits.fileMs]): the total time limit of a file of a method and its expected size; a test sets a short one. */
    private val fileLimit: (method: String, bytes: Long) -> Long = CallLimits::fileMs,
    /** b94: the private network's proxy for a host, while the node carries it ([PrivateLink]); null (always, while the setting is off): opened as before. */
    private val route: (host: String?) -> java.net.Proxy? = PrivateLink::proxyFor,
    /** b108: a call the private network holds while it is not joined and the fallback is no ([PrivateLink.holds]). */
    private val held: (URI) -> Boolean = PrivateLink::holds,
    /** P333: the threads ordinary calls run on ([CALLS]); a test its own, so its timings never share the app's pool. */
    private val calls: ExecutorService = CALLS,
    /** P333 review: the lane of decisions and sign-in steps ([FIRST]); a test its own. */
    private val first: ExecutorService = FIRST,
    private val token: () -> String? = { null },
) : Transport {
    private val root: URI
    private val signInRoot: URI?

    /**
     * OB7 (core `Outbox`; API.md `no_check_in`): a waiting own check-in's `<signed>.<signature>`, sent as
     * `X-Unformat-Pending-Check-In` with every call of the sign-in while it waits, so a call on the key phone is not refused for a
     * check-in that has not arrived yet. Plain base64url text only (`Outbox.pendingHeader`); null: none waits.
     */
    @Volatile
    var pendingCheckIn: () -> String? = { null }

    /**
     * S10 (core `SignedDecision` SD2, SD5): a decision's `X-Signed-Decision` for its request ID and exact body (the
     * one already made for that ID, or signed now with the confirmed fingerprint); null: sent without.
     */
    @Volatile
    var signDecision: (method: String, requestId: String, body: String) -> String? = { _, _, _ -> null }

    /** P396 (core [AccessWatch]): whether the call that leaves now also asks for the number of what the person may do. */
    @Volatile
    var asksAccess: () -> Boolean = { false }

    init {
        // API.md: at most 40 of A-Z a-z 0-9 . _ + -; a build with another version name is a build fault.
        require(VERSION.matches(appVersion)) { "the app version is 1 to 40 of A-Z a-z 0-9 . _ + -" }
        val uri = runCatching { URI(base) }.getOrNull()
        require(
            uri != null && uri.host != null && uri.userInfo == null && uri.query == null && uri.fragment == null &&
                uri.path.orEmpty().trim('/').isEmpty(),
        ) { "the server address is a host and nothing else" }
        require(uri.scheme == "https" || (uri.scheme == "http" && uri.host == LOOPBACK)) { "the server is reached encrypted only" }
        root = uri
        signInRoot = signIn.takeIf { it.isNotEmpty() }?.let { URI(it) }?.also {
            require(it.host != null && it.userInfo == null && it.query == null && it.path.orEmpty().isEmpty()) { "the sign-in address is a host and nothing else" }
            require(it.scheme == "https" || (it.scheme == "http" && it.host == LOOPBACK)) { "the sign-in service is reached encrypted only" }
        }
    }

    /**
     * b94: every connection is opened here. Through the private network's proxy only for the one host it carries; the
     * address keeps the server's own name, so TLS and the certificate rules check that name inside the tunnel.
     * P336: [times] (null: not recorded) is told here that the call goes through it, by the one answer it is opened with.
     * [verb]: the request's method, named only by [release], whose one address the hold lets pass (PN25).
     */
    @androidx.annotation.VisibleForTesting
    internal open fun open(uri: URI, signIn: Boolean = false, times: CallTimes? = null, verb: String? = null): HttpURLConnection {
        val proxy = route(uri.host)
        // b108 (PN19-PN21): not joined and no fallback: held as "no connection", never a silent switch to the normal route.
        // [signIn]: a step of the sign-in itself ([hop], [form]), which keeps the public address (#225 3f).
        if (proxy == null && !signIn && !PrivateNetwork.publicFile(verb, uri) && held(uri)) throw PrivateLink.NotJoined()
        if (proxy == null) return uri.toURL().openConnection() as HttpURLConnection
        times?.tunnelled()
        // b108 (PN17, PN18): through the node, the certificate must also match one of the company system's pins.
        return (uri.toURL().openConnection(proxy) as HttpURLConnection).also { (it as? javax.net.ssl.HttpsURLConnection)?.let(PrivateLink::pin) }
    }

    /**
     * One step of the app's own sign-in or key enrolment (P82, [KeyFlow]): a GET, or a POST of [json], to the ERP or
     * the sign-in service only, in the session [jar] (its cookies sent and kept; on a POST the `authentik_csrf`
     * cookie's value as `X-authentik-CSRF`, as the sign-in service asks). A redirect is never followed: its Location
     * is handed back for the rules to decide. No `X-App-Version` or token goes with it, and nothing of it is logged but
     * (P395) the class name of the error when no answer came: never its message, which can hold an address.
     * Null: no answer (no connection, a timeout, an address that is not one of the two).
     */
    open fun hop(jar: CookieManager, address: String, json: Map<String, Any?>? = null, enrol: Boolean = false): Page? {
        val uri = try {
            URI(address)
        } catch (e: java.net.URISyntaxException) {
            return null
        }
        if (uri.rawUserInfo != null || listOfNotNull(root, signInRoot).none { it.scheme == uri.scheme && it.rawAuthority == uri.rawAuthority }) return null
        val connection = try {
            open(uri, signIn = true)
        } catch (e: IOException) {
            KeyFlow.note(lostLine(e))
            return null
        } catch (e: IllegalArgumentException) {
            KeyFlow.note(lostLine(e))
            return null
        }
        // b121: a key enrolment's step ([enrol]) waits CallLimits.ENROL's longer total: its invitation is used once.
        // P395: why no answer came. The first reason counts: past the limit the connection is ended, which is an error too.
        val why = java.util.concurrent.atomic.AtomicReference<Exception?>()
        val page = bounded(limit(if (enrol) CallLimits.ENROL else "", false), connection, { why.compareAndSet(null, TimeoutException()); null }, urgent = true) { gate ->
            hopOn(connection, gate, jar, uri, json, enrol) { why.compareAndSet(null, it) }
        }
        if (page == null) why.get()?.let { KeyFlow.note(lostLine(it)) }
        return page
    }

    /** P395: the error's class name and nothing else of it. */
    private fun lostLine(e: Exception) = "no answer: ${e.javaClass.simpleName}"

    private fun hopOn(connection: HttpURLConnection, gate: Gate, jar: CookieManager, uri: URI, json: Map<String, Any?>?, enrol: Boolean, lost: (Exception) -> Unit): Page? {
        try {
            connection.requestMethod = if (json == null) "GET" else "POST"
            connection.instanceFollowRedirects = false
            // b121: an enrolment's step waits as long for its connection and each read as its total ([CallLimits.ENROL]):
            // a slow service is never cut by the shorter per-read limit before it (bounded still caps the whole hop).
            connection.connectTimeout = if (enrol) CallLimits.SAVE_MS.toInt() else CONNECT_MS
            connection.readTimeout = if (enrol) CallLimits.SAVE_MS.toInt() else READ_MS
            connection.useCaches = false
            // JSON for every step, as the owner's reference client (p82/android-key-reference) does against the same service.
            connection.setRequestProperty("Accept", "application/json")
            cookieHeader(jar, uri)?.let { connection.setRequestProperty("Cookie", it) }
            if (json != null) {
                sessionCookies(jar, uri).firstOrNull { it.name == "authentik_csrf" }?.let { connection.setRequestProperty("X-authentik-CSRF", it.value) }
                val bytes = JSONObject(json).toString().toByteArray()
                connection.setRequestProperty("Content-Type", "application/json")
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.connect()
                gate.pass(body = true)
                connection.outputStream.use { it.write(bytes) }
            } else {
                connection.connect()
                gate.pass(body = false)
            }
            val status = connection.responseCode
            // Past the limit nothing of a late answer is kept in the session.
            gate.pass(body = false)
            keepCookies(jar, uri, connection.headerFields)
            val text = (if (status < 400) connection.inputStream else connection.errorStream)?.use { readCapped(it, gate = gate) }.orEmpty()
            // Nested too deep (b64, L3: JsonDepth) is unreadable as a page is, never a crash of the app.
            val body = if (com.example.erp.core.JsonDepth.tooDeep(text)) null else try {
                settingsMap(JSONObject(text))
            } catch (e: org.json.JSONException) {
                null // a page, not an answer of the flow API: the rules read it as such
            } catch (e: StackOverflowError) {
                null // nested deeper than JsonDepth sees (single quotes, comments): unreadable, never a crash
            }
            return Page(status, connection.getHeaderField("Location"), body)
        } catch (e: IOException) {
            lost(e)
            return null
        } catch (e: RuntimeException) {
            lost(e)
            return null // some phones' network code throws unchecked errors (as in [send])
        } finally {
            connection.disconnect()
        }
    }

    override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply = callAs(token(), method, args, trackingId)

    /**
     * One call with exactly this sign-in token, so whoever renews tokens knows which one the server refused.
     * [read]: a call that only reads, sent as GET with its arguments in the address (some reading calls of the
     * server accept nothing else). The token still goes only into the header.
     * [start]: the start call as a step of a sign-in ([Account.start]) or of a refused write (its 401's code), in the
     * lane of decisions ([FIRST]). Only those two ask it: about ten screens read the same call for their own lists, and
     * in that lane a decision could wait behind them.
     * [go] (P331), here and in [fetch], [picture] and [callWithSendToken]: asked once, on the call's own thread, just before
     * its request leaves ([Gate]): a call can wait a minute for its turn ([queueMs]), and a sign-out may be asked for
     * meanwhile. False: nothing is sent, "no connection".
     */
    open fun callAs(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, read: Boolean = false, start: Boolean = false, go: () -> Boolean = { true }): Reply {
        require(!start || (read && method == com.example.erp.core.SignIn.BOOTSTRAP)) { "only the start call is a step of a sign-in" }
        if (read) {
            val query = args.entries.filter { it.value != null }.joinToString("&") { (name, value) -> encode(name) + "=" + encode(value!!) }
            return send(method, query, trackingId, null, null, bearer, wrapped = true, start = start, go = go)
        }
        // SD3: a decision's body is written one way only (sorted keys), so the bytes signed are the bytes sent, every time.
        if (SignedDecision.signs(method)) {
            val body = SignedDecision.body(args)
            val made = signDecision(method, args["request_id"] ?: trackingId, body)
            // The key could not sign, or the request ID was signed for another body: nothing leaves the phone.
            if (made == Decisions.NOT_SIGNED) return Reply.Answer(SignedDecision.NOT_SIGNED_STATUS, SignedDecision.NOT_SIGNED, mapOf("code" to SignedDecision.NOT_SIGNED_CODE))
            val signed = made?.takeIf(::headerText)
            return send(method, "", trackingId, "application/json", body, bearer, wrapped = true, decision = signed, go = go)
        }
        val body = JSONObject()
        for ((name, value) in args) body.put(name, value ?: JSONObject.NULL)
        return send(method, "", trackingId, "application/json", body.toString(), bearer, wrapped = true, go = go)
    }

    /**
     * BG-1 (the owner's contract 4aec240c266b): one call with the send-only token in its own header, **alone**: never with
     * `Authorization` (the server refuses both together) and never with the waiting check-in's header, which belongs to
     * the sign-in. [read] as in [callAs]. Only plain base64url text goes into the header.
     */
    fun callWithSendToken(sendToken: String, method: String, args: Map<String, String?>, trackingId: String, read: Boolean = false, go: () -> Boolean = { true }): Reply {
        require(sendToken.isNotEmpty() && sendToken.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' || it == '_' }) { "the send token is base64url" }
        if (read) {
            val query = args.entries.filter { it.value != null }.joinToString("&") { (name, value) -> encode(name) + "=" + encode(value!!) }
            return send(method, query, trackingId, null, null, null, wrapped = true, sendToken = sendToken, go = go)
        }
        val body = JSONObject()
        for ((name, value) in args) body.put(name, value ?: JSONObject.NULL)
        return send(method, "", trackingId, "application/json", body.toString(), null, wrapped = true, sendToken = sendToken, go = go)
    }

    /**
     * The sign-in's own calls (a code for tokens, a renewal, a revoke): a form, as the OAuth standard asks, and an
     * answer whose fields are the JSON itself, not under "message". [fields] is `name=value&...`, already encoded.
     * [bearer] only where the gateway lets nothing through without it (the revoke). [streamed]: only the code exchange
     * (b87 review): a streamed POST is never sent twice by the phone's HTTP code, so the one-time code cannot go out
     * twice; it needs no body on a 401 (`sign_in_expired` is refused at the authorization, in the browser). The renewal
     * and the revoke are buffered, so a 401 keeps its body and its code (P216); a renewal sent twice gets the grace.
     */
    open fun form(method: String, fields: String, trackingId: String, bearer: String? = null, streamed: Boolean = false): Reply =
        send(method, "", trackingId, "application/x-www-form-urlencoded", fields, bearer, wrapped = false, streamed = streamed)

    /** A POST of [body] (of [type]), or a GET when there is no body; [query] is already encoded. */
    private fun send(method: String, query: String, trackingId: String, type: String?, body: String?, bearer: String?, wrapped: Boolean, streamed: Boolean = wrapped, sendToken: String? = null, decision: String? = null, start: Boolean = false, go: () -> Boolean = { true }): Reply {
        require(METHOD.matches(method)) { "not a server method name" }
        require(bearer == null || sendToken == null) { "the send token goes alone" }
        require(sendToken == null || decision == null) { "a decision never goes with the send token" }
        require(TRACKING.matches(trackingId)) { "not a tracking number" }
        // b56 S10: the server asked to slow this call down: nothing leaves the phone until then, by itself or at a tap,
        // and the answer is the server's own "slow down" again, at once, before any timer (a save says "Please try again
        // later."). Not the sign-in's own forms (the token, the revoke): never held, never holding (review S1).
        if (wrapped && slowDown.held(method)) return Reply.Answer(429).also { Speed.ended(timed(method, trackingId), "held") }
        val started = System.nanoTime()
        fun took() = (System.nanoTime() - started) / 1_000_000
        val times = timed(method, trackingId)
        val connection = try {
            open(root.resolve("/api/method/$method" + if (query.isEmpty()) "" else "?$query"), times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return Reply.NoConnection(e.javaClass.simpleName, took())
        }
        // Past the limit: "no answer"; [sent] when the body had begun to go out, since all of it may have arrived.
        // P333 review: a decision, the sign-in's own forms (the token, a renewal, the revoke: not [wrapped]) and its start
        // call ([start], also read before a refused decision's renewal) in [first].
        val urgent = start || !wrapped || SignedDecision.signs(method)
        return times.bounded(limit(method, wrapped && body != null), connection, { began -> Reply.NoConnection(PAST_LIMIT, took(), sent = began) }, urgent, go) { gate ->
            sendOn(connection, gate, method, trackingId, type, body, bearer, wrapped, streamed, ::took, sendToken, decision)
        }
    }

    private fun sendOn(connection: HttpURLConnection, gate: Gate, method: String, trackingId: String, type: String?, body: String?, bearer: String?, wrapped: Boolean, streamed: Boolean, took: () -> Long, sendToken: String?, decision: String? = null): Reply {
        // Set once the whole request has gone out: an answer lost after that may mean it was done (review, 1 Dec).
        var sent = false
        try {
            connection.requestMethod = if (body == null) "GET" else "POST"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            type?.let { connection.setRequestProperty("Content-Type", it) }
            connection.setRequestProperty("X-Request-ID", trackingId)
            connection.setRequestProperty("X-App-Version", appVersion)
            bearer?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            sendToken?.let { connection.setRequestProperty(com.example.erp.core.BackgroundSend.HEADER, it) }
            // `no_check_in` (API.md): a check-in waiting on this phone counts. On every call of the app's own sign-in,
            // reads too; never on a sign-in form.
            if (wrapped && bearer != null) pendingCheckIn()?.takeIf(::headerText)?.let { connection.setRequestProperty(PENDING_CHECK_IN, it) }
            decision?.let { connection.setRequestProperty(SignedDecision.HEADER, it) }
            if (wrapped && bearer != null && asksAccess()) connection.setRequestProperty(AccessWatch.HEADER, "1")
            if (body != null) {
                val bytes = body.toByteArray()
                connection.doOutput = true
                // Streamed with its length, so the body really leaves while it is written, not at the answer. Not the
                // renewal or the revoke (b87, P216): a 401 to a streamed POST loses its body, and the token endpoint's 401
                // carries its code there only (`refresh_reused`, `refresh_raced`, `sign_in_ended`); see [form].
                if (streamed) connection.setFixedLengthStreamingMode(bytes.size)
                // Name lookup, connection and handshake first: past the limit there, nothing of the request has gone out.
                connection.connect()
                gate.pass(body = true)
                connection.outputStream.use { it.write(bytes); sent = true } // before the close: one that fails may come after all of it went out (SD22)
                gate.times.written(bytes.size)
            } else {
                connection.connect()
                gate.pass(body = false)
            }
            val status = gate.times.answered(connection.responseCode)
            // b56 S6 to S9: a 429 or 503 with Retry-After holds this call. Only here, after the answer came through the
            // connection's TLS check (https; plain http only to this phone's own loopback, for tests).
            if (wrapped) slowDown.note(method, status, connection.getHeaderField("Retry-After"), System.currentTimeMillis())
            // The face download's pages carry many workers' face numbers (up to 200 a page, P135): a larger cap.
            // R11 (D6b): the whole document behind an approval has its own, larger cap; past it the page says "too large",
            // never a damaged answer with a Try again that cannot help.
            val document = method == com.example.erp.core.ApprovalDocument.READ
            val cap = when {
                method == com.example.erp.core.FacePhone.DOWNLOAD -> FACE_PAGE_BYTES
                document -> com.example.erp.core.ApprovalDocument.ANSWER_BYTES
                else -> MAX_BYTES
            }
            val bytes = (if (status < 400) connection.inputStream else connection.errorStream)?.use { readBytesCapped(it, if (document) cap + 1 else cap, gate) } ?: ByteArray(0)
            gate.times.read(bytes.size)
            if (document && bytes.size > cap) return Reply.Answer(413, fields = mapOf("code" to com.example.erp.core.ApprovalDocument.TOO_LARGE_CODE), tookMs = took())
            val text = String(bytes, Charsets.UTF_8)
            // P321: the server's own time, for a reading that must not trust the phone's clock (0: no `Date` header).
            val got = answer(status, text, took(), wrapped).let { if (it is Reply.Answer) it.copy(serverMs = connection.date.takeIf { ms -> ms > 0 }, access = connection.getHeaderField(AccessWatch.HEADER)) else it }
            // DA-1 (Opus M1): a 401's code may also come in a header; the body's code wins. Only a 401: every other
            // refusal is read as before (a gateway's 5xx or 429 without a code means "no answer", Signup, Recovery).
            val header = if (status == 401 && wrapped) headerCode(ownCode(connection.getHeaderField(UNFORMAT_CODE), connection.getHeaderField(ERROR_CODE)), connection.getHeaderField("WWW-Authenticate")) else null
            return if (header != null && got is Reply.Answer && got.fields["code"] == null) got.copy(fields = got.fields + ("code" to header)) else got
        } catch (e: IOException) {
            // A certificate this app does not trust, or one for another name: not safe, never "no signal".
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Reply.Unsafe(e.javaClass.simpleName, took(), clock = clockWrong(e))
            // No signal, a timeout, an unknown host; or, after the request went out whole, an answer that never came.
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Reply.Unsafe(e.javaClass.simpleName, took(), clock = clockWrong(e))
            // Some phones' network code throws unchecked errors (a security refusal, a broken socket): the same
            // answer, saying whether the request had gone out.
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } finally {
            connection.disconnect()
        }
    }

    /**
     * One face file (P135, `face_addon_file`) streamed into [part], continuing it where it stopped (HTTP Range,
     * `core` FaceAddon A10 to A16). [size] is the manifest's: nothing beyond it is ever written. The same rules as every
     * call: the one server, encrypted, no redirect, the token in the header only. [progress] gets the part file's
     * length as it grows. The caller checks the whole file's SHA-256 before anything uses it. [seen] gets a file
     * answer's headers (by name) and `Content-Length` (-1: none) before its bytes (Drive's `fetch`, core DriveFiles DF6, DF25).
     */
    open fun fetch(bearer: String?, method: String, args: Map<String, String?>, part: File, size: Long, trackingId: String, progress: (Long) -> Unit = {}, go: () -> Boolean = { true }, seen: (((String) -> String?, Long) -> Unit)? = null): Fetched {
        require(METHOD.matches(method)) { "not a server method name" }
        require(TRACKING.matches(trackingId)) { "not a tracking number" }
        val from = part.length()
        val query = args.entries.filter { it.value != null }.joinToString("&") { (name, value) -> encode(name) + "=" + encode(value!!) }
        val times = timed(method, trackingId)
        val connection = try {
            open(root.resolve("/api/method/$method?$query"), times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return Fetched.Lost(e.javaClass.simpleName)
        }
        // b83 (core CallLimits L6): the whole file within its limit; past it "no answer", the part file kept for the next
        // try's Range (as after any lost connection), never written again by this call ([Gate.unlessEnded]).
        return times.bounded(fileLimit(method, size), connection, { Fetched.Lost(PAST_LIMIT) }, go = go) { gate ->
            fetchOn(connection, gate, bearer, part, from, size, trackingId, progress, seen)
        }
    }

    private fun fetchOn(connection: HttpURLConnection, gate: Gate, bearer: String?, part: File, from: Long, size: Long, trackingId: String, progress: (Long) -> Unit, seen: (((String) -> String?, Long) -> Unit)?): Fetched {
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("X-Request-ID", trackingId)
            connection.setRequestProperty("X-App-Version", appVersion)
            bearer?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            FaceAddon.range(from)?.let { connection.setRequestProperty("Range", it) }
            // Whole bytes, never a compressed stream: the length and the range are the file's own.
            connection.setRequestProperty("Accept-Encoding", "identity")
            connection.connect()
            gate.pass(body = false) // past the limit: the request never leaves
            val status = gate.times.answered(connection.responseCode)
            if (status != 200 && status != 206) {
                if (status == 416) {
                    gate.unlessEnded { part.delete() }
                    return Fetched.RangeRefused
                }
                val text = connection.errorStream?.use { readCapped(it, gate = gate) }.orEmpty()
                val code = runCatching { JSONObject(text).optString("code").ifEmpty { null } }.getOrNull()
                    ?: (if (status == 401) headerCode(ownCode(connection.getHeaderField(UNFORMAT_CODE), connection.getHeaderField(ERROR_CODE)), connection.getHeaderField("WWW-Authenticate")) else null)
                return Fetched.Refused(status, code)
            }
            val start = when (FaceAddon.piece(status, connection.getHeaderField("Content-Range"), from, size)) {
                FilePiece.ADD -> from
                FilePiece.START_AGAIN -> 0L
                FilePiece.DAMAGED, FilePiece.RANGE_REFUSED -> {
                    gate.unlessEnded { part.delete() }
                    return Fetched.Damaged
                }
            }
            // Past the limit nothing is told any more: no progress line overwrites the "no answer".
            gate.unlessEnded { seen?.invoke({ name -> connection.getHeaderField(name) }, connection.contentLengthLong) }
            gate.unlessEnded { java.io.FileOutputStream(part, start > 0) }.use { out ->
                connection.inputStream.use { input ->
                    val buffer = ByteArray(FILE_CHUNK)
                    var have = start
                    var told = have
                    gate.unlessEnded { progress(have) }
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        gate.times.read(n)
                        if (have + n > size) {
                            // More than the manifest's size: not this file.
                            gate.unlessEnded { out.close(); part.delete() }
                            return Fetched.Damaged
                        }
                        gate.unlessEnded { out.write(buffer, 0, n) } // past the limit: nothing more is written
                        have += n
                        if (have - told >= PROGRESS_STEP) { gate.unlessEnded { progress(have) }; told = have }
                    }
                    out.fd.sync()
                    gate.unlessEnded { progress(have) }
                    return if (have == size) Fetched.Whole else Fetched.Lost("cut short")
                }
            }
        } catch (e: IOException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Fetched.Unsafe(clockWrong(e))
            // What arrived stays in the part file: the next try asks for the rest.
            return Fetched.Lost(e.javaClass.simpleName)
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Fetched.Unsafe(clockWrong(e))
            return Fetched.Lost(e.javaClass.simpleName)
        } finally {
            connection.disconnect()
        }
    }

    /**
     * P384 (core [SelfUpdate] U5, U10 to U14): the new release's file into [part], going on where it stopped (HTTP Range).
     * Always the one server's fixed [SelfUpdate.PATH], never an address from an answer. The page is public: no token, no
     * tracking number, no app version goes with it, and a phone that has not joined the private network may load it (PN25).
     * The same rules as every call: encrypted, the same certificates, no redirect, a total limit (the longest a file has).
     * [more] is asked before the first byte and after each [PROGRESS_STEP], with what is here and the whole size; false
     * ends it, the part kept. The caller checks the file.
     */
    open fun release(part: File, more: (done: Long, total: Long) -> Boolean): Fetched {
        val connection = try {
            open(root.resolve(SelfUpdate.PATH), verb = "GET")
        } catch (e: IOException) {
            return Fetched.Lost(e.javaClass.simpleName)
        }
        val ms = fileLimit(SelfUpdate.PATH, SelfUpdate.MAX_BYTES)
        return bounded(ms, connection, { Fetched.Lost(PAST_LIMIT) }, urgent = false) { gate -> releaseOn(connection, gate, part, more) }
    }

    private fun releaseOn(connection: HttpURLConnection, gate: Gate, part: File, more: (Long, Long) -> Boolean): Fetched {
        try {
            val from = part.length()
            connection.requestMethod = "GET" // what [open] was told
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            FaceAddon.range(from)?.let { connection.setRequestProperty("Range", it) }
            connection.setRequestProperty("Accept-Encoding", "identity")
            connection.connect()
            gate.pass(body = false)
            val status = connection.responseCode
            if (status == 416) return Fetched.RangeRefused
            if (status != 200 && status != 206) return Fetched.Refused(status, null)
            val total = SelfUpdate.total(status, connection.getHeaderField("Content-Range"), connection.contentLengthLong, from) ?: return Fetched.Damaged
            var have = if (status == 200) 0L else from
            if (!gate.unlessEnded { more(have, total) }) return Fetched.Lost(STOPPED)
            gate.unlessEnded { java.io.FileOutputStream(part, have > 0) }.use { out ->
                connection.inputStream.use { input ->
                    val buffer = ByteArray(FILE_CHUNK)
                    var told = have
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        if (have + n > total) return Fetched.Damaged
                        gate.unlessEnded { out.write(buffer, 0, n) }
                        have += n
                        if (have - told >= PROGRESS_STEP) {
                            if (!gate.unlessEnded { more(have, total) }) return Fetched.Lost(STOPPED)
                            told = have
                        }
                    }
                    out.fd.sync()
                    return if (have == total) Fetched.Whole else Fetched.Lost("cut short")
                }
            }
        } catch (e: IOException) {
            return if (unsafe(e)) Fetched.Unsafe(clockWrong(e)) else Fetched.Lost(e.javaClass.simpleName)
        } catch (e: RuntimeException) {
            return if (unsafe(e)) Fetched.Unsafe(clockWrong(e)) else Fetched.Lost(e.javaClass.simpleName)
        } finally {
            connection.disconnect()
        }
    }

    /**
     * One picture the server answers as an image (cleanup 2.40: `entry_photo`), read into memory only: never a file,
     * never the gallery, never logged. The same rules as every call: the one server, encrypted, no redirect, the token
     * in the header only, the waiting check-in's header with a sign-in. Null when there is no picture: no connection, a
     * certificate not trusted, a refusal, an answer that is not an image, or one larger than [PICTURE_BYTES].
     * [refused] gets a refusal's answer (its status and the server's `code`), so the screen can say why (b99, Q11).
     */
    open fun picture(bearer: String?, method: String, args: Map<String, String?>, trackingId: String, go: () -> Boolean = { true }, refused: (Reply.Answer) -> Unit = {}): ByteArray? {
        require(METHOD.matches(method)) { "not a server method name" }
        require(TRACKING.matches(trackingId)) { "not a tracking number" }
        val query = args.entries.filter { it.value != null }.joinToString("&") { (name, value) -> encode(name) + "=" + encode(value!!) }
        val times = timed(method, trackingId)
        val connection = try {
            open(root.resolve("/api/method/$method?$query"), times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return null
        }
        // b83 (core CallLimits L6): the largest picture's limit in all; past it no picture.
        return times.bounded(fileLimit(method, PICTURE_BYTES.toLong()), connection, { null }, go = go) { gate -> pictureOn(connection, gate, bearer, trackingId, refused) }
    }

    private fun pictureOn(connection: HttpURLConnection, gate: Gate, bearer: String?, trackingId: String, refused: (Reply.Answer) -> Unit): ByteArray? {
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Accept", "image/*")
            connection.setRequestProperty("X-Request-ID", trackingId)
            connection.setRequestProperty("X-App-Version", appVersion)
            bearer?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            if (bearer != null) pendingCheckIn()?.takeIf(::headerText)?.let { connection.setRequestProperty(PENDING_CHECK_IN, it) }
            // Whole bytes, and only an image: a page or a JSON answer is not a picture.
            connection.setRequestProperty("Accept-Encoding", "identity")
            connection.connect()
            gate.pass(body = false)
            val status = gate.times.answered(connection.responseCode)
            if (status >= 400) {
                // Only the refusal's words and code are read (capped); the screen says it in its own words.
                val text = connection.errorStream?.use { readCapped(it, gate = gate) }.orEmpty()
                (answer(status, text, 0, wrapped = true) as? Reply.Answer)?.let(refused)
                return null
            }
            if (status != 200 || connection.contentType?.startsWith("image/") != true) return null
            return connection.inputStream.use { input ->
                val out = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(FILE_CHUNK)
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    gate.times.read(n)
                    gate.pass(body = false)
                    if (out.size() + n > PICTURE_BYTES) return null
                    out.write(buffer, 0, n)
                }
                out.toByteArray()
            }
        } catch (e: IOException) {
            gate.times.failed(e, unsafe(e))
            return null
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            return null // some phones' network code throws unchecked errors (as in [send])
        } finally {
            connection.disconnect()
        }
    }

    /**
     * What the caller and the call's own thread agree on when the limit passes: once [close]d, [pass] stops the call
     * before anything more of it leaves the phone (a name lookup that answers late sends nothing).
     */
    internal class Gate(private val go: () -> Boolean = { true }, val times: CallTimes = unrecorded()) {
        private var closed = false
        private var out = false
        private var began = false

        /**
         * Before the request (or, with [body], its body) goes out; throws once the limit has passed. The first pass is the
         * request's own: it asks [go] (P331). Later ones (its answer being read) do not: a call on its way ends by itself.
         */
        @Synchronized
        fun pass(body: Boolean) {
            if (closed) throw IOException(PAST_LIMIT)
            if (!out && !go()) throw IOException("held back")
            out = true
            if (body) began = true
            times.connected(body)
        }

        /**
         * b83: [work] (opening or writing a file) only while the limit has not passed; throws once it has. Under the same
         * lock as [close], so a write on its way ends before the late answer is given and none begins after it.
         */
        @Synchronized
        fun <T> unlessEnded(work: () -> T): T {
            if (closed) throw IOException(PAST_LIMIT)
            return work()
        }

        /** The limit passed: whether a body had begun to go out (all of it may have arrived). */
        @Synchronized
        fun close(): Boolean {
            closed = true
            return began
        }
    }

    /**
     * [work] within [ms] ([CallLimits]), on a thread of its own, so even a name lookup that hangs (which ending the
     * connection cannot stop: it keeps its pool thread until it returns) never holds the caller. Past it the connection is ended and [late] answers. Null [ms] (only the
     * pages of [com.example.erp.core.FacePhone.DOWNLOAD]): no total limit, on the caller's thread, outside both pools. Certificates and redirects are [work]'s, unchanged.
     *
     * P333: [ms] counts from when the call's thread starts it, never while it waits its turn in [CALLS]; that wait has
     * its own allowance ([queueMs]). A call that never started in it ends as [late] with nothing sent, and never runs later.
     * [urgent]: a decision or a sign-in step, in [first] instead, so it never waits behind the 4 (uploads, files).
     * P336: however it ends, its times go to [Speed] once, off this thread; the wait for its turn is a time of its own.
     */
    private fun <T> CallTimes.bounded(ms: Long?, connection: HttpURLConnection, late: (began: Boolean) -> T, urgent: Boolean = false, go: () -> Boolean = { true }, work: (Gate) -> T): T {
        val gate = Gate(go, this)
        if (ms == null) return try { work(gate) } finally { Speed.ended(this) }
        val turn = java.util.concurrent.atomic.AtomicInteger(WAITING)
        val from = java.util.concurrent.atomic.AtomicLong()
        val started = java.util.concurrent.CountDownLatch(1)
        val task = FutureTask {
            if (!turn.compareAndSet(WAITING, RUNNING)) throw IOException(PAST_LIMIT)
            from.set(System.nanoTime())
            started.countDown() // first: nothing of the recording may keep the caller from knowing it began
            turned()
            work(gate)
        }
        (if (urgent) first else calls).execute(task)
        return try {
            if (!started.await(queueMs(ms), TimeUnit.MILLISECONDS) && turn.compareAndSet(WAITING, GAVE_UP)) {
                task.cancel(false) // never started: it never will
                stop(PAST)
                return late(gate.close())
            }
            started.await() // it took its turn just as the allowance passed: at once
            val left = ms - (System.nanoTime() - from.get()) / 1_000_000
            if (left > 0) task.get(left, TimeUnit.MILLISECONDS) else if (task.isDone) task.get() else throw TimeoutException()
        } catch (e: TimeoutException) {
            stop(PAST)
            late(gate.close())
        } catch (e: InterruptedException) {
            Thread.currentThread().interrupt()
            stop(PAST)
            late(gate.close())
        } catch (e: ExecutionException) {
            // [work] answers every network fault itself; only an Error (out of memory) comes here.
            throw e.cause ?: e
        } finally {
            Speed.ended(this)
            if (!task.isDone) {
                // Ends a connection, a handshake, a body write or a read that is on its way; its late answer is dropped.
                // On a thread of its own: some platforms' disconnect waits for the read it ends to let go of the stream
                // (a server trickling bytes held the caller for minutes in the tests), and the caller never waits.
                // P333: never on [CALLS], whose 4 threads may all be the stuck calls this frees.
                task.cancel(true)
                ENDS.execute { connection.disconnect() }
            }
        }
    }

    /** A step of the sign-in itself ([hop]): as every call, and never recorded (P336: nobody's yet). */
    private fun <T> bounded(ms: Long?, connection: HttpURLConnection, late: (began: Boolean) -> T, urgent: Boolean, work: (Gate) -> T): T =
        unrecorded().bounded(ms, connection, late, urgent, work = work)

    /** P336: the marks of a call that begins now; its name only when it is a known one (core [SpeedRecord.call]). */
    private fun timed(name: String, trackingId: String? = null): CallTimes = Speed.begin(name, trackingId)

    /**
     * Mail (b61, core `Jmap`): one JMAP request ([json] posted, or a GET without it) to an address on this transport's
     * own host only (the mail host, from the private build settings), with the mail sign-in's [bearer] in the header
     * only. The same rules as every call: encrypted, the same trust roots, no redirect; no app headers go to the mail
     * host. The whole call has its total limit ([CallLimits.MAIL]); past it the answer is [MailReply.Late].
     */
    open fun mail(address: String, json: Map<String, Any?>?, bearer: String): MailReply {
        val uri = try {
            URI(address)
        } catch (e: java.net.URISyntaxException) {
            return MailReply.NoConnection
        }
        if (uri.rawUserInfo != null || uri.scheme != root.scheme || uri.rawAuthority != root.rawAuthority) return MailReply.NoConnection
        val times = timed(SpeedRecord.MAIL)
        val connection = try {
            open(uri, times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return MailReply.NoConnection
        }
        return times.bounded(limit(CallLimits.MAIL, false), connection, { MailReply.Late }) { gate -> mailOn(connection, gate, json, bearer) }
    }

    private fun mailOn(connection: HttpURLConnection, gate: Gate, json: Map<String, Any?>?, bearer: String): MailReply {
        try {
            connection.requestMethod = if (json == null) "GET" else "POST"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("Authorization", "Bearer $bearer")
            if (json != null) {
                val bytes = jsonOf(json).toString().toByteArray()
                connection.setRequestProperty("Content-Type", "application/json")
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.connect()
                gate.pass(body = true)
                connection.outputStream.use { it.write(bytes) }
                gate.times.written(bytes.size)
            } else {
                connection.connect()
                gate.pass(body = false)
            }
            val status = gate.times.answered(connection.responseCode)
            val bytes = (if (status < 400) connection.inputStream else connection.errorStream)?.use { readBytesCapped(it, MAIL_BYTES + 1, gate) } ?: ByteArray(0)
            gate.times.read(bytes.size)
            if (bytes.size > MAIL_BYTES) return MailReply.TooBig // J28: counted on the bytes read (b74), never half an answer
            val text = String(bytes, Charsets.UTF_8)
            // Nested too deep (b83, as the ERP's answers: JsonDepth) is unreadable, never a crash of the app.
            val body = if (com.example.erp.core.JsonDepth.tooDeep(text)) null else try {
                settingsMap(JSONObject(text))
            } catch (e: org.json.JSONException) {
                null // a page from something in between, never an answer
            } catch (e: StackOverflowError) {
                null // nested deeper than JsonDepth sees (single quotes, comments): unreadable, never a crash
            }
            return MailReply.Answer(status, body)
        } catch (e: IOException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return MailReply.Unsafe(clockWrong(e))
            return MailReply.NoConnection
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return MailReply.Unsafe(clockWrong(e))
            return MailReply.NoConnection
        } finally {
            connection.disconnect()
        }
    }

    /**
     * One mail attachment (b74, core `Jmap` J17, J33, J34) streamed into [part]: [address] on this transport's own host
     * only (the session's download address filled in), the mail sign-in's [bearer] in the header only, encrypted, the same
     * trust roots, no redirect. Never more than [size] bytes (the mail's own count) is written; fewer is [Fetched.Lost]
     * "cut short". The whole file has its total limit (b83, core [CallLimits.fileMs]); the caller deletes [part]'s folder
     * on any failure.
     */
    open fun mailFile(address: String, bearer: String, part: File, size: Long): Fetched {
        val uri = try {
            URI(address)
        } catch (e: java.net.URISyntaxException) {
            return Fetched.Lost("not an address")
        }
        if (uri.rawUserInfo != null || uri.scheme != root.scheme || uri.rawAuthority != root.rawAuthority) return Fetched.Lost("another host")
        val times = timed(SpeedRecord.MAIL_FILE)
        val connection = try {
            open(uri, times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return Fetched.Lost(e.javaClass.simpleName)
        }
        // b83 (core CallLimits L6): the whole attachment within its limit; past it "no answer" (the caller deletes the
        // folder, as on any failure), never written again by this call ([Gate.unlessEnded]).
        return times.bounded(fileLimit(CallLimits.MAIL, size), connection, { Fetched.Lost(PAST_LIMIT) }) { gate -> mailFileOn(connection, gate, bearer, part, size) }
    }

    private fun mailFileOn(connection: HttpURLConnection, gate: Gate, bearer: String, part: File, size: Long): Fetched {
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Authorization", "Bearer $bearer")
            connection.setRequestProperty("Accept-Encoding", "identity")
            connection.connect()
            gate.pass(body = false)
            val status = gate.times.answered(connection.responseCode)
            if (status != 200) return Fetched.Refused(status, null)
            gate.unlessEnded { java.io.FileOutputStream(part) }.use { out ->
                connection.inputStream.use { input ->
                    val buffer = ByteArray(FILE_CHUNK)
                    var have = 0L
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        gate.times.read(n)
                        if (have + n > size) return Fetched.Damaged // more than the mail said: not this file
                        gate.unlessEnded { out.write(buffer, 0, n) }
                        have += n
                    }
                    return if (have == size) Fetched.Whole else Fetched.Lost("cut short")
                }
            }
        } catch (e: IOException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Fetched.Unsafe(clockWrong(e))
            return Fetched.Lost(e.javaClass.simpleName)
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Fetched.Unsafe(clockWrong(e))
            return Fetched.Lost(e.javaClass.simpleName)
        } finally {
            connection.disconnect()
        }
    }

    /**
     * The mail sign-in's own calls (core `MailSignIn`: the code for a pair, a renewal, a revoke): a form posted to [path]
     * at the sign-in service only, answered as plain JSON fields. Null [signInRoot]: no answer. Its total limit is the
     * app's own sign-in's: the token path as the token endpoint (L4), a revoke as a read (L1).
     */
    open fun signInForm(path: String, fields: String): Reply {
        val at = signInRoot ?: return Reply.NoConnection("no sign-in address is set in this build")
        require(Regex("(/[A-Za-z0-9._-]+)+/?").matches(path)) { "not a sign-in path" }
        val started = System.nanoTime()
        fun took() = (System.nanoTime() - started) / 1_000_000
        val times = timed(if (path == com.example.erp.core.MailSignIn.TOKEN) SpeedRecord.SIGNIN_TOKEN else SpeedRecord.SIGNIN_REVOKE)
        val connection = try {
            open(at.resolve(path), signIn = true, times = times)
        } catch (e: IOException) {
            times.failed(e, unsafe(e))
            Speed.ended(times)
            return Reply.NoConnection(e.javaClass.simpleName, took())
        }
        val ms = limit(if (path == com.example.erp.core.MailSignIn.TOKEN) com.example.erp.core.SignIn.TOKEN else "", false)
        return times.bounded(ms, connection, { began -> Reply.NoConnection(PAST_LIMIT, took(), sent = began) }, urgent = true) { gate -> formOn(connection, gate, fields, ::took) }
    }

    private fun formOn(connection: HttpURLConnection, gate: Gate, fields: String, took: () -> Long): Reply {
        var sent = false
        try {
            connection.requestMethod = "POST"
            connection.instanceFollowRedirects = false
            connection.connectTimeout = CONNECT_MS
            connection.readTimeout = READ_MS
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
            val bytes = fields.toByteArray()
            connection.doOutput = true
            connection.setFixedLengthStreamingMode(bytes.size)
            connection.connect()
            gate.pass(body = true)
            connection.outputStream.use { it.write(bytes) }
            gate.times.written(bytes.size)
            sent = true
            val status = gate.times.answered(connection.responseCode)
            val text = (if (status < 400) connection.inputStream else connection.errorStream)?.use { readCapped(it, gate = gate) }.orEmpty()
            gate.times.read(text.length)
            return answer(status, text, took(), wrapped = false)
        } catch (e: IOException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Reply.Unsafe(e.javaClass.simpleName, took(), clock = clockWrong(e))
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } catch (e: RuntimeException) {
            gate.times.failed(e, unsafe(e))
            if (unsafe(e)) return Reply.Unsafe(e.javaClass.simpleName, took(), clock = clockWrong(e))
            return Reply.NoConnection(e.javaClass.simpleName, took(), sent = sent)
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val PAST_LIMIT = "past the call's time limit"
        const val PAST = "past_limit"
        const val STOPPED = "stopped by the caller"

        /** Marks that go nowhere: of no epoch, so [Speed] keeps no row of them (P336). */
        fun unrecorded() = CallTimes(SpeedRecord.OTHER, null, startedIn = -1)

        /**
         * The ordinary calls' own threads (P333): at most 4 at once ([FIRST]'s 2 beside them: 6 in all). One exception, as
         * before P333: the pages of the workers' face numbers ([com.example.erp.core.FacePhone.DOWNLOAD], one at a time)
         * have no total limit and run on their caller's thread outside both pools, so there can be a 7th call, and a server
         * that trickles bytes can hold that one for as long as it trickles. The rest of the ordinary calls wait
         * their turn in an unbounded queue, so a busy moment never overloads the phone and no call (no outbox send) is ever
         * refused. A call's own limit starts when
         * its turn comes ([bounded]); the wait for it has the allowance [queueMs].
         */
        val CALLS = Executors.newFixedThreadPool(4) { Thread(it, "erp-call").apply { isDaemon = true } }

        /**
         * P333 review: 2 of the 6 threads, a lane of their own, for a decision ([SignedDecision.signs]) and every step
         * of a sign-in ([hop], the token form, a renewal, the revoke, the mail sign-in's forms, and the start call where it is
         * a step of a sign-in or of a refused write: [callAs]'s start). Four photo saves or long file
         * downloads fill [CALLS] for up to a minute (a file: longer); a decision or a renewal behind them would wait that
         * long and could fail with nothing sent. Here it starts at once, unless 2 such calls are already on their way.
         * Ordinary calls all the same: `request_status` after `signature_used`, and the sign-up and new-phone calls.
         */
        val FIRST = Executors.newFixedThreadPool(2) { Thread(it, "erp-first").apply { isDaemon = true } }

        /**
         * P333: the wait for a turn in [CALLS]: the call's own limit, and at least [CallLimits.SAVE_MS], the longest limit
         * of any ordinary call except a file. Each of the 4 calls ahead ends within its own limit, so a thread frees within that unless
         * all 4 are long file transfers. Worst case for a call: this plus its own limit (a read: 60 + 20 s; a save: 2 x 60 s).
         * Decisions and sign-in steps never wait behind them: they have [FIRST].
         */
        fun queueMs(ms: Long) = maxOf(ms, CallLimits.SAVE_MS)

        private const val WAITING = 0
        private const val RUNNING = 1
        private const val GAVE_UP = 2

        /**
         * P333: the disconnects of calls past their limit, so they never wait behind the stuck calls they free. Uncapped,
         * but in practice it never holds more than 6 (the calls that can be stuck at once).
         */
        val ENDS = Executors.newCachedThreadPool { Thread(it, "erp-end").apply { isDaemon = true } }

        const val PENDING_CHECK_IN = "X-Unformat-Pending-Check-In"
        const val ERROR_CODE = "X-Error-Code"

        /** S2 / DA-2 (10 Dec 2026): the server's own header for a 401's code (`account_disabled`), read first; only on a 401. */
        const val UNFORMAT_CODE = "X-Unformat-Code"

        /** Only base64url and the dot between its two parts ever go into that header: never a line break. */
        fun headerText(value: String) = value.isNotEmpty() && value.length < 8_000 && value.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' || it == '_' || it == '.' }

        const val PROGRESS_STEP = 1_000_000L
        const val LOOPBACK = "127.0.0.1"
        const val CONNECT_MS = 10_000
        const val READ_MS = 30_000
        const val MAX_BYTES = 1_048_576

        /** A mail answer: a mail's first 64 KB of text (core `Jmap.BODY_BYTES`) and its JSON around it. */
        const val MAIL_BYTES = 2 * 1_048_576

        /** ponytail: 200 workers of 10 templates is about 7 MB sealed; raise it if the server's pages grow. */
        const val FACE_PAGE_BYTES = 32 * 1_048_576
        /** ponytail: an entry's photo is at most 1,920 px (`photo_max_side_px`), well below this; raise it if photos grow. */
        const val PICTURE_BYTES = 8 * 1_048_576
        const val FILE_CHUNK = 1 shl 16
        val METHOD = Regex("[A-Za-z0-9_]+(\\.[A-Za-z0-9_]+)*")
        val TRACKING = Regex("[A-Za-z0-9_-]{16,80}")
        val VERSION = Regex("[A-Za-z0-9._+-]{1,40}")

        fun encode(text: String): String = java.net.URLEncoder.encode(text, Charsets.UTF_8.name())

        /** An answer larger than any real one is cut, so a faulty server cannot fill the phone's memory. */
        fun readCapped(stream: InputStream, cap: Int = MAX_BYTES, gate: Gate? = null): String = String(readBytesCapped(stream, cap, gate), Charsets.UTF_8)

        /**
         * As [readCapped], the bytes themselves (b74: a size counted on what was read, never on decoded text). [gate]: the
         * read ends on its own thread once the call's limit has passed (P333: a trickling server's reads each return, and
         * a disconnect from another thread can wait behind them for good, so that thread alone never ended the call).
         */
        fun readBytesCapped(stream: InputStream, cap: Int, gate: Gate? = null): ByteArray {
            val buffer = ByteArray(8192)
            val out = java.io.ByteArrayOutputStream()
            while (out.size() < cap) {
                val n = stream.read(buffer, 0, minOf(buffer.size, cap - out.size()))
                if (n < 0) break
                gate?.pass(body = false)
                out.write(buffer, 0, n)
            }
            return out.toByteArray()
        }

        fun answer(status: Int, text: String, tookMs: Long, wrapped: Boolean): Reply {
            val json = if (com.example.erp.core.JsonDepth.tooDeep(text)) null else runCatching { JSONObject(text) }.getOrNull() // b64, L3
            if (json == null) {
                // The server's functions always answer in JSON. A "success" that is a page came from something in
                // between (a sign-in page, a hotspot's page), so the function was not reached: never "saved".
                return Reply.Answer(if (status in 200..299) 502 else status, tookMs = tookMs)
            }
            val message = if (wrapped) json.opt("message") else json
            val fields: Map<String, String?> = when (message) {
                is JSONObject -> message.keys().asSequence().associateWith { if (message.isNull(it)) null else plain(message.get(it)) }
                null, JSONObject.NULL -> emptyMap()
                else -> mapOf("value" to plain(message))
            }
            // A refusal's `code` stands at the top of the answer, beside the sentence ([com.example.erp.core.RefusalCodes]).
            // A decision on a record that changed since it was opened has no code of its own, only its kind (API.md).
            val code = when {
                status < 400 || !wrapped -> emptyMap()
                json.has("code") && !json.isNull("code") -> mapOf("code" to plain(json.get("code")))
                json.optString("exc_type") == "TimestampMismatchError" -> mapOf("code" to "changed")
                else -> emptyMap()
            }
            // P118: `approval_decide`'s `decided` and `changed` carry `now` beside the code (who decided, the state now).
            // S7 (TM-W1): `marks_final` beside the code of a refusal of the phone: its kept team marks can never go.
            // P238: `approval_amend`'s `already_amended` names the corrected copy made earlier in `amended`.
            // P311: `reason` beside `signature_expired` (`clock_ahead`: the phone's clock is ahead, not a late decision).
            val now = if (status >= 400 && wrapped) listOf("now", "marks_final", "amended", "reason").filter { json.has(it) && !json.isNull(it) }.associateWith { plain(json.get(it)) } else emptyMap()
            // A refusal of the sign-in's own calls has no sentence for a person: the app says its own.
            // b110: a refusal in Frappe's own frame (its rules said no), as opposed to a JSON page of something in between.
            val frappe = status >= 400 && wrapped && (json.has("exc_type") || json.has("_server_messages"))
            return Reply.Answer(status, if (status >= 400 && wrapped) sentence(json) else null, fields + code + now, tookMs, frappe = frappe)
        }

        /**
         * A value as text. Numbers are written out in full: the reader's own form for large and small numbers
         * ("1.25E7") is not an amount anyone can read or compare.
         * ponytail: the reader keeps about 15 significant digits of a decimal; enough for any amount in rupees and
         * paise. Read the number's original text (android.util.JsonReader) if a longer number ever matters.
         */
        fun plain(value: Any): String = when (value) {
            is Double, is Float -> java.math.BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
            else -> value.toString()
        }

        /** The server's own words for a refusal. Whether a person may read them is decided by the saving layer. */
        fun sentence(json: JSONObject): String? {
            val first = runCatching { JSONObject(JSONArray(json.getString("_server_messages")).getString(0)).getString("message") }.getOrNull()
            return first ?: (json.opt("message") as? String) ?: (json.opt("exception") as? String)
        }
    }
}

/**
 * The server's `bootstrap.settings` object as the plain values `AppSettings.parse` reads: `JSONObject.NULL` becomes
 * null (so a field left empty on the desk is the default, not a wrong type), a `JSONArray` becomes a List, and a
 * nested object a Map. Nothing is guessed or converted besides.
 */
fun settingsMap(json: JSONObject): Map<String, Any?> = json.keys().asSequence().associateWith { plain(json.opt(it)) }

private fun plain(value: Any?): Any? = when (value) {
    null, JSONObject.NULL -> null
    is JSONArray -> (0 until value.length()).map { plain(value.opt(it)) }
    is JSONObject -> settingsMap(value)
    else -> value
}

/** Plain values as JSON for a request: a null stays an explicit null (JMAP's `ids: null` means "all"). */
internal fun jsonOf(value: Any?): Any = when (value) {
    null -> JSONObject.NULL
    is Map<*, *> -> JSONObject().apply { for ((k, v) in value) put(k as String, jsonOf(v)) }
    is List<*> -> JSONArray().apply { value.forEach { put(jsonOf(it)) } }
    else -> value
}

/**
 * b124: a session's cookies kept from one answer of [HttpTransport.hop]. java.net reads a Set-Cookie with Max-Age and no
 * Expires (the ERP gate's `authentik_proxy_*`) as an RFC 2965 cookie and then sends it back quoted with `$Version`,
 * `$Path` and `$Domain`; the gate keeps the quotes as part of the value and refuses its own cookie ("auth callback
 * without a valid session cookie"). Every cookie is kept as a plain one, so [cookieHeader] sends `name=value` (RFC 6265).
 */
internal fun keepCookies(jar: java.net.CookieManager, uri: URI, headers: Map<String, List<String>>) {
    jar.put(uri, headers)
    jar.cookieStore.cookies.forEach { it.version = 0 }
}

/**
 * b124, the owner's review of 19 Dec 2026: the cookies [uri] may receive from the session [jar]. java.net's own domain
 * rule for a plain cookie (OpenJDK's Netscape rule, Android's RFC 2965 one) takes a bare suffix, so a host whose name
 * ends with another host's name would receive its cookies. Here a cookie's domain must be the exact host, or end the
 * host on a dot boundary; its path must start the request's path, and a Secure cookie goes over https only. Most
 * specific path first, as RFC 6265 orders them.
 */
internal fun sessionCookies(jar: java.net.CookieManager, uri: URI): List<java.net.HttpCookie> {
    val host = uri.host?.lowercase() ?: return emptyList()
    val path = uri.rawPath.orEmpty().ifEmpty { "/" }
    return jar.cookieStore.get(uri).filter { c ->
        val domain = c.domain?.lowercase()?.removePrefix(".")
        domain != null && (host == domain || host.endsWith(".$domain")) &&
            path.startsWith(c.path ?: "/") && (!c.secure || uri.scheme.equals("https", ignoreCase = true))
    }.sortedByDescending { it.path?.length ?: 0 }
}

/** b124: the Cookie header for [uri] from the session [jar] ([sessionCookies]), `name=value; ...`; null for none. */
internal fun cookieHeader(jar: java.net.CookieManager, uri: URI): String? =
    sessionCookies(jar, uri).joinToString("; ") { "${it.name}=${it.value}" }.takeIf { it.isNotEmpty() }

/** What one face file request ended with ([HttpTransport.fetch]). */
sealed interface Fetched {
    /** The part file holds the whole file, of the manifest's size (its SHA-256 is checked next). */
    data object Whole : Fetched

    /** The connection was lost or the file was cut short: what arrived is kept, the next try asks for the rest. */
    data class Lost(val reason: String) : Fetched

    /** Not the asked bytes (another range, more than the size): the part file is deleted. */
    data object Damaged : Fetched

    /** 416: the range did not fit the server's file: the part file is deleted, the next try asks from the start. */
    data object RangeRefused : Fetched

    /** The server refused: [code] from its answer, when it sent one (`file_not_found`). */
    data class Refused(val status: Int, val code: String?) : Fetched

    /** Refused as not safe ([Reply.Unsafe]): what arrived before stays in the part file. */
    data class Unsafe(val clock: Boolean = false) : Fetched {
        val sentence: String get() = if (clock) com.example.erp.core.CLOCK_WRONG else com.example.erp.core.UNSAFE
    }
}

/**
 * Whether [e] is the phone refusing the other end's certificate (CH3-ERP: a chain that does not end at one of the
 * four roots, an expired or broken one) or its name: not "no signal". A handshake cut by a bad network (a reset, an
 * end of stream) carries no certificate cause and stays a lost connection.
 */
internal fun unsafe(e: Throwable): Boolean = generateSequence(e) { it.cause }.take(10).any {
    it is java.security.cert.CertificateException || it is java.security.cert.CertPathValidatorException || it is javax.net.ssl.SSLPeerUnverifiedException
}

/**
 * Of the [unsafe] refusals, those only for the certificate's dates (expired or not yet valid): with the pinned roots and
 * a server that renews on time, that is almost always the phone's own clock, so the person is told to set it.
 */
internal fun clockWrong(e: Throwable): Boolean = generateSequence(e) { it.cause }.take(10).any {
    it is java.security.cert.CertificateExpiredException || it is java.security.cert.CertificateNotYetValidException ||
        (it is java.security.cert.CertPathValidatorException && (it.reason == java.security.cert.CertPathValidatorException.BasicReason.EXPIRED ||
            it.reason == java.security.cert.CertPathValidatorException.BasicReason.NOT_YET_VALID))
}

/**
 * DA-1 (Opus M1): a refusal's code from the answer's headers, when the server sends it there: `X-Error-Code`, or
 * `WWW-Authenticate: Bearer error="..."`. Only a plain code (`a-z`, `_`) counts; null without one.
 */
internal fun headerCode(errorCode: String?, authenticate: String?): String? =
    (errorCode?.trim() ?: authenticate?.let { Regex("error=\"([^\"]*)\"").find(it)?.groupValues?.get(1) })?.takeIf { Regex("[a-z_]{1,64}").matches(it) }

/** b82: the server's own `X-Unformat-Code` first; one that is not a plain code counts as missing, so `X-Error-Code` is read. */
internal fun ownCode(unformat: String?, errorCode: String?): String? = unformat?.trim()?.takeIf { Regex("[a-z_]{1,64}").matches(it) } ?: errorCode
