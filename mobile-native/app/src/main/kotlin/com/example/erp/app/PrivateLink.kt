package com.example.erp.app

import android.content.Context
import android.util.Base64
import com.example.erp.core.PrivateNetwork
import com.example.erp.core.Reply
import java.io.File
import java.net.Authenticator
import java.net.InetSocketAddress
import java.net.PasswordAuthentication
import java.net.Proxy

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

    /** The line for This phone; null: nothing to say (the setting is off). */
    @Volatile
    var line: String? = null
        private set

    private const val STATE = "pn.state."
    private const val JOINED = "pn.joined"
    private const val USER = "pn"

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
    fun follow(context: Context, on: Boolean, signedIn: Boolean, serverHost: String, join: () -> Reply) {
        when (PrivateNetwork.want(on, library != null, signedIn, Session.isOpen)) {
            PrivateNetwork.Want.OFF -> {
                close()
                line = if (on) line else null
            }
            PrivateNetwork.Want.NOT_IN_BUILD -> {
                close()
                line = PrivateNetwork.NOT_IN_BUILD_LINE
            }
            PrivateNetwork.Want.JOIN -> if (up == null) {
                line = PrivateNetwork.CONNECTING
                line = if (start(context, serverHost, join)) PrivateNetwork.CONNECTED else PrivateNetwork.FAILED
            }
        }
    }

    private fun start(context: Context, serverHost: String, join: () -> Reply): Boolean {
        val lib = library ?: return false
        val safe = Safe(context)
        val kept = safe.get(JOINED)?.split('\n')?.takeIf { it.size == 2 }
        val made = generation
        started++
        // With a kept node: rejoin with no key. A failed rejoin (the control server removed the idle node): a new key, once.
        for (fresh in if (kept != null) listOf(false, true) else listOf(true)) {
            val joined = if (fresh) PrivateNetwork.read(join()) ?: return false else null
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
                return false
            }
            return true
        }
        return false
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

    /** The lock (on the main thread): the node stops on its own thread; its state stays sealed for the next unlock. */
    fun locked() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        Thread({ stop(was.node) }, "pn-close").start()
    }

    private fun close() {
        val was = synchronized(gate) { up.also { up = null } } ?: return
        stop(was.node)
    }

    /**
     * Every wipe (sign-out, the safety sign-out, the key's erase), through [Safe.wipe]: the node is told to leave (best
     * effort, on its own thread: a wipe never waits for the network), its sealed state and its folder go.
     */
    fun wipe(context: Context) {
        // The joins begun so far, read before the generation changes (review of b98): a join that reads the old
        // generation is counted here or makes the cleanup below stand aside; either way it never loses its state.
        val joinsBefore = started
        val (was, now) = synchronized(gate) {
            generation++
            (up to generation).also { up = null }
        }
        line = null
        forgetState(context)
        dir(context).deleteRecursively()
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

    /** [made]: the wipe generation it was made in; after a wipe it writes nothing (a leaving node never writes its key back). */
    private class SealedStore(private val safe: Safe, private val made: Int) : Store {
        override fun read(key: String): ByteArray = safe.get(STATE + key)?.let { Base64.decode(it, Base64.NO_WRAP) } ?: ByteArray(0)
        override fun write(key: String, value: ByteArray): Boolean = generation == made && safe.put(STATE + key, Base64.encodeToString(value, Base64.NO_WRAP))
    }
}
