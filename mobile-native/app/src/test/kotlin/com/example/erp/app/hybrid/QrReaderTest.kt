package com.example.erp.app.hybrid

import com.example.erp.core.ComputerChanges
import com.example.erp.core.hybrid.Hybrid
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.Reader
import com.google.zxing.Result
import com.google.zxing.multi.MultipleBarcodeReader
import com.google.zxing.qrcode.QRCodeWriter
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The QR reader's decoding ([readQr], [isSignInCode]) on frames made here with ZXing's own encoder: no camera. A
 * computer's code reads back exactly and is taken; any other code is read but refused; a damaged or empty frame gives
 * nothing; either reader failing inside (a crafted code) gives nothing and takes nothing down. The camera itself
 * (permission, preview, Back) is only seen on a phone. Robolectric only for the log line.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class QrReaderTest {
    /** A computer's code as Chrome shows it: CBOR {0: its compressed key, 1: a 16-byte secret}, written as digits. */
    private fun computersCode(): String {
        val key = Hybrid.newKeyPair().public as ECPublicKey
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val x = Hybrid.uncompressed(key).copyOfRange(1, 33)
        val data = byteArrayOf(0xa2.toByte(), 0, 0x58, 33, if (key.w.affineY.testBit(0)) 3 else 2) + x + byteArrayOf(1, 0x50) + secret
        val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
        return "FIDO:/" + data.toList().chunked(7).joinToString("") { chunk ->
            val n = ByteBuffer.wrap((chunk + List(8 - chunk.size) { 0.toByte() }).toByteArray()).order(ByteOrder.LITTLE_ENDIAN).long
            n.toString().padStart(if (chunk.size == 7) 17 else tail[chunk.size], '0')
        }
    }

    private val side = 480
    private val stride = 512 // a camera's rows are often longer than the picture is wide

    /** One frame's brightness plane with [text] as a QR code filling it (black 0, white 255). */
    private fun frame(text: String): ByteArray {
        val code = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, side, side)
        return ByteArray(stride * side) { i -> if (i % stride < side && code[i % stride, i / stride]) 0 else 0xff.toByte() }
    }

    private fun read(frame: ByteArray) = readQr(frame, stride, side, side)

    @Test
    fun aComputersCodeReadsBackExactlyAndIsTaken() {
        val code = computersCode()
        val read = read(frame(code))
        assertEquals(code, read)
        assertTrue(isSignInCode(read!!))
        Hybrid.parseQr(read) // the session's own parser takes it: a key on the curve and a 16-byte secret
    }

    /**
     * Codes the reader's own finder misses in every frame (it takes a wrong three of the corner marks; found among
     * random computers' codes, about one in a hundred): read back by the second pass. Without it the first one failed.
     */
    @Test
    fun aCodeTheFirstFinderMissesIsStillRead() {
        for (code in listOf(
            "FIDO:/36159648052019362517504260955290002947359204206924906679436391951748420183462729101113390517755152194814879776992034464160019135683026",
            "FIDO:/47771590352961698155047201089829622894681821942572733944172591530208474738395282982091384798092689634112584054587181617138310585068454",
            "FIDO:/18631237976981666479019694375712695618968657817783613758585579473897531477198446149280693045506036403342128917722207865102944711570440",
            "FIDO:/52017908554399906442167659727653351224559397932823338648358147810830660239593874880736416451923197157816953029530969300254591113137206",
            "FIDO:/44441173927395490251461754878208861598112921713195011969755259916237015958581689048402709364718289397759458072405644540063790402107429",
        )) {
            assertNull(code, runCatching { com.google.zxing.qrcode.QRCodeReader().decode(BinaryBitmap(com.google.zxing.common.HybridBinarizer(com.google.zxing.PlanarYUVLuminanceSource(frame(code), stride, side, 0, 0, side, side, false)))).text }.getOrNull())
            assertEquals(code, read(frame(code)))
        }
    }

    /** Two codes side by side in one frame (the left one [left], the right one [right]), each as large as [frame] draws it. */
    private fun twoCodes(left: String, right: String, takes: (String) -> Boolean = ::isSignInCode): String? {
        val a = QRCodeWriter().encode(left, BarcodeFormat.QR_CODE, side, side)
        val b = QRCodeWriter().encode(right, BarcodeFormat.QR_CODE, side, side)
        val wide = 2 * side
        val bytes = ByteArray(wide * side) { i ->
            val x = i % wide
            val y = i / wide
            if (if (x < side) a[x, y] else b[x - side, y]) 0 else 0xff.toByte()
        }
        return readQr(bytes, wide, wide, side, takes = takes)
    }

    /** Two different sign-in codes in one frame: refused, never guessed between; the screen asks for one (S6). */
    @Test
    fun twoSignInCodesInOneFrameAreRefused() {
        val read = twoCodes(computersCode(), computersCode())
        assertEquals(TWO_SIGN_IN_CODES, read)
        assertFalse(isSignInCode(read!!))
    }

    /** A sign-in code beside another code (a poster, a Wi-Fi code): the sign-in code is read, on either side. */
    @Test
    fun aSignInCodeBesideAnotherCodeIsRead() {
        val code = computersCode()
        assertEquals(code, twoCodes(code, "A web address to sign in"))
        assertEquals(code, twoCodes("WIFI:S:Site A;T:WPA;P:example;;", code))
    }

    /**
     * P364: read for the admin's change from the computer, only its code counts: found beside a sign-in code, two of them
     * refused, and a sign-in code alone is read but not taken (as a change's code is not by the sign-in).
     */
    @Test
    fun forAChangeFromTheComputerOnlyItsCodeIsTaken() {
        val takes = { text: String -> ComputerChanges.id(text) != null }
        val change = "ERP-CHANGE:1:abcDEF0123456789_-abcd"
        val signIn = computersCode()
        assertEquals(change, twoCodes(signIn, change, takes))
        assertEquals(change, twoCodes(change, signIn, takes))
        assertEquals(signIn, twoCodes(signIn, change))
        assertEquals(TWO_SIGN_IN_CODES, twoCodes(change, change.replace("abcd", "wxyz"), takes))
        assertFalse(takes(TWO_SIGN_IN_CODES))
        val alone = readQr(frame(signIn), stride, side, side, takes = takes)
        assertEquals(signIn, alone)
        assertFalse(takes(alone!!))
        assertFalse(isSignInCode(change))
    }

    @Test
    fun anyOtherCodeIsReadButRefused() {
        for (other in listOf("A web address to sign in", "WIFI:S:Site A;T:WPA;P:example;;", "FIDO:", "123456")) {
            val read = read(frame(other))
            assertEquals(other, read)
            assertFalse(other, isSignInCode(read!!))
        }
        assertFalse(isSignInCode("A code: FIDO:/0123"))
        assertFalse(isSignInCode("FIDO:0123"))
    }

    @Test
    fun aDamagedOrEmptyFrameGivesNothing() {
        // A band across the middle third wiped white: more than the code's error correction can mend.
        val damaged = frame(computersCode()).also { for (y in side / 3 until 2 * side / 3) it.fill(0xff.toByte(), y * stride, y * stride + side) }
        assertNull(read(damaged))
        assertNull(read(ByteArray(stride * side) { 0xff.toByte() }))
        val noise = SecureRandom()
        assertNull(read(ByteArray(stride * side) { if (noise.nextBoolean()) 0 else 0xff.toByte() }))
    }

    @Test
    fun aReaderThatFailsInsideGivesNothingAndNoCrash() {
        for (fault in listOf(IllegalStateException("crafted"), ArrayIndexOutOfBoundsException(7), IllegalArgumentException("crafted"))) {
            val failing = object : Reader {
                override fun decode(image: BinaryBitmap): Result = throw fault
                override fun decode(image: BinaryBitmap, hints: Map<DecodeHintType, *>?): Result = throw fault
                override fun reset() = Unit
            }
            assertNull(fault.javaClass.simpleName, readQr(frame(computersCode()), stride, side, side, failing))
            // The second pass (the multi-code reader) failing inside: nothing either, and no crash.
            val failingMulti = object : MultipleBarcodeReader {
                override fun decodeMultiple(image: BinaryBitmap): Array<Result> = throw fault
                override fun decodeMultiple(image: BinaryBitmap, hints: Map<DecodeHintType, *>?): Array<Result> = throw fault
            }
            assertNull(fault.javaClass.simpleName, readQr(frame(computersCode()), stride, side, side, multi = failingMulti))
        }
    }
}
