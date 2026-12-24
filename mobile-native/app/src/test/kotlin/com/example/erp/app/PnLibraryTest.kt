package com.example.erp.app

import java.io.IOException
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test

/**
 * The adapter between [PrivateLink] and the Go binding (b98), against a pretend binding in the binding's own shapes
 * (Go errors thrown, Go ints as Long): what it passes, the safe's refusal turned into Go's error, the port checked,
 * the name fixed, a library that cannot load turned into a failed join. The real binding is proven against the test
 * control server from the Go side (`pn_test.go`).
 */
class PnLibraryTest {
    private companion object {
        const val CONTROL = "control.example.com"
    }

    private class Pretend(var port: Long = 18123, var secret: String = "made-up-proxy-secret", var loadFails: Boolean = false) : PnGo {
        var config: PnGo.Config? = null
        var fed: (() -> String)? = null
        var closed = 0
        var left = 0
        var read: ((String) -> ByteArray)? = null
        var write: ((String, ByteArray) -> Unit)? = null

        override fun setInterfaces(get: () -> String) {
            if (loadFails) throw UnsatisfiedLinkError("made-up: no libgojni.so")
            fed = get
        }

        override fun start(config: PnGo.Config, read: (String) -> ByteArray, write: (String, ByteArray) -> Unit): PnGo.Node {
            this.config = config
            this.read = read
            this.write = write
            return object : PnGo.Node {
                override val port = this@Pretend.port
                override val secret = this@Pretend.secret
                override fun close() {
                    closed++
                }
                override fun leave() {
                    left++
                }
            }
        }
    }

    private class Kept(var writable: Boolean = true) : PrivateLink.Store {
        val m = HashMap<String, ByteArray>()
        override fun read(key: String) = m[key] ?: ByteArray(0)
        override fun write(key: String, value: ByteArray): Boolean = writable.also { if (it) m[key] = value }
    }

    private fun start(go: Pretend, store: PrivateLink.Store = Kept(), hostname: String = PrivateLink.HOSTNAME) =
        PnLibrary(go) { "lo 1 65536 true true false false | 127.0.0.1/8" }.start("/data/pn", hostname, "https://" + CONTROL, "made-up-key", "erp.example.com:443", "100.100.0.5:443", store)

    @Test
    fun passesEverythingToGo() {
        val go = Pretend()
        val running = start(go)
        val c = go.config!!
        assertEquals(listOf("/data/pn", "https://" + CONTROL, "made-up-key", "app-phone", "erp.example.com:443", "100.100.0.5:443"), listOf(c.dir, c.controlUrl, c.authKey, c.hostname, c.host, c.target))
        assertEquals(PnLibrary.UP_SECONDS, c.upSeconds)
        assertEquals("the phone's interfaces reach Go", "lo 1 65536 true true false false | 127.0.0.1/8", go.fed!!())
        assertEquals(18123, running.port)
        assertEquals("made-up-proxy-secret", running.secret)
        running.close()
        running.leave()
        assertEquals(1, go.closed)
        assertEquals(1, go.left)
    }

    @Test
    fun theSafesRefusalIsGosError() {
        val store = Kept()
        val go = Pretend()
        start(go, store)
        go.write!!("_machinekey", byteArrayOf(1, 2, 3))
        assertArrayEquals(byteArrayOf(1, 2, 3), go.read!!("_machinekey"))
        assertEquals("nothing kept reads as empty (Go: no state)", 0, go.read!!("other").size)
        store.writable = false // locked, or the phone is full
        try {
            go.write!!("_machinekey", byteArrayOf(4))
            fail("a refused write must reach Go as an error")
        } catch (_: IOException) {
        }
        assertArrayEquals(byteArrayOf(1, 2, 3), store.m["_machinekey"])
    }

    @Test
    fun aBadProxyIsClosedAndRefused() {
        for (go in listOf(Pretend(port = 0), Pretend(port = 70000), Pretend(port = -1), Pretend(secret = ""))) {
            try {
                start(go)
                fail("accepted port ${go.port}, secret '${go.secret}'")
            } catch (_: IllegalStateException) {
            }
            assertEquals("the node behind it is stopped", 1, go.closed)
        }
    }

    @Test
    fun theNameIsFixed() {
        val go = Pretend()
        try {
            start(go, hostname = "someones-phone")
            fail("another name was accepted")
        } catch (_: IllegalArgumentException) {
        }
        assertEquals("nothing started", null, go.config)
    }

    @Test
    fun aLibraryThatCannotLoadIsAFailedJoin() {
        // PrivateLink catches an Exception as a failed join; an Error (UnsatisfiedLinkError) would end the app.
        val go = Pretend(loadFails = true)
        try {
            start(go)
            fail("no failure")
        } catch (e: IllegalStateException) {
            assertTrue(e.cause is UnsatisfiedLinkError)
        }
    }

    @Test
    fun interfacesTextReadsAsGoExpects() {
        // The computer's own interfaces, in the line form pn/interfaces.go parses (TestParseInterfaces holds the same form).
        val lines = interfacesText().lines().filter { it.isNotBlank() }
        val form = Regex("""\S+ \d+ \d+ (true|false) (true|false) (true|false) (true|false) \|( [0-9a-fA-F.:]+/\d+)* ?""")
        assertTrue("no interfaces read", lines.isNotEmpty())
        lines.forEach { assertTrue("not in Go's form: $it", form.matches(it)) }
        assertTrue("the loopback is listed as one", lines.any { it.split(' ')[4] == "true" && "127.0.0.1/8" in it })
        assertFalse("no zone in an address", lines.any { '%' in it })
    }
}
