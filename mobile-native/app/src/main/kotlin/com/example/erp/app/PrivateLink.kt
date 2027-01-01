package com.example.erp.app

import android.content.Context
import android.util.Base64
import androidx.core.content.edit
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import java.io.File
import java.net.Authenticator
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy
import java.net.URI
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import java.security.KeyStore
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLPeerUnverifiedException
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/**
 * The private network on the phone (b94, stage 1; rules in core [PrivateNetwork]). Off by default (setting B71): then
 * nothing here runs and every connection is opened exactly as before. On, signed in and unlocked: a one-time join key
 * from `pn_join`, the node started, and the app's own HTTPS to the server's name sent through the node's proxy on
 * 127.0.0.1 to the server's private address. TLS stays the app's own inside the tunnel, so the certificate rules
 * (`network_security.xml`) still check the server's name; the proxy allows only that one name and only with a
 * password made new at every start.
 *
 * The node's state (its private key among it) is kept only in the safe ([Safe], sealed with the data key, no backup),
 * so a locked app cannot start it and the node stops at the lock ([locked]). Every wipe ([Safe.wipe]: sign-out, the
 * safety sign-out, the key's erase) removes the node: it is told to leave, its state and folder go.
 *
 * [library] (b98): the gomobile binding of `mobile-native/pn` ([PnLibrary] on [PnBinding]) when the build has the library
 * (`pn/build-aar.sh`, checked by SHA-256); null without it, and then the setting on gives one quiet line and changes
 * nothing. The Go library is loaded only at the first join (the setting on, signed in, unlocked).
 * ponytail: the node runs only while the app is open; no background service (stage 1).
 *
 * Stage 3 (b108; core rows PN13-PN23): the tunnel's TLS is also checked against the pins the company system sends
 * (B74, current and next, [check]; no pins: never joined); while not joined, the server's calls take the normal route
 * only when the fallback (B73) allows it, otherwise they are held as "no connection" ([holds]) and This phone says so
 * ([status], [shown]). Never a silent switch: a pin refusal is "unsafe", never a fallback.
 */
object PrivateLink {
    /** One running node: the proxy's port and password (memory only), and the one name it carries. */
    interface Running {
        val port: Int
        val secret: String
        fun close()
        fun leave()
    }

    /** The node's sealed state, read and written by the library. Empty / false: nothing kept, or the app is locked. */
    interface Store {
        fun read(key: String): ByteArray
        fun write(key: String, value: ByteArray): Boolean
    }

    /** The node library. Throws when joining fails (nothing then keeps running). */
    fun interface Library {
        fun start(dir: String, hostname: String, controlUrl: String, joinKey: String, host: String, target: String, store: Store): Running
    }

    /** The node's name on the private network: the same neutral word on every phone, never a person's or a phone's name. */
    const val HOSTNAME = "app-phone"

    @Volatile
    var library: Library? = PnBinding.go?.let(::PnLibrary)

    private class Up(val node: Running, val host: String)

    @Volatile
    private var up: Up? = null

    private val gate = Any()

    /** Changes at every wipe: a join that was on its way across a wipe leaves at once, never stays (sign-out wins). */
    @Volatile
    private var generation = 0

    /** Counts every join begun (under this object's monitor, as [follow] runs): a leaving node's cleanup never removes a newer join's state. */
    @Volatile
    private var started = 0

    /** PN22: This phone's row. */
    @Volatile
    var status = PrivateNetwork.Status.OFF
        private set

    /** PN24: This phone offers "Join" (one fingerprint, then [follow] again): the last join needs a new signature. */
    @Volatile
    var asks = false
        private set

    /** Told at every change of [status], [line] or [asks] (on whichever thread): the open screen reads [shown] again. */
    @Volatile
    var changed: () -> Unit = {}

    /** PN19-PN21: the server's name, whose calls [holds] may hold (a test sets its own). */
    @Volatile
    internal var server: String? = try {
        URI(BuildConfig.SERVER).host
    } catch (e: java.net.URISyntaxException) {
        null
    }

    /**
     * PN20, PN21: whether someone is signed in, read at every call; the open app sets the account's. A process the open
     * app did not start runs only a background send, which is always for a signed-in person: true.
     */
    @Volatile
    var signedIn: () -> Boolean = { true }

    /**
     * PN20 (Opus review of b108): the hold rule (`private_network` yes and the fallback no) as the company system last
     * said, kept in plain preferences (not secret), so a process started by a background send, or the open app before
     * its start answer, holds as well. Written at every start answer and resume ([keep]); gone at every wipe.
     */
    @Volatile
    private var kept = false

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** Only at the company system's start answer (Account), before anything is sent: the rule as it says it now. */
    fun keep(context: Context, hold: Boolean) {
        kept = hold
        prefs(context).edit { putBoolean(HOLD, hold) }
    }

    /** At a process start (the open app, the background send): the kept rule. */
    fun load(context: Context) {
        kept = prefs(context).getBoolean(HOLD, false)
    }

    /** The settings in use now, or the kept rule: hold the server's calls while not joined. */
    private fun holdRule(): Boolean = SettingsInUse.now.let { it.privateNetwork && !it.privateNetworkFallback } || kept

    /** PN17, PN18: one verifier per pin set (a new set gives new connections: none verified with older pins is reused). */
    @Volatile
    private var pins: List<String> = emptyList()

    @Volatile
    private var verifier: HostnameVerifier = pinned(emptyList())

    /** The line for This phone; null: nothing to say (the setting is off). */
    @Volatile
    var line: String? = null
        private set

    private const val STATE = "pn.state."
    private const val JOINED = "pn.joined"
    private const val USER = "pn"

    /** PN22: the row's status and line, for This phone. */
    fun shown(): Pair<PrivateNetwork.Status, String> = status.let { now ->
        now to PrivateNetwork.line(now, line?.takeIf { it != PrivateNetwork.CONNECTED && it != PrivateNetwork.CONNECTING }, fallback = !holdRule())
    }

    /** This phone's own words about the last Join (the fingerprint question's trouble, for example no key): on the row. */
    fun tell(why: String) {
        line = why
        set(status)
    }

    /** Every change of the row (its state, its line, Join) is told, so the open screen never shows an old line. */
    private fun set(now: PrivateNetwork.Status) {
        status = now
        changed()
    }

    /**
     * PN19-PN21: a connection to [uri] that must not go out: the node does not carry the server, the fallback is no and
     * the call is not one of the sign-in, start or join calls. Every other address of the server is held too (a page or
     * file outside `/api/method/`); the sign-in's own pages ([HttpTransport.hop]) and the app's update file (PN25, [HttpTransport.release]) are exempt by their caller, not here. [HttpTransport] then answers "no connection", so unsent
     * work stays and is sent by itself once joined.
     */
    fun holds(uri: URI): Boolean {
        if (uri.host == null || uri.host != server) return false
        val method = uri.path.orEmpty().takeIf { it.startsWith(API) }?.removePrefix(API)
        // Read at every call (Opus review): the settings in use or the kept rule, and the account's sign-in now.
        return PrivateNetwork.held(on = holdRule(), fallback = false, signedIn = signedIn(), joined = up?.host == uri.host, method = method)
    }

    /** What [HttpTransport] throws for a held call: an I/O failure, so every caller reads it as "no connection". */
    class NotJoined : java.io.IOException("the company network is not joined")

    /** PN17, PN18: the tunnel's TLS checked against the pins too, for a connection through the node's proxy. */
    fun pin(connection: HttpsURLConnection) {
        connection.hostnameVerifier = verifier
    }

    /** The pin check in use now (one object per pin set). */
    internal fun check(): HostnameVerifier = verifier

    /**
     * PN17, PN18. The pins are compared with the chain the phone's own trust rules built and verified for [host]
     * (`X509TrustManagerExtensions`, the app's trusted roots), never with the certificates as the server sent them: a
     * pinned certificate merely added to a sent chain proves nothing (the CVE-2016-2402 class, Opus review of b108).
     * [name]: the phone's own name check; [verify]: the verified chain (a test passes its own for made-up certificates).
     */
    internal fun pinned(
        set: List<String>,
        name: HostnameVerifier = HttpsURLConnection.getDefaultHostnameVerifier(),
        verify: (Array<X509Certificate>, String) -> List<X509Certificate> = ::verified,
    ): HostnameVerifier = HostnameVerifier { host, session ->
        val chain = try {
            verify(session.peerCertificates.filterIsInstance<X509Certificate>().toTypedArray(), host).map { it.publicKey.encoded }
        } catch (e: SSLPeerUnverifiedException) {
            emptyList()
        } catch (e: CertificateException) {
            emptyList()
        } catch (e: RuntimeException) {
            android.util.Log.w("PrivateLink", "chain not verified: ${e.javaClass.simpleName}")
            emptyList()
        }
        // Fail closed: the name as always, and one key of the verified chain among the pins; refused, the call is "unsafe".
        (name.verify(host, session) && PrivateNetwork.pinned(set, chain)).also { if (!it) android.util.Log.w("PrivateLink", "pin refused") }
    }

    /** The phone's default trust rules (the app's network security configuration), with the host-aware check. */
    private val trust by lazy {
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(null as KeyStore?)
        android.net.http.X509TrustManagerExtensions(factory.trustManagers.filterIsInstance<X509TrustManager>().first())
    }

    /** The chain as verified for [host]; throws [CertificateException] when it does not verify. */
    private fun verified(chain: Array<X509Certificate>, host: String): List<X509Certificate> =
        // authType "RSA" is not used to check a server chain (Conscrypt ignores it).
        trust.checkServerTrusted(chain, "RSA", host)

    /** The proxy for a connection to [host], only while the node carries that name; null: open it as before. */
    fun proxyFor(host: String?): Proxy? {
        val now = up ?: return null
        if (host == null || host != now.host) return null
        return Proxy(Proxy.Type.HTTP, InetSocketAddress(LOOPBACK, now.node.port))
    }

    /**
     * Brings the node to what the setting and the app's state want. Off the main thread (joining waits for the network).
     * [join] asks `pn_join` as the signed-in person.
     */
    @Synchronized
    fun follow(context: Context, on: Boolean, signedIn: Boolean, serverHost: String, pins: List<String>, join: () -> Reply) {
        if (pins != this.pins) {
            this.pins = pins
            verifier = pinned(pins)
        }
        when (PrivateNetwork.want(on, library != null, signedIn, Session.isOpen, pins.isNotEmpty())) {
            PrivateNetwork.Want.OFF -> {
                close()
                line = if (on) line else null
                set(if (on) PrivateNetwork.Status.NOT_JOINED else PrivateNetwork.Status.OFF)
            }
            PrivateNetwork.Want.NOT_IN_BUILD -> notJoined(PrivateNetwork.NOT_IN_BUILD_LINE)
            PrivateNetwork.Want.NO_PINS -> notJoined(PrivateNetwork.NO_PINS_LINE)
            PrivateNetwork.Want.JOIN -> if (up == null) {
                asks = false
                line = PrivateNetwork.CONNECTING
                set(PrivateNetwork.Status.JOINING)
                val refused = start(context, serverHost, join)
                line = refused ?: PrivateNetwork.CONNECTED
                set(if (refused == null) PrivateNetwork.Status.ON else PrivateNetwork.Status.NOT_JOINED)
            }
        }
    }

    private fun notJoined(why: String) {
        close()
        line = why
        set(PrivateNetwork.Status.NOT_JOINED)
    }

    /** Null: joined; otherwise the line why not (PN23: a refusal in the app's own words; a phone clock that is ahead in the server's). */
    private fun start(context: Context, serverHost: String, join: () -> Reply): String? {
        val lib = library ?: return PrivateNetwork.FAILED
        val safe = Safe(context)
        val kept = safe.get(JOINED)?.split('\n')?.takeIf { it.size == 2 }
        val made = generation
        started++
        // With a kept node: rejoin with no key. A failed rejoin (the control server removed the idle node): a new key, once.
        for (fresh in if (kept != null) listOf(false, true) else listOf(true)) {
            val joined = if (fresh) {
                join().let { reply ->
                    PrivateNetwork.read(reply) ?: return PrivateNetwork.refusal(reply).also { asks = PrivateNetwork.asks(reply) }
                }
            } else null
            // The kept node goes only once a new join key is here: a refused or lost pn_join keeps it for the next try.
            if (fresh) forgetState(context)
            val control = joined?.controlUrl ?: kept!![0]
            val target = joined?.serverAddress ?: kept!![1]
            val node = try {
                lib.start(dir(context).path, HOSTNAME, control, joined?.key.orEmpty(), PrivateNetwork.target(serverHost), target, SealedStore(safe, made))
            } catch (e: Exception) {
                android.util.Log.w("PrivateLink", "join failed: ${e.javaClass.simpleName}")
                continue
            }
            answerProxy(node) // before the node is used: it answers only for this node, once it is the one up
            // The join's control server and address, sealed before the gate: nothing under the gate takes Session's
            // monitor (Session.lock holds it while it calls [locked], which takes the gate: review b94, 1).
            val wrote = joined == null || safe.put(JOINED, "$control\n$target")
            val held = wrote && synchronized(gate) {
                // Signed out or erased while joining: it leaves. Locked while joining: it stops, its state stays sealed.
                // Session.isOpen only reads the key's state; it takes no monitor of Session's.
                if (generation == made && Session.isOpen) {
                    up = Up(node, serverHost)
                    true
                } else {
                    false
                }
            }
            if (!held) {
                if (generation != made) {
                    safe.remove(JOINED)
                    leave(node)
                    // What the node wrote after the wipe goes too (cleanup 3.60 b); no newer join can run meanwhile: this
                    // runs under the monitor every join takes.
                    forgetState(context)
                    dir(context).deleteRecursively()
                } else {
                    stop(node)
                }
                // Locked while joining: a new key was used, so a new try needs a new fingerprint (Join); wiped: nothing.
                asks = fresh && generation == made
                return PrivateNetwork.FAILED
            }
            return null
        }
        asks = true // the node did not start with a new key (it is used): a new try needs a new fingerprint
        return PrivateNetwork.FAILED
    }

    /** The proxy's password for the app's own connections: only for a proxy question from 127.0.0.1 at this port. */
    private fun answerProxy(node: Running) {
        Authenticator.setDefault(object : Authenticator() {
            override fun getPasswordAuthentication(): PasswordAuthentication? {
                val now = up?.node ?: return null
                if (requestorType != RequestorType.PROXY || requestingHost != LOOPBACK || requestingPort != now.port || now !== node) return null
                return PasswordAuthentication(USER, now.secret.toCharArray())
            }
        })
    }

    /** The lock (on the thread that locks: the main one, a wipe's or the background sending's): the node stops on its own thread; its state stays sealed for the next unlock. */
    fun locked() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        set(PrivateNetwork.Status.NOT_JOINED)
        Thread({ stop(was.node) }, "pn-close").start()
    }

    private fun close() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        stop(was.node)
    }

    /**
     * Every wipe (sign-out, the safety sign-out, the key's erase), through [Safe.wipe]: the node is told to leave (best
     * effort, on its own thread: a wipe never waits for the network), its sealed state and its folder go.
     * P323: false when the folder could not be deleted.
     */
    fun wipe(context: Context): Boolean {
        // The joins begun so far, read before the generation changes (review of b98): a join that reads the old
        // generation is counted here or makes the cleanup below stand aside; either way it never loses its state.
        val joinsBefore = started
        val (was, now) = synchronized(gate) {
            generation++
            (up to generation).also { up = null }
        }
        line = null
        kept = false
        prefs(context).edit { remove(HOLD) }
        asks = false
        set(PrivateNetwork.Status.OFF)
        forgetState(context)
        val gone = dir(context).deleteRecursively()
        if (was != null) {
            Thread({
                leave(was.node)
                // Whatever the leaving node wrote into its folder goes too (its sealed store refuses writes after the wipe);
                // never when a newer wipe came or a newer join began meanwhile (cleanup 3.60 a): under the monitor every
                // join takes, so none can begin between this check and the removal.
                synchronized(this) {
                    if (generation == now && started == joinsBefore) {
                        forgetState(context)
                        dir(context).deleteRecursively()
                    }
                }
            }, "pn-leave").start()
        }
        return gone
    }

    /** Logged, never thrown: a stop runs on its own thread too, where a throw would end the app. */
    private fun stop(node: Running) {
        runCatching { node.close() }.onFailure { android.util.Log.w("PrivateLink", "stop failed: ${it.javaClass.simpleName}") }
    }

    /** Best effort: the control server removes an idle node by itself. Logged, never thrown (it runs on its own thread). */
    private fun leave(node: Running) {
        runCatching { node.leave() }.onFailure { android.util.Log.w("PrivateLink", "leave failed: ${it.javaClass.simpleName}") }
    }

    private fun forgetState(context: Context) {
        val safe = Safe(context)
        safe.names().filter { it.startsWith(STATE) || it == JOINED }.forEach(safe::remove)
    }

    private fun dir(context: Context) = File(context.noBackupFilesDir, "pn")

    private const val LOOPBACK = "127.0.0.1"
    private const val API = "/api/method/"
    private const val PREFS = "pn"
    private const val HOLD = "hold"

    /** [made]: the wipe generation it was made in; after a wipe it writes nothing (a leaving node never writes its key back). */
    private class SealedStore(private val safe: Safe, private val made: Int) : Store {
        override fun read(key: String): ByteArray = safe.get(STATE + key)?.let { Base64.decode(it, Base64.NO_WRAP) } ?: ByteArray(0)
        override fun write(key: String, value: ByteArray): Boolean = generation == made && safe.put(STATE + key, Base64.encodeToString(value, Base64.NO_WRAP))
    }
}
