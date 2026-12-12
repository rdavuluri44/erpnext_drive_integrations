package com.example.erp.app

import java.io.IOException
import java.net.NetworkInterface

/**
 * The node library's calls in the shapes gomobile gives them (b98): a Go error is a thrown exception, a Go int a Long.
 * [PnBinding] holds the real one in a build with the library (`mobile-native/pn`, built by `pn/build-aar.sh`); the
 * adapter's test uses a pretend one.
 */
interface PnGo {
    class Config(val dir: String, val controlUrl: String, val authKey: String, val hostname: String, val host: String, val target: String, val upSeconds: Long)

    interface Node {
        val port: Long
        val secret: String
        fun close()
        fun leave()
    }

    /** Go's `SetInterfaces`: the phone's interface lines for tailscale's network monitor (Android refuses it the kernel's list). */
    fun setInterfaces(get: () -> String)

    fun start(config: Config, read: (String) -> ByteArray, write: (String, ByteArray) -> Unit): Node
}

/** [PrivateLink.Library] on the Go binding: the safe's "not written" becomes Go's error, the port is checked, the name is fixed. */
class PnLibrary(private val go: PnGo, private val interfaces: () -> String = ::interfacesText) : PrivateLink.Library {
    override fun start(dir: String, hostname: String, controlUrl: String, joinKey: String, host: String, target: String, store: PrivateLink.Store): PrivateLink.Running {
        require(hostname == PrivateLink.HOSTNAME) { "pn: the node's name is fixed" }
        val node = try {
            go.setInterfaces(interfaces) // Go keeps the first one only
            go.start(
                PnGo.Config(dir, controlUrl, joinKey, hostname, host, target, UP_SECONDS),
                read = store::read,
                // A locked app or a full phone keeps nothing: Go must hear it, or the node would believe its key is kept.
                write = { key, value -> if (!store.write(key, value)) throw IOException("pn: not kept") },
            )
        } catch (e: LinkageError) {
            // The Go library could not be loaded on this phone: a failed join (the app works as before), never a crash.
            throw IllegalStateException("pn: the library cannot be loaded", e)
        }
        val port = node.port
        if (port !in 1L..65535L || node.secret.isEmpty()) {
            node.close()
            throw IllegalStateException("pn: no proxy")
        }
        return object : PrivateLink.Running {
            override val port = port.toInt()
            override val secret: String = node.secret
            override fun close() = node.close()
            override fun leave() = node.leave()
        }
    }

    companion object {
        /** How long one join may take before it counts as failed (the app then works as before). */
        const val UP_SECONDS = 30L
    }
}

/**
 * The phone's network interfaces as Go's `SetInterfaces` reads them: "name index mtu up loopback pointToPoint multicast |
 * address/bits ...", addresses without their zone. A failure is thrown (Go then sees an error, never an empty list).
 */
fun interfacesText(): String =
    NetworkInterface.getNetworkInterfaces()?.toList().orEmpty().joinToString("\n") { i ->
        val addresses = i.interfaceAddresses.filter { it.address != null }.joinToString(" ") { "${it.address.hostAddress.orEmpty().substringBefore('%')}/${it.networkPrefixLength}" }
        "${i.name} ${i.index.coerceAtLeast(0)} ${i.mtu.coerceAtLeast(0)} ${i.isUp} ${i.isLoopback} ${i.isPointToPoint} ${i.supportsMulticast()} | $addresses"
    }
