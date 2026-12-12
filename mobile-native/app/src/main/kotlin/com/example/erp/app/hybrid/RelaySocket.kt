package com.example.erp.app.hybrid

import com.example.erp.core.hybrid.Hybrid
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/**
 * The tunnel to the relay (the own QR route): one WebSocket (RFC 6455) over the phone's own TLS, to the standard's
 * relay only. The platform has no WebSocket client and the app no library for one (OkHttp would be the vetted choice,
 * not added without asking), so this is the minimum: the upgrade with its accept check and the `fido.cable`
 * subprotocol, binary messages out (masked) and in (unmasked, continued frames joined), ping answered, close. No
 * redirect is followed; anything unexpected is an [IOException]. The relay only ever sees the encrypted channel.
 *
 * [open] makes the connection; the real one is TLS to [Hybrid.RELAY_HOST] on 443 with the host name checked, a test
 * hands in a plain socket on this computer.
 */
internal class RelaySocket private constructor(private val socket: Socket, private val input: InputStream, private val output: OutputStream, val headers: Map<String, String>) {
    private val random = SecureRandom()

    /** One writer at a time: two writers must never mix their frames. */
    private val writing = ReentrantLock()
    private var closeSent = false // under [writing]
    private var pings = 0 // on the reading thread

    /** One binary message to the relay. */
    fun send(message: ByteArray) = writing.withLock { frame(OP_BINARY, message) }

    /** The next whole binary message; null when the relay closed the tunnel. Blocks: run it on its own thread. */
    fun receive(): ByteArray? {
        var joined: ByteArrayOutputStream? = null // a message in several frames, collected
        while (true) {
            val first = read()
            val second = read()
            val fin = first and 0x80 != 0
            val opcode = first and 0x0f
            if (first and 0x70 != 0) throw IOException("the relay used an extension")
            if (second and 0x80 != 0) throw IOException("the relay masked its frame")
            val length = when (val low = second and 0x7f) {
                126 -> (read() shl 8) or read()
                127 -> {
                    var n = 0L
                    repeat(8) { n = (n shl 8) or read().toLong() }
                    if (n !in 0..Hybrid.MAX_MESSAGE_BYTES.toLong()) throw IOException("the relay's message is too large")
                    n.toInt()
                }
                else -> low
            }
            if (length > Hybrid.MAX_MESSAGE_BYTES) throw IOException("the relay's message is too large")
            // RFC 6455 5.5: a control frame (close, ping, pong) is whole and at most 125 bytes. Pings are counted against
            // a flood only; the session's own time limits end the tunnel whatever the relay sends.
            if (opcode >= OP_CLOSE && (!fin || length > MAX_CONTROL_BYTES)) throw IOException("the relay sent a broken control frame ($opcode)")
            if (opcode == OP_PING && ++pings > MAX_PINGS) throw IOException("the relay pinged too often")
            val payload = readFully(length)
            when (opcode) {
                OP_BINARY, OP_CONTINUATION -> {
                    if ((opcode == OP_BINARY) != (joined == null)) throw IOException("the relay broke a message")
                    if (fin && joined == null) return payload
                    val all = joined ?: ByteArrayOutputStream().also { joined = it }
                    if (all.size() + payload.size > Hybrid.MAX_MESSAGE_BYTES) throw IOException("the relay's message is too large")
                    all.write(payload)
                    if (fin) return all.toByteArray()
                }
                OP_CLOSE -> {
                    writing.withLock { sendClose() }
                    return null
                }
                OP_PING -> writing.withLock { frame(OP_PONG, payload) }
                OP_PONG -> Unit
                else -> throw IOException("the relay sent a text or unknown frame ($opcode)")
            }
        }
    }

    /**
     * Ends the tunnel; a blocked [receive] then ends with an [IOException]. The close frame goes only when no other write
     * holds the line (a stalled write never holds up the end); the socket is closed in any case.
     */
    fun close() {
        try {
            if (writing.tryLock()) {
                try {
                    sendClose()
                } finally {
                    writing.unlock()
                }
            }
        } finally {
            socket.close()
        }
    }

    private fun sendClose() {
        if (closeSent) return
        closeSent = true
        frame(OP_CLOSE, ByteArray(0))
    }

    private fun frame(opcode: Int, payload: ByteArray) {
        val mask = ByteArray(4).also { random.nextBytes(it) }
        val head = when {
            payload.size < 126 -> byteArrayOf((0x80 or opcode).toByte(), (0x80 or payload.size).toByte())
            payload.size < 0x10000 -> byteArrayOf((0x80 or opcode).toByte(), (0x80 or 126).toByte(), (payload.size shr 8).toByte(), payload.size.toByte())
            else -> byteArrayOf((0x80 or opcode).toByte(), (0x80 or 127).toByte(), 0, 0, 0, 0) + ByteArray(4) { (payload.size shr (24 - 8 * it)).toByte() }
        }
        output.write(head + mask + ByteArray(payload.size) { (payload[it].toInt() xor mask[it % 4].toInt()).toByte() })
        output.flush()
    }

    private fun read(): Int = input.read().also { if (it < 0) throw EOFException("the relay connection ended") }

    private fun readFully(n: Int): ByteArray {
        val out = ByteArray(n)
        var at = 0
        while (at < n) {
            val got = input.read(out, at, n - at)
            if (got < 0) throw EOFException("the relay connection ended")
            at += got
        }
        return out
    }

    companion object {
        private const val OP_CONTINUATION = 0
        private const val OP_BINARY = 2
        private const val OP_CLOSE = 8
        private const val OP_PING = 9
        private const val OP_PONG = 10
        private const val GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
        private const val MAX_HEADERS = 8192
        private const val MAX_CONTROL_BYTES = 125

        /** Flood control only: one ping a second over the longest sign-in, and a quarter more. */
        internal const val MAX_PINGS = ((Hybrid.SESSION_MS + Hybrid.AFTER_ANSWER_MS) / 1000 * 5 / 4).toInt()

        /**
         * The real connection: [raw] connected to the relay, then TLS over it, its certificate checked by the phone and its
         * name checked here. Closing [raw] from another thread ends any of these steps at once.
         */
        fun tls(raw: Socket, timeoutMs: Int): Socket {
            try {
                raw.connect(InetSocketAddress(Hybrid.RELAY_HOST, 443), timeoutMs)
                raw.soTimeout = timeoutMs
                // The host name here also goes out as the TLS server name; the phone's trust store checks the certificate.
                val tls = (SSLSocketFactory.getDefault() as SSLSocketFactory).createSocket(raw, Hybrid.RELAY_HOST, 443, true) as SSLSocket
                tls.startHandshake()
                if (!HttpsURLConnection.getDefaultHostnameVerifier().verify(Hybrid.RELAY_HOST, tls.session)) throw IOException("the relay's certificate is not for its name")
                return tls
            } catch (e: IOException) {
                raw.close()
                throw e
            }
        }

        /**
         * Opens a new tunnel at [path] (`/cable/new/<tunnel ID>`): the upgrade, its answer checked (101, the accept
         * value, websocket, `fido.cable`). [socket] is already connected; it is closed when anything fails.
         */
        fun open(socket: Socket, host: String, path: String): RelaySocket {
            try {
                val key = Base64.getEncoder().encodeToString(ByteArray(16).also { SecureRandom().nextBytes(it) })
                val output = socket.getOutputStream()
                output.write(
                    ("GET $path HTTP/1.1\r\nHost: $host\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n" +
                        "Sec-WebSocket-Key: $key\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: ${Hybrid.SUBPROTOCOL}\r\n\r\n").toByteArray(Charsets.US_ASCII),
                )
                output.flush()
                val input = BufferedInputStream(socket.getInputStream())
                val lines = headerLines(input)
                if (!lines.first().matches(Regex("HTTP/1\\.1 101( .*)?"))) throw IOException("the relay did not open a tunnel: ${lines.first().take(12)}")
                val headers = lines.drop(1).associate { line ->
                    val colon = line.indexOf(':')
                    if (colon <= 0) throw IOException("the relay's answer is damaged")
                    line.substring(0, colon).trim().lowercase() to line.substring(colon + 1).trim()
                }
                val accept = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1").digest((key + GUID).toByteArray(Charsets.US_ASCII)))
                if (headers["sec-websocket-accept"] != accept) throw IOException("the relay's accept value is wrong")
                if (!headers["upgrade"].equals("websocket", ignoreCase = true)) throw IOException("the relay did not upgrade")
                if (headers["connection"]?.split(',')?.none { it.trim().equals("upgrade", ignoreCase = true) } != false) throw IOException("the relay did not upgrade")
                if (headers["sec-websocket-protocol"] != Hybrid.SUBPROTOCOL) throw IOException("the relay chose another protocol")
                socket.soTimeout = 0 // the session's own time limits end a silent tunnel by closing it
                return RelaySocket(socket, input, output, headers)
            } catch (e: IOException) {
                socket.close()
                throw e
            }
        }

        /** The answer's lines up to the empty one, at most [MAX_HEADERS] bytes, ASCII only. */
        private fun headerLines(input: InputStream): List<String> {
            val lines = mutableListOf<String>()
            val line = StringBuilder()
            var total = 0
            while (true) {
                val c = input.read()
                if (c < 0) throw EOFException("the relay ended its answer early")
                if (++total > MAX_HEADERS) throw IOException("the relay's answer is too long")
                if (c == '\n'.code) {
                    if (line.endsWith('\r')) line.setLength(line.length - 1)
                    if (line.isEmpty()) return lines.also { if (it.isEmpty()) throw IOException("the relay's answer is empty") }
                    lines += line.toString()
                    line.setLength(0)
                } else if (c in 0x20..0x7e || c == '\r'.code || c == '\t'.code) line.append(c.toChar()) else throw IOException("the relay's answer is not text")
            }
        }
    }
}
