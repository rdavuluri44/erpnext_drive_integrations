// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude); adapt, do not
// wire in unchanged. See ../../../../../../../README.md.
package com.example.erp.appkey

import java.io.ByteArrayOutputStream

/**
 * The part of CBOR (RFC 8949) that WebAuthn needs, as an encoder only: unsigned and negative integers, byte strings,
 * text strings, arrays, maps and the two booleans. Definite lengths and the shortest head always (preferred
 * serialisation). Map keys are sorted the CTAP2 canonical way (shorter encoded key first, then byte by byte), so the
 * same value always gives the same bytes; for the three maps this reference writes (the COSE key, the attestation
 * object and its statement) that order is also the order the sign-in service's own test encoder uses, so the bytes
 * are equal to the server side's byte for byte (cross-checked by crosscheck/cross_check.py).
 *
 * No library: the app has no CBOR library today, and WebAuthn's registration needs about forty lines of it.
 */
object Cbor {
    fun encode(value: Any?): ByteArray = ByteArrayOutputStream().also { write(it, value, 0) }.toByteArray()

    private fun write(out: ByteArrayOutputStream, value: Any?, depth: Int) {
        require(depth <= 16) { "CBOR nested too deep" }
        when (value) {
            is Boolean -> out.write(if (value) 0xF5 else 0xF4)
            is Int -> integer(out, value.toLong())
            is Long -> integer(out, value)
            is ByteArray -> {
                head(out, 2, value.size.toLong())
                out.write(value)
            }
            is String -> {
                val raw = value.toByteArray(Charsets.UTF_8)
                head(out, 3, raw.size.toLong())
                out.write(raw)
            }
            is List<*> -> {
                head(out, 4, value.size.toLong())
                value.forEach { write(out, it, depth + 1) }
            }
            is Map<*, *> -> {
                val entries = value.entries.map { (k, v) ->
                    require(k is String || k is Int || k is Long) { "CBOR map keys are text or integers here" }
                    encode(k) to v
                }.sortedWith { a, b -> canonical(a.first, b.first) }
                for (i in 1 until entries.size) require(!entries[i].first.contentEquals(entries[i - 1].first)) { "a CBOR map key twice" }
                head(out, 5, entries.size.toLong())
                for ((key, item) in entries) {
                    out.write(key)
                    write(out, item, depth + 1)
                }
            }
            else -> throw IllegalArgumentException("not encodable as CBOR here: " + (value?.let { it::class.simpleName } ?: "null"))
        }
    }

    private fun integer(out: ByteArrayOutputStream, n: Long) = if (n >= 0) head(out, 0, n) else head(out, 1, -1 - n)

    /** The head of an item: major type and argument, in the fewest bytes. [n] is never negative here. */
    private fun head(out: ByteArrayOutputStream, major: Int, n: Long) {
        val type = major shl 5
        when {
            n < 24 -> out.write(type or n.toInt())
            n < 0x100 -> { out.write(type or 24); out.write(n.toInt()) }
            n < 0x10000 -> { out.write(type or 25); for (s in intArrayOf(8, 0)) out.write((n ushr s).toInt() and 0xFF) }
            n < 0x100000000L -> { out.write(type or 26); for (s in intArrayOf(24, 16, 8, 0)) out.write((n ushr s).toInt() and 0xFF) }
            else -> { out.write(type or 27); for (s in 56 downTo 0 step 8) out.write((n ushr s).toInt() and 0xFF) }
        }
    }

    /** CTAP2 canonical order of two encoded keys: the shorter first, then byte by byte as unsigned. */
    private fun canonical(a: ByteArray, b: ByteArray): Int {
        if (a.size != b.size) return a.size - b.size
        for (i in a.indices) {
            val d = (a[i].toInt() and 0xFF) - (b[i].toInt() and 0xFF)
            if (d != 0) return d
        }
        return 0
    }
}
