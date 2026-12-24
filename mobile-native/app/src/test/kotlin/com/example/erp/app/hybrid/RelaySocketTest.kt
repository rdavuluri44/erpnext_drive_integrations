package com.example.erp.app.hybrid

import com.example.erp.core.hybrid.Hybrid
import java.io.DataInputStream
import java.io.IOException
import java.io.OutputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.security.MessageDigest
import java.util.Base64
import java.util.concurrent.CompletableFuture
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The tunnel's WebSocket against a pretend relay on this computer (plain socket; the real one is TLS to the relay). */
class RelaySocketTest {
    private class Relay(val answer: (key: String) -> String, val talk: (DataInputStream, OutputStream) -> Unit = { _, _ -> }) : AutoCloseable {
        val server = ServerSocket(0, 1, InetAddress.getLoopbackAddress())
        val request = CompletableFuture<List<String>>()
        val done = CompletableFuture<Unit>()

        init {
            Thread {
                try {
                    server.accept().use { socket ->
                        socket.soTimeout = 10_000
                        val input = DataInputStream(socket.getInputStream())
                        val lines = mutableListOf<String>()
                        val line = StringBuilder()
                        while (true) {
                            val c = input.read()
                            if (c == '\n'.code) {
                                if (line.toString() == "\r") break
                                lines += line.toString().trimEnd('\r')
                                line.setLength(0)
                            } else line.append(c.toChar())
                        }
                        request.complete(lines)
                        val key = lines.first { it.startsWith("Sec-WebSocket-Key: ") }.removePrefix("Sec-WebSocket-Key: ")
                        socket.getOutputStream().write(answer(key).toByteArray(Charsets.US_ASCII))
                        talk(input, socket.getOutputStream())
                        done.complete(Unit)
                    }
                } catch (e: Exception) {
                    request.completeExceptionally(e)
                    done.completeExceptionally(e)
                }
            }.apply { isDaemon = true }.start()
        }

        fun connect(): Socket = Socket(InetAddress.getLoopbackAddress(), server.localPort).apply { soTimeout = 10_000 }

        override fun close() = server.close()
    }

    private fun accept(key: String) = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray()))

    private fun upgraded(key: String, extra: String = "X-Cable-Routing-Id: 0a0b0c\r\n") =
        "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept(key)}\r\nSec-WebSocket-Protocol: fido.cable\r\n$extra\r\n"

    /** A frame from the relay: never masked. */
    private fun frame(opcode: Int, payload: ByteArray, fin: Boolean = true): ByteArray {
        val head = if (payload.size < 126) byteArrayOf(((if (fin) 0x80 else 0) or opcode).toByte(), payload.size.toByte())
        else byteArrayOf(((if (fin) 0x80 else 0) or opcode).toByte(), 126, (payload.size shr 8).toByte(), payload.size.toByte())
        return head + payload
    }

    /** Reads one frame from the phone: it must be masked. */
    private fun readMasked(input: DataInputStream): Pair<Int, ByteArray> {
        val first = input.readUnsignedByte()
        val second = input.readUnsignedByte()
        assertTrue("the phone masks its frames", second and 0x80 != 0)
        val length = when (val low = second and 0x7f) {
            126 -> input.readUnsignedShort()
            127 -> input.readLong().toInt()
            else -> low
        }
        val mask = ByteArray(4).also { input.readFully(it) }
        val payload = ByteArray(length).also { input.readFully(it) }
        return (first and 0x0f) to ByteArray(length) { (payload[it].toInt() xor mask[it % 4].toInt()).toByte() }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun theUpgradeIsTheStandardsAndMessagesGoBothWays() {
        val got = CompletableFuture<List<Pair<Int, ByteArray>>>()
        Relay({ upgraded(it) }) { input, output ->
            val seen = mutableListOf(readMasked(input), readMasked(input))
            output.write(frame(2, byteArrayOf(1, 2, 3)))
            output.write(frame(9, byteArrayOf(7))) // ping
            // One message in two frames with a ping between them; then one with the 8-byte length form.
            output.write(frame(2, ByteArray(200) { 4 }, fin = false) + frame(9, byteArrayOf(6)) + frame(0, ByteArray(100) { 5 }))
            output.write(byteArrayOf(0x82.toByte(), 127, 0, 0, 0, 0, 0, 0, 0, 3, 7, 8, 9))
            seen += readMasked(input) // the pong
            seen += readMasked(input) // the second pong
            output.write(frame(8, ByteArray(0)))
            seen += readMasked(input) // the phone's close
            got.complete(seen)
        }.use { relay ->
            val socket = RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00ff")
            val request = relay.request.get(5, TimeUnit.SECONDS)
            assertEquals("GET /cable/new/00ff HTTP/1.1", request.first())
            for (header in listOf("Host: relay.example", "Upgrade: websocket", "Connection: Upgrade", "Sec-WebSocket-Version: 13", "Sec-WebSocket-Protocol: fido.cable")) {
                assertTrue(header, header in request)
            }
            assertEquals("0a0b0c", socket.headers["x-cable-routing-id"])
            socket.send(byteArrayOf(9, 8))
            socket.send(ByteArray(300) { 6 }) // the two-byte length
            assertArrayEquals(byteArrayOf(1, 2, 3), socket.receive())
            assertArrayEquals(ByteArray(200) { 4 } + ByteArray(100) { 5 }, socket.receive())
            assertArrayEquals(byteArrayOf(7, 8, 9), socket.receive())
            assertNull(socket.receive()) // closed
            val seen = got.get(5, TimeUnit.SECONDS)
            assertEquals(2, seen[0].first)
            assertArrayEquals(byteArrayOf(9, 8), seen[0].second)
            assertArrayEquals(ByteArray(300) { 6 }, seen[1].second)
            assertEquals(10, seen[2].first)
            assertArrayEquals(byteArrayOf(7), seen[2].second)
            assertEquals(10, seen[3].first)
            assertArrayEquals(byteArrayOf(6), seen[3].second)
            assertEquals(8, seen[4].first)
            socket.close()
        }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun anythingButTheExactUpgradeIsRefused() {
        val answers = listOf<(String) -> String>(
            { "HTTP/1.1 302 Found\r\nLocation: /elsewhere\r\n\r\n" }, // no redirect is followed
            { "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: AAAA\r\nSec-WebSocket-Protocol: fido.cable\r\n\r\n" }, // wrong accept
            { upgraded(it).replace("fido.cable", "other") }, // another protocol
            { upgraded(it).replace("Upgrade: websocket", "Upgrade: h2c") },
            { upgraded(it).replace("Connection: Upgrade\r\n", "") }, // no Connection: Upgrade
            { "HTTP/1.1 101 OK\r\n" + "X: " + "a".repeat(9000) + "\r\n\r\n" }, // too long
            { "HTTP/1.1 101 OK\r\nbroken line\r\n\r\n" },
        )
        for (answer in answers) Relay(answer).use { relay ->
            assertThrows(IOException::class.java) { RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00") }
        }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun aMaskedTextOrOversizedFrameFromTheRelayIsRefused() {
        val bad = listOf(
            byteArrayOf(0x82.toByte(), 0x81.toByte(), 1, 2, 3, 4, 5), // masked by the relay
            frame(1, "text".toByteArray()), // text
            byteArrayOf(0x82.toByte(), 127, 0, 0, 0, 0, 0, 2, 0, 1), // above the message limit
            frame(0, byteArrayOf(1)), // a continuation without a start
        )
        for (frame in bad) Relay({ upgraded(it) }) { _, output -> output.write(frame); output.flush(); Thread.sleep(200) }.use { relay ->
            val socket = RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00")
            assertThrows(IOException::class.java) { socket.receive() }
            socket.close()
        }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun theLargestPingIsAnsweredAndManySmallFragmentsArriveWhole() {
        val pong = CompletableFuture<Pair<Int, ByteArray>>()
        val pieces = (0 until 1000).map { ByteArray(10) { _ -> it.toByte() } }
        Relay({ upgraded(it) }) { input, output ->
            output.write(frame(9, ByteArray(125) { 3 })) // RFC 6455 5.5: 125 bytes is the most a ping may carry
            output.flush()
            pong.complete(readMasked(input))
            pieces.forEachIndexed { i, piece -> output.write(frame(if (i == 0) 2 else 0, piece, fin = i == pieces.lastIndex)) }
            output.flush()
            readMasked(input) // the phone's close
        }.use { relay ->
            val socket = RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00")
            assertArrayEquals(pieces.fold(ByteArray(0)) { all, piece -> all + piece }, socket.receive())
            assertEquals(10, pong.get(5, TimeUnit.SECONDS).first)
            assertArrayEquals(ByteArray(125) { 3 }, pong.get(5, TimeUnit.SECONDS).second)
            socket.close()
        }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun aMessageInFragmentsAboveTheLimitIsRefused() {
        val read = CountDownLatch(1)
        Relay({ upgraded(it) }) { _, output ->
            // 1 KB fragments, never finished: exactly the limit is still collected, the next fragment is refused.
            repeat(Hybrid.MAX_MESSAGE_BYTES / 1024 + 1) { output.write(frame(if (it == 0) 2 else 0, ByteArray(1024), fin = false)) }
            output.flush()
            read.await(10, TimeUnit.SECONDS)
        }.use { relay ->
            val socket = RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00")
            assertEquals("the relay's message is too large", assertThrows(IOException::class.java) { socket.receive() }.message)
            read.countDown()
            socket.close()
        }
    }

    @Test(timeout = 30_000) // never longer: a stuck socket fails the test instead of holding the build
    fun controlFramesAreWholeAndSmallAndPingsAreCounted() { // RFC 6455 5.5
        val cases = listOf(
            frame(9, ByteArray(126)) to "the relay sent a broken control frame (9)", // a ping above 125 bytes
            frame(9, byteArrayOf(1), fin = false) to "the relay sent a broken control frame (9)", // a fragmented ping
            frame(8, ByteArray(126)) to "the relay sent a broken control frame (8)", // a close above 125 bytes
            (1..RelaySocket.MAX_PINGS + 1).fold(ByteArray(0)) { all, _ -> all + frame(9, byteArrayOf(1)) } to "the relay pinged too often",
        )
        for ((bytes, message) in cases) {
            val read = CountDownLatch(1) // the relay stays open until the phone has read everything: the pongs must have somewhere to go
            Relay({ upgraded(it) }) { _, output -> output.write(bytes); output.flush(); read.await(10, TimeUnit.SECONDS) }.use { relay ->
                val socket = RelaySocket.open(relay.connect(), "relay.example", "/cable/new/00")
                assertEquals(message, assertThrows(IOException::class.java) { socket.receive() }.message)
                // The close frame goes while the relay still listens. Released first, the relay closes with the pongs
                // unread, which Linux answers with a reset, and this close then fails (on the phone closeQuietly).
                socket.close()
                read.countDown()
            }
        }
    }
}
