// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

/**
 * A small, strict JSON reader and writer (RFC 8259), so this reference needs no library and runs on the plain JVM.
 * Objects read as `Map<String, Any?>` (in their order), arrays as `List<Any?>`, numbers as `Long` when they are whole
 * and `Double` otherwise. In the app, Android's own `org.json` can take its place; nothing here depends on this one.
 */
object Json {
    class Malformed(message: String) : Exception(message)

    private const val MAX_DEPTH = 64
    private const val MAX_CHARS = 1_000_000

    fun parse(text: String): Any? {
        if (text.length > MAX_CHARS) throw Malformed("answer too large")
        val reader = Reader(text)
        val value = reader.value(0)
        reader.space()
        if (reader.i != text.length) throw Malformed("text after the value")
        return value
    }

    /** The value as an object, or [Malformed]. */
    @Suppress("UNCHECKED_CAST")
    fun obj(text: String): Map<String, Any?> = parse(text) as? Map<String, Any?> ?: throw Malformed("not an object")

    fun write(value: Any?): String = StringBuilder().also { write(it, value) }.toString()

    private fun write(out: StringBuilder, value: Any?) {
        when (value) {
            null -> out.append("null")
            is Boolean -> out.append(value)
            is Int, is Long -> out.append(value.toString())
            is String -> string(out, value)
            is Map<*, *> -> {
                out.append('{')
                value.entries.forEachIndexed { n, (k, v) ->
                    if (n > 0) out.append(',')
                    string(out, k as? String ?: throw IllegalArgumentException("JSON keys are text"))
                    out.append(':')
                    write(out, v)
                }
                out.append('}')
            }
            is List<*> -> {
                out.append('[')
                value.forEachIndexed { n, v ->
                    if (n > 0) out.append(',')
                    write(out, v)
                }
                out.append(']')
            }
            else -> throw IllegalArgumentException("not writable as JSON here: " + value::class.simpleName)
        }
    }

    private fun string(out: StringBuilder, s: String) {
        out.append('"')
        for (c in s) {
            when {
                c == '"' -> out.append("\\\"")
                c == '\\' -> out.append("\\\\")
                c == '\n' -> out.append("\\n")
                c == '\r' -> out.append("\\r")
                c == '\t' -> out.append("\\t")
                c < ' ' -> out.append(String.format("\\u%04x", c.code))
                else -> out.append(c)
            }
        }
        out.append('"')
    }

    private class Reader(val s: String) {
        var i = 0

        fun space() {
            while (i < s.length && s[i] in " \t\r\n") i++
        }

        fun value(depth: Int): Any? {
            if (depth > MAX_DEPTH) throw Malformed("nested too deep")
            space()
            if (i >= s.length) throw Malformed("value expected")
            return when (s[i]) {
                '{' -> obj(depth)
                '[' -> array(depth)
                '"' -> string()
                't' -> word("true", true)
                'f' -> word("false", false)
                'n' -> word("null", null)
                else -> number()
            }
        }

        private fun word(w: String, v: Any?): Any? {
            if (!s.startsWith(w, i)) throw Malformed("unknown word")
            i += w.length
            return v
        }

        private fun obj(depth: Int): Map<String, Any?> {
            val out = LinkedHashMap<String, Any?>()
            i++
            space()
            if (i < s.length && s[i] == '}') { i++; return out }
            while (true) {
                space()
                if (i >= s.length || s[i] != '"') throw Malformed("key expected")
                val key = string()
                if (key in out) throw Malformed("a key twice")
                space()
                if (i >= s.length || s[i] != ':') throw Malformed("':' expected")
                i++
                out[key] = value(depth + 1)
                space()
                if (i >= s.length) throw Malformed("unfinished object")
                when (s[i++]) {
                    ',' -> continue
                    '}' -> return out
                    else -> throw Malformed("',' or '}' expected")
                }
            }
        }

        private fun array(depth: Int): List<Any?> {
            val out = ArrayList<Any?>()
            i++
            space()
            if (i < s.length && s[i] == ']') { i++; return out }
            while (true) {
                out.add(value(depth + 1))
                space()
                if (i >= s.length) throw Malformed("unfinished array")
                when (s[i++]) {
                    ',' -> continue
                    ']' -> return out
                    else -> throw Malformed("',' or ']' expected")
                }
            }
        }

        private fun string(): String {
            val out = StringBuilder()
            i++
            while (true) {
                if (i >= s.length) throw Malformed("unfinished text")
                val c = s[i++]
                when {
                    c == '"' -> return out.toString()
                    c == '\\' -> {
                        if (i >= s.length) throw Malformed("unfinished escape")
                        when (val e = s[i++]) {
                            '"', '\\', '/' -> out.append(e)
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000C')
                            'n' -> out.append('\n')
                            'r' -> out.append('\r')
                            't' -> out.append('\t')
                            'u' -> {
                                if (i + 4 > s.length) throw Malformed("short \\u escape")
                                val hex = s.substring(i, i + 4)
                                if (!hex.all { it in "0123456789abcdefABCDEF" }) throw Malformed("bad \\u escape")
                                out.append(hex.toInt(16).toChar())
                                i += 4
                            }
                            else -> throw Malformed("unknown escape")
                        }
                    }
                    c < ' ' -> throw Malformed("control character in text")
                    else -> out.append(c)
                }
            }
        }

        private fun number(): Any {
            val start = i
            if (i < s.length && s[i] == '-') i++
            if (i >= s.length || !s[i].isDigit()) throw Malformed("number expected")
            if (s[i] == '0') i++ else while (i < s.length && s[i].isDigit()) i++
            var whole = true
            if (i < s.length && s[i] == '.') {
                whole = false
                i++
                if (i >= s.length || !s[i].isDigit()) throw Malformed("digits after '.'")
                while (i < s.length && s[i].isDigit()) i++
            }
            if (i < s.length && (s[i] == 'e' || s[i] == 'E')) {
                whole = false
                i++
                if (i < s.length && (s[i] == '+' || s[i] == '-')) i++
                if (i >= s.length || !s[i].isDigit()) throw Malformed("digits in the exponent")
                while (i < s.length && s[i].isDigit()) i++
            }
            val text = s.substring(start, i)
            return if (whole) text.toLongOrNull() ?: text.toDouble() else text.toDouble()
        }
    }
}

/** Small accessors for the answers this reference reads. */
@Suppress("UNCHECKED_CAST")
internal fun Map<String, Any?>.objOrNull(key: String): Map<String, Any?>? = this[key] as? Map<String, Any?>

internal fun Map<String, Any?>.text(key: String): String? = this[key] as? String

@Suppress("UNCHECKED_CAST")
internal fun Map<String, Any?>.list(key: String): List<Any?> = this[key] as? List<Any?> ?: emptyList()
