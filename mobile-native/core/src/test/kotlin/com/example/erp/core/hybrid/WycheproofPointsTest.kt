package com.example.erp.core.hybrid

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

/**
 * The QR route's own point checks (`Hybrid.decompress`, `Hybrid.fromUncompressed`, `Hybrid.onCurve`) against Project
 * Wycheproof's public-key cases for P-256: `testvectors_v1/ecdh_secp256r1_ecpoint_test.json` of google/wycheproof at
 * commit c0cfeee0654850a5f407628a00381e6e685227cd. Copied as data only (the public point, the result, the flags and
 * comment); no code of the project is used or run. Wycheproof is licensed under the Apache License, Version 2.0
 * (Apache-2.0); this file keeps its case numbers so each row can be found there.
 *
 * Taken: case 1 (normal) and 2 (the same point compressed), every 4th valid EdgeCaseEphemeralKey case (coordinates at
 * the edges), and every invalid case of the file (16 points off the curve, the empty encoding, a compressed x with no
 * point, six points on the twist). Valid and "acceptable" must be read as the same point; invalid must be refused.
 */
class WycheproofPointsTest {
    private class W(val id: Int, val result: String, val public: String)

    private fun unhex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    private fun read(encoded: ByteArray) = if (encoded.size == 33) Hybrid.decompress(encoded) else Hybrid.fromUncompressed(encoded)

    private val cases = listOf(
        W(1, "valid", "0462d5bd3372af75fe85a040715d0f502428e07046868b0bfdfa61d731afe44f26ac333a93a9e70a81cd5a95b5bf8d13990eb741c8c38872b4a07d275a014e30cf"), // Normal: normal case
        W(2, "acceptable", "0362d5bd3372af75fe85a040715d0f502428e07046868b0bfdfa61d731afe44f26"), // CompressedPublic,CompressedPoint: compressed public key
        W(48, "valid", "047fffffffffffffffffffffffeecf2230ffffffffffffffffffffffffffffffff00000001c7c30643abed0af0a49fe352cb483ff9b97dccdf427c658e8793240d"), // EdgeCaseEphemeralKey: y-coordinate of the public key is small
        W(55, "valid", "04000000000000000000000000111124f400000000000000000000000000000000fffffff1ed2c7e5089f4e3af4175307a6c7afad480ac3219831ec8a621cedc5f"), // EdgeCaseEphemeralKey: y-coordinate of the public key is large
        W(62, "valid", "04000000000000000000000002099f55d5ffffffffffffffffffffffffffffffff152c1a22d823a27855ed03f8e2ab5038bb1df4d87e43865f2daf6948ffffffff"), // EdgeCaseEphemeralKey: y-coordinate of the public key has many trailing 1's
        W(69, "valid", "04000000000000000000000000000000000000000000000000000000000000000066485c780e2f83d72433bd5d84a06bb6541c2af31dae871728bf856a174f93f4"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate that satisfies x**2 = 0
        W(73, "valid", "04000000000000000000000000000000000000000000000001000000000000000010048b687675af9815297d73a7f25b1a3c42d33c64b466991a7573b4954aa0b0"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate 2**64 + 0
        W(77, "valid", "04085ec5a4af40176b63189069aeffcb229c96d3e046e0283ed2f9dac21b15ad3c7859f97cb6e203f46bf3438f61282325e94e681b60b5669788aeb0655bf19d38"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate that satisfies x**2 = 5
        W(81, "valid", "0455555555555555555555555555555555555555555555555555555555555555540a46712790e63f981f0103b2a609fa691c5291a17974eb0c3b518faac21535d6"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 2
        W(85, "valid", "040f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f03425ba0d8a018b42861e816c79a17d3b47df8f5f7107c181168e9edc62cb3cf"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 8
        W(89, "valid", "047fff0001fffc0007fff0001fffc0007fff0001fffc0007fff0001fffc0007fff2e2213caf03033e0fd0f7951154f6e6c3a9244a72faca65e9ce9eeb5c8e1cea9"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 30
        W(93, "valid", "048000003ffffff0000007fffffe000000ffffffc000001ffffff8000003fffffc0c3527bd081c1c07b313bc1a0c3f845fb2fe22557699ccc8f1354e61a27b7f88"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 51
        W(97, "valid", "04ffff00000003fffffff00000003fffffff00000003fffffff00000003fffffff2c63650e6a5d332e2987dd09a79008e8faabbd37e49cb016bfb92c8cd0f5da77"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 60
        W(101, "valid", "0400000000ffffffff00000000ffffffff00000000ffffffff00000000fffffffc4de9de6942e770033f5f1defbb36249e6bdf45a33e2ef4ec75a7ad880b5432c8"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 64
        W(105, "valid", "040000000000000000ffffffffffffffff0000000000000000fffffffffffffffd137bd006820a8be23475ea25d8fa05c8ed47fca1236cd5d1f07667db6fcd2979"), // EdgeCaseEphemeralKey: ephemeral key has x-coordinate with repeating bit-pattern of size 128
        W(109, "valid", "04249249246db6db6ddb6db6db6db6db6db6db6db70000000000000000000000005ebbe906d14cfa3e7e90d397973f093a6c678a23bcb2896189ffece5a1ca398e"), // EdgeCaseEphemeralKey: ephemeral key has an x-coordinate of approx p//7
        W(332, "invalid", "0400000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000"), // InvalidCurveAttack: point is not on curve
        W(333, "invalid", "0400000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000001"), // InvalidCurveAttack: point is not on curve
        W(334, "invalid", "040000000000000000000000000000000000000000000000000000000000000000ffffffff00000001000000000000000000000000fffffffffffffffffffffffe"), // InvalidCurveAttack: point is not on curve
        W(335, "invalid", "040000000000000000000000000000000000000000000000000000000000000000ffffffff00000001000000000000000000000000ffffffffffffffffffffffff"), // InvalidCurveAttack: point is not on curve
        W(336, "invalid", "0400000000000000000000000000000000000000000000000000000000000000010000000000000000000000000000000000000000000000000000000000000000"), // InvalidCurveAttack: point is not on curve
        W(337, "invalid", "0400000000000000000000000000000000000000000000000000000000000000010000000000000000000000000000000000000000000000000000000000000001"), // InvalidCurveAttack: point is not on curve
        W(338, "invalid", "040000000000000000000000000000000000000000000000000000000000000001ffffffff00000001000000000000000000000000fffffffffffffffffffffffe"), // InvalidCurveAttack: point is not on curve
        W(339, "invalid", "040000000000000000000000000000000000000000000000000000000000000001ffffffff00000001000000000000000000000000ffffffffffffffffffffffff"), // InvalidCurveAttack: point is not on curve
        W(340, "invalid", "04ffffffff00000001000000000000000000000000fffffffffffffffffffffffe0000000000000000000000000000000000000000000000000000000000000000"), // InvalidCurveAttack: point is not on curve
        W(341, "invalid", "04ffffffff00000001000000000000000000000000fffffffffffffffffffffffe0000000000000000000000000000000000000000000000000000000000000001"), // InvalidCurveAttack: point is not on curve
        W(342, "invalid", "04ffffffff00000001000000000000000000000000fffffffffffffffffffffffeffffffff00000001000000000000000000000000fffffffffffffffffffffffe"), // InvalidCurveAttack: point is not on curve
        W(343, "invalid", "04ffffffff00000001000000000000000000000000fffffffffffffffffffffffeffffffff00000001000000000000000000000000ffffffffffffffffffffffff"), // InvalidCurveAttack: point is not on curve
        W(344, "invalid", "04ffffffff00000001000000000000000000000000ffffffffffffffffffffffff0000000000000000000000000000000000000000000000000000000000000000"), // InvalidCurveAttack: point is not on curve
        W(345, "invalid", "04ffffffff00000001000000000000000000000000ffffffffffffffffffffffff0000000000000000000000000000000000000000000000000000000000000001"), // InvalidCurveAttack: point is not on curve
        W(346, "invalid", "04ffffffff00000001000000000000000000000000ffffffffffffffffffffffffffffffff00000001000000000000000000000000fffffffffffffffffffffffe"), // InvalidCurveAttack: point is not on curve
        W(347, "invalid", "04ffffffff00000001000000000000000000000000ffffffffffffffffffffffffffffffff00000001000000000000000000000000ffffffffffffffffffffffff"), // InvalidCurveAttack: point is not on curve
        W(348, "invalid", ""), // InvalidEncoding: empty
        W(349, "invalid", "02fd4bf61763b46581fd9174d623516cf3c81edd40e29ffa2777fb6cb0ae3ce535"), // InvalidCompressedPublic,CompressedPoint: invalid public key
        W(350, "invalid", "03efdde3b32872a9effcf3b94cbf73aa7b39f9683ece9121b9852167f4e3da609b"), // WrongCurve,CompressedPoint: public key is a low order point on twist
        W(351, "invalid", "02efdde3b32872a9effcf3b94cbf73aa7b39f9683ece9121b9852167f4e3da609b"), // WrongCurve,CompressedPoint: public key is a low order point on twist
        W(352, "invalid", "02c49524b2adfd8f5f972ef554652836e2efb2d306c6d3b0689234cec93ae73db5"), // WrongCurve,CompressedPoint: public key is a low order point on twist
        W(353, "invalid", "0318f9bae7747cd844e98525b7ccd0daf6e1d20a818b2175a9a91e4eae5343bc98"), // WrongCurve,CompressedPoint: public key is a low order point on twist
        W(354, "invalid", "0218f9bae7747cd844e98525b7ccd0daf6e1d20a818b2175a9a91e4eae5343bc98"), // WrongCurve,CompressedPoint: public key is a low order point on twist
        W(355, "invalid", "03c49524b2adfd8f5f972ef554652836e2efb2d306c6d3b0689234cec93ae73db5"), // WrongCurve,CompressedPoint: public key is a low order point on twist
    )

    @Test(timeout = 30_000)
    fun validPointsAreReadAndInvalidOnesRefused() {
        assertEquals(40, cases.size)
        for (case in cases) {
            val encoded = unhex(case.public)
            if (case.result == "invalid") {
                assertThrows("tcId ${case.id}", IllegalArgumentException::class.java) { read(encoded) }
            } else {
                val key = read(encoded)
                assertEquals("tcId ${case.id}", true, Hybrid.onCurve(key.w.affineX, key.w.affineY))
            }
        }
    }

    @Test(timeout = 30_000)
    fun theCompressedFormOfCase1GivesCase1sPoint() { // tcId 2 is tcId 1's point, compressed
        assertEquals(read(unhex(cases.single { it.id == 1 }.public)).w, read(unhex(cases.single { it.id == 2 }.public)).w)
    }
}
