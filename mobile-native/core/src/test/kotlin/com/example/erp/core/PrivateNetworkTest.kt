package com.example.erp.core

import com.example.erp.core.PrivateNetwork.Want
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in `PrivateNetwork.kt`. Made-up keys and addresses only. */
class PrivateNetworkTest {
    private val control = "control.example.com"
    private val good = mapOf("key" to "hskey-auth-ABCdef0123456789_x", "control_url" to "https://$control", "server_address" to "100.100.0.5:443", "expires_in" to "600")

    private fun answer(fields: Map<String, String?>, status: Int = 200) = Reply.Answer(status, fields = fields)

    @Test
    fun pn1SettingOffIsOffWhateverElse() {
        for (library in listOf(true, false)) for (signedIn in listOf(true, false)) for (open in listOf(true, false)) {
            assertEquals(Want.OFF, PrivateNetwork.want(on = false, library = library, signedIn = signedIn, unlocked = open))
        }
        assertFalse("off by default", AppSettings.DEFAULTS.privateNetwork)
    }

    @Test
    fun pn2NoLibraryInThisBuild() = assertEquals(Want.NOT_IN_BUILD, PrivateNetwork.want(on = true, library = false, signedIn = true, unlocked = true))

    @Test
    fun pn3SignedOutOrLockedHoldsNoNode() {
        assertEquals(Want.OFF, PrivateNetwork.want(on = true, library = true, signedIn = false, unlocked = true))
        assertEquals(Want.OFF, PrivateNetwork.want(on = true, library = true, signedIn = true, unlocked = false))
    }

    @Test
    fun pn4Join() = assertEquals(Want.JOIN, PrivateNetwork.want(on = true, library = true, signedIn = true, unlocked = true))

    @Test
    fun pn5WholeAnswer() {
        val join = PrivateNetwork.read(answer(good))!!
        assertEquals("100.100.0.5:443", join.serverAddress)
        assertEquals(600, join.expiresInS)
        assertFalse("the key never appears in a log line", join.key in join.toString())
    }

    @Test
    fun pn6ControlServerChecked() {
        for (bad in listOf("http://$control", "https://$control/path", "https://" + "u@$control", "https://$control?a=1", "https://", "control.example.com", "")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("control_url" to bad))))
        }
        assertNull(PrivateNetwork.read(answer(good - "control_url")))
    }

    @Test
    fun pn7PrivateAddressChecked() {
        for (bad in listOf("10.0.0.5:443", "100.63.255.1:443", "100.128.0.1:443", "100.100.0.5", "100.100.0.256:443", "100.100.0.5:0", "100.100.0.5:70000", "erp.example.com:443", "")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("server_address" to bad))))
        }
        assertTrue(PrivateNetwork.privateAddress("100.64.0.1:443"))
        assertTrue(PrivateNetwork.privateAddress("100.127.255.254:8443"))
    }

    @Test
    fun pn8KeyChecked() {
        for (bad in listOf("", "short", "a".repeat(201), "hskey auth with spaces", "hskey-auth-ABCdef0123456789/x")) {
            assertNull(bad, PrivateNetwork.read(answer(good + ("key" to bad))))
        }
        assertNull(PrivateNetwork.read(answer(good + ("key" to null))))
    }

    @Test
    fun pn9ExpiryChecked() {
        for (bad in listOf("0", "3601", "-5", "ten", "6.5", "")) assertNull(bad, PrivateNetwork.read(answer(good + ("expires_in" to bad))))
        assertNull(PrivateNetwork.read(answer(good - "expires_in")))
        assertNotNull(PrivateNetwork.read(answer(good + ("expires_in" to "3600"))))
    }

    @Test
    fun pn10NotAnAnswer() {
        assertNull(PrivateNetwork.read(answer(good, status = 403)))
        assertNull(PrivateNetwork.read(answer(good, status = 201)))
        assertNull(PrivateNetwork.read(Reply.NoConnection("no signal")))
        assertNull(PrivateNetwork.read(Reply.Unsafe("certificate")))
    }

    @Test
    fun pn11TheOneTarget() = assertEquals("erp.example.com:443", PrivateNetwork.target("erp.example.com"))

    @Test
    fun pn12FixedWords() {
        for (line in listOf(PrivateNetwork.CONNECTING, PrivateNetwork.CONNECTED, PrivateNetwork.NOT_IN_BUILD_LINE, PrivateNetwork.FAILED)) {
            assertTrue(line, line.isNotBlank() && !line.contains("tailnet", ignoreCase = true) && !line.contains("node", ignoreCase = true))
        }
    }
}
